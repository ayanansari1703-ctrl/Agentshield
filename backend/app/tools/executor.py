"""The single executor the gateway controls.

Every tool call goes through `execute_tool` — there is no other way to run a tool.
Deny by default (rule 2): an unknown tool, a disallowed role, invalid arguments or any
error inside the gateway results in BLOCK, never in execution.
"""

from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.db.models import User
from app.tools import definitions  # noqa: F401  (import registers the tools)
from app.tools import gateway_scope
from app.tools.registry import RiskLevel, get_tool


@dataclass
class ToolResult:
    tool: str
    status: str  # "executed" or "blocked"
    risk: RiskLevel | None = None
    output: dict | None = None
    reason: str | None = None


def blocked(tool: str, reason: str) -> ToolResult:
    return ToolResult(tool=tool, status="blocked", reason=reason)


def execute_tool(db: Session, user: User, tool_name: str, arguments: Any) -> ToolResult:
    try:
        tool = get_tool(tool_name)
        if tool is None:
            return blocked(tool_name, "unknown tool")

        if user.role not in tool.allowed_roles:
            return blocked(tool_name, "your role may not call this tool")

        if not isinstance(arguments, dict):
            return blocked(tool_name, "arguments must be a JSON object")
        try:
            args = tool.args_model.model_validate(arguments)
        except ValidationError:
            return blocked(tool_name, "invalid arguments")

        # Handler-specific authorization (e.g. customer assignment) raises; anything it
        # raises is a BLOCK, not a crash.
        with gateway_scope.gateway():
            output = tool.handler(db, user, args)
        return ToolResult(tool=tool_name, status="executed", risk=tool.risk, output=output)
    except PermissionError as exc:
        return blocked(tool_name, str(exc) or "not permitted")
    except LookupError as exc:
        return blocked(tool_name, str(exc) or "not found")
    except Exception:
        # Rule 2: any error inside the gateway results in BLOCK.
        return blocked(tool_name, "internal error; request blocked")
