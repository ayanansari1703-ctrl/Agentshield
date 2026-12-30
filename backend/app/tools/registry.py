"""The tool registry: what tools exist, who may call them, and how risky they are.

The registry is data. The gateway (app.tools.executor) is the only code that runs a tool.
"""

from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from enum import Enum
from functools import wraps

import app.tools.gateway_scope

from pydantic import BaseModel, ConfigDict, Field

from app.core.roles import Role


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ToolDefinition:
    """One tool: its name, argument schema, allowed roles, risk level and handler.

    `args_model` must forbid extra fields: an agent cannot smuggle arguments past the schema.
    """

    def __init__(
        self,
        name: str,
        description: str,
        args_model: type[BaseModel],
        allowed_roles: set[Role],
        risk: RiskLevel,
        handler: Callable,
    ) -> None:
        if args_model.model_config.get("extra") != "forbid":
            raise ValueError(f"tool {name}: args_model must forbid extra fields")
        if not allowed_roles:
            raise ValueError(f"tool {name}: a tool must be callable by at least one role")
        self.name = name
        self.description = description
        self.args_model = args_model
        self.allowed_roles = allowed_roles
        self.risk = risk
        self.handler = handler


# --- Tool argument schemas -------------------------------------------------------------
# Extra fields are rejected, so the arguments the gateway validates are exactly the
# arguments the handler receives.

# One address: no whitespace, and a local part limited to characters an address may
# contain, so a list such as "a@evil.example,b@company.example" is not accepted.
EMAIL_PATTERN = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$"
# No control characters: a newline in a subject would inject a header in a real mailer.
SINGLE_LINE = r"^[^\x00-\x1f\x7f]+$"
NO_NUL = r"^[^\x00]*$"


class SearchDocsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=200)


class QueryCustomerRecordArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: int = Field(ge=1)


class SendEmailArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to: str = Field(pattern=EMAIL_PATTERN, max_length=255)
    subject: str = Field(min_length=1, max_length=200, pattern=SINGLE_LINE)
    body: str = Field(min_length=1, max_length=10000, pattern=NO_NUL)


# --- Registry --------------------------------------------------------------------------

_REGISTRY: dict[str, ToolDefinition] = {}


def register(tool: ToolDefinition) -> None:
    if tool.name in _REGISTRY:
        raise ValueError(f"tool {tool.name} is already registered")
    # The gateway (app.tools.executor) is the only code that may run a tool. Every
    # handler is wrapped: a direct call from anywhere else raises, so a future module
    # cannot quietly bypass the gateway. The Attack Lab's simulation is the one
    # exception, and it must open app.tools.gateway_scope.simulation explicitly.
    original = tool.handler

    @wraps(original)
    def guarded(*args, **kwargs):
        if not app.tools.gateway_scope.allowed():
            raise RuntimeError(
                f"tool '{tool.name}' may only run through app.tools.executor.execute_tool"
            )
        return original(*args, **kwargs)

    tool.handler = guarded
    _REGISTRY[tool.name] = tool


def get_tool(name: str) -> ToolDefinition | None:
    return _REGISTRY.get(name)


def list_tools() -> list[ToolDefinition]:
    return sorted(_REGISTRY.values(), key=lambda tool: tool.name)
