# AgentShield

AgentShield is Phase 1 of a final-year project: a security gateway between an AI agent and its
tools. Every tool call is checked before it runs and is ALLOWED, BLOCKED or sent for APPROVAL.

## Stack

- Frontend (`frontend/`): React + TypeScript + Vite + Tailwind
- Backend (`backend/`): Python + FastAPI + Pydantic + SQLAlchemy + SQLite
- LLM: Ollama
- Classifier: scikit-learn
- Tests: pytest

## Rules for the whole project

1. All security decisions are made in the backend, never in the frontend or by the LLM.
2. Deny by default. Any error inside the gateway results in BLOCK.
3. Tools are mocks. No real email, shell, file or internet access from tools.
4. Secrets come from `.env`. Commit `.env.example` only.
5. Never store detected secrets or personal data unmasked in logs.
6. Do only what the current step asks. Finish by running the tests and listing what you changed.

Run commands and the project layout are in `README.md`.
