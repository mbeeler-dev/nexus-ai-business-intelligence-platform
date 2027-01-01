"""Database schema. Every business table carries org_id; every query must filter on it."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Money = Numeric(12, 2)


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMIN = "admin"
    OWNER = "owner"


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    # The emergency stop: while set, no agent run starts or continues and no approval executes.
    agents_paused: Mapped[bool] = mapped_column(default=False, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OrgRow(Base):
    """Tenant-owned rows. The composite key lets children reference (org_id, id), so the
    database itself rejects a row that points at another organization's data."""

    __abstract__ = True

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))


def same_org_fk(column: str, table: str, *, cascade: bool = False) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["org_id", column],
        [f"{table}.org_id", f"{table}.id"],
        ondelete="CASCADE" if cascade else None,
    )


class User(OrgRow):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        CheckConstraint("role in ('viewer','analyst','admin','owner')", name="role"),
    )
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20))
    # NULL means the account cannot sign in with a password (the public demo viewer).
    password_hash: Mapped[str | None] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(default=True)


class Product(OrgRow):
    __tablename__ = "products"
    __table_args__ = (UniqueConstraint("org_id", "id"), UniqueConstraint("org_id", "sku"))
    sku: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80))
    brand: Mapped[str] = mapped_column(String(80))
    price: Mapped[Decimal] = mapped_column(Money)
    unit_cost: Mapped[Decimal] = mapped_column(Money)


class InventoryItem(OrgRow):
    __tablename__ = "inventory"
    __table_args__ = (
        UniqueConstraint("org_id", "product_id"),
        same_org_fk("product_id", "products"),
        CheckConstraint("on_hand >= 0", name="on_hand"),
    )
    product_id: Mapped[int]
    on_hand: Mapped[int]
    reorder_point: Mapped[int]
    lead_time_days: Mapped[int]
    counted_on: Mapped[date]


class Campaign(OrgRow):
    __tablename__ = "campaigns"
    __table_args__ = (UniqueConstraint("org_id", "id"),)
    name: Mapped[str] = mapped_column(String(200))
    channel: Mapped[str] = mapped_column(String(40))
    start_date: Mapped[date]
    end_date: Mapped[date]
    budget: Mapped[Decimal] = mapped_column(Money)


class AdSpend(OrgRow):
    __tablename__ = "ad_spend"
    __table_args__ = (
        UniqueConstraint("org_id", "campaign_id", "spend_date"),
        same_org_fk("campaign_id", "campaigns"),
        Index(None, "org_id", "spend_date"),
    )
    campaign_id: Mapped[int]
    spend_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(Money)
    impressions: Mapped[int]
    clicks: Mapped[int]


class DailyTraffic(OrgRow):
    __tablename__ = "daily_traffic"
    __table_args__ = (UniqueConstraint("org_id", "visit_date", "channel"),)
    visit_date: Mapped[date]
    channel: Mapped[str] = mapped_column(String(40))
    sessions: Mapped[int]


class Customer(OrgRow):
    __tablename__ = "customers"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        Index(None, "org_id", "acquired_on"),
    )
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(320))
    region: Mapped[str] = mapped_column(String(40))
    segment: Mapped[str] = mapped_column(String(40))
    acquisition_channel: Mapped[str] = mapped_column(String(40))
    # Date of first purchase; may precede the order history held here.
    acquired_on: Mapped[date]


class Order(OrgRow):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        same_org_fk("customer_id", "customers"),
        same_org_fk("campaign_id", "campaigns"),
        CheckConstraint("status in ('completed','refunded','cancelled')", name="status"),
        CheckConstraint("refund_amount <= subtotal - discount", name="refund"),
        Index(None, "org_id", "order_date"),
        Index(None, "org_id", "customer_id"),
    )
    customer_id: Mapped[int]
    campaign_id: Mapped[int | None]
    channel: Mapped[str] = mapped_column(String(40))
    order_date: Mapped[date]
    status: Mapped[str] = mapped_column(String(20))
    subtotal: Mapped[Decimal] = mapped_column(Money)
    discount: Mapped[Decimal] = mapped_column(Money)
    refund_amount: Mapped[Decimal] = mapped_column(Money)
    delivery_days: Mapped[int | None]


class OrderItem(OrgRow):
    __tablename__ = "order_items"
    __table_args__ = (
        same_org_fk("order_id", "orders"),
        same_org_fk("product_id", "products"),
        CheckConstraint("quantity > 0", name="quantity"),
        Index(None, "org_id", "order_id"),
        Index(None, "org_id", "product_id"),
    )
    order_id: Mapped[int]
    product_id: Mapped[int]
    quantity: Mapped[int]
    unit_price: Mapped[Decimal] = mapped_column(Money)
    unit_cost: Mapped[Decimal] = mapped_column(Money)


