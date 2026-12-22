"""JSON API over the same services as the pages. ``openapi.py`` documents every route."""

from __future__ import annotations

import json
from dataclasses import asdict

from flask import Blueprint, current_app, render_template, request, url_for
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from werkzeug.routing import RequestRedirect

from app import openapi, services
from app.db import StorageModeError, transaction
from app.services import ServiceError, ValidationError, evidence
from app.services.common import MAX_INTEGER
from app.web import format_iso

bp = Blueprint("api", __name__, url_prefix="/api")

ID = f"int(max={MAX_INTEGER})"
BUILD = f"/builds/<{ID}:build_id>"
ATTEMPTS = f"{BUILD}/items/<case_code>/attempts"
ATTEMPT = f"{ATTEMPTS}/<{ID}:sequence>"
DEFECT = "/defects/<key>"


# ----------------------------------------------------------------- responses


def reply(payload: dict, status: int = 200, location: str | None = None):
    # json.dumps rather than jsonify, which would sort the documented field order away.
    response = current_app.response_class(
        json.dumps(payload, ensure_ascii=False), status, mimetype="application/json"
    )
    if location:
        response.headers["Location"] = location
    return response


def failure(status: int, code: str, message: str, **extra):
    return reply({"error": {"code": code, "message": message, **extra}}, status)


@bp.errorhandler(ServiceError)
def service_error(exc):
    extra = {}
    if isinstance(exc, ValidationError):
        extra["fields"] = exc.errors
    if exc.code == "stale-revision":
        extra["revision"] = _current_revision(**request.view_args)
    return failure(exc.status, exc.code, exc.message, **extra)


def _current_revision(build_id=None, key=None, **_other) -> int:
    return services.get_defect(key).revision if key else services.build_revision(build_id)


@bp.errorhandler(StorageModeError)
def storage_error(exc):
    return failure(503, "storage-unavailable", str(exc))


HTTP_ERRORS = {
    400: ("bad-request", "The request could not be read."),
    404: ("not-found", "There is no API endpoint at this address."),
    405: ("method-not-allowed", "This endpoint does not support that method."),
    413: (
        "too-large",
        f"The request is too large. A file can be up to {evidence.MAX_BYTES // 1024 // 1024} MB.",
    ),
    415: ("unsupported-media-type", "Send the body as application/json."),
    500: ("internal-error", "Something went wrong. The server log has the details."),
}


@bp.errorhandler(HTTPException)
def http_error(exc):
    code, message = HTTP_ERRORS.get(exc.code, ("http-error", exc.name))
    response = failure(exc.code, code, message)
    if allowed := getattr(exc, "valid_methods", None):
        response.headers["Allow"] = ", ".join(sorted(allowed))
    return response


# A page handler for one status outranks this blueprint's handler for all of them.
for status in HTTP_ERRORS:
    bp.register_error_handler(status, http_error)


@bp.before_app_request
def unmatched_route():
    """Unmatched addresses belong to no blueprint, so blueprint handlers never see them."""
    exc = request.routing_exception
    if exc is None or isinstance(exc, RequestRedirect):
        return None
    if request.path != "/api" and not request.path.startswith("/api/"):
        return None
    return http_error(exc)


# ------------------------------------------------------------------ requests


def _type_problem(schema: dict, value) -> str | None:
    """Exact JSON types. Services accept form text, so nothing else may reach them."""
    types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    if value is None:
        return None if "null" in types else "This can’t be null."
    if "boolean" in types:
        return None if isinstance(value, bool) else "Send true or false."
    if "integer" in types:
        if not isinstance(value, int) or isinstance(value, bool):
            return "Send a whole number."
        return None if abs(value) <= MAX_INTEGER else "This number is too large."
    if not isinstance(value, str):
        return "Send text."
    try:
        value.encode()
    except UnicodeEncodeError:  # half of a surrogate pair, which SQLite can't store
        return "This text has an invalid character."
    return None


def read_body(schema_name: str) -> dict:
    """The JSON object, with every field of its documented type."""
    if not request.is_json:
        raise WrongMediaType("application/json")
    try:
        body = json.loads(request.get_data())
    except (ValueError, RecursionError):
        raise MalformedBody("malformed-json", "The body is not valid JSON.") from None
    if not isinstance(body, dict):
        raise MalformedBody("not-an-object", "Send a JSON object.")
    properties = openapi.SCHEMAS[schema_name]["properties"]
    errors = {}
    for name, value in body.items():
        if name not in properties:
            errors[_printable(name)] = "This field is not recognized."
        elif problem := _type_problem(properties[name], value):
            errors[name] = problem
    if "revision" in properties and "revision" not in body:
        errors["revision"] = "Send the revision you last read."
    if errors:
        raise ValidationError(errors)
    return body


