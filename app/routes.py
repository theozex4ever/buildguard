"""HTML pages. Forms POST and redirect; every page works without JavaScript.

With htmx the same templates render without the surrounding shell, and errors
re-render the page in place with the typed input kept."""

from __future__ import annotations

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from sqlalchemy import text
from werkzeug.exceptions import HTTPException, SecurityError

from app import demo, report, rules, services
from app.db import StorageModeError, reading
from app.services import CONFIGURATIONS, PLATFORMS, Conflict, NotFound, ServiceError
from app.services import evidence as evidence_service
from app.services.pages import EVENT_TYPES
from app.services.verification import MAX_BUILD_NUMBER

bp = Blueprint("main", __name__)
SECTIONS = {"register": "builds", "build": "builds", "report": "defects", "defect": "defects"}


# --------------------------------------------------------------- rendering


def wants_partial() -> bool:
    """htmx replaces only the main region, except when it restores a history entry."""
    headers = request.headers
    return "HX-Request" in headers and "HX-History-Restore-Request" not in headers


def page(template: str, status: int = 200, **context):
    name = template.removesuffix(".html")
    context.setdefault("section", SECTIONS.get(name, name))
    context.setdefault("snap", services.workspace())
    context.setdefault("error", None)
    response = make_response(
        render_template(
            template, partial=wants_partial(), mode=current_app.config["MODE"], **context
        ),
        status,
    )
    if status >= 400:
        response.headers["HX-Push-Url"] = "false"  # the address of a failed POST can't be reloaded
    return response


def error_page(status: int, title: str, message: str):
    response = make_response(
        render_template(
            "error.html",
            title=title,
            message=message,
            partial=wants_partial(),
            section="",
            snap=None,
            mode=current_app.config["MODE"],
        ),
        status,
    )
    response.headers["HX-Push-Url"] = "false"
    return response


@bp.app_errorhandler(StorageModeError)
def storage_mode_error(exc):
    return error_page(503, "Storage unavailable", str(exc))


@bp.app_errorhandler(NotFound)
def not_found(exc):
    return error_page(404, "Not found", exc.message)


@bp.app_errorhandler(SecurityError)
def untrusted_host(_exc):
    """No page here: without a trusted host there are no addresses to build one from."""
    message = "BuildGuard only answers on the host names in BUILDGUARD_HOSTS."
    return message, 400, {"Content-Type": "text/plain; charset=utf-8"}


@bp.app_errorhandler(HTTPException)
def http_error(exc):
    titles = {404: "Page not found", 413: "File too large"}
    messages = {
        404: "The address doesn’t match a page. It may have been removed by a demo reset.",
        413: "Use a file of 5 MB or less. Nothing was saved.",
    }
    return error_page(
        exc.code, titles.get(exc.code, exc.name), messages.get(exc.code, exc.description)
    )


@bp.app_errorhandler(500)
def server_error(_exc):
    return error_page(
        500,
        "Something went wrong",
        "The change was not saved. Go back and try again; text you typed is kept in this browser.",
    )


def back_to(endpoint: str, **values):
    return redirect(url_for(endpoint, **values), code=303)


def positive_int(value: str | None) -> int | None:
    return int(value) if value and value.isascii() and value.isdigit() and len(value) < 16 else None


def changes_since(events, exc):
    """What changed behind a stale page, from the version its forms were rendered with."""
    seen = positive_int(request.form.get("seen"))
    if getattr(exc, "code", "") != "stale-revision" or seen is None:
        return []
    return [e for e in events if e.id > seen]


# ---------------------------------------------------------------- overview


@bp.get("/health")
def health():
    with reading() as session:
        session.execute(text("SELECT 1"))
    return jsonify(status="ok")


@bp.get("/state")
def state():
    """Newest activity ID, polled by open pages to notice changes made elsewhere."""
    return jsonify(version=services.version())


@bp.get("/")
def index():
    data = services.overview()
    return page("overview.html", data=data, snap=data.snap)


@bp.get("/settings")
def settings():
    return page("settings.html")


@bp.get("/palette.json")
def palette():
    """Everything the command palette can jump to."""
    snap = services.workspace()
    return jsonify(
        version=snap.version,
        builds=[
            {
                "id": b.id,
                "title": f"Build {b.number}",
                "detail": f"{b.target} · {b.branch}",
                "state": snap.decision(b).readiness,
                "url": url_for("main.build_detail", build_id=b.id),
            }
            for b in snap.newest_builds
        ],
        defects=[
            {
                "title": f"{d.key} {d.title}",
                "detail": f"{d.severity} · {d.status}",
                "url": url_for("main.defect_detail", key=d.key),
            }
            for d in snap.recent_defects
        ],
    )


# ------------------------------------------------------------------ builds