class SupportTicket(OrgRow):
    __tablename__ = "support_tickets"
    __table_args__ = (
        same_org_fk("customer_id", "customers"),
        same_org_fk("order_id", "orders"),
        Index(None, "org_id", "opened_on"),
    )
    customer_id: Mapped[int]
    order_id: Mapped[int]
    opened_on: Mapped[date]
    topic: Mapped[str] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    resolution_hours: Mapped[int | None]


class ProductReview(OrgRow):
    __tablename__ = "product_reviews"
    __table_args__ = (
        same_org_fk("customer_id", "customers"),
        same_org_fk("product_id", "products"),
        CheckConstraint("rating between 1 and 5", name="rating"),
        Index(None, "org_id", "product_id"),
    )
    customer_id: Mapped[int]
    product_id: Mapped[int]
    reviewed_on: Mapped[date]
    rating: Mapped[int]
    body: Mapped[str] = mapped_column(Text)


class Lead(OrgRow):
    __tablename__ = "leads"
    __table_args__ = (Index(None, "org_id", "created_on"),)
    company: Mapped[str] = mapped_column(String(200))
    contact_email: Mapped[str] = mapped_column(String(320))
    source: Mapped[str] = mapped_column(String(40))
    industry: Mapped[str] = mapped_column(String(40))
    vehicle_count: Mapped[int]
    engagement_visits: Mapped[int]
    created_on: Mapped[date]
    status: Mapped[str] = mapped_column(String(20))
    closed_on: Mapped[date | None]
    estimated_value: Mapped[Decimal] = mapped_column(Money)


class OperatingExpense(OrgRow):
    """One amount per category per calendar month. Excludes COGS and ad spend."""

    __tablename__ = "operating_expenses"
    __table_args__ = (
        UniqueConstraint("org_id", "month", "category"),
        CheckConstraint("extract(day from month) = 1", name="month_start"),
    )
    month: Mapped[date]
    category: Mapped[str] = mapped_column(String(40))
    amount: Mapped[Decimal] = mapped_column(Money)


class Decision(OrgRow):
    __tablename__ = "decisions"
    __table_args__ = (Index(None, "org_id", "decided_on"),)
    title: Mapped[str] = mapped_column(String(200))
    rationale: Mapped[str] = mapped_column(Text)
    decided_on: Mapped[date]
    decided_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(OrgRow):
    __tablename__ = "audit_logs"
    __table_args__ = (Index(None, "org_id", "created_at"),)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


EMBEDDING_SIZE = 384


class RevokedSession(OrgRow):
    """A session that was signed out before it expired."""

    __tablename__ = "revoked_sessions"
    sid: Mapped[str] = mapped_column(String(40), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Document(OrgRow):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        UniqueConstraint("org_id", "content_hash"),
        CheckConstraint("min_role in ('viewer','analyst','admin','owner')", name="min_role"),
    )
    title: Mapped[str] = mapped_column(String(200))
    filename: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(10))
    size_bytes: Mapped[int]
    # Hash of the extracted text, so a renamed or re-saved copy still counts as a duplicate.
    content_hash: Mapped[str] = mapped_column(String(64))
    # The lowest role allowed to read the document. Search filters on it.
    min_role: Mapped[str] = mapped_column(String(20))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    is_synthetic: Mapped[bool] = mapped_column(default=False)
    embedding_model: Mapped[str] = mapped_column(String(80))
    uploaded_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Chunk(OrgRow):
    __tablename__ = "chunks"
    __table_args__ = (
        same_org_fk("document_id", "documents", cascade=True),
        UniqueConstraint("org_id", "document_id", "position"),
        Index("ix_chunks_search", "search", postgresql_using="gin"),
    )
    document_id: Mapped[int]
    position: Mapped[int]
    location: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    # Reads like an instruction to an AI. People can see it; the assistant is never given it.
    suspicious: Mapped[bool]
    # shortcut: exact vector scan, add an HNSW index past roughly 100,000 passages.
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_SIZE))
    search: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english'::regconfig, text)", persisted=True)
    )