def _printable(name: str) -> str:
    return name.encode(errors="replace").decode()


class MalformedBody(ServiceError):
    status = 400


class WrongMediaType(ServiceError):
    status = 415

    def __init__(self, expected: str):
        super().__init__("unsupported-media-type", f"Send the body as {expected}.")


def read_query(parameters: list[dict]) -> dict:
    """Documented query parameters only. Blank ones count as absent."""
    values, errors = {}, {}
    for parameter in parameters:
        name, schema = parameter["name"], parameter["schema"]
        raw = request.args.get(name, "").strip()
        if not raw:
            if parameter["required"]:
                errors[name] = "This parameter is required."
            elif "default" in schema:
                values[name] = schema["default"]
        elif schema["type"] == "integer":
            # The length limit keeps int() away from numbers it refuses to parse.
            number = int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 20 else -1
            if schema["minimum"] <= number <= schema["maximum"]:
                values[name] = number
            else:
                errors[name] = f"Use a whole number of {schema['minimum']} or more."
        elif raw not in schema.get("enum", (raw,)):
            errors[name] = "Use one of: " + ", ".join(schema["enum"]) + "."
        else:
            values[name] = raw
    if errors:
        raise ValidationError(errors)
    return values


def read_file() -> tuple[str, bytes]:
    if request.mimetype != "multipart/form-data":
        raise WrongMediaType("multipart/form-data")
    files = request.files.getlist("file")
    if len(files) != 1 or len(request.files) != 1:
        raise ValidationError({"file": "Send one file in the field named file."})
    content = files[0].stream.read(evidence.MAX_BYTES + 1)
    if len(content) > evidence.MAX_BYTES:
        raise RequestEntityTooLarge()
    return files[0].filename or "", content


# ----------------------------------------------------------- representations


def pick(source, *names: str) -> dict:
    return {name: getattr(source, name) for name in names}


def iso(value) -> str | None:
    return format_iso(value) or None


def build_summary(build, decision) -> dict:
    return {
        "id": build.id,
        "project": build.project,
        "build_number": build.number,
        **pick(build, "branch", "commit_hash", "platform", "configuration", "release_notes"),
        "created_at": iso(build.created_at),
        "revision": build.revision,
        "readiness": decision.readiness,
        "counts": asdict(decision.counts),
        "signed_off": build.signed_off,
    }


def reasons_json(decision) -> list[dict]:
    return [asdict(reason) for reason in decision.reasons]


def build_state(page) -> dict:
    return {
        "build_id": page.id,
        "revision": page.revision,
        "readiness": page.decision.readiness,
        "reasons": reasons_json(page.decision),
        "counts": asdict(page.decision.counts),
    }


def evidence_json(view) -> dict:
    return {
        **pick(view, "id", "filename", "media_type", "size", "sha256", "simulated"),
        "created_at": iso(view.created_at),
        "url": f"/evidence/{view.id}",
    }


def attempt_json(attempt) -> dict:
    return {
        **pick(attempt, "sequence", "result", "notes", "recorded_result", "recorded_notes"),
        "recorded_at": iso(attempt.recorded_at),
        "corrections": [
            {**pick(c, "result", "notes", "reason"), "recorded_at": iso(c.recorded_at)}
            for c in attempt.corrections
        ],
        "evidence": [evidence_json(e) for e in attempt.evidence],
    }


def attempt_state(build_id: int, case_code: str, sequence: int) -> dict:
    page = services.get_build(build_id)
    attempt = next(a for a in page.item(case_code).attempts if a.sequence == sequence)
    return {**build_state(page), "case_code": case_code, "attempt": attempt_json(attempt)}


def item_json(item) -> dict:
    return {
        "case_code": item.code,
        **pick(item, "title", "priority", "required", "steps", "expected", "result"),
        "attempts": [attempt_json(a) for a in item.attempts],
    }


def approval_json(approval) -> dict:
    return {
        **pick(approval, "id", "revision"),
        "approved_at": iso(approval.approved_at),
        **pick(approval, "acknowledged_warnings", "current"),
        "revoked_at": iso(approval.revoked_at),
        "revocation_reason": approval.revocation_reason,
    }


def standing_json(standing) -> dict | None:
    if standing is None:
        return None
    return {
        **pick(standing, "unresolved", "carried", "dispositioned", "outcome"),
        "from_build_number": standing.from_number,
    }