@bp.get("/builds")
def builds():
    filters = {name: request.args.get(name, "") for name in ("q", "platform", "readiness")}
    return page(
        "builds.html",
        rows=services.list_builds(**filters),
        filters=filters,
        platforms=PLATFORMS,
        readiness_options=rules.READINESS[:-1],
    )


def _register_page(form, exc=None, status=200):
    snap = services.workspace()
    return page(
        "register.html",
        status,
        snap=snap,
        form=form,
        error=exc,
        projects=services.project_names(),
        platforms=PLATFORMS,
        configurations=CONFIGURATIONS,
        branches=sorted({b.branch for b in snap.builds.values()}),
        existing=_existing_build(snap, form)
        if getattr(exc, "code", "") == "duplicate-build"
        else None,
        carried=_carried(form),
    )


def _existing_build(snap, form):
    number = positive_int(form.build_number)
    line = (form.project, form.platform, form.configuration)
    return next((b for b in snap.builds.values() if b.number == number and b.line == line), None)


def _carried(form):
    number = positive_int(form.build_number)
    if not number or number > MAX_BUILD_NUMBER:
        number = None
    return services.carried_blockers(form.project, form.platform, form.configuration, number)


@bp.get("/builds/new")
def new_build():
    form = services.Registration.from_mapping(
        {"project": "Swordster", "platform": "Linux", "configuration": "Debug", **request.args}
    )
    if request.args.get("only") == "carried":
        return render_template("_carried.html", form=form, carried=_carried(form))
    return _register_page(form)


@bp.post("/builds")
def create_build():
    form = services.Registration.from_mapping(request.form)
    try:
        build_id = services.register_build(request.form)
    except ServiceError as exc:
        return _register_page(form, exc, exc.status)
    carried = [s.defect.key for s in _carried(form)]
    flash(
        f"Build {form.build_number} registered with a fresh checklist."
        + (f" {', '.join(carried)} carried over as a blocker." if carried else "")
    )
    return back_to("main.build_detail", build_id=build_id)


def _build_page(build_id, status=200, **context):
    everything = request.args.get("events") == "all"
    build = services.get_build(build_id, event_limit=1000 if everything else 8)
    error = context.get("error")
    context.setdefault("failed_form", None)
    context.setdefault("draft", {})
    return page(
        "build.html",
        status,
        page=build,
        snap=build.snap,
        open_code=context.pop("open_code", None) or request.args.get("check"),
        picked=request.args.get("result", ""),
        changes=changes_since(build.events, error),
        **context,
    )


@bp.get("/builds/<int:build_id>")
def build_detail(build_id):
    return _build_page(build_id)


def _build_failure(build_id, exc, form_key, code=None):
    """Show the error beside the form it came from, keeping what was typed."""
    if isinstance(exc, NotFound):
        raise exc
    return _build_page(
        build_id,
        exc.status,
        error=exc,
        failed_form=form_key,
        draft=request.form,
        open_code=code,
    )


@bp.post("/builds/<int:build_id>/items/<case_code>/attempts")
def record_attempt(build_id, case_code):
    try:
        outcome = services.record_attempt(build_id, case_code, request.form)
    except ServiceError as exc:
        return _build_failure(build_id, exc, f"record-{build_id}-{case_code}", case_code)
    flash(case_code, "saved")
    keep_open = outcome.result == "Fail" and not wants_partial()
    return back_to(
        "main.build_detail",
        build_id=build_id,
        check=case_code if keep_open else None,
        _anchor=None if wants_partial() else f"check-{case_code}",
    )


@bp.post("/builds/<int:build_id>/items/<case_code>/attempts/<int:sequence>/corrections")
def correct_attempt(build_id, case_code, sequence):
    try:
        services.correct_attempt(build_id, case_code, sequence, request.form)
    except ServiceError as exc:
        return _build_failure(
            build_id, exc, f"correct-{build_id}-{case_code}-{sequence}", case_code
        )
    flash(f"{case_code} attempt {sequence} corrected. The original entry is kept.")
    return back_to("main.build_detail", build_id=build_id)


@bp.post("/builds/<int:build_id>/items/<case_code>/defects")
def link_defect(build_id, case_code):
    key = request.form.get("defect", "")
    try:
        if not key:
            raise services.ValidationError({"defect": "Choose the defect you saw again."})
        services.link_defect(
            key,
            {"build_id": build_id, "case_code": case_code, "notes": request.form.get("notes")},
        )
    except ServiceError as exc:
        return _build_failure(build_id, exc, f"link-{build_id}-{case_code}", case_code)
    flash(f"{key} linked to {case_code}.")
    return back_to("main.build_detail", build_id=build_id)


