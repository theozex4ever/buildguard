"""Command line: ``flask --app app init-db`` and ``flask --app app seed-demo``."""

from __future__ import annotations

from pathlib import Path

import click
from alembic import command
from alembic.config import Config
from flask import Flask, current_app
from sqlalchemy import inspect, select

from app.db import transaction
from app.models import Meta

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


def seed_demo(scenario: str = "studio") -> bool:
    """Add synthetic records to an empty demo database.

    Returns False and changes nothing when any build is already registered."""
    if current_app.config["MODE"] != "demo" or stored_mode() != "demo":
        raise ModeMismatch("seed-demo only writes to a demo database. Run init-db in demo mode.")
    from app import demo

    with transaction():
        if not demo.is_empty():
            return False
        demo.add_scenario(scenario)
    return True


def register(app: Flask) -> None:
    from app.demo import SCENARIOS

    @app.cli.command("init-db")
    def init_db_command():
        """Create or upgrade the database. Safe to repeat."""
        path = init_db()
        click.echo(f"Database ready ({current_app.config['MODE']} mode): {path}")

    @app.cli.command("seed-demo")
    @click.option(
        "--scenario", type=click.Choice(list(SCENARIOS)), default="studio", show_default=True
    )
    @click.option("--reset", is_flag=True, help="Replace every record in the demo database.")
    def seed_demo_command(scenario, reset):
        """Add a synthetic Swordster scenario to the demo database."""
        from app import demo

        if reset:
            if stored_mode() != "demo":
                raise ModeMismatch("seed-demo only writes to a demo database.")
            demo.load_scenario(scenario)
            click.echo(f"Demo records replaced with: {SCENARIOS[scenario][0]}.")
        elif seed_demo(scenario):
            click.echo(f"Added synthetic records: {SCENARIOS[scenario][0]}.")
        else:
            click.echo("Records already present; nothing changed. Use --reset to replace them.")
