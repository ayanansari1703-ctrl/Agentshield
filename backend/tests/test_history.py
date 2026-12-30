"""The read-only views: scoping, masking and counts, exercised through the API."""

from sqlalchemy import select
from sqlalchemy.orm import Session

import pytest
from fastapi.testclient import TestClient

from app.core.security import create_access_token
from app.db.models import ActionRequest, Customer, User
from app.seed import seed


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


def get(client: TestClient, user: User | None, settings, path: str) -> object:
    headers = bearer(user, settings) if user is not None else {}
    return client.get(path, headers=headers)


def evaluate(client: TestClient, user: User, settings, tool: str, arguments: dict) -> dict:
    response = client.post(
        "/api/actions/evaluate",
        json={"tool": tool, "arguments": arguments},
        headers=bearer(user, settings),
    )
    assert response.status_code == 200
    return response.json()


class TestAccess:
    def test_every_view_requires_a_token(self, client):
        for path in ("/api/overview", "/api/actions", "/api/actions/1", "/api/audit"):
            assert client.get(path).status_code == 401

    def test_an_analyst_sees_only_their_own_actions(self, client, db, analyst, manager, settings):
        mine = evaluate(client, analyst, settings, "search_docs", {"query": "expense"})["action_request_id"]
        theirs = evaluate(client, manager, settings, "search_docs", {"query": "expense"})["action_request_id"]

        listed = get(client, analyst, settings, "/api/actions").json()
        assert [item["id"] for item in listed["items"]] == [mine]

        # Outside the caller's scope is a 404, so the id's existence is not revealed.
        assert get(client, analyst, settings, f"/api/actions/{theirs}").status_code == 404

    def test_a_manager_sees_everyones_actions(self, client, analyst, manager, settings):
        mine = evaluate(client, analyst, settings, "search_docs", {"query": "expense"})["action_request_id"]

        listed = get(client, manager, settings, "/api/actions").json()
        assert mine in [item["id"] for item in listed["items"]]

    def test_an_analyst_sees_only_their_own_audit_events(self, client, analyst, manager, settings):
        evaluate(client, analyst, settings, "search_docs", {"query": "expense"})
        theirs = evaluate(client, manager, settings, "search_docs", {"query": "expense"})["action_request_id"]

        events = get(client, analyst, settings, "/api/audit").json()["items"]
        assert theirs not in [event["action_request_id"] for event in events]
        assert all(event["actor"] == "analyst" for event in events)


class TestActionDetails:
    def test_arguments_are_masked_before_they_leave_the_server(self, client, db, analyst, settings):
        email = db.scalars(select(Customer.contact_email)).first()
        body = evaluate(
            client, analyst, settings, "search_docs", {"query": f"key sk-live-abcdef1234567890 mail {email}"}
        )
        assert body["decision"] == "ALLOW"

        detail = get(client, analyst, settings, f"/api/actions/{body['action_request_id']}").json()

        assert detail["arguments"] == {
            "query": f"key [REDACTED:api_key] mail [REDACTED:customer_email]"
        }
        assert "sk-live-abcdef1234567890" not in str(detail)
        assert email not in str(detail)
        # The stored copy is untouched: the server keeps what was actually run.
        stored = db.get(ActionRequest, body["action_request_id"]).arguments
        assert stored == {"query": f"key sk-live-abcdef1234567890 mail {email}"}

    def test_the_detail_carries_the_decision_and_its_audit_trail(self, client, analyst, settings):
        body = evaluate(client, analyst, settings, "search_docs", {"query": "expense"})

        detail = get(client, analyst, settings, f"/api/actions/{body['action_request_id']}").json()

        assert detail["decision"] == "ALLOW"
        assert detail["reason"] == "no rule matched"
        assert detail["reason_code"] is None
        assert detail["policy_version"] == body["policy_version"]
        assert [event["event_type"] for event in detail["audit"]] == ["action_evaluated", "action_executed"]

    def test_a_blocked_action_shows_its_reason_code(self, client, analyst, settings):
        body = evaluate(client, analyst, settings, "send_email", {"to": "x"})

        detail = get(client, analyst, settings, f"/api/actions/{body['action_request_id']}").json()

        assert (detail["decision"], detail["reason_code"]) == ("BLOCK", "invalid_arguments")

    def test_an_unknown_action_is_a_404(self, client, analyst, settings):
        assert get(client, analyst, settings, "/api/actions/999999").status_code == 404


class TestOverview:
    def test_counts_by_decision(self, client, analyst, settings):
        evaluate(client, analyst, settings, "search_docs", {"query": "expense"})  # ALLOW
        evaluate(client, analyst, settings, "send_email", {"to": "someone@company.example", "subject": "s", "body": "b"})  # REQUIRE_APPROVAL
        evaluate(client, analyst, settings, "send_email", {"to": "x"})  # BLOCK

        overview = get(client, analyst, settings, "/api/overview").json()

        assert overview["allowed"] == 1
        assert overview["pending"] == 1
        assert overview["blocked"] == 1
        assert overview["decided"] == 0
        assert overview["total"] == 3
        assert [item["id"] for item in overview["recent"]] == sorted(
            [item["id"] for item in overview["recent"]], reverse=True
        )

    def test_a_decided_approval_is_not_pending(self, client, analyst, manager, settings):
        body = evaluate(
            client, analyst, settings,
            "send_email", {"to": "someone@company.example", "subject": "s", "body": "b"},
        )
        decided = client.post(
            "/api/approvals",
            json={"action_request_id": body["action_request_id"], "decision": "reject"},
            headers=bearer(manager, settings),
        )
        assert decided.status_code == 200

        overview = get(client, analyst, settings, "/api/overview").json()

        assert (overview["pending"], overview["decided"]) == (0, 1)


class TestAudit:
    def test_events_are_newest_first_and_filterable(self, client, analyst, settings):
        evaluate(client, analyst, settings, "search_docs", {"query": "expense"})

        everything = get(client, analyst, settings, "/api/audit").json()
        assert everything["total"] == 2
        assert [event["event_type"] for event in everything["items"]] == [
            "action_executed", "action_evaluated"
        ]

        only = get(client, analyst, settings, "/api/audit?event_type=action_executed").json()
        assert only["total"] == 1
        assert only["items"][0]["tool"] == "search_docs"

    def test_paging(self, client, analyst, settings):
        evaluate(client, analyst, settings, "search_docs", {"query": "expense"})

        page = get(client, analyst, settings, "/api/audit?limit=1&offset=1").json()

        assert page["total"] == 2
        assert len(page["items"]) == 1

    def test_an_out_of_range_limit_is_refused(self, client, analyst, settings):
        assert get(client, analyst, settings, "/api/audit?limit=1000").status_code == 422
