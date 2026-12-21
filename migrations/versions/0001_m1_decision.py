"""M1: projects, builds, checklist snapshots, attempts and approvals

Revision ID: 0001
Revises:
Create Date: 2026-12-20
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meta",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.String(255), nullable=False),
    )
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("key", sa.String(10), nullable=False, unique=True),
    )
    op.create_table(
        "builds",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("branch", sa.String(200), nullable=False),
        sa.Column("commit_hash", sa.String(40)),
        sa.Column("platform", sa.String(20), nullable=False),
        sa.Column("configuration", sa.String(20), nullable=False),
        sa.Column("release_notes", sa.Text),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint(
            "project_id", "number", "platform", "configuration", name="uq_build_target"
        ),
        sa.CheckConstraint("number > 0", name="ck_build_number_positive"),
        sa.CheckConstraint("revision >= 0", name="ck_build_revision"),
    )
    op.create_table(
        "checklist_items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("build_id", sa.Integer, sa.ForeignKey("builds.id"), nullable=False),
        sa.Column("case_code", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("priority", sa.String(20), nullable=False),
        sa.Column("required", sa.Boolean, nullable=False),
        sa.UniqueConstraint("build_id", "case_code", name="uq_item_code"),
    )
    op.create_table(
        "attempts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("item_id", sa.Integer, sa.ForeignKey("checklist_items.id"), nullable=False),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("result", sa.String(10), nullable=False),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("recorded_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("item_id", "sequence", name="uq_attempt_sequence"),
        sa.CheckConstraint("result IN ('Pass', 'Fail', 'Blocked')", name="ck_attempt_result"),
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("build_id", sa.Integer, sa.ForeignKey("builds.id"), nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("approved_at", sa.DateTime, nullable=False),
        sa.Column("acknowledged_warnings", sa.Text, nullable=False, server_default="[]"),
        sa.Column("revoked_at", sa.DateTime),
        sa.Column("revocation_reason", sa.Text),
        sa.UniqueConstraint("build_id", "revision", name="uq_approval_revision"),
    )


def downgrade() -> None:
    for table in ("approvals", "attempts", "checklist_items", "builds", "projects", "meta"):
        op.drop_table(table)