@bp.post("/builds/<int:build_id>/approvals")
def approve(build_id):
    try:
        outcome = services.approve(build_id, request.form)
    except ServiceError as exc:
        return _build_failure(build_id, exc, f"signoff-{build_id}")
    flash("QA sign-off recorded." if outcome.created else "This revision was already signed off.")
    return back_to("main.build_detail", build_id=build_id)


@bp.post("/builds/<int:build_id>/revocations")
def revoke(build_id):
    try:
        services.revoke(build_id, request.form)
    except ServiceError as exc:
        return _build_failure(build_id, exc, f"revoke-{build_id}")
    flash("QA sign-off revoked. The original record is kept.")
    return back_to("main.build_detail", build_id=build_id)


@bp.get("/builds/<int:build_id>/report")
def build_report(build_id):
    build = services.get_build(build_id, event_limit=0)
    return page(
        "report.html",
        page=build,
        snap=build.snap,
        markdown=report.markdown(build),
        section="builds",
    )


@bp.get("/builds/<int:build_id>/report.md")
def build_report_markdown(build_id):
    build = services.get_build(build_id, event_limit=0)
    name = f"buildguard-{build.number}-{build.platform}-{build.configuration}.md".lower()
    return (
        report.markdown(build),
        200,
        {
            "Content-Type": "text/markdown; charset=utf-8",
            "Content-Disposition": f'attachment; filename="{name}"',
        },
    )


# ----------------------------------------------------------------- defects


@bp.get("/defects")
def defects():
    names = ("q", "status", "severity", "priority", "build")
    filters = {name: request.args.get(name, "") for name in names}
    snap = services.workspace()
    origins = {d.origin_build_id for d in snap.defects.values()}
    return page(
        "defects.html",
        snap=snap,
        rows=services.list_defects(**filters),
        filters=filters,
        origins=[b for b in snap.newest_builds if b.id in origins],
    )


def _report_page(values, exc=None, status=200):
    snap = services.workspace()
    source = snap.builds.get(positive_int(values.get("build_id")))
    item = source.item(values.get("case_code")) if source else None
    return page(
        "defect_form.html",
        status,
        section="defects",
        snap=snap,
        source=source,
        item=item,
        values=values,
        error=exc,
    )


@bp.get("/defects/new")
def new_defect():
    values = {"build_id": request.args.get("build", ""), "case_code": request.args.get("check", "")}
    source = services.workspace().builds.get(positive_int(values["build_id"]))
    item = source.item(values["case_code"]) if source else None
    if item:
        note = item.current.notes if item.current else ""
        values |= {
            "title": note.split(". ")[0].split("\n")[0].rstrip(".")[:90],
            "steps": item.steps,
            "expected": item.expected,
            "actual": note,
        }
    return _report_page(values)


@bp.post("/defects")
def create_defect():
    try:
        key = services.file_defect(request.form)
    except NotFound:
        raise
    except ServiceError as exc:
        return _report_page(request.form, exc, exc.status)
    upload = request.files.get("file")
    message = f"{key} reported."
    if upload and upload.filename:
        try:
            evidence_service.attach(upload.filename, upload.read(), defect_key=key)
        except ServiceError as exc:
            reason = " ".join(getattr(exc, "errors", {}).values()) or exc.message
            message += f" The file wasn’t attached: {reason}"
    flash(message)
    return back_to("main.defect_detail", key=key)


def _defect_page(key, status=200, **context):
    defect = services.get_defect(key)
    context.setdefault("failed_form", None)
    context.setdefault("draft", {})
    return page(
        "defect.html",
        status,
        section="defects",
        page=defect,
        snap=defect.snap,
        verify=defect.snap.builds.get(positive_int(request.args.get("verify"))),
        changes=changes_since(defect.events, context.get("error")),
        **context,
    )


@bp.get("/defects/<key>")
def defect_detail(key):
    return _defect_page(key)


@bp.get("/defects/<key>/edit")
def edit_defect_form(key):
    defect = services.get_defect(key)
    return page("defect_edit.html", section="defects", page=defect, snap=defect.snap, values=defect)


@bp.post("/defects/<key>")
def edit_defect(key):
    try:
        services.edit_defect(key, request.form)
    except NotFound:
        raise
    except ServiceError as exc:
        defect = services.get_defect(key)
        return page(
            "defect_edit.html",
            exc.status,
            section="defects",
            page=defect,
            snap=defect.snap,
            values=request.form,
            error=exc,
        )
    flash(f"{key} updated.")
    return back_to("main.defect_detail", key=key)


def _defect_action(key, form, action, message):
    try:
        action()
    except NotFound:
        raise
    except ServiceError as exc:
        return _defect_page(
            key, exc.status, error=exc, failed_form=f"{form}-{key}", draft=request.form
        )
    flash(message)
    return back_to("main.defect_detail", key=key)


