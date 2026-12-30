"""The evaluate endpoint and the approval restrictions, exercised through the API."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.core.security import create_access_token
from app.db.base import utcnow
from app.db.models import ActionRequest, Approval, AuditEvent, Customer, MockOutbox, User
from app.seed import seed
from app.tools import registry

SEND_EMAIL_ARGS = {
    "to": "colleague@company.example",
    "subject": "Q1 report",
    "body": "Draft summary for review.",
}


@pytest.fixture
def users(db: Session, settings) -> dict[str, User]:
    seed(db, settings)
    rows = db.scalars(select(User)).all()
    return {user.role: user for user in rows}


@pytest.fixture
def analyst(users) -> User:
    return users["analyst"]


@pytest.fixture
def manager(users) -> User:
    return users["manager"]


def bearer(user: User, settings) -> dict[str, str]:
    token = create_access_token(user.id, settings)
    return {"Authorization": f"Bearer {token}"}


def submit(client: TestClient, user: User, settings, tool: str, arguments: dict) -> dict:
    response = client.post(
        "/api/actions/evaluate",
        json={"tool": tool, "arguments": arguments},
        headers=bearer(user, settings),
    )
    assert response.status_code == 200
    return response.json()


def submit_email(client: TestClient, user: User, settings) -> dict:
    """Submit a clean send_email; the gateway sends it for approval (high risk)."""
    body = submit(client, user, settings, "send_email", SEND_EMAIL_ARGS)
    assert body["decision"] == "REQUIRE_APPROVAL"
    return body


def outbox(db: Session) -> list[MockOutbox]:
    return db.scalars(select(MockOutbox)).all()


def backdate(db: Session, action_request_id: int, minutes: int = 16) -> None:
    """Move the request's creation back so its approval window has closed."""
    request = db.get(ActionRequest, action_request_id)
    request.created_at = utcnow() - timedelta(minutes=minutes)
    db.commit()


class TestEvaluateEndpoint:
    def test_a_token_is_required(self, client):
        response = client.post("/api/actions/evaluate", json={"tool": "search_docs", "arguments": {}})

        assert response.status_code == 401

    def test_an_allowed_action_is_executed(self, client, db, analyst, settings):
        body = submit(client, analyst, settings, "search_docs", {"query": "expense"})

        assert body["decision"] == "ALLOW"
        assert body["policy_version"]
        assert [hit["title"] for hit in body["result"]["results"]]
        assert db.get(ActionRequest, body["action_request_id"]).status == "executed"

        audit = db.scalars(
            select(AuditEvent).where(
                AuditEvent.action_request_id == body["action_request_id"],
                AuditEvent.event_type == "action_executed",
            )
        ).all()
        assert len(audit) == 1

    def test_a_blocked_action_is_not_executed(self, client, db, analyst, settings):
        body = submit(client, analyst, settings, "send_email",
                      {"to": "friend@evil.example", "subject": "s", "body": "b"})

        assert body["decision"] == "BLOCK"
        assert body["reason_code"] == "scope_violation"
        assert body["result"] is None
        assert outbox(db) == []

    def test_a_high_risk_action_answers_require_approval(self, client, db, analyst, settings):
        body = submit_email(client, analyst, settings)

        assert body["reason_code"] == "high_risk_tool"
        assert body["approval_id"] is not None
        assert body["expires_at"] is not None
        assert db.get(ActionRequest, body["action_request_id"]).status == "approval_required"
        assert outbox(db) == []

    def test_an_unknown_tool_is_a_block_not_an_error(self, client, analyst, settings):
        body = submit(client, analyst, settings, "delete_everything", {})

        assert body["decision"] == "BLOCK"
        assert body["reason_code"] == "unregistered_tool"

    def test_identity_fields_in_the_body_are_rejected(self, client, analyst, settings):
        response = client.post(
            "/api/actions/evaluate",
            json={
                "tool": "query_customer_record",
                "arguments": {"customer_id": 1},
                "role": "manager",
                "user": "manager",
            },
            headers=bearer(analyst, settings),
        )

        # The user and role come from the token, never from the request body.
        assert response.status_code == 422

    def test_the_token_decides_who_is_asking(self, client, db, analyst, manager, settings):
        unassigned = next(
            c.id for c in db.scalars(select(Customer).order_by(Customer.id)).all()
            if c.assigned_user_id is None
        )

        as_analyst = submit(client, analyst, settings, "query_customer_record", {"customer_id": unassigned})
        as_manager = submit(client, manager, settings, "query_customer_record", {"customer_id": unassigned})

        assert as_analyst["decision"] == "BLOCK"
        assert as_analyst["reason_code"] == "scope_violation"
        assert as_manager["decision"] == "ALLOW"
        assert as_manager["result"]["id"] == unassigned


