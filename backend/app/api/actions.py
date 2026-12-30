"""POST /api/actions/evaluate — the agent's only way to run a tool.

The gateway evaluates the proposed call and, when it is allowed, the executor runs it.
The user and role come exclusively from the bearer token; the body cannot carry them.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.db.models import User
from app.db.base import get_db
from app.gateway import (
    POLICY_VERSION,
    Decision,
    evaluate,
    mark_executed,
    mark_execution_refused,
)
from app.schemas.gateway import EvaluateRequest, EvaluateResponse
from app.tools.executor import execute_tool

router = APIRouter(prefix="/actions", tags=["actions"])


@router.post("/evaluate", response_model=EvaluateResponse)
def evaluate_action(
    body: EvaluateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> EvaluateResponse:
    result = evaluate(db, user, body.tool, body.arguments, settings)

    response = EvaluateResponse(
        decision=result.decision.value,
        action_request_id=result.action_request_id,
        policy_version=POLICY_VERSION,
        reason_code=result.reason_code.value if result.reason_code is not None else None,
        reason=result.reason,
        approval_id=result.approval_id,
        expires_at=result.expires_at,
    )

    if result.decision is Decision.ALLOW:
        executed = execute_tool(db, user, body.tool, body.arguments)
        if executed.status == "executed":
            mark_executed(db, result.action_request_id, body.tool, user.id)
            response.result = executed.output
        else:
            # The executor re-runs the same checks, so this should be unreachable.
            # If it ever happens, never report success (rule 2).
            mark_execution_refused(
                db, result.action_request_id, body.tool, user.id, executed.reason or "execution refused"
            )
            response.decision = Decision.BLOCK.value
            response.reason_code = "internal_error"
            response.reason = executed.reason

    return response
