"""Storage schema. Migrations under migrations/ are the source of truth for the database."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.clock import now


class Base(DeclarativeBase):
    pass


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    key: Mapped[str] = mapped_column(String(10), unique=True)
    next_defect: Mapped[int] = mapped_column(Integer, default=1)


class Build(Base):
    __tablename__ = "builds"
    __table_args__ = (
        UniqueConstraint(
            "project_id", "number", "platform", "configuration", name="uq_build_target"
        ),
        CheckConstraint("number > 0", name="ck_build_number_positive"),
        CheckConstraint("revision >= 0", name="ck_build_revision"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    number: Mapped[int] = mapped_column(Integer)
    branch: Mapped[str] = mapped_column(String(200))
    commit_hash: Mapped[str | None] = mapped_column(String(40))
    platform: Mapped[str] = mapped_column(String(20))
    configuration: Mapped[str] = mapped_column(String(20))
    release_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    revision: Mapped[int] = mapped_column(Integer, default=0)
    # Trusted local export (ADR 0003). Unset for builds without one.
    artifact_path: Mapped[str | None] = mapped_column(Text)
    artifact_fingerprint: Mapped[str | None] = mapped_column(String(64))
    artifact_files: Mapped[int | None] = mapped_column(Integer)
    artifact_bytes: Mapped[int | None] = mapped_column(Integer)

    project: Mapped[Project] = relationship()
    items: Mapped[list[ChecklistItem]] = relationship(
        back_populates="build", order_by="ChecklistItem.case_code"
    )
    approvals: Mapped[list[Approval]] = relationship(order_by="Approval.id")


class ChecklistItem(Base):
    __tablename__ = "checklist_items"
    __table_args__ = (UniqueConstraint("build_id", "case_code", name="uq_item_code"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"))
    case_code: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    priority: Mapped[str] = mapped_column(String(20))
    required: Mapped[bool] = mapped_column(Boolean)
    short: Mapped[str] = mapped_column(String(40), default="")
    steps: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")

    build: Mapped[Build] = relationship(back_populates="items")
    attempts: Mapped[list[Attempt]] = relationship(order_by="Attempt.sequence")


class Attempt(Base):
    """Append-only record of one execution of a check."""

    __tablename__ = "attempts"
    __table_args__ = (
        UniqueConstraint("item_id", "sequence", name="uq_attempt_sequence"),
        CheckConstraint("result IN ('Pass', 'Fail', 'Blocked')", name="ck_attempt_result"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("checklist_items.id"))
    sequence: Mapped[int] = mapped_column(Integer)
    result: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str] = mapped_column(Text, default="")
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    corrections: Mapped[list[Correction]] = relationship(order_by="Correction.id")


class Correction(Base):
    """Append-only amendment of a recording mistake. The latest one is effective."""

    __tablename__ = "corrections"
    __table_args__ = (
        CheckConstraint("result IN ('Pass', 'Fail', 'Blocked')", name="ck_correction_result"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("attempts.id"), index=True)
    result: Mapped[str] = mapped_column(String(10))
    notes: Mapped[str] = mapped_column(Text, default="")
    reason: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Approval(Base):
    """QA sign-off of one build revision. Current only while unrevoked and matching."""

    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("build_id", "revision", name="uq_approval_revision"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"))
    revision: Mapped[int] = mapped_column(Integer)
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    acknowledged_warnings: Mapped[str] = mapped_column(Text, default="[]")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    revocation_reason: Mapped[str | None] = mapped_column(Text)


class Defect(Base):
    """A project-level problem report with a permanent key such as SWD-0042."""

    __tablename__ = "defects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    key: Mapped[str] = mapped_column(String(20), unique=True)
    origin_build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"), index=True)
    origin_attempt_id: Mapped[int | None] = mapped_column(ForeignKey("attempts.id"))
    case_code: Mapped[str | None] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    steps: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text)
    actual: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20))
    priority: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default="Open")
    claimed_build_id: Mapped[int | None] = mapped_column(ForeignKey("builds.id"))
    disposition: Mapped[str | None] = mapped_column(String(30))
    disposition_reason: Mapped[str | None] = mapped_column(Text)
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("defects.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    revision: Mapped[int] = mapped_column(Integer, default=0)


class Observation(Base):
    """Append-only evidence of one defect on one build."""

    __tablename__ = "observations"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('reported', 'reproduced', 'verified')", name="ck_observation_outcome"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    defect_id: Mapped[int] = mapped_column(ForeignKey("defects.id"), index=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"), index=True)
    case_code: Mapped[str | None] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(20))
    notes: Mapped[str] = mapped_column(Text)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Evidence(Base):
    """Metadata for one stored file, attached to a defect or an attempt."""

    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(
            "(defect_id IS NULL) != (attempt_id IS NULL)", name="ck_evidence_one_owner"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    defect_id: Mapped[int | None] = mapped_column(ForeignKey("defects.id"), index=True)
    attempt_id: Mapped[int | None] = mapped_column(ForeignKey("attempts.id"), index=True)
    filename: Mapped[str] = mapped_column(String(120))
    media_type: Mapped[str] = mapped_column(String(40))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Event(Base):
    """Activity log. Every write appends one, so the highest ID versions the workspace.

    AUTOINCREMENT keeps IDs from being reused after a demo reset."""

    __tablename__ = "events"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    type: Mapped[str] = mapped_column(String(20))  # build, result, defect or signoff
    build_id: Mapped[int | None] = mapped_column(ForeignKey("builds.id"), index=True)
    defect_id: Mapped[int | None] = mapped_column(ForeignKey("defects.id"), index=True)
    case_code: Mapped[str | None] = mapped_column(String(20))
    result: Mapped[str | None] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    detail: Mapped[str | None] = mapped_column(Text)