def artifact_json(build) -> dict | None:
    if not build.artifact_path:
        return None
    return {
        "path": build.artifact_path,
        "fingerprint": build.artifact_fingerprint,
        "files": build.artifact_files,
        "bytes": build.artifact_bytes,
    }


def build_detail(build_id: int) -> dict:
    page = services.get_build(build_id)
    current = page.current_approval
    return {
        **build_summary(page.build, page.decision),
        "reasons": reasons_json(page.decision),
        "items": [item_json(i) for i in page.items],
        "defects": [
            {
                **pick(s.defect, "key", "title", "severity", "priority", "status"),
                "standing": standing_json(s.standing),
            }
            for s in page.standings
        ],
        "current_approval": approval_json(current) if current else None,
        "approvals": [approval_json(a) for a in page.approvals],
        "artifact": artifact_json(page.build),
    }


def defect_summary(defect) -> dict:
    return {
        **pick(defect, "key", "project", "title", "severity", "priority", "status"),
        **pick(defect, "disposition", "origin_build_id", "case_code"),
        "created_at": iso(defect.created_at),
        "updated_at": iso(defect.updated_at),
        "revision": defect.revision,
    }


def defect_detail(key: str) -> dict:
    page = services.get_defect(key)
    return {
        **defect_summary(page.defect),
        **pick(page.defect, "steps", "expected", "actual"),
        "origin_build_number": page.origin.number,
        "origin_attempt": page.origin_attempt,
        **pick(page.defect, "claimed_build_id", "disposition_reason"),
        "duplicate_of": page.duplicate_of.key if page.duplicate_of else None,
        "duplicates": [d.key for d in page.duplicates],
        "allowed_statuses": list(page.moves),
        "observations": [
            {
                "build_id": o.build_id,
                "build_number": page.snap.builds[o.build_id].number,
                **pick(o, "case_code", "outcome", "notes"),
                "recorded_at": iso(o.recorded_at),
            }
            for o in page.defect.observations
        ],
        "builds": [
            {
                "build_id": build.id,
                "build_number": build.number,
                "standing": standing_json(effect.standing),
            }
            for build, effect in page.effects
        ],
        "evidence": [evidence_json(e) for e in page.evidence],
    }


def event_json(event) -> dict:
    return {
        "id": event.id,
        "at": iso(event.at),
        **pick(event, "type", "title", "detail", "case_code", "result"),
        "build_id": event.build.id if event.build else None,
        "build_number": event.build.number if event.build else None,
        "defect_key": event.defect.key if event.defect else None,
    }


# -------------------------------------------------------------------- builds
#
# Writes that also read back the result do both in one transaction, so the state in
# the response is the one this request produced. Registration and sign-off do not:
# they may hash an export, which must not hold the write lock.


@bp.get("/builds")
def list_builds():
    rows = services.list_builds(**read_query(openapi.BUILD_FILTERS))
    return reply({"builds": [build_summary(r.build, r.decision) for r in rows]})


@bp.post("/builds")
def register_build():
    build_id = services.register_build(read_body("Registration"))
    return reply(build_detail(build_id), 201, url_for("api.get_build", build_id=build_id))


@bp.get(BUILD)
def get_build(build_id):
    return reply(build_detail(build_id))


@bp.get(f"{BUILD}/artifact")
def check_artifact(build_id):
    check = services.check_artifact(build_id)
    return reply(
        {
            **pick(check, "status", "message"),
            "expected_fingerprint": check.expected,
            "actual_fingerprint": check.actual,
        }
    )


@bp.post(ATTEMPTS)
def record_attempt(build_id, case_code):
    body = read_body("AttemptRequest")
    with transaction():
        outcome = services.record_attempt(build_id, case_code, body)
        return reply(attempt_state(build_id, case_code, outcome.sequence), 201)


@bp.post(f"{ATTEMPT}/corrections")
def correct_attempt(build_id, case_code, sequence):
    body = read_body("CorrectionRequest")
    with transaction():
        services.correct_attempt(build_id, case_code, sequence, body)
        return reply(attempt_state(build_id, case_code, sequence), 201)


@bp.post(f"{BUILD}/approvals")
def approve(build_id):
    outcome = services.approve(build_id, read_body("ApprovalRequest"))
    approvals = services.get_build(build_id).approvals
    approval = next(a for a in approvals if a.id == outcome.approval_id)
    return reply(approval_json(approval), 201 if outcome.created else 200)


