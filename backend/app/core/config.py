from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Values come from environment variables or backend/.env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./agentshield.db"

    # Minimum length chosen so the placeholder in .env.example is rejected.
    jwt_secret: SecretStr = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = Field(default=60, ge=1)

    # Outgoing email is in scope only for recipients at this exact domain (gateway rule 4).
    # Empty means nothing is configured: every outgoing email is out of scope.
    company_domain: str = ""

    # The agent's model server (Ollama) and the model to use. The model must support
    # tool calling; an empty OLLAMA_MODEL means the agent refuses to start a task.
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = ""

    # Attack Lab only: when true, a manager can queue one fixed email with no gateway
    # checks, inside the simulation. Off by default.
    demo_mode: bool = False

    # Only the seed command needs these; the API starts without them.
    seed_analyst_password: SecretStr | None = None
    seed_manager_password: SecretStr | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
