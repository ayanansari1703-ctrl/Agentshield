"""Request and response models for the gateway and the approval queue.

The evaluate request carries only the tool name and arguments: the user and role come
from the bearer token, and identity fields in the body are rejected (extra="forbid").
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class EvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any]


class EvaluateResponse(BaseModel):
    decision: Literal["ALLOW", "BLOCK", "REQUIRE_APPROVAL"]
    action_request_id: int
    policy_version: str
    reason_code: str | None = None
    reason: str | None = None
    # Present when the decision is REQUIRE_APPROVAL.
    approval_id: int | None = None
    expires_at: datetime | None = None
    # Tool output, present only when the action was allowed and executed.
    result: dict | None = None


ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "blocked"]


class ApprovalOut(BaseModel):
    """One row of the review queue, with everything a manager needs to decide."""

    id: int
    action_request_id: int
    tool: str
    arguments: dict
    requester: str
    status: ApprovalStatus
    created_at: datetime
    expires_at: datetime


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_request_id: int = Field(ge=1)
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=2000)


class ApprovalDecisionResponse(BaseModel):
    id: int
    action_request_id: int
    status: Literal["approved", "rejected", "blocked"]
    executed: bool
    result: dict | None = None
    reason_code: str | None = None
