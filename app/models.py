"""Storage schema. Migrations under migrations/ are the source of truth for the database."""

from __future__ import annotations

from datetime import UTC, datetime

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


def utcnow() -> datetime:
    """Naive UTC timestamp; SQLite keeps no zone, so every stored time is UTC."""
    return datetime.now(UTC).replace(tzinfo=None)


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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    revision: Mapped[int] = mapped_column(Integer, default=0)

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
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Approval(Base):
    """QA sign-off of one build revision. Current only while unrevoked and matching."""

    __tablename__ = "approvals"
    __table_args__ = (UniqueConstraint("build_id", "revision", name="uq_approval_revision"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"))
    revision: Mapped[int] = mapped_column(Integer)
    approved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    acknowledged_warnings: Mapped[str] = mapped_column(Text, default="[]")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    revocation_reason: Mapped[str | None] = mapped_column(Text)
