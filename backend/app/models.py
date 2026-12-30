"""Database schema. Every business table carries org_id; every query must filter on it."""

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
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
)
from sqlalchemy.dialects.postgresql import JSONB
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OrgRow(Base):
    """Tenant-owned rows. The composite key lets children reference (org_id, id), so the
    database itself rejects a row that points at another organization's data."""

    __abstract__ = True

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"))


def same_org_fk(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["org_id", column], [f"{table}.org_id", f"{table}.id"])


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
