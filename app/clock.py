"""One source of time. Demo seeding backdates records by overriding it."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime

_fixed: ContextVar[datetime | None] = ContextVar("buildguard_clock", default=None)


def now() -> datetime:
    """Naive UTC timestamp; SQLite keeps no zone, so every stored time is UTC."""
    return _fixed.get() or datetime.now(UTC).replace(tzinfo=None)


@contextmanager
def at(moment: datetime) -> Iterator[None]:
    token = _fixed.set(moment)
    try:
        yield
    finally:
        _fixed.reset(token)
