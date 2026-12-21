"""Engine and transaction handling.

Every unit of work runs in ``BEGIN IMMEDIATE`` so SQLite serializes writers and
conditional revision updates cannot interleave.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from flask import current_app
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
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


@contextmanager
def transaction() -> Iterator[Session]:
    """One atomic unit of work: commit on success, roll back everything on error."""
    factory: sessionmaker[Session] = current_app.extensions["buildguard.sessions"]
    with factory() as session, session.begin():
        yield session