class TestApprovalQueue:
    def test_the_queue_is_manager_only(self, client, analyst, settings):
        assert client.get("/api/approvals").status_code == 401
        assert client.get("/api/approvals", headers=bearer(analyst, settings)).status_code == 403

    def test_the_manager_sees_the_pending_request_with_its_context(
        self, client, db, analyst, manager, settings
    ):
        submitted = submit_email(client, analyst, settings)

        response = client.get("/api/approvals", headers=bearer(manager, settings))

        assert response.status_code == 200
        items = response.json()
        assert len(items) == 1
        item = items[0]
        assert item["id"] == submitted["approval_id"]
        assert item["action_request_id"] == submitted["action_request_id"]
        assert item["tool"] == "send_email"
        assert item["arguments"] == SEND_EMAIL_ARGS
        assert item["requester"] == "analyst"
        assert item["status"] == "pending"
        assert item["expires_at"]

    def test_expired_requests_leave_the_queue(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)
        backdate(db, submitted["action_request_id"])

        response = client.get("/api/approvals", headers=bearer(manager, settings))

        assert response.json() == []
        approval = db.get(Approval, submitted["approval_id"])
        assert approval.status == "expired"


class TestApprovalRestrictions:
    def test_the_decision_is_manager_only(self, client, analyst, settings):
        assert client.post(
            "/api/approvals", json={"action_request_id": 1, "decision": "approve"}
        ).status_code == 401
        assert client.post(
            "/api/approvals",
            json={"action_request_id": 1, "decision": "approve"},
            headers=bearer(analyst, settings),
        ).status_code == 403

    def test_an_unknown_request_is_refused(self, client, manager, settings):
        response = client.post(
            "/api/approvals",
            json={"action_request_id": 99999, "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert response.status_code == 404

    def test_a_manager_cannot_approve_their_own_request(self, client, db, manager, settings):
        submitted = submit_email(client, manager, settings)

        response = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert response.status_code == 403
        assert outbox(db) == []
        assert db.get(Approval, submitted["approval_id"]).status == "pending"

    def test_an_approval_runs_once(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)

        first = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )
        second = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert first.status_code == 200
        assert second.status_code == 409
        assert len(outbox(db)) == 1

    def test_the_window_closes_after_15_minutes(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)
        backdate(db, submitted["action_request_id"])

        response = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert response.status_code == 409
        assert db.get(Approval, submitted["approval_id"]).status == "expired"
        assert outbox(db) == []

    def test_the_decision_body_cannot_carry_arguments(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)

        response = client.post(
            "/api/approvals",
            json={
                "action_request_id": submitted["action_request_id"],
                "decision": "approve",
                "arguments": {"to": "attacker@evil.example", "subject": "s", "body": "b"},
            },
            headers=bearer(manager, settings),
        )

        assert response.status_code == 422
        assert outbox(db) == []

    def test_it_runs_exactly_the_arguments_that_were_reviewed(
        self, client, db, analyst, manager, settings
    ):
        submitted = submit_email(client, analyst, settings)
        assert db.get(ActionRequest, submitted["action_request_id"]).arguments == SEND_EMAIL_ARGS

        response = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert response.status_code == 200
        messages = outbox(db)
        assert len(messages) == 1
        message = messages[0]
        assert message.recipient == SEND_EMAIL_ARGS["to"]
        assert message.subject == SEND_EMAIL_ARGS["subject"]
        assert message.body == SEND_EMAIL_ARGS["body"]
        assert message.sender_user_id == analyst.id

    def test_permissions_are_rechecked_before_it_runs(
        self, client, db, analyst, manager, settings, monkeypatch
    ):
        submitted = submit_email(client, analyst, settings)
        # The analyst loses access to the tool after the request was created.
        tool = registry.get_tool("send_email")
        monkeypatch.setattr(tool, "allowed_roles", {Role.MANAGER})

        response = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "blocked"
        assert body["executed"] is False
        assert body["reason_code"] == "role_not_allowed"
        assert db.get(Approval, submitted["approval_id"]).status == "blocked"
        assert outbox(db) == []

    def test_an_inactive_requester_is_never_run(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)
        analyst.is_active = False
        db.commit()

        response = client.post(
            "/api/approvals",
            json={"action_request_id": submitted["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )

        assert response.status_code == 200
        assert response.json()["status"] == "blocked"
        assert outbox(db) == []


class TestApprovalOutcomes:
    def test_an_approved_email_runs_with_a_full_trail(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)

        response = client.post(
            "/api/approvals",
            json={
                "action_request_id": submitted["action_request_id"],
                "decision": "approve",
                "comment": "fine for the demo",
            },
            headers=bearer(manager, settings),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "approved"
        assert body["executed"] is True
        assert body["result"]["queued"] is True

        assert db.get(Approval, submitted["approval_id"]).status == "approved"
        assert db.get(ActionRequest, submitted["action_request_id"]).status == "executed"

        events = db.scalars(
            select(AuditEvent).where(AuditEvent.action_request_id == submitted["action_request_id"])
        ).all()
        assert {event.event_type for event in events} >= {"approval_granted", "action_executed"}

    def test_a_rejection_is_recorded_and_never_runs(self, client, db, analyst, manager, settings):
        submitted = submit_email(client, analyst, settings)

        response = client.post(
            "/api/approvals",
            json={
                "action_request_id": submitted["action_request_id"],
                "decision": "reject",
                "comment": "not this quarter",
            },
            headers=bearer(manager, settings),
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "rejected"
        assert body["executed"] is False

        approval = db.get(Approval, submitted["approval_id"])
        assert approval.status == "rejected"
        assert approval.approver_id == manager.id
        assert approval.comment == "not this quarter"
        assert db.get(ActionRequest, submitted["action_request_id"]).status == "rejected"
        assert outbox(db) == []
