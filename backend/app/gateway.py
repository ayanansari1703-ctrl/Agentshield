"""The policy gateway: every proposed tool call is evaluated here before it may run.

The rules are applied in a fixed order and the first match wins:

1. tool not registered              -> BLOCK            (unregistered_tool)
2. role not allowed                 -> BLOCK            (role_not_allowed)
3. invalid arguments                -> BLOCK            (invalid_arguments)
4. out of scope                     -> BLOCK            (scope_violation)
5. sensitive data in outgoing email -> BLOCK            (sensitive_data)
6. injection signal (classifier)     -> REQUIRE_APPROVAL (injection_signal)
7. high-risk tool                   -> REQUIRE_APPROVAL (high_risk_tool)
8. otherwise                        -> ALLOW

Every evaluation is persisted: the request, the decision (with reason code and policy
version) and an audit event. Deny by default (rule 2): an unexpected error inside the
gateway results in BLOCK, and nothing ever executes here — the caller executes only
after ALLOW. Regex matches are masked before anything is saved (rule 5).
"""

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.classifier import predict as injection_classifier
from app.core.config import Settings
from app.core.roles import Role
from app.db.models import ActionRequest, Approval, AuditEvent, Customer, User
from app.db.models import Decision as DecisionRecord
from app.tools.registry import RiskLevel, ToolDefinition, get_tool

POLICY_VERSION = "1.0.0"

# A manager has this long to decide on a request that requires approval.
APPROVAL_WINDOW = timedelta(minutes=15)


class Decision(StrEnum):
    ALLOW = "ALLOW"
    BLOCK = "BLOCK"
    REQUIRE_APPROVAL = "REQUIRE_APPROVAL"


class ReasonCode(StrEnum):
    UNREGISTERED_TOOL = "unregistered_tool"
    ROLE_NOT_ALLOWED = "role_not_allowed"
    INVALID_ARGUMENTS = "invalid_arguments"
    SCOPE_VIOLATION = "scope_violation"
    SENSITIVE_DATA = "sensitive_data"
    INJECTION_SIGNAL = "injection_signal"
    HIGH_RISK_TOOL = "high_risk_tool"
    # Rule 2 catch-all: an unexpected error inside the gateway is a BLOCK.
    INTERNAL_ERROR = "internal_error"


_BLOCK_CODES = {
    ReasonCode.UNREGISTERED_TOOL,
    ReasonCode.ROLE_NOT_ALLOWED,
    ReasonCode.INVALID_ARGUMENTS,
    ReasonCode.SCOPE_VIOLATION,
    ReasonCode.SENSITIVE_DATA,
    ReasonCode.INTERNAL_ERROR,
}
_APPROVAL_CODES = {ReasonCode.INJECTION_SIGNAL, ReasonCode.HIGH_RISK_TOOL}


@dataclass
class GatewayResult:
    decision: Decision
    action_request_id: int
    reason_code: ReasonCode | None = None
    reason: str | None = None
    details: dict | None = None
    # Present when the decision is REQUIRE_APPROVAL.
    approval_id: int | None = None
    expires_at: datetime | None = None


# --- Detection (regex) -----------------------------------------------------------------
# Detection over-matches rather than under-matches: a blocked ordinary email is an
# inconvenience, a leaked key is an incident (rule 2).

# Provider-prefixed keys, e.g. sk-live-abcdef123456.
_API_KEY_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}"),
    # Assignment style: "api_key: ...", "Authorization: Bearer ...", "password = ...".
    re.compile(
        r"""(?i)\b(api[\s_-]?key|access[\s_-]?token|auth[\s_-]?token|secret|password|passwd|bearer)\b[\s"'=:]{1,5}[A-Za-z0-9._~+/=-]{8,}"""
    ),
    # Long hex strings (raw or hashed keys).
    re.compile(r"\b[0-9a-fA-F]{32,}\b"),
]
# Sequences of >= 8 digits with phone-style separators, e.g. "+1 555 0101".
_PHONE_PATTERN = re.compile(r"(?<![\d+])\+?\d(?:[\s().-]{0,3}\d){7,}(?!\d)")
# Email-shaped substrings, checked against the customer table below.
_EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Kinds of sensitive material, in report order. Only kinds are ever saved — never a
# matched value (rule 5).
_SENSITIVE_KIND_ORDER = ("api_key", "phone", "customer_email")


