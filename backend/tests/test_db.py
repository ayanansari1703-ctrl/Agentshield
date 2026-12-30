from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import IntegrityError, StatementError

from app.db.models import ActionRequest, Approval, AuditEvent, Customer, Decision, User


def test_new_rows_get_a_utc_timestamp(db):
    user = User(username="analyst", password_hash="hash", role="analyst")
    db.add(user)
    db.commit()

    assert user.created_at.tzinfo == timezone.utc
    assert abs(datetime.now(timezone.utc) - user.created_at) < timedelta(minutes=1)
    assert user.updated_at.tzinfo == timezone.utc


def test_timestamps_from_other_timezones_are_converted_to_utc(db):
    # 12:00 at UTC+5 is 07:00 UTC.
    local = datetime(2026, 1, 1, 12, 0, tzinfo=timezone(timedelta(hours=5)))
    user = User(username="analyst", password_hash="hash", role="analyst", created_at=local, updated_at=local)
    db.add(user)
    db.commit()
    db.expire(user)

    assert db.get(User, user.id).created_at == datetime(2026, 1, 1, 7, 0, tzinfo=timezone.utc)


def test_naive_timestamps_are_rejected(db):
    with pytest.raises(StatementError) as excinfo:
        db.add(User(username="analyst", password_hash="hash", role="analyst", created_at=datetime(2026, 1, 1, 12, 0)))
        db.commit()
    db.rollback()

    assert isinstance(excinfo.value.orig, ValueError)


def test_unknown_roles_are_rejected_by_the_database(db):
    with pytest.raises(IntegrityError):
        db.add(User(username="root", password_hash="hash", role="admin"))
        db.commit()
    db.rollback()


def test_foreign_keys_are_enforced(db):
    user = User(username="analyst", password_hash="hash", role="analyst")
    db.add(user)
    db.commit()

    with pytest.raises(IntegrityError):
        db.add(
            Customer(
                name="No Such Owner",
                contact_name="Nobody",
                contact_email="nobody@nowhere.example",
                phone="+1 555 0999",
                address="Nowhere",
                assigned_user_id=user.id + 1000,
            )
        )
        db.commit()
    db.rollback()


def test_request_decision_approval_and_audit_rows_link_together(db):
    user = User(username="analyst", password_hash="hash", role="analyst")
    db.add(user)
    db.flush()
    request = ActionRequest(user_id=user.id, tool_name="send_email", arguments={"to": "someone@example.com"})
    db.add(request)
    db.flush()
    db.add_all(
        [
            Decision(action_request_id=request.id, decision="BLOCK", reason="test", details={"rule": "external recipient"}),
            Approval(action_request_id=request.id, status="approved", approver_id=user.id, comment="ok"),
            AuditEvent(user_id=user.id, event_type="decision", action_request_id=request.id, detail={"decision": "BLOCK"}),
        ]
    )
    db.commit()

    assert request.id == 1
    assert db.get(Decision, 1).created_at.tzinfo == timezone.utc
    assert db.get(Approval, 1).action_request_id == request.id
    assert db.get(AuditEvent, 1).detail == {"decision": "BLOCK"}