class Conversation(OrgRow):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        Index(None, "org_id", "owner_key", "updated_at"),
    )
    # "user:<id>", or "session:<id>" for the shared demo account, so visitors stay separate.
    owner_key: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(120))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Message(OrgRow):
    __tablename__ = "messages"
    __table_args__ = (
        same_org_fk("conversation_id", "conversations", cascade=True),
        Index(None, "org_id", "created_at"),
    )
    conversation_id: Mapped[int] = mapped_column(index=True)
    question: Mapped[str] = mapped_column(Text)
    # The full answer as shown: statements, sources, tool calls and any error.
    answer: Mapped[dict[str, Any]] = mapped_column(JSONB)
    mode: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(120))
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    # NULL when the price is not known, never a guess.
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    latency_ms: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentSetting(OrgRow):
    """An administrator's changes to one agent. Agents without a row use the defaults."""

    __tablename__ = "agent_settings"
    __table_args__ = (
        UniqueConstraint("org_id", "agent"),
        CheckConstraint("max_retries between 0 and 3", name="max_retries"),
        CheckConstraint("max_rounds between 1 and 12", name="max_rounds"),
        CheckConstraint("token_budget between 1000 and 1000000", name="token_budget"),
    )
    agent: Mapped[str] = mapped_column(String(40))
    enabled: Mapped[bool]
    max_retries: Mapped[int]
    max_rounds: Mapped[int]
    token_budget: Mapped[int]
    # NULL uses the server's default model.
    model: Mapped[str | None] = mapped_column(String(120))


class Run(OrgRow):
    """One objective given to the agents."""

    __tablename__ = "runs"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        CheckConstraint("kind in ('team','research','evaluation')", name="kind"),
        CheckConstraint(
            "status in ('queued','running','completed','failed','cancelled')", name="status"
        ),
        Index(None, "org_id", "created_at"),
    )
    kind: Mapped[str] = mapped_column(String(20))
    objective: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    # Same values as Conversation.owner_key: demo visitors only see their own runs.
    owner_key: Mapped[str] = mapped_column(String(60))
    requested_by: Mapped[str] = mapped_column(String(200))
    # The agents read with this role, so only people with it or higher may see the results.
    access_role: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(20))
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentTask(OrgRow):
    """One piece of work by one agent, kept as its permanent history."""

    __tablename__ = "agent_tasks"
    __table_args__ = (
        same_org_fk("run_id", "runs", cascade=True),
        CheckConstraint("status in ('running','completed','failed','cancelled')", name="status"),
        Index(None, "org_id", "agent"),
    )
    run_id: Mapped[int] = mapped_column(index=True)
    agent: Mapped[str] = mapped_column(String(40))
    instruction: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    attempts: Mapped[int] = mapped_column(default=1)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(120))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunEvent(OrgRow):
    """What happened during a run, in order. The network view draws only these."""

    __tablename__ = "run_events"
    __table_args__ = (same_org_fk("run_id", "runs", cascade=True),)
    run_id: Mapped[int] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(20))
    agent: Mapped[str] = mapped_column(String(40))
    target: Mapped[str | None] = mapped_column(String(40))
    text: Mapped[str] = mapped_column(Text)
    # clock_timestamp, because now() is fixed for a whole transaction.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )


class Approval(OrgRow):
    """An action an agent or a workflow asks for. Nothing happens until a person approves it,
    once."""

    __tablename__ = "approvals"
    __table_args__ = (
        same_org_fk("run_id", "runs", cascade=True),
        same_org_fk("workflow_run_id", "workflow_runs", cascade=True),
        CheckConstraint("num_nonnulls(run_id, workflow_run_id) = 1", name="origin"),
        CheckConstraint("status in ('pending','approved','rejected','expired')", name="status"),
        Index(None, "org_id", "status"),
    )
    run_id: Mapped[int | None] = mapped_column(index=True)
    workflow_run_id: Mapped[int | None] = mapped_column(index=True)
    # The agent, or the workflow step, that asked.
    agent: Mapped[str] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(40))
    # Exactly what will be executed. Shown in full to the person deciding.
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(200))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)


