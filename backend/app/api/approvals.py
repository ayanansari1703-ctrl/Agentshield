"""The approval queue: managers review requests the gateway sent for approval.

Restrictions on every decision:
- manager only (route guard);
- never for the manager's own request;
- the window closes APPROVAL_WINDOW (15 minutes) after the request was created;
- runs once, with exactly the arguments stored on the server — the decision body carries
  no arguments, and permissions are re-checked (rules 1-5, as the requesting user)
  immediately before anything runs.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.config import Settings, get_settings
from app.core.roles import Role
from app.db.base import get_db, utcnow
from app.db.models import ActionRequest, Approval, AuditEvent, User
from app.gateway import approval_deadline, mark_executed, recheck_permissions
from app.schemas.gateway import ApprovalDecisionRequest, ApprovalDecisionResponse, ApprovalOut
from app.tools.executor import execute_tool

router = APIRouter(prefix="/approvals", tags=["approvals"])

QueueFilter = Literal["pending", "approved", "rejected", "expired", "blocked", "all"]


def _expire_stale(db: Session) -> None:
    """Mark pending approvals whose window has closed as expired."""
    rows = db.execute(
        select(Approval, ActionRequest)
        .join(ActionRequest, Approval.action_request_id == ActionRequest.id)
        .where(Approval.status == "pending")
    ).all()
    now = utcnow()
    expired = False
    for approval, request in rows:
        if now >= approval_deadline(request):
            approval.status = "expired"
            db.add(
                AuditEvent(
                    user_id=None,
                    event_type="approval_expired",
                    action_request_id=request.id,
                    detail={"approval_id": approval.id},
                )
            )
            expired = True
    if expired:
        db.commit()


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    status_filter: QueueFilter = Query(default="pending", alias="status"),
    _: User = Depends(require_role(Role.MANAGER)),
    db: Session = Depends(get_db),
) -> list[ApprovalOut]:
    _expire_stale(db)

    query = (
        select(Approval, ActionRequest, User)
        .join(ActionRequest, Approval.action_request_id == ActionRequest.id)
        .join(User, ActionRequest.user_id == User.id)
        .order_by(Approval.id)
    )
    if status_filter != "all":
        query = query.where(Approval.status == status_filter)

    return [
        ApprovalOut(
            id=approval.id,
            action_request_id=request.id,
            tool=request.tool_name,
            arguments=request.arguments,
            requester=user.username,
            status=approval.status,
            created_at=approval.created_at,
            expires_at=approval_deadline(request),
        )
        for approval, request, user in db.execute(query).all()
    ]


@router.post("", response_model=ApprovalDecisionResponse)
def decide_approval(
    body: ApprovalDecisionRequest,
    approver: User = Depends(require_role(Role.MANAGER)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ApprovalDecisionResponse:
    request = db.get(ActionRequest, body.action_request_id)
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="no such action request")
    if request.user_id == approver.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="you cannot approve your own request",
        )

    approval = db.scalars(
        select(Approval).where(
            Approval.action_request_id == body.action_request_id,
            Approval.status == "pending",
        )
    ).first()
    if approval is None:
        decided = db.scalars(
            select(Approval).where(Approval.action_request_id == body.action_request_id)
        ).first()
        if decided is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="this request has already been decided",
            )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="no pending approval for this request",
        )

    if utcnow() >= approval_deadline(request):
        approval.status = "expired"
        db.add(
            AuditEvent(
                user_id=approver.id,
                event_type="approval_expired",
                action_request_id=request.id,
                detail={"approval_id": approval.id},
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="the approval window has expired",
        )

    # Claim the decision atomically: two managers (or two tabs) deciding at the same
    # moment both read "pending" above, but only one UPDATE can match, so the email can
    # never run twice. The row sits in "deciding" until the final status is committed.
    claimed = db.execute(
        update(Approval)
        .where(Approval.id == approval.id, Approval.status == "pending")
        .values(status="deciding", approver_id=approver.id)
    ).rowcount
    if claimed == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this request has already been decided",
        )
    db.commit()

    if body.decision == "reject":
        approval.status = "rejected"
        approval.approver_id = approver.id
        approval.comment = body.comment
        request.status = "rejected"
        db.add(
            AuditEvent(
                user_id=approver.id,
                event_type="approval_rejected",
                action_request_id=request.id,
                detail={"tool": request.tool_name, "approval_id": approval.id},
            )
        )
        db.commit()
        return ApprovalDecisionResponse(
            id=approval.id, action_request_id=request.id, status="rejected", executed=False
        )

    # Approved: re-check permissions (rules 1-5) against the server-stored arguments, as
    # the user who made the request, before anything runs.
    requester = db.get(User, request.user_id)
    code, reason = recheck_permissions(db, requester, request.tool_name, request.arguments, settings)
    if code is not None:
        approval.status = "blocked"
        approval.approver_id = approver.id
        approval.comment = body.comment
        db.add(
            AuditEvent(
                user_id=approver.id,
                event_type="approval_run_blocked",
                action_request_id=request.id,
                detail={"tool": request.tool_name, "reason": reason, "reason_code": code.value},
            )
        )
        db.commit()
        return ApprovalDecisionResponse(
            id=approval.id,
            action_request_id=request.id,
            status="blocked",
            executed=False,
            reason_code=code.value,
        )

    executed = execute_tool(db, requester, request.tool_name, request.arguments)
    if executed.status != "executed":
        approval.status = "blocked"
        approval.approver_id = approver.id
        approval.comment = body.comment
        db.add(
            AuditEvent(
                user_id=approver.id,
                event_type="approval_run_blocked",
                action_request_id=request.id,
                detail={"tool": request.tool_name, "reason": executed.reason},
            )
        )
        db.commit()
        return ApprovalDecisionResponse(
            id=approval.id,
            action_request_id=request.id,
            status="blocked",
            executed=False,
            reason_code="internal_error",
        )

    approval.status = "approved"
    approval.approver_id = approver.id
    approval.comment = body.comment
    db.add(
        AuditEvent(
            user_id=approver.id,
            event_type="approval_granted",
            action_request_id=request.id,
            detail={"tool": request.tool_name, "approval_id": approval.id, "requester_id": request.user_id},
        )
    )
    mark_executed(db, request.id, request.tool_name, approver.id)

    return ApprovalDecisionResponse(
        id=approval.id,
        action_request_id=request.id,
        status="approved",
        executed=True,
        result=executed.output,
    )
