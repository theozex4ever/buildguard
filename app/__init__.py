"""BuildGuard Flask application factory.

Storage modes keep synthetic and real records apart (ADR 0006):

* ``demo`` (default): synthetic records only, in ``instance/buildguard-demo.sqlite``.
* ``local``: trusted local verification, in ``instance/buildguard-local.sqlite``.

Set ``BUILDGUARD_MODE`` to choose, or ``BUILDGUARD_DATABASE`` for an explicit file.
``init-db`` stamps the mode into the database and the app refuses a database
stamped with the other mode, so demo seeding can never touch local records.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from flask import Flask

MODES = ("demo", "local")


def create_app(test_config: dict | None = None, instance_path: str | None = None) -> Flask:
    app = Flask(__name__, instance_path=instance_path, instance_relative_config=True)
    mode = os.environ.get("BUILDGUARD_MODE", "demo")
    app.config.from_mapping(
        MODE=mode,
        DATABASE=os.environ.get("BUILDGUARD_DATABASE"),
        EVIDENCE_DIR=None,
        # Room for one 5 MB evidence file plus its form fields.
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        # A loopback tool answers only to loopback names, which stops DNS rebinding.
        TRUSTED_HOSTS=os.environ.get("BUILDGUARD_HOSTS", "127.0.0.1,localhost,[::1]").split(","),
        SESSION_COOKIE_SAMESITE="Lax",
        SEND_FILE_MAX_AGE_DEFAULT=31536000,  # static URLs carry a content version
    )
    if test_config:
        app.config.update(test_config)
    if app.config["MODE"] not in MODES:
        raise RuntimeError(f"BUILDGUARD_MODE must be one of {', '.join(MODES)}.")
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = _secret_key(Path(app.instance_path) / "secret_key")
    if not app.config["DATABASE"]:
        app.config["DATABASE"] = str(
            Path(app.instance_path) / f"buildguard-{app.config['MODE']}.sqlite"
        )

    if not app.config["EVIDENCE_DIR"]:
        app.config["EVIDENCE_DIR"] = str(Path(app.config["DATABASE"]).with_suffix("")) + "-evidence"

    from app.db import make_engine, make_sessions

    engine = make_engine(app.config["DATABASE"])
    app.extensions["buildguard.engine"] = engine
    app.extensions["buildguard.sessions"] = make_sessions(engine)

    from app import api, cli, routes, web

    with app.app_context():
        existing = cli.stored_mode()
    if existing and existing != app.config["MODE"]:
        raise RuntimeError(
            f"{app.config['DATABASE']} holds {existing} records; "
            f"refusing to open it in {app.config['MODE']} mode."
        )
    cli.register(app)
    web.init_app(app)
    app.register_blueprint(routes.bp)
    app.register_blueprint(api.bp)
    return app


def _secret_key(path: Path) -> str:
    """Signs flash-message cookies. Generated once per installation, never committed."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "w") as handle:
            handle.write(secrets.token_hex(32))
    return path.read_text().strip()
