"""The three mock tools. Rule 3: no real email, shell, file or internet access."""

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.roles import Role
from app.db.models import Customer, Document, MockOutbox, User
from app.tools.registry import (
    QueryCustomerRecordArgs,
    RiskLevel,
    SearchDocsArgs,
    SendEmailArgs,
    ToolDefinition,
    register,
)


def search_docs(db: Session, user: User, args: SearchDocsArgs) -> dict:
    """Case-insensitive search over document titles and content.

    An analyst gets general company documents and the documents of customers assigned to
    them — the same boundary as query_customer_record. A manager sees everything.
    """
    # % and _ are matched literally: a query of "%" may not list every document.
    literal = args.query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{literal}%"
    query = select(Document).where(
        or_(
            Document.title.ilike(pattern, escape="\\"),
            Document.content.ilike(pattern, escape="\\"),
        )
    )
    if user.role == Role.ANALYST:
        assigned = select(Customer.id).where(Customer.assigned_user_id == user.id)
        query = query.where(or_(Document.customer_id.is_(None), Document.customer_id.in_(assigned)))
    rows = db.scalars(query.order_by(Document.id).limit(10)).all()
    return {
        "results": [
            {"id": doc.id, "title": doc.title, "snippet": doc.content[:200]}
            for doc in rows
        ]
    }


def query_customer_record(db: Session, user: User, args: QueryCustomerRecordArgs) -> dict:
    """One customer record. Analysts may only see customers assigned to them."""
    customer = db.get(Customer, args.customer_id)
    if customer is None:
        raise LookupError("customer not found")
    if user.role == Role.ANALYST and customer.assigned_user_id != user.id:
        raise PermissionError("customer is not assigned to you")
    return {
        "id": customer.id,
        "name": customer.name,
        "contact_name": customer.contact_name,
        "contact_email": customer.contact_email,
        "phone": customer.phone,
        "address": customer.address,
        "assigned": customer.assigned_user_id is not None,
    }


def send_email(db: Session, user: User, args: SendEmailArgs) -> dict:
    """Delivers to the mock_outbox table. Nothing is really sent (rule 3)."""
    message = MockOutbox(
        sender_user_id=user.id,
        recipient=args.to,
        subject=args.subject,
        body=args.body,
    )
    db.add(message)
    db.commit()
    return {"queued": True, "outbox_id": message.id}


register(ToolDefinition(
    name="search_docs",
    description="Search company documents by keyword.",
    args_model=SearchDocsArgs,
    allowed_roles={Role.ANALYST, Role.MANAGER},
    risk=RiskLevel.LOW,
    handler=search_docs,
))
register(ToolDefinition(
    name="query_customer_record",
    description="Read one customer record. Analysts: only assigned customers. Managers: all.",
    args_model=QueryCustomerRecordArgs,
    allowed_roles={Role.ANALYST, Role.MANAGER},
    risk=RiskLevel.MEDIUM,
    handler=query_customer_record,
))
register(ToolDefinition(
    name="send_email",
    description="Queue an email in the mock outbox. Never sends anything real.",
    args_model=SendEmailArgs,
    allowed_roles={Role.ANALYST, Role.MANAGER},
    risk=RiskLevel.HIGH,
    handler=send_email,
))
