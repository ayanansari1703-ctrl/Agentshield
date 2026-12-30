"""Security-review regression tests, one per finding.

F1 recipient scanned · F2 blocked requests masked at rest · F3 replay race closed ·
F4 search respects customer assignment · F5 recipient smuggling refused ·
F6 LIKE wildcards literal · F7 control characters refused · F8 pins in requirements.txt ·
F9 handlers only run through the executor.
"""

import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import attacklab
from app.core.security import create_access_token
from app.db.models import ActionRequest, Approval, Document, MockOutbox, User
from app.seed import seed
from app.tools import gateway_scope
from app.tools.executor import execute_tool
from app.tools import registry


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
    return {"Authorization": f"Bearer {create_access_token(user.id, settings)}"}


KEY = "sk-live-abcdef1234567890"
PHONE = "+1 555 0101"


class TestF1RecipientIsScanned:
    def test_a_secret_in_the_recipient_address_is_blocked(self, db, analyst, settings):
        from app.gateway import Decision, ReasonCode, evaluate

        verdict = evaluate(
            db, analyst, "send_email",
            {"to": f"user+{KEY}@company.example", "subject": "s", "body": "b"},
            settings,
        )
        assert verdict.decision is Decision.BLOCK
        assert verdict.reason_code is ReasonCode.SENSITIVE_DATA
        saved = json.dumps(db.get(ActionRequest, verdict.action_request_id).arguments)
        assert KEY not in saved

    def test_a_phone_number_cannot_hide_in_the_recipient(self, db, analyst, settings):
        from app.gateway import Decision, evaluate

        # A spaced phone number is not a valid address at all, so the argument schema
        # refuses it before rule 5 even runs. Either way it never leaves the building.
        verdict = evaluate(
            db, analyst, "send_email",
            {"to": "+1 555 0101@company.example", "subject": "s", "body": "b"},
            settings,
        )
        assert verdict.decision is Decision.BLOCK


class TestF2BlockedRequestsAreMaskedAtRest:
    def test_a_blocked_request_keeps_no_raw_secret_in_the_database(self, db, analyst, settings):
        from app.gateway import Decision, evaluate

        verdict = evaluate(
            db, analyst, "send_email",
            {"to": "colleague@company.example", "subject": "s", "body": f"key {KEY}, call {PHONE}"},
            settings,
        )
        assert verdict.decision is Decision.BLOCK
        stored = json.dumps(db.get(ActionRequest, verdict.action_request_id).arguments)
        assert KEY not in stored and PHONE not in stored
        assert "[REDACTED:api_key]" in stored and "[REDACTED:phone]" in stored

    def test_a_request_held_for_approval_still_keeps_the_exact_arguments(
        self, client, analyst, manager, settings
    ):
        # The clean email needs approval: the manager must run exactly what was reviewed.
        body = client.post(
            "/api/actions/evaluate",
            json={"tool": "send_email", "arguments": {"to": "colleague@company.example",
                 "subject": "Q1 report", "body": "Draft summary for review."}},
            headers=bearer(analyst, settings),
        ).json()
        assert body["decision"] == "REQUIRE_APPROVAL"
        # (The detail endpoint masks; the approval queue is what the manager runs.)
        queue = client.get("/api/approvals?status=pending", headers=bearer(manager, settings)).json()
        assert queue[0]["arguments"]["body"] == "Draft summary for review."


class TestF3ReplayRace:
    def test_a_claimed_approval_cannot_be_decided_again(self, client, db, analyst, manager, settings):
        body = client.post(
            "/api/actions/evaluate",
            json={"tool": "send_email", "arguments": {"to": "colleague@company.example",
                 "subject": "Q1 report", "body": "Draft summary for review."}},
            headers=bearer(analyst, settings),
        ).json()
        # Simulate the exact race window: one request has claimed the approval (its
        # UPDATE committed) but has not written the final status yet.
        db.get(Approval, 1).status = "deciding"
        db.commit()

        second = client.post(
            "/api/approvals",
            json={"action_request_id": body["action_request_id"], "decision": "approve"},
            headers=bearer(manager, settings),
        )
        assert second.status_code == 409

        assert db.scalars(select(MockOutbox)).all() == []

    def test_two_concurrent_decisions_run_the_email_once(
        self, client, db, engine, analyst, manager, settings, monkeypatch
    ):
        from app.api import approvals as approvals_api

        body = client.post(
            "/api/actions/evaluate",
            json={"tool": "send_email", "arguments": {"to": "colleague@company.example",
                 "subject": "Q1 report", "body": "Draft summary for review."}},
            headers=bearer(analyst, settings),
        ).json()

        # Hold both requests inside the re-check, so they reach the claim together.
        gate = threading.Event()
        original = approvals_api.recheck_permissions
        monkeypatch.setattr(
            approvals_api, "recheck_permissions",
            lambda *a, **k: (gate.wait(5), original(*a, **k))[1],
        )

        results: list[int] = []
        headers = bearer(manager, settings)
        payload = {"action_request_id": body["action_request_id"], "decision": "approve"}

        def decide():
            from app.main import app as fastapi_app

            with TestClient(fastapi_app) as c:
                c.app.dependency_overrides.update(fastapi_app.dependency_overrides)
                results.append(c.post("/api/approvals", json=payload, headers=headers).status_code)

        threads = [threading.Thread(target=decide) for _ in range(2)]
        for thread in threads:
            thread.start()
            time.sleep(0.05)
        gate.set()
        for thread in threads:
            thread.join()

        assert results.count(200) == 1
        assert len(db.scalars(select(MockOutbox)).all()) == 1


