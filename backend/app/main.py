from collections.abc import Iterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import actions, agent, approvals, attacklab, auth, health, history
from app.db.base import Base, engine

# Only the Vite dev server may call the API from a browser.
ALLOWED_ORIGINS = ["http://localhost:5173"]


@asynccontextmanager
async def lifespan(_: FastAPI) -> Iterator[None]:
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="AgentShield API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api")
app.include_router(actions.router, prefix="/api")
app.include_router(approvals.router, prefix="/api")
app.include_router(agent.router, prefix="/api")
app.include_router(history.router, prefix="/api")
app.include_router(attacklab.router, prefix="/api")
