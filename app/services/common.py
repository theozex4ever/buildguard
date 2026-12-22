"""Errors, input cleaning and activity logging shared by every service."""

from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.clock import now
from app.models import Build, Defect, Event

MAX_TEXT = 5000
MAX_TITLE = 200
MAX_INTEGER = 2**63 - 1  # the largest SQLite can store


class ServiceError(Exception):
    status = 400

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ValidationError(ServiceError):
    status = 422

    def __init__(self, errors: dict[str, str]):
        super().__init__("invalid-fields", "Some fields need attention.")
        self.errors = errors


class NotFound(ServiceError):
    status = 404


class Conflict(ServiceError):
    status = 409


def clean(value) -> str:
    """Trimmed text with normalized line endings. None becomes empty.

    JSON can carry half a surrogate pair, which UTF-8 can't store; it becomes "?"."""
    if value is None:
        return ""
    text = str(value).encode("utf-8", "replace").decode("utf-8")
    return text.replace("\r\n", "\n").replace("\x00", "").strip()


def storable(*numbers: int) -> bool:
    """Whether SQLite can hold these IDs. Larger ones can't belong to any record."""
    return all(0 <= n <= MAX_INTEGER for n in numbers)


def flag(value) -> bool:
    return value is True or clean(value).lower() in ("on", "true", "1", "yes")


def too_long(value: str, limit: int = MAX_TEXT) -> str | None:
    return f"Use {limit:,} characters or fewer." if len(value) > limit else None


def required_text(errors: dict, name: str, value: str, missing: str, limit: int = MAX_TEXT) -> None:
    problem = too_long(value, limit) if value else missing
    if problem:
        errors[name] = problem


def parse_revision(value, name: str = "revision") -> int:
    try:
        if isinstance(value, (bool, float)):
            raise ValueError
        revision = int(clean(value))
    except ValueError:
        raise ValidationError({name: "The page revision is missing."}) from None
    if not storable(revision):
        raise ValidationError({name: "The page revision is invalid."})
    return revision


def advance_build(session: Session, build_id: int, expected: int) -> int:
    """Conditionally move the build to the next revision or raise a stale conflict."""
    moved = session.execute(
        update(Build)
        .where(Build.id == build_id, Build.revision == expected)
        .values(revision=Build.revision + 1)
        .execution_options(synchronize_session=False)
    ).rowcount
    if moved != 1:
        raise Conflict(
            "stale-revision",
            "This build changed since the page loaded. Refresh and review before saving.",
        )
    return expected + 1


def advance_defect(session: Session, defect: Defect, expected: int) -> None:
    moved = session.execute(
        update(Defect)
        .where(Defect.id == defect.id, Defect.revision == expected)
        .values(revision=Defect.revision + 1, updated_at=now())
        .execution_options(synchronize_session=False)
    ).rowcount
    if moved != 1:
        raise Conflict(
            "stale-revision",
            f"{defect.key} changed since the page loaded. Refresh and review before saving.",
        )
    session.refresh(defect)


def log(session: Session, type_: str, title: str, detail: str | None = None, **refs) -> None:
    """Append to the activity log. Every write must do this: the newest event ID
    versions the cached read model (see snapshot.py)."""
    session.add(Event(at=now(), type=type_, title=title[:300], detail=detail or None, **refs))