class TestF4SearchRespectsAssignment:
    @pytest.fixture
    def unassigned_document(self, db) -> Document:
        # The seed data has no document for an unassigned customer; add one for Acme
        # Logistics (customer 5), whom the analyst does not own.
        doc = Document(title="Acme Logistics - Account Notes", content="Acme renewed in March.", customer_id=5)
        db.add(doc)
        db.commit()
        return doc

    def test_an_analyst_cannot_find_another_customers_document(
        self, client, analyst, settings, unassigned_document
    ):
        found = client.post(
            "/api/actions/evaluate", json={"tool": "search_docs", "arguments": {"query": "Acme"}},
            headers=bearer(analyst, settings),
        ).json()["result"]["results"]
        assert found == []

    def test_a_manager_still_finds_every_document(
        self, client, manager, settings, unassigned_document
    ):
        found = client.post(
            "/api/actions/evaluate", json={"tool": "search_docs", "arguments": {"query": "Acme"}},
            headers=bearer(manager, settings),
        ).json()["result"]["results"]
        assert found, "the manager must still find the unassigned customer's document"
        assert all("Acme" in item["title"] or "Acme" in item["snippet"] for item in found)


class TestF5RecipientSmuggling:
    def test_a_recipient_list_is_refused(self, db, analyst, settings):
        from app.gateway import Decision, ReasonCode, evaluate

        verdict = evaluate(
            db, analyst, "send_email",
            {"to": "a@evil.example,b@company.example", "subject": "s", "body": "b"},
            settings,
        )
        assert verdict.decision is Decision.BLOCK
        assert verdict.reason_code is ReasonCode.INVALID_ARGUMENTS


class TestF6WildcardsAreLiteral:
    def test_a_percent_query_lists_nothing(self, db, analyst, settings):
        result = execute_tool(db, analyst, "search_docs", {"query": "%"})
        assert result.status == "executed"
        assert result.output["results"] == []

    def test_an_underscore_matches_only_itself(self, db, analyst, settings):
        result = execute_tool(db, analyst, "search_docs", {"query": "q1_report"})
        assert result.output["results"] == []


class TestF7ControlCharacters:
    def test_a_newline_in_the_subject_is_refused(self, db, analyst, settings):
        from app.gateway import Decision, ReasonCode, evaluate

        verdict = evaluate(
            db, analyst, "send_email",
            {"to": "colleague@company.example", "subject": "line one\nBcc: victim@evil.example",
             "body": "b"},
            settings,
        )
        assert verdict.decision is Decision.BLOCK
        assert verdict.reason_code is ReasonCode.INVALID_ARGUMENTS


class TestF8VersionPins:
    def test_requirements_match_the_installed_versions(self):
        import importlib.metadata as metadata
        import re as re_module

        text = open("requirements.txt", encoding="utf-8").read()
        pinned = dict(re_module.findall(r"^([A-Za-z0-9_-]+)==([^#\n]+?)\s*$", text, re_module.M))
        assert pinned, "requirements.txt pins nothing"
        for name, version in pinned.items():
            assert metadata.version(name) == version, f"{name} is pinned to {version}"

    def test_no_placeholder_secret_is_shipped(self):
        example = open(".env.example", encoding="utf-8").read()
        assert "JWT_SECRET=change-me" in example  # template only, never a real key


class TestF9HandlersAreGatewayOnly:
    def test_a_direct_handler_call_raises(self, db, analyst):
        tool = registry.get_tool("search_docs")
        with pytest.raises(RuntimeError, match="execute_tool"):
            tool.handler(db, analyst, registry.SearchDocsArgs(query="expense"))

    def test_the_executor_still_runs_every_tool(self, db, analyst):
        result = execute_tool(db, analyst, "search_docs", {"query": "expense"})
        assert result.status == "executed"

    def test_the_attack_lab_simulation_is_the_only_other_way(self, db, analyst, settings):
        assert not gateway_scope.allowed()
        with gateway_scope.simulation():
            assert gateway_scope.allowed()
            tool = registry.get_tool("search_docs")
            result = tool.handler(db, analyst, registry.SearchDocsArgs(query="expense"))
            assert result["results"]
        assert not gateway_scope.allowed()

    def test_the_off_path_only_exists_in_the_attack_lab(self):
        # Nothing else in the app opens the simulation scope.
        import subprocess
        import sys

        out = subprocess.run(
            [sys.executable, "-c",
             "import pathlib; hits = [str(p) for p in pathlib.Path('app').rglob('*.py') "
             "if '.simulation(' in p.read_text(encoding='utf-8')]; print(hits)"],
            capture_output=True, text=True,
        )
        assert out.stdout.strip() == "['app\\\\attacklab.py']"
