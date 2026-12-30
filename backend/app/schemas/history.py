"""Response models for the read-only views: overview counts, action history, audit log.

Everything here is a copy of what the gateway stored, with arguments masked on the way
out (rule 5). Decision and reason codes are plain strings: the tables are read directly.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

from app.schemas.gateway import ApprovalStatus


class ActionOut(BaseModel):
    """One evaluated tool call, as listed on the overview and in the history."""

    id: int
    tool: str
    user: str
    status: str
    decision: str
    reason_code: str | None
    reason: str
    created_at: datetime
    approval_status: ApprovalStatus | None = None
    expires_at: datetime | None = None


class ActionDetail(ActionOut):
    arguments: dict[str, Any]
    details: dict[str, Any] | None
    policy_version: str
    approver: str | None = None
    approval_comment: str | None = None
    audit: list["AuditEventOut"]


class AuditEventOut(BaseModel):
    id: int
    created_at: datetime
    event_type: str
    # The user the event is about; system events (e.g. an expiry) have none.
    actor: str | None
    action_request_id: int | None
    tool: str | None
    detail: dict[str, Any] | None


class ActionPage(BaseModel):
    items: list[ActionOut]
    total: int


class AuditPage(BaseModel):
    items: list[AuditEventOut]
    total: int


class Overview(BaseModel):
    total: int
    # The gateway allowed it, and it ran.
    allowed: int
    blocked: int
    # Sent for approval and still waiting for a manager.
    pending: int
    # Sent for approval and since approved, rejected, expired or blocked.
    decided: int
    recent: list[ActionOut]


HistoryFilter = Literal["ALLOW", "BLOCK", "REQUIRE_APPROVAL"]
