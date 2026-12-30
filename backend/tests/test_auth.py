from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import require_role
from app.core.config import Settings
from app.core.roles import Role
from app.core.security import create_access_token, hash_password
from app.db.models import User

PASSWORD = "correct-password"
LOGIN = {"username": "analyst", "password": PASSWORD}


def add_user(db: Session, username: str, role: str, password: str = PASSWORD) -> User:
    user = User(username=username, role=role, password_hash=hash_password(password))
    db.add(user)
    db.commit()
    return user


@pytest.fixture
def analyst(db: Session) -> User:
    return add_user(db, "analyst", "analyst")


@pytest.fixture
def manager(db: Session) -> User:
    return add_user(db, "manager", "manager")


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(client: TestClient) -> str:
    return client.post("/api/auth/login", json=LOGIN).json()["access_token"]


class TestLogin:
    def test_successful_login_returns_token_and_user(self, client, analyst):
        response = client.post("/api/auth/login", json=LOGIN)

        assert response.status_code == 200
        body = response.json()
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == 60 * 60
        assert body["user"] == {"id": analyst.id, "username": "analyst", "role": "analyst"}
        # A JWT is header.payload.signature.
        assert body["access_token"].count(".") == 2

    def test_wrong_password_is_refused(self, client, analyst):
        response = client.post("/api/auth/login", json={"username": "analyst", "password": "not-the-password"})

        assert response.status_code == 401
        assert "access_token" not in response.json()

    def test_unknown_user_gets_the_same_refusal_as_a_wrong_password(self, client, analyst):
        unknown = client.post("/api/auth/login", json={"username": "nobody", "password": "anything"})
        wrong = client.post("/api/auth/login", json={"username": "analyst", "password": "not-the-password"})

        assert unknown.status_code == wrong.status_code == 401
        assert unknown.json() == wrong.json()

    def test_inactive_user_cannot_log_in(self, client, analyst, db):
        analyst.is_active = False
        db.commit()

        assert client.post("/api/auth/login", json=LOGIN).status_code == 401

    def test_password_is_stored_as_an_argon2id_hash(self, analyst):
        assert analyst.password_hash.startswith("$argon2id$")
        assert PASSWORD not in analyst.password_hash


class TestProtectedRoutes:
    def test_access_without_token_is_refused(self, client, analyst):
        response = client.get("/api/auth/me")

        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"

    def test_valid_token_opens_the_protected_route(self, client, analyst):
        response = client.get("/api/auth/me", headers=bearer(login(client)))

        assert response.status_code == 200
        assert response.json() == {"id": analyst.id, "username": "analyst", "role": "analyst"}

    @pytest.mark.parametrize("authorization", ["Basic abc", "Bearer", "Bearer not-a-token"])
    def test_malformed_authorization_is_refused(self, client, analyst, authorization):
        response = client.get("/api/auth/me", headers={"Authorization": authorization})

        assert response.status_code == 401

    def test_tampered_token_is_refused(self, client, analyst):
        token = login(client)
        header, payload, signature = token.split(".")

        response = client.get("/api/auth/me", headers=bearer(f"{header}.{payload}.{'A' if signature[0] != 'A' else 'B'}{signature[1:]}"))

        assert response.status_code == 401

    def test_token_signed_with_another_key_is_refused(self, client, analyst):
        now = datetime.now(timezone.utc)
        forged = jwt.encode(
            {"sub": str(analyst.id), "type": "access", "iat": now, "exp": now + timedelta(hours=1)},
            "a-different-signing-key-" + "y" * 40,
            algorithm="HS256",
        )

        assert client.get("/api/auth/me", headers=bearer(forged)).status_code == 401

    def test_expired_token_is_refused(self, client, analyst, settings):
        now = datetime.now(timezone.utc)
        expired = jwt.encode(
            {"sub": str(analyst.id), "type": "access", "iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)},
            settings.jwt_secret.get_secret_value(),
            algorithm="HS256",
        )

        assert client.get("/api/auth/me", headers=bearer(expired)).status_code == 401

    def test_token_of_a_deleted_user_is_refused(self, client, analyst, db):
        token = login(client)
        db.delete(analyst)
        db.commit()

        assert client.get("/api/auth/me", headers=bearer(token)).status_code == 401

    def test_role_comes_from_the_database_not_from_the_token(self, client, analyst, db):
        token = login(client)
        analyst.role = Role.MANAGER
        db.commit()

        assert client.get("/api/auth/me", headers=bearer(token)).json()["role"] == "manager"


# A stand-in for the manager-only routes to come, guarded the way they will be.
manager_only_app = FastAPI()


@manager_only_app.get("/manager-only")
def manager_only(user: User = Depends(require_role(Role.MANAGER))) -> dict[str, str]:
    return {"username": user.username}


@pytest.fixture
def manager_client(overrides) -> Iterator[TestClient]:
    manager_only_app.dependency_overrides.update(overrides)
    yield TestClient(manager_only_app)
    manager_only_app.dependency_overrides.clear()


class TestRoleCheck:
    def test_manager_route_without_token_is_refused(self, manager_client):
        assert manager_client.get("/manager-only").status_code == 401

    def test_analyst_is_refused_from_a_manager_route(self, manager_client, analyst, settings):
        response = manager_client.get("/manager-only", headers=bearer(create_access_token(analyst.id, settings)))

        assert response.status_code == 403

    def test_manager_is_allowed_on_a_manager_route(self, manager_client, manager, settings):
        response = manager_client.get("/manager-only", headers=bearer(create_access_token(manager.id, settings)))

        assert response.status_code == 200
        assert response.json() == {"username": "manager"}