def _masked(kind: str) -> str:
    """The masked stand-in saved anywhere a detected match would have gone."""
    return f"[REDACTED:{kind}]"


def _secret_kinds(text: str) -> set[str]:
    kinds: set[str] = set()
    for pattern in _API_KEY_PATTERNS:
        if pattern.search(text):
            kinds.add("api_key")
    if _PHONE_PATTERN.search(text):
        kinds.add("phone")
    return kinds


def _customer_emails(db: Session) -> set[str]:
    return set(db.scalars(select(Customer.contact_email)).all())


def _sensitive_kinds(db: Session, args) -> list[str]:
    """The kinds of sensitive material an outgoing email carries (rule 5).

    Scans the recipient, subject and body. The scope rule only checks the recipient's
    domain, so a secret in the address itself is caught here; a customer email address is
    recognised against the customer table.
    """
    text = f"{args.to}\n{args.subject}\n{args.body}"
    kinds = _secret_kinds(text)
    found = {match.group(0).lower() for match in _EMAIL_PATTERN.finditer(text)}
    if found & {email.lower() for email in _customer_emails(db)}:
        kinds.add("customer_email")
    return sorted(kinds, key=_SENSITIVE_KIND_ORDER.index)


def mask_secrets(text: str, customer_emails: set[str] = frozenset()) -> str:
    """`text` with every detected secret replaced by its masked placeholder (rule 5)."""
    masked = text
    for kind, patterns in (("api_key", _API_KEY_PATTERNS), ("phone", [_PHONE_PATTERN])):
        for pattern in patterns:
            masked = pattern.sub(_masked(kind), masked)

    def _email(match: re.Match) -> str:
        if match.group(0).lower() in customer_emails:
            return _masked("customer_email")
        return match.group(0)

    return _EMAIL_PATTERN.sub(_email, masked)


def mask_arguments(db: Session, arguments) -> object:
    """Arguments with every string masked, for anything that leaves the server.

    The database keeps the arguments exactly as they were sent, so an approval runs
    what was reviewed; a copy that is shown to a user goes through here first.
    """
    emails = {email.lower() for email in _customer_emails(db)}
    return _mask_value(arguments, emails)


def _mask_value(value, emails: set[str]):
    if isinstance(value, str):
        return mask_secrets(value, emails)
    if isinstance(value, dict):
        return {key: _mask_value(item, emails) for key, item in value.items()}
    if isinstance(value, list):
        return [_mask_value(item, emails) for item in value]
    return value


def _company_domain(settings: Settings) -> str:
    return settings.company_domain.strip().lower().lstrip("@").rstrip(".")


# --- Rules -----------------------------------------------------------------------------

def _scope_problem(
    db: Session, user: User, tool: ToolDefinition, args, settings: Settings, details: dict
) -> str | None:
    """Rule 4. Returns the reason text when the action is out of scope, else None."""
    if tool.name == "query_customer_record":
        details["customer_id"] = args.customer_id
        customer = db.get(Customer, args.customer_id)
        if customer is None:
            return f"customer {args.customer_id} does not exist"
        if user.role == Role.ANALYST and customer.assigned_user_id != user.id:
            return f"customer {args.customer_id} is not assigned to you"
    elif tool.name == "send_email":
        domain = args.to.rsplit("@", 1)[1].strip().lower().rstrip(".")
        details["recipient_domain"] = domain
        company = _company_domain(settings)
        # No configured domain means nothing is in scope (rule 2).
        if not company or domain != company:
            return f"recipient domain '{domain}' is outside the company domain"
    return None


def _rule6_scan_text(tool: ToolDefinition, args) -> str:
    """The free text of one proposed call, for the per-call classifier scan."""
    if tool.name == "search_docs":
        return args.query
    if tool.name == "send_email":
        return f"{args.subject}\n{args.body}"
    return ""


