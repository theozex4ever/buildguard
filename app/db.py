"""Engine and transaction handling.

Every unit of work runs in ``BEGIN IMMEDIATE`` so SQLite serializes writers and
conditional revision updates cannot interleave.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from flask import current_app
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker


def make_engine(path: str) -> Engine:
    engine = create_engine(f"sqlite:///{path}", connect_args={"timeout": 15})

    @event.listens_for(engine, "connect")
    def _connect(dbapi_conn, _record):
        dbapi_conn.isolation_level = None  # let the begin hook control transactions
        dbapi_conn.execute("PRAGMA foreign_keys = ON")

    @event.listens_for(engine, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


class StorageModeError(RuntimeError):
    """The database is not initialized for this app's mode (demo or local)."""


@contextmanager
def transaction(check_mode: bool = True) -> Iterator[Session]:
    """One atomic unit of work: commit on success, roll back everything on error.

    The database's stamped mode is checked inside the same transaction, so a
    running demo instance can never read or write a file that has since been
    initialized for local records, nor an uninitialized one."""
    factory: sessionmaker[Session] = current_app.extensions["buildguard.sessions"]
    with factory() as session, session.begin():
        if check_mode:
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
        yield session
