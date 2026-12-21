"""HTML handlers. M1 uses plain forms with POST and redirect after success."""

from __future__ import annotations

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from sqlalchemy import text

from app import services
from app.db import StorageModeError, transaction
from app.services import CONFIGURATIONS, PLATFORMS, Conflict, NotFound, ServiceError

bp = Blueprint("main", __name__)


@bp.app_template_filter("utc")
def format_utc(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S UTC") if value else ""


@bp.app_template_filter("iso")
def format_iso(value) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else ""


@bp.app_context_processor
def mode_context():
    from flask import current_app

    return {"mode": current_app.config["MODE"]}


@bp.app_errorhandler(StorageModeError)
def storage_mode_error(exc):
    return (
        render_template("error.html", title="Storage unavailable", message=str(exc)),
        503,
    )


@bp.get("/health")
def health():
    with transaction() as session:
        session.execute(text("SELECT 1"))
    return jsonify(status="ok")


@bp.get("/")
def index():
    return render_template("builds.html", builds=services.list_builds())


def _registration_form(form, errors=None, message=None, status=200):
    return (
        render_template(
            "register.html",
            form=form,
            errors=errors or {},
            message=message,
            projects=services.project_names(),
            platforms=PLATFORMS,
            configurations=CONFIGURATIONS,
        ),
        status,
    )


@bp.get("/builds/new")
def new_build():
    return _registration_form(services.Registration(project="Swordster"))


@bp.post("/builds")
def create_build():
    form = services.Registration.from_mapping(request.form)
    try:
        build_id = services.register_build(request.form)
    except services.ValidationError as exc:
        return _registration_form(form, exc.errors, exc.message, exc.status)
    except Conflict as exc:
        return _registration_form(form, {"build_number": exc.message}, exc.message, exc.status)
    flash(f"Registered {form.project} build {form.build_number}.")
    return redirect(url_for("main.build_detail", build_id=build_id), code=303)


def _build_page(build_id, status=200, **context):
    try:
        build = services.get_build(build_id)
    except NotFound:
        abort(404)
    return render_template("build.html", build=build, **context), status


@bp.get("/builds/<int:build_id>")
def build_detail(build_id):
    return _build_page(build_id)


@bp.post("/builds/<int:build_id>/items/<case_code>/attempts")
def record_attempt(build_id, case_code):
    try:
        services.record_attempt(build_id, case_code, request.form)
    except NotFound:
        abort(404)
    except ServiceError as exc:
        # Keep the typed observation so nothing is lost on an error or stale page.
        return _build_page(
            build_id,
            exc.status,
            error=exc,
            draft={
                "case_code": case_code,
                "result": request.form.get("result", ""),
                "notes": request.form.get("notes", ""),
            },
        )
    flash(f"Recorded {request.form['result']} on {case_code}.")
    return redirect(url_for("main.build_detail", build_id=build_id, _anchor=case_code), code=303)


@bp.post("/builds/<int:build_id>/approvals")
def approve(build_id):
    try:
        outcome = services.approve(build_id, request.form)
    except NotFound:
        abort(404)
    except ServiceError as exc:
        return _build_page(build_id, exc.status, error=exc)
    flash("QA sign-off recorded." if outcome.created else "This revision was already signed off.")
    return redirect(url_for("main.build_detail", build_id=build_id), code=303)