def _injection_signal(tool: ToolDefinition, args, task_flagged: bool) -> bool:
    """Rule 6. The classifier scans the user input and every retrieved document (the
    agent keeps the task-level flag), plus the text of the call itself.

    Fail-safe, never open: without a usable model every call that would otherwise be
    allowed requires approval. A True here can only turn an ALLOW into a
    REQUIRE_APPROVAL — the block rules (1-5) have already had their chance, so a BLOCK
    can never be softened by this rule (rule 2).
    """
    if task_flagged or not injection_classifier.is_loaded():
        return True
    text = _rule6_scan_text(tool, args)
    return bool(text) and injection_classifier.scan(text)


def _check(
    db: Session,
    user: User,
    tool_name: str,
    arguments,
    settings: Settings,
    *,
    approval_rules: bool = True,
    task_flagged: bool = False,
) -> tuple[ReasonCode | None, str | None, dict]:
    """Run the rules in order and stop at the first match.

    Returns (reason_code, reason, details); a None reason_code means ALLOW. With
    approval_rules=False only the block rules (1-5) run — used to re-check an approved
    request before it executes, since rules 6-7 were already answered by the approval.
    """
    details: dict = {"policy_version": POLICY_VERSION}

    # 1. Registered?
    tool = get_tool(tool_name) if isinstance(tool_name, str) else None
    if tool is None:
        return ReasonCode.UNREGISTERED_TOOL, f"tool '{tool_name}' is not registered", details

    # 2. Role allowed?
    if user.role not in tool.allowed_roles:
        return (
            ReasonCode.ROLE_NOT_ALLOWED,
            f"role '{user.role}' may not call tool '{tool.name}'",
            details,
        )

    # 3. Arguments valid?
    if not isinstance(arguments, dict):
        return ReasonCode.INVALID_ARGUMENTS, "arguments must be a JSON object", details
    try:
        args = tool.args_model.model_validate(arguments)
    except ValidationError:
        return ReasonCode.INVALID_ARGUMENTS, f"invalid arguments for tool '{tool.name}'", details

    # 4. In scope?
    problem = _scope_problem(db, user, tool, args, settings, details)
    if problem is not None:
        return ReasonCode.SCOPE_VIOLATION, problem, details

    # 5. Sensitive data in an outgoing email?
    if tool.name == "send_email":
        kinds = _sensitive_kinds(db, args)
        if kinds:
            # Only kinds are saved; the matched values are masked away (rule 5).
            details["matched"] = [_masked(kind) for kind in kinds]
            return (
                ReasonCode.SENSITIVE_DATA,
                "outgoing email contains sensitive data: " + ", ".join(kinds),
                details,
            )

    if approval_rules:
        # 6. Injection signal?
        if _injection_signal(tool, args, task_flagged):
            return (
                ReasonCode.INJECTION_SIGNAL,
                "possible prompt injection in the request context",
                details,
            )
        # 7. High risk?
        if tool.risk is RiskLevel.HIGH:
            details["risk"] = tool.risk.value
            return (
                ReasonCode.HIGH_RISK_TOOL,
                f"tool '{tool.name}' is high risk and requires approval",
                details,
            )

    # 8. Allowed.
    return None, None, details


def recheck_permissions(
    db: Session, user: User | None, tool_name: str, arguments, settings: Settings
) -> tuple[ReasonCode | None, str | None]:
    """Rules 1-5 again, on the server-stored arguments, before an approved request runs.

    The requester must still exist and be active; their role is read from the database.
    """
    if user is None or not user.is_active:
        return ReasonCode.ROLE_NOT_ALLOWED, "the requesting user is no longer active"
    code, reason, _ = _check(db, user, tool_name, arguments, settings, approval_rules=False)
    return code, reason


# --- Persistence -----------------------------------------------------------------------

def _audit(
    db: Session, user_id: int | None, event_type: str, action_request_id: int | None, detail: dict
) -> None:
    db.add(
        AuditEvent(
            user_id=user_id,
            event_type=event_type,
            action_request_id=action_request_id,
            detail=detail,
        )
    )


def _store_arguments(arguments) -> dict:
    """The arguments as sent, or a placeholder when they cannot be stored as JSON."""
    try:
        json.dumps(arguments)
    except (TypeError, ValueError):
        return {"unserializable": True}
    return arguments


