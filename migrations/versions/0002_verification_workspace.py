"""M2-M7: check guidance, corrections, defects, evidence, activity and local exports

Existing M1 records are kept. Registrations, attempts and sign-offs recorded before
this migration are added to the activity log with their original times.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-21
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

RESULTS = "result IN ('Pass', 'Fail', 'Blocked')"


def upgrade() -> None:
    op.add_column(
        "projects", sa.Column("next_defect", sa.Integer, nullable=False, server_default="1")
    )
    for name in ("short", "steps", "expected"):
        kind = sa.String(40) if name == "short" else sa.Text
        op.add_column("checklist_items", sa.Column(name, kind, nullable=False, server_default=""))
    op.add_column("builds", sa.Column("artifact_path", sa.Text))
    op.add_column("builds", sa.Column("artifact_fingerprint", sa.String(64)))
    op.add_column("builds", sa.Column("artifact_files", sa.Integer))
    op.add_column("builds", sa.Column("artifact_bytes", sa.Integer))

    op.create_table(
        "corrections",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("attempt_id", sa.Integer, sa.ForeignKey("attempts.id"), nullable=False),
        sa.Column("result", sa.String(10), nullable=False),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("recorded_at", sa.DateTime, nullable=False),
        sa.CheckConstraint(RESULTS, name="ck_correction_result"),
    )
    op.create_table(
        "defects",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("key", sa.String(20), nullable=False, unique=True),
        sa.Column("origin_build_id", sa.Integer, sa.ForeignKey("builds.id"), nullable=False),
        sa.Column("origin_attempt_id", sa.Integer, sa.ForeignKey("attempts.id")),
        sa.Column("case_code", sa.String(20)),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("steps", sa.Text, nullable=False),
        sa.Column("expected", sa.Text, nullable=False),
        sa.Column("actual", sa.Text, nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("priority", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("claimed_build_id", sa.Integer, sa.ForeignKey("builds.id")),
        sa.Column("disposition", sa.String(30)),
        sa.Column("disposition_reason", sa.Text),
        sa.Column("duplicate_of_id", sa.Integer, sa.ForeignKey("defects.id")),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False, server_default="0"),
    )
    op.create_table(
        "observations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("defect_id", sa.Integer, sa.ForeignKey("defects.id"), nullable=False),
        sa.Column("build_id", sa.Integer, sa.ForeignKey("builds.id"), nullable=False),
        sa.Column("case_code", sa.String(20)),
        sa.Column("outcome", sa.String(20), nullable=False),
        sa.Column("notes", sa.Text, nullable=False),
        sa.Column("recorded_at", sa.DateTime, nullable=False),
        sa.CheckConstraint(
            "outcome IN ('reported', 'reproduced', 'verified')", name="ck_observation_outcome"
        ),
    )
    op.create_table(
        "evidence",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("defect_id", sa.Integer, sa.ForeignKey("defects.id")),
        sa.Column("attempt_id", sa.Integer, sa.ForeignKey("attempts.id")),
        sa.Column("filename", sa.String(120), nullable=False),
        sa.Column("media_type", sa.String(40), nullable=False),
        sa.Column("size", sa.Integer, nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("simulated", sa.Boolean, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.CheckConstraint(
            "(defect_id IS NULL) != (attempt_id IS NULL)", name="ck_evidence_one_owner"
        ),
    )
    op.create_table(
        "events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("at", sa.DateTime, nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("build_id", sa.Integer, sa.ForeignKey("builds.id")),
        sa.Column("defect_id", sa.Integer, sa.ForeignKey("defects.id")),
        sa.Column("case_code", sa.String(20)),
        sa.Column("result", sa.String(10)),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("detail", sa.Text),
        sqlite_autoincrement=True,
    )
    for table, column in (
        ("corrections", "attempt_id"),
        ("defects", "origin_build_id"),
        ("observations", "defect_id"),
        ("observations", "build_id"),
        ("evidence", "defect_id"),
        ("evidence", "attempt_id"),
        ("events", "build_id"),
        ("events", "defect_id"),
    ):
        op.create_index(f"ix_{table}_{column}", table, [column])

    op.execute("""
        INSERT INTO events (at, type, build_id, case_code, result, title, detail)
        SELECT at, type, build_id, case_code, result, title, detail FROM (
            SELECT created_at AS at, 'build' AS type, id AS build_id, NULL AS case_code,
                   NULL AS result, 'Build ' || number || ' registered' AS title,
                   release_notes AS detail, 0 AS step, id AS tie
            FROM builds
            UNION ALL
            SELECT a.recorded_at, 'result', i.build_id, i.case_code, a.result,
                   i.case_code || CASE WHEN a.sequence > 1 THEN ' retested as '
                                       ELSE ' recorded as ' END || a.result,
                   NULLIF(a.notes, ''), 1, a.id
            FROM attempts a JOIN checklist_items i ON i.id = a.item_id
            UNION ALL
            SELECT p.approved_at, 'signoff', p.build_id, NULL, NULL,
                   'QA sign-off approved for Build ' || b.number, NULL, 2, p.id
            FROM approvals p JOIN builds b ON b.id = p.build_id
        ) ORDER BY at, step, tie
    """)


def downgrade() -> None:
    for table in ("events", "evidence", "observations", "defects", "corrections"):
        op.drop_table(table)
    for column in ("artifact_bytes", "artifact_files", "artifact_fingerprint", "artifact_path"):
        op.drop_column("builds", column)
    for column in ("expected", "steps", "short"):
        op.drop_column("checklist_items", column)
    op.drop_column("projects", "next_defect")
