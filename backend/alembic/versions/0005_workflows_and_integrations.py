"""workflows and integrations

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-31 23:48:46.825897

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "connections",
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("settings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("secret", sa.Text(), nullable=False),
        sa.Column("account", sa.String(length=300), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("connected_by", sa.String(length=200), nullable=False),
        sa.Column("tested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status <> 'connected' or account is not null", name=op.f("ck_connections_account")
        ),
        sa.CheckConstraint("status in ('connected','failed')", name=op.f("ck_connections_status")),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_connections_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_connections")),
        sa.UniqueConstraint("org_id", "provider", name=op.f("uq_connections_org_id_provider")),
    )
    op.create_table(
        "data_imports",
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("added", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("unchanged", sa.Integer(), nullable=False),
        sa.Column("imported_by", sa.String(length=200), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_data_imports_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_imports")),
    )
    op.create_table(
        "workflows",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("graph", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("template", sa.String(length=40), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("webhook_secret", sa.Text(), nullable=True),
        sa.Column("minutes_saved", sa.Integer(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "minutes_saved between 1 and 10000", name=op.f("ck_workflows_minutes_saved")
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "owner_id"],
            ["users.org_id", "users.id"],
            name=op.f("fk_workflows_org_id_owner_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_workflows_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflows")),
        sa.UniqueConstraint("org_id", "id", name=op.f("uq_workflows_org_id_id")),
    )
    op.create_table(
        "workflow_runs",
        sa.Column("workflow_id", sa.Integer(), nullable=False),
        sa.Column("graph", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("input", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("owner_key", sa.String(length=60), nullable=False),
        sa.Column("requested_by", sa.String(length=200), nullable=False),
        sa.Column("access_role", sa.String(length=20), nullable=False),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("minutes_saved", sa.Integer(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status in ('queued','running','waiting','completed','failed','cancelled')",
            name=op.f("ck_workflow_runs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "workflow_id"],
            ["workflows.org_id", "workflows.id"],
            name=op.f("fk_workflow_runs_org_id_workflow_id_workflows"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_workflow_runs_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_runs")),
        sa.UniqueConstraint("org_id", "id", name=op.f("uq_workflow_runs_org_id_id")),
        sa.UniqueConstraint(
            "org_id",
            "workflow_id",
            "idempotency_key",
            name=op.f("uq_workflow_runs_org_id_workflow_id_idempotency_key"),
        ),
    )
    op.create_index(
        op.f("ix_workflow_runs_org_id_created_at"),
        "workflow_runs",
        ["org_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "notifications",
        sa.Column("workflow_run_id", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["org_id", "workflow_run_id"],
            ["workflow_runs.org_id", "workflow_runs.id"],
            name=op.f("fk_notifications_org_id_workflow_run_id_workflow_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_notifications_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_notifications")),
    )
    op.create_index(
        op.f("ix_notifications_org_id_created_at"),
        "notifications",
        ["org_id", "created_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_notifications_workflow_run_id"), "notifications", ["workflow_run_id"], unique=False
    )
    op.create_table(
        "workflow_steps",
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("node", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("branch", sa.String(length=10), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("output", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=12, scale=6), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "status in ('running','waiting','completed','failed','skipped')",
            name=op.f("ck_workflow_steps_status"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id", "run_id"],
            ["workflow_runs.org_id", "workflow_runs.id"],
            name=op.f("fk_workflow_steps_org_id_run_id_workflow_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_workflow_steps_org_id_organizations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_workflow_steps")),
        sa.UniqueConstraint(
            "org_id", "run_id", "node", name=op.f("uq_workflow_steps_org_id_run_id_node")
        ),
    )
    op.add_column("approvals", sa.Column("workflow_run_id", sa.Integer(), nullable=True))
    op.alter_column("approvals", "run_id", existing_type=sa.INTEGER(), nullable=True)
    op.create_index(
        op.f("ix_approvals_workflow_run_id"), "approvals", ["workflow_run_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_approvals_org_id_workflow_run_id_workflow_runs"),
        "approvals",
        "workflow_runs",
        ["org_id", "workflow_run_id"],
        ["org_id", "id"],
        ondelete="CASCADE",
    )
    op.create_check_constraint(
        op.f("ck_approvals_origin"), "approvals", "num_nonnulls(run_id, workflow_run_id) = 1"
    )


def downgrade() -> None:
    """Downgrade schema. Requests made by workflows have no place in the older schema."""
    op.execute("delete from approvals where workflow_run_id is not null")
    op.drop_constraint(op.f("ck_approvals_origin"), "approvals", type_="check")
    op.drop_constraint(
        op.f("fk_approvals_org_id_workflow_run_id_workflow_runs"), "approvals", type_="foreignkey"
    )
    op.drop_index(op.f("ix_approvals_workflow_run_id"), table_name="approvals")
    op.alter_column("approvals", "run_id", existing_type=sa.INTEGER(), nullable=False)
    op.drop_column("approvals", "workflow_run_id")
    op.drop_table("workflow_steps")
    op.drop_index(op.f("ix_notifications_workflow_run_id"), table_name="notifications")
    op.drop_index(op.f("ix_notifications_org_id_created_at"), table_name="notifications")
    op.drop_table("notifications")
    op.drop_index(op.f("ix_workflow_runs_org_id_created_at"), table_name="workflow_runs")
    op.drop_table("workflow_runs")
    op.drop_table("workflows")
    op.drop_table("data_imports")
    op.drop_table("connections")
