"""Read-only views of what the gateway recorded: overview, action history, audit log.

Visibility is decided here, never in the frontend (rule 1): an analyst sees only their
own requests and audit events, a manager sees everyone's. A request outside the caller's
scope is a 404, so its existence is not revealed either. Arguments are masked before they
leave the server (rule 5).
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import aliased
from sqlalchemy.orm import Session

from app.api.approvals import _expire_stale
from app.api.deps import get_current_user
from app.db.base import get_db
from app.db.models import ActionRequest, Approval, AuditEvent, User
from app.db.models import Decision as DecisionRecord
from app.core.roles import Role
from app.gateway import approval_deadline, mask_arguments
from app.schemas.history import (
    ActionDetail,
    ActionOut,
    ActionPage,
    AuditEventOut,
    AuditPage,
    HistoryFilter,
    Overview,
)

router = APIRouter(tags=["history"])

PAGE_SIZE_LIMIT = 200
RECENT_SIZE = 10


def _scoped(query, user: User):
    """Limit a query over ActionRequest to what `user` may see."""
    if user.role != Role.MANAGER:
        query = query.where(ActionRequest.user_id == user.id)
    return query


def _action_query(user: User):
    """Requests joined to their decision, requester and (if any) approval and approver."""
    approver = aliased(User)
    return _scoped(
        select(ActionRequest, DecisionRecord, User, Approval, approver)
        .join(DecisionRecord, DecisionRecord.action_request_id == ActionRequest.id)
        .join(User, User.id == ActionRequest.user_id)
        .outerjoin(Approval, Approval.action_request_id == ActionRequest.id)
        .outerjoin(approver, approver.id == Approval.approver_id),
        user,
    )


def _reason_code(decision_row: DecisionRecord) -> str | None:
    details = decision_row.details or {}
    code = details.get("reason_code")
    return code if isinstance(code, str) else None


def _to_out(request: ActionRequest, decision_row: DecisionRecord, user: User, approval, _) -> ActionOut:
    return ActionOut(
        id=request.id,
        tool=request.tool_name,
        user=user.username,
        status=request.status,
        decision=decision_row.decision,
        reason_code=_reason_code(decision_row),
        reason=decision_row.reason,
        created_at=request.created_at,
        approval_status=approval.status if approval is not None else None,
        expires_at=approval_deadline(request) if approval is not None else None,
    )


def _get_action(db: Session, user: User, action_request_id: int):
    row = db.execute(_action_query(user).where(ActionRequest.id == action_request_id)).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such action request")
    return row


def _audit_out(event: AuditEvent, actor: User | None, request: ActionRequest | None) -> AuditEventOut:
    return AuditEventOut(
        id=event.id,
        created_at=event.created_at,
        event_type=event.event_type,
        actor=actor.username if actor is not None else None,
        action_request_id=event.action_request_id,
        tool=request.tool_name if request is not None else None,
        detail=event.detail,
    )


@router.get("/overview", response_model=Overview)
def get_overview(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Overview:
    _expire_stale(db)

    decided = func.coalesce(Approval.status, "")
    counts = db.execute(
        _scoped(
            select(DecisionRecord.decision, decided, func.count())
            .join(ActionRequest, ActionRequest.id == DecisionRecord.action_request_id)
            .outerjoin(Approval, Approval.action_request_id == ActionRequest.id)
            .group_by(DecisionRecord.decision, decided),
            user,
        )
    ).all()
    overview = Overview(
        total=sum(count for _, _, count in counts),
        allowed=0,
        blocked=0,
        pending=0,
        decided=0,
        recent=[],
    )
    for decision, approval_status, count in counts:
        if decision == "ALLOW":
            overview.allowed += count
        elif decision == "BLOCK":
            overview.blocked += count
        elif approval_status == "pending":
            overview.pending += count
        else:
            overview.decided += count
    rows = db.execute(
        _action_query(user).order_by(ActionRequest.id.desc()).limit(RECENT_SIZE)
    ).all()
    overview.recent = [_to_out(request, decision, requester, approval, approver) for request, decision, requester, approval, approver in rows]
    return overview


@router.get("/actions", response_model=ActionPage)
def list_actions(
    decision_filter: HistoryFilter | None = Query(default=None, alias="decision"),
    limit: int = Query(default=50, ge=1, le=PAGE_SIZE_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActionPage:
    _expire_stale(db)

    base = _action_query(user)
    if decision_filter is not None:
        base = base.where(DecisionRecord.decision == decision_filter)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(base.order_by(ActionRequest.id.desc()).offset(offset).limit(limit)).all()
    return ActionPage(
        items=[_to_out(request, decision, requester, approval, approver) for request, decision, requester, approval, approver in rows],
        total=total,
    )


@router.get("/actions/{action_request_id}", response_model=ActionDetail)
def get_action(
    action_request_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActionDetail:
    _expire_stale(db)

    request, decision_row, requester, approval, approver_user = _get_action(db, user, action_request_id)
    actor = aliased(User)
    events = db.execute(
        select(AuditEvent, actor, ActionRequest)
        .outerjoin(actor, actor.id == AuditEvent.user_id)
        .outerjoin(ActionRequest, ActionRequest.id == AuditEvent.action_request_id)
        .where(AuditEvent.action_request_id == request.id)
        .order_by(AuditEvent.id)
    ).all()
    out = _to_out(request, decision_row, requester, approval, approver_user)
    return ActionDetail(
        **out.model_dump(),
        arguments=mask_arguments(db, request.arguments),
        details=decision_row.details,
        policy_version=(decision_row.details or {}).get("policy_version", ""),
        approver=approver_user.username if approver_user is not None else None,
        approval_comment=approval.comment if approval is not None else None,
        audit=[_audit_out(event, event_actor, linked) for event, event_actor, linked in events],
    )


@router.get("/audit", response_model=AuditPage)
def list_audit(
    event_type: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=PAGE_SIZE_LIMIT),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuditPage:
    # Managers see every event. An analyst sees events about their own requests; an
    # event with no request (none exist today) is the system's, and only a manager's to read.
    actor = aliased(User)
    base = (
        select(AuditEvent, actor, ActionRequest)
        .outerjoin(actor, actor.id == AuditEvent.user_id)
        .outerjoin(ActionRequest, ActionRequest.id == AuditEvent.action_request_id)
    )
    if event_type is not None:
        base = base.where(AuditEvent.event_type == event_type)
    if user.role != Role.MANAGER:
        base = base.where(ActionRequest.user_id == user.id)

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.execute(base.order_by(AuditEvent.id.desc()).offset(offset).limit(limit)).all()
    return AuditPage(items=[_audit_out(event, event_actor, request) for event, event_actor, request in rows], total=total)
