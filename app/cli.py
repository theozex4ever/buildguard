"""Command line: ``flask --app app init-db`` and ``flask --app app seed-demo``."""

from __future__ import annotations

from pathlib import Path

import click
from alembic import command
from alembic.config import Config
from flask import Flask, current_app
from sqlalchemy import inspect, select

from app.db import transaction
from app.models import Build, Meta, Project

ROOT = Path(__file__).resolve().parent.parent


class ModeMismatch(click.ClickException):
    pass


def stored_mode() -> str | None:
    engine = current_app.extensions["buildguard.engine"]
    if not inspect(engine).has_table("meta"):
        return None
    with transaction(check_mode=False) as session:
        return session.scalar(select(Meta.value).where(Meta.key == "mode"))


def init_db() -> str:
    """Migrate to the latest schema, stamp the mode and add configured projects.

    Safe to repeat. Returns the database path."""
    mode = current_app.config["MODE"]
    existing = stored_mode()
    if existing and existing != mode:
        raise ModeMismatch(
            f"{current_app.config['DATABASE']} holds {existing} records; "
            f"refusing to use it in {mode} mode."
        )
    engine = current_app.extensions["buildguard.engine"]
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    with engine.connect() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        connection.commit()

    from app.services import ensure_projects

    with transaction(check_mode=False) as session:
        if existing is None:
            session.add(Meta(key="mode", value=mode))
        ensure_projects(session)
    return current_app.config["DATABASE"]


DEMO_BUILD = {
    "project": "Swordster",
    "build_number": "1046",
    "branch": "develop",
    "commit_hash": "9f8e7d6",
    "platform": "Windows",
    "configuration": "Release",
    "release_notes": "Synthetic demo record",
}


def seed_demo() -> bool:
    """Add synthetic demo records once. Returns False when they already exist."""
    if current_app.config["MODE"] != "demo" or stored_mode() != "demo":
        raise ModeMismatch("seed-demo only writes to a demo database. Run init-db in demo mode.")
    from app import services

    with transaction() as session:
        exists = session.scalar(
            select(Build.id)
            .join(Project)
            .where(
                Project.name == DEMO_BUILD["project"],
                Build.number == int(DEMO_BUILD["build_number"]),
                Build.platform == DEMO_BUILD["platform"],
                Build.configuration == DEMO_BUILD["configuration"],
            )
        )
    if exists:
        return False
    build_id = services.register_build(DEMO_BUILD)
    services.record_attempt(
        build_id,
        "TC-005",
        {"revision": 0, "result": "Pass", "notes": "Simulated demo observation"},
    )
    return True


def register(app: Flask) -> None:
    @app.cli.command("init-db")
    def init_db_command():
        """Create or upgrade the database. Safe to repeat."""
        path = init_db()
        click.echo(f"Database ready ({current_app.config['MODE']} mode): {path}")

    @app.cli.command("seed-demo")
    def seed_demo_command():
        """Add synthetic Swordster records to the demo database."""
        if seed_demo():
            click.echo("Added synthetic Swordster build 1046 (Windows Release).")
        else:
            click.echo("Demo records already present; nothing changed.")
