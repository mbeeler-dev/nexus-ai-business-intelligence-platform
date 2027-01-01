"""observatory and row security

Revision ID: 0006
Revises: 0005
Create Date: 2027-01-01 21:46:39.918394

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "ad_spend agent_settings agent_tasks approvals audit_logs campaigns chunks connections "
    "conversations customers daily_traffic data_imports decisions documents evaluations "
    "inventory leads messages model_versions notifications operating_expenses order_items "
    "orders product_reviews products revoked_sessions run_events runs support_tickets users "
    "workflow_runs workflow_steps workflows"
).split()


def protect() -> None:
    """Requests switch to the nexus_app role and name their organization. PostgreSQL then shows
    that role only the rows of that organization, and nothing at all when none is named. The
    account that owns the tables isn't limited, because sign-in, migrations and the scheduler
    work across organizations."""
    op.execute("""
        do $$ begin
            create role nexus_app nologin;
        exception when duplicate_object or unique_violation then null;
        end $$
    """)
    # Lets an ordinary account switch to it. A superuser already can.
    op.execute("grant nexus_app to current_user")
    op.execute("grant usage on schema public to nexus_app")
    op.execute("grant usage on all sequences in schema public to nexus_app")
    # In a subquery, so it is worked out once for each query and not for each row.
    own = "(select nullif(current_setting('nexus.org_id', true), '')::int)"
    for table in TABLES:
        op.execute(f"grant select, insert, update, delete on {table} to nexus_app")
        op.execute(f"alter table {table} enable row level security")
        op.execute(f"create policy same_org on {table} to nexus_app using (org_id = {own})")
    op.execute("grant select, update on organizations to nexus_app")
    op.execute("alter table organizations enable row level security")
    op.execute(f"create policy same_org on organizations to nexus_app using (id = {own})")
    # What the app has written to the audit log, it can't change or remove.
    op.execute("revoke update, delete on audit_logs from nexus_app")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "evaluations",
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("dataset_version", sa.String(length=12), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("results", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_by", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.CheckConstraint("mode in ('live','deterministic')", name=op.f("ck_evaluations_mode")),
        sa.CheckConstraint(
            "status in ('running','completed','failed','cancelled')",
            name=op.f("ck_evaluations_status"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_evaluations_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluations")),
    )
    op.create_index(
        op.f("ix_evaluations_org_id_created_at"),
        "evaluations",
        ["org_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "uq_evaluations_running",
        "evaluations",
        ["org_id"],
        unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_table(
        "revoked_sessions",
        sa.Column("sid", sa.String(length=40), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_revoked_sessions_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_revoked_sessions")),
        sa.UniqueConstraint("sid", name=op.f("uq_revoked_sessions_sid")),
    )
    op.create_index(
        op.f("ix_messages_org_id_created_at"), "messages", ["org_id", "created_at"], unique=False
    )
    op.drop_constraint(op.f("ck_runs_kind"), "runs")
    op.create_check_constraint(
        op.f("ck_runs_kind"), "runs", "kind in ('team','research','evaluation')"
    )
    protect()


def downgrade() -> None:
    """Downgrade schema."""
    for table in [*TABLES, "organizations"]:
        op.execute(f"drop policy same_org on {table}")
        op.execute(f"alter table {table} disable row level security")
        op.execute(f"revoke all on {table} from nexus_app")
    op.execute("revoke usage on all sequences in schema public from nexus_app")
    op.execute("revoke usage on schema public from nexus_app")
    # The role itself stays, because other databases on this server may use it.
    op.execute("delete from runs where kind = 'evaluation'")
    op.drop_constraint(op.f("ck_runs_kind"), "runs")
    op.create_check_constraint(op.f("ck_runs_kind"), "runs", "kind in ('team','research')")
    op.drop_index(op.f("ix_messages_org_id_created_at"), table_name="messages")
    op.drop_table("revoked_sessions")
    op.drop_index(
        "uq_evaluations_running",
        table_name="evaluations",
        postgresql_where=sa.text("status = 'running'"),
    )
    op.drop_index(op.f("ix_evaluations_org_id_created_at"), table_name="evaluations")
    op.drop_table("evaluations")