@bp.post("/defects/<key>/status")
def defect_status(key):
    status = request.form.get("status", "")
    note = " A claimed fix doesn’t unblock any build." if status == "Ready for Verification" else ""
    return _defect_action(
        key,
        "status",
        lambda: services.set_status(key, request.form),
        f"{key} moved to {status}.{note}",
    )


@bp.post("/defects/<key>/observations")
def observe_defect(key):
    build = services.workspace().builds.get(positive_int(request.form.get("build_id")))
    number = build.number if build else ""
    verified = request.form.get("outcome") == rules.FIX_VERIFIED
    message = (
        f"{key} verified on Build {number}."
        if verified
        else f"{key} reopened. It still reproduces on Build {number}."
    )
    return _defect_action(
        key, "observe", lambda: services.observe_defect(key, request.form), message
    )


@bp.post("/defects/<key>/disposition")
def disposition_defect(key):
    kind = request.form.get("disposition", "")
    return _defect_action(
        key,
        "disposition",
        lambda: services.disposition_defect(key, request.form),
        f"{key} closed as {kind}.",
    )


@bp.post("/defects/<key>/reopen")
def reopen_defect(key):
    return _defect_action(
        key, "reopen", lambda: services.reopen_defect(key, request.form), f"{key} reopened."
    )


# ---------------------------------------------------------------- evidence


def _uploaded():
    upload = request.files.get("file")
    if not upload or not upload.filename:
        raise services.ValidationError({"file": "Choose a file."})
    return upload.filename, upload.read()


@bp.post("/defects/<key>/evidence")
def add_defect_evidence(key):
    return _defect_action(
        key,
        "evidence",
        lambda: evidence_service.attach(*_uploaded(), defect_key=key),
        "Evidence attached.",
    )


@bp.post("/builds/<int:build_id>/items/<case_code>/attempts/<int:sequence>/evidence")
def add_attempt_evidence(build_id, case_code, sequence):
    try:
        evidence_service.attach(*_uploaded(), attempt=(build_id, case_code, sequence))
    except ServiceError as exc:
        return _build_failure(
            build_id, exc, f"evidence-{build_id}-{case_code}-{sequence}", case_code
        )
    flash(f"Evidence attached to {case_code} attempt {sequence}.")
    return back_to("main.build_detail", build_id=build_id)


@bp.get("/evidence/<int:evidence_id>")
def evidence(evidence_id):
    found, path = evidence_service.open_file(evidence_id)
    response = send_file(
        path,
        mimetype=found.media_type,
        as_attachment="download" in request.args,
        download_name=found.filename,
    )
    response.headers["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response


# ------------------------------------------------------- compare, activity


@bp.get("/compare")
def compare():
    snap = services.workspace()
    comparable = [b for b in snap.newest_builds if snap.earlier(b)]
    target = snap.builds.get(positive_int(request.args.get("target"))) or next(
        iter(comparable), None
    )
    bases = snap.earlier(target) if target else []
    wanted = positive_int(request.args.get("base"))
    base = next((b for b in bases if b.id == wanted), bases[0] if bases else None)
    return page(
        "compare.html",
        snap=snap,
        target=target,
        base=base,
        bases=bases,
        show_all=request.args.get("show") == "all",
        comparison=services.compare(base.id, target.id) if base else None,
    )


@bp.get("/activity")
def activity():
    kind = request.args.get("type", "")
    build = services.workspace().builds.get(positive_int(request.args.get("build")))
    limit = min(positive_int(request.args.get("limit")) or 40, 2000)
    data = services.activity(
        build.id if build else None, kind if kind in EVENT_TYPES else "", limit=limit
    )
    return page("activity.html", data=data, build=build, kind=kind, limit=limit)


# -------------------------------------------------------------------- demo


@bp.get("/demo")
def demo_guide():
    if current_app.config["MODE"] != "demo":
        abort(404)
    return page("demo.html", scenarios=demo.SCENARIOS, guide=demo.guide(services.workspace()))


@bp.post("/demo/scenario")
def load_scenario():
    name = request.form.get("scenario", "")
    try:
        demo.load_scenario(name)
    except Conflict:
        abort(404)
    except services.ValidationError:
        flash("Choose one of the listed scenarios.")
        return back_to("main.demo_guide")
    flash(f"{demo.SCENARIOS[name][0]} loaded.")
    return back_to("main.index")


@bp.post("/demo/elsewhere")
def demo_elsewhere():
    """Stand in for a second tester, so conflict handling can be tried alone."""
    if current_app.config["MODE"] != "demo":
        abort(404)
    build = services.workspace().builds.get(positive_int(request.form.get("build_id")))
    if build is None or not build.item("TC-009"):
        abort(404)
    services.record_attempt(
        build.id,
        "TC-009",
        {
            "revision": build.revision,
            "result": "Pass",
            "notes": "Recorded by a simulated second tester.",
        },
    )
    return "", 204
