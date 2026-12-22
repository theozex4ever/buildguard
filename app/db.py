"""Engine and transaction handling.

Writes run in ``BEGIN IMMEDIATE`` so SQLite serializes them and conditional
revision updates cannot interleave. Reads run in a deferred transaction. With
write-ahead logging they see one consistent snapshot and never wait for a writer.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from flask import current_app
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

_READ_ONLY = "buildguard_read_only"
_active: ContextVar[Session | None] = ContextVar("buildguard_session", default=None)


def make_engine(path: str) -> Engine:
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 15})

    @event.listens_for(engine, "connect")
    def _connect(dbapi_conn, _record):
        dbapi_conn.isolation_level = None  # let the begin hook control transactions
        dbapi_conn.execute("PRAGMA foreign_keys = ON")
        dbapi_conn.execute("PRAGMA journal_mode = WAL")

    @event.listens_for(engine, "begin")
    def _begin(conn):
        read_only = conn.get_execution_options().get(_READ_ONLY)
        conn.exec_driver_sql("BEGIN" if read_only else "BEGIN IMMEDIATE")

    return engine


def make_sessions(engine: Engine) -> dict[str, sessionmaker[Session]]:
    reader = engine.execution_options(**{_READ_ONLY: True})
    return {
        "write": sessionmaker(engine, expire_on_commit=False),
        "read": sessionmaker(reader, expire_on_commit=False, autoflush=False),
    }


class StorageModeError(RuntimeError):
    """The database is not initialized for this app's mode (demo or local)."""


def _check_mode(session: Session) -> None:
    expected = current_app.config["MODE"]
    try:
        stored = session.execute(text("SELECT value FROM meta WHERE key = 'mode'")).scalar()
    except OperationalError:
        stored = None
    if stored != expected:
        raise StorageModeError(
            f"{current_app.config['DATABASE']} is not initialized for {expected} mode"
            f" (found {stored or 'no mode'}). Run `flask --app app init-db` in {expected}"
            " mode or point BUILDGUARD_DATABASE at the right file."
        )


@contextmanager
def transaction(check_mode: bool = True) -> Iterator[Session]:
    """One atomic unit of work: commit on success, roll back everything on error.

    A nested call joins the outer unit of work. The database's stamped mode is
    checked inside the same transaction, so a running demo instance can never
    read or write a file that has since been initialized for local records."""
    outer = _active.get()
    if outer is not None:
        yield outer
        outer.flush()
        return
    factory = current_app.extensions["buildguard.sessions"]["write"]
    with factory() as session, session.begin():
        if check_mode:
            _check_mode(session)
        token = _active.set(session)
        try:
            yield session
        finally:
            _active.reset(token)


@contextmanager
def reading() -> Iterator[Session]:
    """A consistent read that does not block, and is not blocked by, writers."""
    outer = _active.get()
    if outer is not None:
        yield outer
        return
    factory = current_app.extensions["buildguard.sessions"]["read"]
    with factory() as session, session.begin():
        _check_mode(session)
        yield session


def in_write_transaction() -> bool:
    return _active.get() is not None
