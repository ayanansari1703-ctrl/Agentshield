import os

# The app reads its settings when it is first imported, so a placeholder key must exist first.
os.environ.setdefault("JWT_SECRET", "test-only-secret-" + "x" * 40)

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import Settings, get_settings
from app.db.base import Base, get_db, make_engine
from app.main import app

TEST_SECRET = "test-only-secret-" + "x" * 40


@pytest.fixture
def make_settings():
    """Settings for one test. `_env_file=None` keeps the developer's real .env out of the tests."""

    def _make_settings(**overrides) -> Settings:
        values = {
            "jwt_secret": TEST_SECRET,
            "seed_analyst_password": "analyst-test-password",
            "seed_manager_password": "manager-test-password",
            "database_url": "sqlite://",
            "company_domain": "company.example",
        }
        values.update(overrides)
        return Settings(**values, _env_file=None)

    return _make_settings


@pytest.fixture
def settings(make_settings) -> Settings:
    return make_settings()


@pytest.fixture
def engine(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with Session(engine) as session:
        yield session


@pytest.fixture
def overrides(engine, settings, monkeypatch):
    # The production code path with cheap Argon2 parameters, so the suite stays fast.
    monkeypatch.setattr(security, "hasher", PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1))

    def override_get_db():
        session = Session(engine)
        try:
            yield session
        finally:
            session.close()

    return {get_db: override_get_db, get_settings: lambda: settings}


@pytest.fixture
def client(overrides):
    app.dependency_overrides.update(overrides)
    yield TestClient(app)
    app.dependency_overrides.clear()
