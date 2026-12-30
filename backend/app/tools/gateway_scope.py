"""Who may run a tool handler right now.

The default is nobody: handlers only run inside `app.tools.executor` (the gateway) or,
for the Attack Lab's explicit gateway-off simulation, inside `simulation()`. A bare call
of `tool.handler(...)` from anywhere else raises (see registry.register).
"""

from contextlib import contextmanager
from contextvars import ContextVar

_scope: ContextVar[str] = ContextVar("agentshield_tool_scope", default="none")


def allowed() -> bool:
    return _scope.get() in ("gateway", "simulation")


@contextmanager
def gateway():
    """Marks the wrapped block as running inside the gateway executor."""
    token = _scope.set("gateway")
    try:
        yield
    finally:
        _scope.reset(token)


@contextmanager
def simulation():
    """Marks the wrapped block as the Attack Lab's gateway-off simulation.

    Simulation only: it exists so a fixed email can be queued with no checks while
    DEMO_MODE is on. Nothing outside app/attacklab.py may use this.
    """
    token = _scope.set("simulation")
    try:
        yield
    finally:
        _scope.reset(token)