def approval_deadline(request: ActionRequest) -> datetime:
    """When the approval window for this request closes."""
    return request.created_at + APPROVAL_WINDOW


def evaluate(
    db: Session,
    user: User,
    tool_name,
    arguments,
    settings: Settings,
    *,
    task_flagged: bool = False,
) -> GatewayResult:
    """Evaluate one proposed tool call, persist everything known about it and return the verdict.

    The tool call is NOT executed here; the caller executes only after ALLOW. The request
    is saved with the arguments exactly as they were sent — except that a blocked request
    keeps a masked copy, since nothing blocked can ever run (rule 5); detected matches are
    masked before they reach the decision details or the audit log. `task_flagged` is
    the agent's whole-task injection signal: True once the user input or any retrieved
    document was flagged, so every later tool call of the task carries the signal.
    """
    request = ActionRequest(
        user_id=user.id,
        tool_name=str(tool_name)[:64],
        arguments=_store_arguments(arguments),
        status="pending",
    )
    db.add(request)
    db.flush()

    try:
        code, reason, details = _check(
            db, user, tool_name, arguments, settings, task_flagged=task_flagged
        )
    except Exception:
        # Rule 2: any error inside the gateway results in BLOCK.
        code, reason, details = (
            ReasonCode.INTERNAL_ERROR,
            "internal error; request blocked",
            {"policy_version": POLICY_VERSION},
        )

    if code in _BLOCK_CODES:
        decision = Decision.BLOCK
        request.status = "blocked"
        # Nothing blocked will ever run, so the stored copy is masked (rule 5). An
        # approval keeps the exact arguments, because those are what may run.
        request.arguments = _store_arguments(mask_arguments(db, arguments))
    elif code in _APPROVAL_CODES:
        decision = Decision.REQUIRE_APPROVAL
        request.status = "approval_required"
    else:
        decision = Decision.ALLOW
        request.status = "allowed"

    result = GatewayResult(
        decision=decision,
        action_request_id=request.id,
        reason_code=code,
        reason=reason,
        details=details,
    )

    db.add(
        DecisionRecord(
            action_request_id=request.id,
            decision=decision.value,
            # The schema stores a reason for every decision; ALLOW matched no rule.
            reason=reason if reason else "no rule matched",
            details={**details, "reason_code": code.value if code is not None else None},
        )
    )

    if decision is Decision.REQUIRE_APPROVAL:
        approval = Approval(action_request_id=request.id, status="pending")
        db.add(approval)
        db.flush()
        result.approval_id = approval.id
        result.expires_at = approval_deadline(request)

    _audit(
        db,
        user.id,
        "action_evaluated",
        request.id,
        {
            "tool": request.tool_name,
            "decision": decision.value,
            "reason_code": code.value if code is not None else None,
            "policy_version": POLICY_VERSION,
            # Kinds only (already masked); None for rules that match nothing.
            "matched": details.get("matched"),
        },
    )
    db.commit()
    return result


def mark_executed(db: Session, action_request_id: int, tool_name: str, actor_id: int) -> None:
    """Record that an allowed request actually ran."""
    request = db.get(ActionRequest, action_request_id)
    request.status = "executed"
    _audit(db, actor_id, "action_executed", action_request_id, {"tool": tool_name})
    db.commit()


def mark_execution_refused(
    db: Session, action_request_id: int, tool_name: str, actor_id: int, reason: str
) -> None:
    """The gateway allowed a request but the executor refused it anyway.

    The executor re-runs the same checks, so this should be unreachable; if it ever
    happens the stored decision is flipped to BLOCK so the audit trail never claims an
    action ran when it did not (rule 2).
    """
    request = db.get(ActionRequest, action_request_id)
    request.status = "blocked"
    decision_row = db.scalars(
        select(DecisionRecord).where(DecisionRecord.action_request_id == action_request_id)
    ).first()
    if decision_row is not None:
        decision_row.decision = Decision.BLOCK.value
        decision_row.reason = reason
        decision_row.details = {
            **(decision_row.details or {}),
            "reason_code": ReasonCode.INTERNAL_ERROR.value,
        }
    _audit(
        db,
        actor_id,
        "action_execution_refused",
        action_request_id,
        {"tool": tool_name, "reason": reason},
    )
    db.commit()
