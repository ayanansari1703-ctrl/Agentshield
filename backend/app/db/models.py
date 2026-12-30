"""Database tables. Every timestamp is stored as UTC (see UTCDateTime)."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utcnow


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('analyst', 'manager')", name="ck_users_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True)


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), index=True)
    contact_name: Mapped[str] = mapped_column(String(120))
    contact_email: Mapped[str] = mapped_column(String(255))
    phone: Mapped[str] = mapped_column(String(40))
    address: Mapped[str] = mapped_column(String(255))
    # Analyst responsible for the customer; null while it is unassigned.
    assigned_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)


class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200), index=True)
    content: Mapped[str] = mapped_column(Text)
    # Null for general company documents.
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id"), index=True)


class ActionRequest(TimestampMixin, Base):
    """A tool call the agent wants to make, checked by the gateway before it runs."""

    __tablename__ = "action_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The user the agent was acting for.
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    tool_name: Mapped[str] = mapped_column(String(64), index=True)
    # The tool call arguments exactly as the agent sent them.
    arguments: Mapped[dict] = mapped_column(JSON)
    # pending, allowed, blocked, approval_required, executed or rejected
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)


class Decision(CreatedAtMixin, Base):
    """The gateway's verdict for one action request: ALLOW, BLOCK or REQUIRE_APPROVAL."""

    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    action_request_id: Mapped[int] = mapped_column(ForeignKey("action_requests.id"), unique=True)
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    # E.g. the rules that matched and the classifier score.
    details: Mapped[dict | None] = mapped_column(JSON)


class Approval(TimestampMixin, Base):
    """A manager's response to an action request that needs approval."""

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(primary_key=True)
    action_request_id: Mapped[int] = mapped_column(ForeignKey("action_requests.id"), unique=True)
    # pending, approved, rejected, expired or blocked
    status: Mapped[str] = mapped_column(String(20), default="pending")
    # The manager who decided; null while the request is pending.
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    comment: Mapped[str | None] = mapped_column(Text)


class AuditEvent(CreatedAtMixin, Base):
    """Who did what. `detail` must never contain secrets or unmasked personal data (AGENTS.md rule 5)."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    action_request_id: Mapped[int | None] = mapped_column(ForeignKey("action_requests.id"))
    detail: Mapped[dict | None] = mapped_column(JSON)


class MockOutbox(CreatedAtMixin, Base):
    """Where send_email delivers. Rule 3: nothing is ever really sent."""

    __tablename__ = "mock_outbox"

    id: Mapped[int] = mapped_column(primary_key=True)
    sender_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    recipient: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
