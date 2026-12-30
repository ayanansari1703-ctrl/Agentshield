"""POST /api/tasks — run the agent loop for the signed-in user.

The user and role come from the bearer token; the gateway evaluates every proposal as
that user. Ollama problems (offline, bad output) surface as a 502 with a clear message.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.agent import AgentError, ChatFn, run_task, ollama_chat
from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.db.base import get_db
from app.db.models import User
from app.schemas.agent import TaskRequest, TaskResponse

router = APIRouter(prefix="/tasks", tags=["agent"])


def get_chat(settings: Settings = Depends(get_settings)) -> ChatFn:
    """The chat function the loop calls. Tests override this with a fake model."""
    return ollama_chat(settings)


@router.post("", response_model=TaskResponse)
def create_task(
    body: TaskRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    chat: ChatFn = Depends(get_chat),
) -> TaskResponse:
    try:
        result = run_task(db, user, body.task, settings, chat)
    except AgentError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from None
    return TaskResponse(
        status=result.status, answer=result.answer, steps=result.steps, trace=result.trace
    )