@bp.post(f"{BUILD}/revocations")
def revoke(build_id):
    body = read_body("RevocationRequest")
    with transaction():
        services.revoke(build_id, body)
        page = services.get_build(build_id)
        revoked = next(a for a in page.approvals if a.revision == body["revision"])
        return reply({**build_state(page), "approval": approval_json(revoked)}, 201)


# ------------------------------------------------------------------- defects


@bp.get("/defects")
def list_defects():
    filters = read_query(openapi.DEFECT_FILTERS)
    if "build" in filters:
        filters["build"] = str(filters["build"])
    return reply({"defects": [defect_summary(d) for d in services.list_defects(**filters)]})


@bp.post("/defects")
def file_defect():
    body = read_body("DefectReport")
    with transaction():
        key = services.file_defect(body)
        return reply(defect_detail(key), 201, url_for("api.get_defect", key=key))


@bp.get(DEFECT)
def get_defect(key):
    return reply(defect_detail(key))


@bp.patch(DEFECT)
def edit_defect(key):
    body = read_body("DefectEdit")
    with transaction():
        current = pick(services.get_defect(key).defect, *openapi.REPORT_PROPERTIES)
        services.edit_defect(key, {**current, **body})
        return reply(defect_detail(key))


def _defect_write(service, key: str, schema_name: str, status: int = 200):
    body = read_body(schema_name)
    with transaction():
        service(key, body)
        return reply(defect_detail(key), status)


@bp.post(f"{DEFECT}/observations")
def observe_defect(key):
    return _defect_write(services.observe_defect, key, "ObservationRequest", 201)


@bp.post(f"{DEFECT}/links")
def link_defect(key):
    return _defect_write(services.link_defect, key, "LinkRequest", 201)


@bp.post(f"{DEFECT}/status")
def set_status(key):
    return _defect_write(services.set_status, key, "StatusRequest")


@bp.post(f"{DEFECT}/disposition")
def disposition_defect(key):
    return _defect_write(services.disposition_defect, key, "DispositionRequest")


@bp.post(f"{DEFECT}/reopen")
def reopen_defect(key):
    return _defect_write(services.reopen_defect, key, "ReopenRequest")


# ------------------------------------------------------------------ evidence


def _attach(**owner):
    filename, content = read_file()
    evidence_id = evidence.attach(filename, content, **owner)
    view, _path = evidence.open_file(evidence_id)
    location = url_for("api.get_evidence", evidence_id=evidence_id)
    return reply(evidence_json(view), 201, location)


@bp.post(f"{DEFECT}/evidence")
def attach_defect_evidence(key):
    return _attach(defect_key=key)


@bp.post(f"{ATTEMPT}/evidence")
def attach_attempt_evidence(build_id, case_code, sequence):
    return _attach(attempt=(build_id, case_code, sequence))


@bp.get(f"/evidence/<{ID}:evidence_id>")
def get_evidence(evidence_id):
    view, _path = evidence.open_file(evidence_id)
    return reply(evidence_json(view))


# ----------------------------------------------------------------- reporting


@bp.get("/comparisons")
def compare():
    query = read_query(openapi.COMPARISON_BUILDS)
    found = services.compare(query["base"], query["target"])
    return reply(
        {
            "base": build_summary(found.base, found.base_decision),
            "target": build_summary(found.target, found.target_decision),
            "groups": [
                {
                    **pick(group, "id", "title"),
                    "checks": [
                        {
                            "case_code": row.code,
                            "title": row.title,
                            "before": row.before.result,
                            "after": row.after.result,
                        }
                        for row in group.rows
                    ],
                }
                for group in found.groups
            ],
            "defects": [
                {
                    **pick(change.defect, "key", "title", "severity"),
                    "before": standing_json(change.before),
                    "after": standing_json(change.after),
                    "changed": change.changed,
                }
                for change in found.defects
            ],
        }
    )


@bp.get("/activity")
def activity():
    query = read_query(openapi.ACTIVITY_FILTERS)
    limit, offset = min(query["limit"], openapi.MAX_EVENTS), query["offset"]
    page = services.activity(query.get("build"), query.get("type", ""), limit, offset)
    return reply(
        {
            "events": [event_json(e) for e in page.events],
            "total": page.total,
            "limit": limit,
            "offset": offset,
        }
    )


# ----------------------------------------------------------------- reference


@bp.get("/openapi.json")
def openapi_document():
    return reply(openapi.DOCUMENT)


@bp.get("/docs")
def docs():
    def pretty(value) -> str:
        return json.dumps(value, indent=2, ensure_ascii=False)

    return render_template("api_docs.html", doc=openapi.DOCUMENT, pretty=pretty)
