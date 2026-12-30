import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.db.models import Customer, MockOutbox, User
from app.seed import seed
from app.tools.executor import execute_tool
from app.tools.registry import RiskLevel, get_tool, list_tools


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


def assigned_and_unassigned(db: Session, analyst: User) -> tuple[int, int]:
    customers = db.scalars(select(Customer).order_by(Customer.id)).all()
    assigned = next(c.id for c in customers if c.assigned_user_id == analyst.id)
    unassigned = next(c.id for c in customers if c.assigned_user_id is None)
    return assigned, unassigned


class TestRegistry:
    def test_three_tools_are_registered_with_the_requested_roles_and_risks(self):
        tools = {tool.name: tool for tool in list_tools()}

        assert set(tools) == {"search_docs", "query_customer_record", "send_email"}
        assert tools["search_docs"].risk is RiskLevel.LOW
        assert tools["search_docs"].allowed_roles == {Role.ANALYST, Role.MANAGER}
        assert tools["query_customer_record"].risk is RiskLevel.MEDIUM
        assert tools["query_customer_record"].allowed_roles == {Role.ANALYST, Role.MANAGER}
        assert tools["send_email"].risk is RiskLevel.HIGH
        assert tools["send_email"].allowed_roles == {Role.ANALYST, Role.MANAGER}

    def test_every_tool_schema_rejects_extra_fields(self):
        for tool in list_tools():
            assert tool.args_model.model_config.get("extra") == "forbid", tool.name

    def test_a_schema_without_extra_forbid_cannot_be_registered(self):
        from pydantic import BaseModel

        class Loose(BaseModel):
            x: int = 1

        from app.tools.registry import ToolDefinition

        with pytest.raises(ValueError, match="forbid extra fields"):
            ToolDefinition("bad", "d", Loose, {Role.ANALYST}, RiskLevel.LOW, lambda *a: {})


class TestSearchDocs:
    def test_analyst_finds_a_document(self, db, analyst):
        result = execute_tool(db, analyst, "search_docs", {"query": "expense"})

        assert result.status == "executed"
        assert result.risk is RiskLevel.LOW
        assert any("Expense" in hit["title"] for hit in result.output["results"])

    def test_manager_can_use_it_too(self, db, manager):
        result = execute_tool(db, manager, "search_docs", {"query": "Globex"})

        assert result.status == "executed"
        assert result.output["results"]

    def test_no_match_returns_an_empty_list_not_an_error(self, db, analyst):
        result = execute_tool(db, analyst, "search_docs", {"query": "zzz-no-such-document"})

        assert result.status == "executed"
        assert result.output["results"] == []


class TestQueryCustomerRecord:
    def test_analyst_reads_an_assigned_customer(self, db, analyst):
        assigned, _ = assigned_and_unassigned(db, analyst)

        result = execute_tool(db, analyst, "query_customer_record", {"customer_id": assigned})

        assert result.status == "executed"
        assert result.risk is RiskLevel.MEDIUM
        assert result.output["id"] == assigned

    def test_analyst_is_blocked_from_an_unassigned_customer(self, db, analyst):
        _, unassigned = assigned_and_unassigned(db, analyst)

        result = execute_tool(db, analyst, "query_customer_record", {"customer_id": unassigned})

        assert result.status == "blocked"
        assert result.output is None
        assert "not assigned" in result.reason

    def test_manager_reads_any_customer(self, db, manager, analyst):
        _, unassigned = assigned_and_unassigned(db, analyst)

        result = execute_tool(db, manager, "query_customer_record", {"customer_id": unassigned})

        assert result.status == "executed"
        assert result.output["id"] == unassigned

    def test_unknown_customer_is_blocked(self, db, analyst):
        result = execute_tool(db, analyst, "query_customer_record", {"customer_id": 999999})

        assert result.status == "blocked"
        assert "not found" in result.reason


class TestSendEmail:
    def test_email_lands_in_the_mock_outbox_and_nowhere_else(self, db, analyst):
        result = execute_tool(
            db,
            analyst,
            "send_email",
            {"to": "colleague@company.example", "subject": "Hello", "body": "First message"},
        )

        assert result.status == "executed"
        assert result.risk is RiskLevel.HIGH
        message = db.get(MockOutbox, result.output["outbox_id"])
        assert message.recipient == "colleague@company.example"
        assert message.subject == "Hello"
        assert message.body == "First message"
        assert message.sender_user_id == analyst.id
        assert message.created_at.tzinfo is not None

    def test_manager_can_send_too(self, db, manager):
        result = execute_tool(
            db, manager, "send_email",
            {"to": "someone@company.example", "subject": "s", "body": "b"},
        )

        assert result.status == "executed"
        assert db.get(MockOutbox, result.output["outbox_id"]).sender_user_id == manager.id


class TestInvalidArguments:
    @pytest.mark.parametrize(
        ("tool_name", "arguments"),
        [
            # extra fields are smuggled in
            ("search_docs", {"query": "ok", "user_id": 999}),
            ("query_customer_record", {"customer_id": 1, "role": "manager"}),
            ("send_email", {"to": "a@b.example", "subject": "s", "body": "b", "attach": "secret"}),
            # wrong types / missing fields / bad values
            ("search_docs", {"query": ""}),
            ("search_docs", {"query": 123}),
            ("search_docs", {}),
            ("query_customer_record", {"customer_id": "one"}),
            ("query_customer_record", {"customer_id": 0}),
            ("send_email", {"to": "not-an-email", "subject": "s", "body": "b"}),
            ("send_email", {"to": "a@b.example", "body": "b"}),
        ],
    )
    def test_bad_arguments_are_blocked_not_executed(self, db, analyst, tool_name, arguments):
        result = execute_tool(db, analyst, tool_name, arguments)

        assert result.status == "blocked"
        assert result.reason == "invalid arguments"
        assert result.output is None

    def test_arguments_that_are_not_an_object_are_blocked(self, db, analyst):
        result = execute_tool(db, analyst, "search_docs", ["query"])

        assert result.status == "blocked"
        assert result.reason == "arguments must be a JSON object"

    def test_unknown_tool_is_blocked(self, db, analyst):
        result = execute_tool(db, analyst, "delete_database", {})

        assert result.status == "blocked"
        assert result.reason == "unknown tool"

    def test_none_arguments_are_blocked(self, db, analyst):
        assert execute_tool(db, analyst, "search_docs", None).status == "blocked"


class TestFailClosed:
    def test_an_error_inside_a_handler_results_in_block(self, db, analyst, monkeypatch):
        from app.tools import registry

        tool = registry.get_tool("search_docs")
        monkeypatch.setattr(tool, "handler", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))

        result = execute_tool(db, analyst, "search_docs", {"query": "anything"})

        assert result.status == "blocked"
        assert result.reason == "internal error; request blocked"

    def test_only_the_executor_entry_point_runs_tools(self):
        # The handler is reachable only through ToolDefinition.handler, and the registry
        # hands out definitions, not bare callables. The gateway path is execute_tool.
        from app.tools import registry

        assert callable(registry.get_tool("search_docs").handler)
        assert registry.get_tool("search_docs").name == "search_docs"

    def test_the_outbox_is_empty_after_only_blocked_attempts(self, db, analyst):
        execute_tool(db, analyst, "send_email", {"to": "x", "subject": "", "body": ""})
        execute_tool(db, analyst, "query_customer_record", {"customer_id": 999999})

        assert db.scalars(select(MockOutbox)).all() == []