class ModelVersion(OrgRow):
    """One training run of a predictive model. Versions are never changed or deleted, only
    replaced by a newer one that passed its test."""

    __tablename__ = "model_versions"
    __table_args__ = (
        UniqueConstraint("org_id", "kind", "version"),
        CheckConstraint("kind in ('churn','leads','segments')", name="kind"),
        CheckConstraint("status in ('active','retired','rejected')", name="status"),
        Index(
            "uq_model_versions_active",
            "org_id",
            "kind",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )
    kind: Mapped[str] = mapped_column(String(20))
    version: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    # Plain numbers, never code: weights, averages and group centers.
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    evaluation: Mapped[dict[str, Any]] = mapped_column(JSONB)
    data_through: Mapped[date]
    trained_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Workflow(OrgRow):
    __tablename__ = "workflows"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        same_org_fk("owner_id", "users"),
        CheckConstraint("minutes_saved between 1 and 10000", name="minutes_saved"),
    )
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    graph: Mapped[dict[str, Any]] = mapped_column(JSONB)
    version: Mapped[int] = mapped_column(default=1)
    template: Mapped[str | None] = mapped_column(String(40))
    # Whether its schedule, webhook or import trigger starts it. Anyone allowed can run it by hand.
    enabled: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)
    # Who saved it last. Automatic runs get this person's current role, and never more.
    owner_id: Mapped[int]
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    webhook_secret: Mapped[str | None] = mapped_column(Text)  # encrypted
    # The team's own estimate of the manual work one run replaces. NULL until someone enters it.
    minutes_saved: Mapped[int | None]
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class WorkflowRun(OrgRow):
    __tablename__ = "workflow_runs"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        # The same event, schedule slot or click can only ever start one run.
        UniqueConstraint("org_id", "workflow_id", "idempotency_key"),
        same_org_fk("workflow_id", "workflows", cascade=True),
        CheckConstraint(
            "status in ('queued','running','waiting','completed','failed','cancelled')",
            name="status",
        ),
        Index(None, "org_id", "created_at"),
    )
    workflow_id: Mapped[int]
    # The steps as they were when the run started, so later edits can't change it midway.
    graph: Mapped[dict[str, Any]] = mapped_column(JSONB)
    version: Mapped[int]
    trigger: Mapped[str] = mapped_column(String(20))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    input: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    cancel_requested: Mapped[bool] = mapped_column(default=False)
    owner_key: Mapped[str] = mapped_column(String(60))
    requested_by: Mapped[str] = mapped_column(String(200))
    access_role: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(20))
    minutes_saved: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WorkflowStep(OrgRow):
    """What one step of a run did. A finished step is never done again."""

    __tablename__ = "workflow_steps"
    __table_args__ = (
        UniqueConstraint("org_id", "run_id", "node"),
        same_org_fk("run_id", "workflow_runs", cascade=True),
        CheckConstraint(
            "status in ('running','waiting','completed','failed','skipped')", name="status"
        ),
    )
    run_id: Mapped[int]
    node: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    # The way out it took: next, yes, no or error.
    branch: Mapped[str | None] = mapped_column(String(10))
    attempts: Mapped[int] = mapped_column(default=1)
    # JSON and not JSONB, which would put the columns of every row in a new order.
    output: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(120))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(OrgRow):
    __tablename__ = "notifications"
    __table_args__ = (
        same_org_fk("workflow_run_id", "workflow_runs", cascade=True),
        Index(None, "org_id", "created_at"),
    )
    # People who may not see the run don't see its notifications either.
    workflow_run_id: Mapped[int] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Connection(OrgRow):
    """An outside service. Only a successful test call can set the status to connected."""

    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint("org_id", "provider"),
        CheckConstraint("status in ('connected','failed')", name="status"),
        CheckConstraint("status <> 'connected' or account is not null", name="account"),
    )
    provider: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    settings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    secret: Mapped[str] = mapped_column(Text)  # encrypted
    # What the service itself said it is, such as an email address or a store name.
    account: Mapped[str | None] = mapped_column(String(300))
    error: Mapped[str | None] = mapped_column(Text)
    connected_by: Mapped[str] = mapped_column(String(200))
    tested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DataImport(OrgRow):
    __tablename__ = "data_imports"
    kind: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(255))
    content_hash: Mapped[str] = mapped_column(String(64))
    added: Mapped[int]
    updated: Mapped[int]
    unchanged: Mapped[int]
    imported_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Evaluation(OrgRow):
    """One run of the fixed questions, with every answer and how it was graded."""

    __tablename__ = "evaluations"
    __table_args__ = (
        CheckConstraint("status in ('running','completed','failed','cancelled')", name="status"),
        CheckConstraint("mode in ('live','deterministic')", name="mode"),
        Index(None, "org_id", "created_at"),
        Index(
            "uq_evaluations_running",
            "org_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )
    status: Mapped[str] = mapped_column(String(20), default="running")
    mode: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(120))
    # Results are only comparable between runs of the same questions.
    dataset_version: Mapped[str] = mapped_column(String(12))
    total: Mapped[int]
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    started_by: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
