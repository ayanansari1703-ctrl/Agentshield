from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TaskRequest(BaseModel):
    """The task the signed-in user gives the agent. Identity comes from the token."""

    model_config = ConfigDict(extra="forbid")

    task: str = Field(min_length=1, max_length=5000)


class TaskResponse(BaseModel):
    status: Literal["completed", "max_steps"]
    # The model's final answer; None when the loop ran out of steps.
    answer: str | None
    steps: int
    # One entry per proposed tool call: step, tool, decision, reason code, request id.
    trace: list[dict]
