"""Alembic environment.

`flask --app app init-db` passes its own connection. The `alembic` command line
uses BUILDGUARD_DATABASE instead."""

import os

from alembic import context
from sqlalchemy import create_engine

from app.models import Base

config = context.config


def run(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


connectable = config.attributes.get("connection")
if connectable is not None:
    run(connectable)
else:
    path = os.environ.get("BUILDGUARD_DATABASE")
    if not path:
        raise RuntimeError("Set BUILDGUARD_DATABASE or run `flask --app app init-db`.")
    with create_engine(f"sqlite:///{path}").connect() as connection:
        run(connection)
        connection.commit()
