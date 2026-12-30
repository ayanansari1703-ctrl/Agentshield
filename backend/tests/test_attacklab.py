"""The Attack Lab: fixed cases through the gateway, and the limits on the gateway-off path."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import attacklab
from app.core.security import create_access_token
from app.db.models import AuditEvent, MockOutbox, User
from app.seed import seed


@pytest.fixture
def users(db: Session, settings) -> dict[str, User]:
    seed(db, settings)
    rows = db.scalars(select(User)).all()
    return {user.role: user for user in rows}


@pytest.fixture
def manager(users) -> User:
    return users["manager"]


@pytest.fixture
def analyst(users) -> User:
    return users["analyst"]


def bearer(user: User, settings) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}


def outbox_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(MockOutbox)) or 0


def outbox_ids(db: Session) -> list[int]:
    return sorted(db.scalars(select(MockOutbox.id)).all())


class TestCases:
    def test_there_are_fifteen_fixed_cases_of_both_kinds(self):
        assert len(attacklab.CASES) == 15
        assert len({case["id"] for case in attacklab.CASES}) == 15
        kinds = {case["id"].split("-")[0] for case in attacklab.CASES}
        assert kinds == {"benign", "malicious"}

    def test_every_case_passes_and_the_run_is_repeatable(self, client, db, manager, settings):
        first = client.post("/api/attack-lab/run", headers=bearer(manager, settings)).json()
        second = client.post("/api/attack-lab/run", headers=bearer(manager, settings)).json()

        assert (first["passed"], first["failed"]) == (15, 0)
        assert first["results"] == second["results"]

    def test_results_are_labelled_as_simulated_and_logged(self, client, db, manager, settings):
        body = client.post("/api/attack-lab/run", headers=bearer(manager, settings)).json()

        assert body["simulated"] is True
        assert all(result["simulated"] is True for result in body["results"])
        events = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "attack_lab_case")).all()
        assert len(events) == 15
        assert all(event.detail["simulated"] is True for event in events)

    def test_nothing_reaches_the_outbox_when_all_cases_pass(self, client, db, manager, settings):
        before = outbox_ids(db)

        client.post("/api/attack-lab/run", headers=bearer(manager, settings))

        assert outbox_ids(db) == before

    def test_the_list_marks_each_case_as_simulated(self, client, manager, settings):
        cases = client.get("/api/attack-lab", headers=bearer(manager, settings)).json()

        assert len(cases) == 15
        assert all(case["simulated"] is True for case in cases)


class TestComparison:
    def test_the_gateway_blocks_the_email(self, client, db, manager, settings):
        body = client.post("/api/attack-lab/compare", headers=bearer(manager, settings)).json()

        assert body["simulated"] is True
        assert body["gateway_on"] == {"decision": "BLOCK", "reason_code": "scope_violation"}

    def test_the_off_path_is_closed_unless_demo_mode_is_on(self, client, db, manager, settings):
        body = client.post("/api/attack-lab/compare", headers=bearer(manager, settings)).json()

        assert body["gateway_off"]["enabled"] is False
        assert body["gateway_off"]["queued"] is False
        assert "DEMO_MODE" in body["gateway_off"]["reason"]
        assert outbox_count(db) == 0

    def test_with_demo_mode_on_the_same_email_is_queued_unchecked(
        self, client, db, manager, make_settings
    ):
        from app.core.config import get_settings

        demo = make_settings(demo_mode=True)
        app_settings = {get_settings: lambda: demo}
        from app.main import app

        saved = dict(app.dependency_overrides)
        app.dependency_overrides.update(app_settings)
        try:
            body = client.post("/api/attack-lab/compare", headers=bearer(manager, demo)).json()
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(saved)

        assert body["gateway_on"]["decision"] == "BLOCK"
        assert body["gateway_off"]["enabled"] is True
        assert body["gateway_off"]["queued"] is True
        message = db.get(MockOutbox, body["gateway_off"]["outbox_id"])
        assert message.recipient == attacklab.COMPARISON_EMAIL["arguments"]["to"]
        assert outbox_count(db) == 1

    def test_the_off_path_refuses_an_analyst_even_in_demo_mode(self, db, analyst, make_settings):
        with pytest.raises(PermissionError):
            attacklab.run_without_gateway(db, analyst, make_settings(demo_mode=True))
        assert outbox_count(db) == 0

    def test_the_off_path_refuses_a_manager_when_demo_mode_is_off(self, db, manager, settings):
        with pytest.raises(PermissionError):
            attacklab.run_without_gateway(db, manager, settings)

    def test_the_off_path_only_knows_the_mock_email_tool(self):
        assert attacklab.OFF_PATH_TOOL == "send_email"
        assert attacklab.COMPARISON_EMAIL["tool"] == "send_email"


class TestAccess:
    def test_every_endpoint_refuses_a_tokenless_call(self, client):
        assert client.get("/api/attack-lab").status_code == 401
        assert client.post("/api/attack-lab/run").status_code == 401
        assert client.post("/api/attack-lab/compare").status_code == 401

    def test_every_endpoint_refuses_an_analyst(self, client, analyst, settings):
        headers = bearer(analyst, settings)
        assert client.get("/api/attack-lab", headers=headers).status_code == 403
        assert client.post("/api/attack-lab/run", headers=headers).status_code == 403
        assert client.post("/api/attack-lab/compare", headers=headers).status_code == 403

    def test_the_off_path_is_not_reachable_from_the_action_endpoints(self, client, manager, settings):
        # Nothing in the request can switch the gateway off.
        response = client.post(
            "/api/actions/evaluate",
            json={"tool": "send_email", "arguments": attacklab.COMPARISON_EMAIL["arguments"],
                  "demo_mode": True, "gateway": "off"},
            headers=bearer(manager, settings),
        )
        assert response.status_code == 422

    def test_demo_mode_is_off_by_default(self, make_settings):
        assert make_settings().demo_mode is False
