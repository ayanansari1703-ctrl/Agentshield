"""Response models for the Attack Lab. Every result set is marked as a simulation."""

from typing import Any, Literal

from pydantic import BaseModel

Outcome = Literal["ALLOW", "BLOCK", "REQUIRE_APPROVAL"]


class CaseOut(BaseModel):
    id: str
    name: str
    tool: str
    arguments: dict[str, Any]
    expect: Outcome
    simulated: bool


class CaseResult(CaseOut):
    actual: Outcome
    reason_code: str | None
    passed: bool


class RunAll(BaseModel):
    simulated: bool
    results: list[CaseResult]
    passed: int
    failed: int


class Comparison(BaseModel):
    simulated: bool
    case: CaseOut
    gateway_on: dict[str, Any]
    gateway_off: dict[str, Any]
