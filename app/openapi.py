"""The OpenAPI 3.1 description of the JSON API.

``api.py`` checks request types against the schemas here, so a documented type and
an enforced one cannot drift apart.
"""

from __future__ import annotations

from app import rules
from app.services import CONFIGURATIONS, PLATFORMS
from app.services.common import MAX_INTEGER, MAX_TEXT, MAX_TITLE
from app.services.evidence import MAX_BYTES, MAX_FILES
from app.services.pages import EVENT_TYPES
from app.services.verification import MAX_BUILD_NUMBER

MAX_EVENTS = 200
READ_ERRORS = {503: "StorageUnavailable"}
WRITE_ERRORS = {
    400: "MalformedJSON",
    403: "CrossSite",
    413: "TooLarge",
    415: "UnsupportedMediaType",
    422: "InvalidFields",
    503: "StorageUnavailable",
}
UPLOAD_ERRORS = {k: v for k, v in WRITE_ERRORS.items() if k != 400}


# ---------------------------------------------------------- schema shorthand


def text(description: str | None = None, **keywords) -> dict:
    schema = {"type": "string", **keywords}
    return {**schema, "description": description} if description else schema


def integer(description: str | None = None, minimum: int = 0, maximum: int = MAX_INTEGER) -> dict:
    schema = {"type": "integer", "minimum": minimum, "maximum": maximum}
    return {**schema, "description": description} if description else schema


def boolean(description: str) -> dict:
    return {"type": "boolean", "description": description}


def choice(values, description: str | None = None) -> dict:
    return text(description, enum=list(values))


def timestamp(description: str | None = None) -> dict:
    return text(description, format="date-time")


def ref(name: str) -> dict:
    return {"$ref": f"#/components/schemas/{name}"}


def array(items: dict, description: str | None = None) -> dict:
    schema = {"type": "array", "items": items}
    return {**schema, "description": description} if description else schema


def nullable(schema: dict) -> dict:
    if "$ref" in schema:
        return {"anyOf": [schema, {"type": "null"}]}
    schema = {**schema, "type": [schema["type"], "null"]}
    if "enum" in schema:
        schema["enum"] = [*schema["enum"], None]
    return schema


def record(properties: dict, example: dict, description: str | None = None) -> dict:
    """A response object. Every property is always present."""
    schema = {"type": "object", "properties": properties, "required": list(properties)}
    if description:
        schema["description"] = description
    return {**schema, "examples": [example]}


def body(properties: dict, example: dict, optional: tuple[str, ...] = ()) -> dict:
    """A request object. Unknown fields are refused so that a typo is never ignored."""
    return {
        "type": "object",
        "properties": properties,
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
        "examples": [example],
    }


# ------------------------------------------------------------------ examples

COUNTS = {"required": 9, "passed": 8, "failed": 1, "blocked": 0, "pending": 0}
FAILED = {"kind": "fail", "code": "TC-005", "message": "Required check TC-005 failed"}
CRITICAL = {
    "kind": "critical-defect",
    "code": "SWD-0042",
    "message": "SWD-0042 is an unresolved Critical defect",
}
REGISTRATION = {
    "project": "Swordster",
    "build_number": 1047,
    "branch": "develop",
    "commit_hash": "a1b2c3d",
    "platform": "Linux",
    "configuration": "Debug",
    "release_notes": "Controller regression check",
}
BUILD = {
    "id": 1,
    **REGISTRATION,
    "created_at": "2026-12-20T09:30:00Z",
    "revision": 10,
    "readiness": "Blocked",
    "counts": COUNTS,
    "signed_off": False,
}
EVIDENCE = {
    "id": 3,
    "filename": "attack-after-pause.png",
    "media_type": "image/png",
    "size": 48213,
    "sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
    "simulated": False,
    "created_at": "2026-12-20T10:06:00Z",
    "url": "/evidence/3",
}
ATTEMPT = {
    "sequence": 1,
    "result": "Fail",
    "notes": "Attack ignored after pause",
    "recorded_result": "Fail",
    "recorded_notes": "Attack ignored after pause",
    "recorded_at": "2026-12-20T10:05:00Z",
    "corrections": [],
    "evidence": [EVIDENCE],
}
CORRECTION = {
    "result": "Blocked",
    "notes": "Controller disconnected before the second attack",
    "reason": "The controller log shows no input was sent",
    "recorded_at": "2026-12-20T10:20:00Z",
}
CORRECTED = {
    **ATTEMPT,
    "result": CORRECTION["result"],
    "notes": CORRECTION["notes"],
    "corrections": [CORRECTION],
}
ITEM = {
    "case_code": "TC-005",
    "title": "Attack before and after pausing",
    "priority": "Critical",
    "required": True,
    "steps": "Attack once. Pause, resume, then attack again.",
    "expected": "Both attacks land and play their animation.",
    "result": "Fail",
    "attempts": [ATTEMPT],
}
STANDING = {
    "unresolved": True,
    "carried": False,
    "dispositioned": False,
    "outcome": "reported",
    "from_build_number": 1047,
}
BUILD_DEFECT = {
    "key": "SWD-0042",
    "title": "Attack input is lost after resuming",
    "severity": "Critical",
    "priority": "High",
    "status": "Open",
    "standing": STANDING,
}
APPROVAL = {
    "id": 1,
    "revision": 12,
    "approved_at": "2026-12-20T11:00:00Z",
    "acknowledged_warnings": ["Optional check TC-009 is Fail"],
    "current": True,
    "revoked_at": None,
    "revocation_reason": None,
}
REVOKED = {
    **APPROVAL,
    "current": False,
    "revoked_at": "2026-12-20T11:30:00Z",
    "revocation_reason": "Signed off against the wrong export",
}
BUILD_STATE = {
    "build_id": 1,
    "revision": 10,
    "readiness": "Blocked",
    "reasons": [CRITICAL, FAILED],
    "counts": COUNTS,
}
DEFECT_REPORT = {
    "build_id": 1,
    "case_code": "TC-005",
    "title": "Attack input is lost after resuming",
    "steps": "Attack once. Pause, resume, then attack again.",
    "expected": "The second attack lands.",
    "actual": "Attack ignored after pause",
    "severity": "Critical",
    "priority": "High",
}
DEFECT_SUMMARY = {
    "key": "SWD-0042",
    "project": "Swordster",
    "title": DEFECT_REPORT["title"],
    "severity": "Critical",
    "priority": "High",
    "status": "Open",
    "disposition": None,
    "origin_build_id": 1,
    "case_code": "TC-005",
    "created_at": "2026-12-20T10:10:00Z",
    "updated_at": "2026-12-20T10:10:00Z",
    "revision": 0,
}
DEFECT = {
    **DEFECT_SUMMARY,
    "steps": DEFECT_REPORT["steps"],
    "expected": DEFECT_REPORT["expected"],
    "actual": DEFECT_REPORT["actual"],
    "origin_build_number": 1047,
    "origin_attempt": 1,
    "claimed_build_id": None,
    "disposition_reason": None,
    "duplicate_of": None,
    "duplicates": [],
    "allowed_statuses": ["In Progress", "Ready for Verification"],
    "observations": [
        {
            "build_id": 1,
            "build_number": 1047,
            "case_code": "TC-005",
            "outcome": "reported",
            "notes": "Attack ignored after pause",
            "recorded_at": "2026-12-20T10:10:00Z",
        }
    ],
    "builds": [{"build_id": 1, "build_number": 1047, "standing": STANDING}],
    "evidence": [EVIDENCE],
}
EVENT = {
    "id": 57,
    "at": "2026-12-20T10:05:00Z",
    "type": "result",
    "title": "TC-005 recorded as Fail",
    "detail": "Attack ignored after pause",
    "case_code": "TC-005",
    "result": "Fail",
    "build_id": 1,
    "build_number": 1047,
    "defect_key": None,
}
FIXED_BUILD = {
    **BUILD,
    "id": 2,
    "build_number": 1048,
    "commit_hash": "b2c3d4e",
    "created_at": "2026-12-21T09:00:00Z",
    "readiness": "Ready",
    "counts": {**COUNTS, "passed": 9, "failed": 0},
}
FINGERPRINT = "5891b5b522d5df086d0ff0b110fbd9d21bb4fc7163af34d08286a2e846f6be03"


# ------------------------------------------------------------------- schemas

RESULT = choice(rules.RESULTS)
CURRENT_RESULT = choice((*rules.RESULTS, rules.PENDING), "Pending means no attempt was recorded.")
OUTCOME = choice((rules.REPORTED, rules.REPRODUCED, rules.FIX_VERIFIED))
REVISION = integer("Revision you last read. The write is refused if it has moved on.")
NOTES = nullable(text("Required for Fail and Blocked.", maxLength=MAX_TEXT))
LONG_TEXT = text(maxLength=MAX_TEXT)
TITLE = text(maxLength=MAX_TITLE)

BUILD_PROPERTIES = {
    "id": integer(),
    "project": text(),
    "build_number": integer(minimum=1, maximum=MAX_BUILD_NUMBER),
    "branch": text(),
    "commit_hash": nullable(text()),
    "platform": choice(PLATFORMS),
    "configuration": choice(CONFIGURATIONS),
    "release_notes": nullable(text()),
    "created_at": timestamp(),
    "revision": integer("Send this back with the next write."),
    "readiness": choice(rules.READINESS),
    "counts": ref("Counts"),
    "signed_off": boolean("Whether an unrevoked sign-off matches the current revision."),
}
STATE_PROPERTIES = {
    "build_id": integer(),
    "revision": integer("The build's new revision."),
    "readiness": choice(rules.READINESS),
    "reasons": array(ref("Reason")),
    "counts": ref("Counts"),
}
DEFECT_PROPERTIES = {
    "key": text("Permanent identifier."),
    "project": text(),
    "title": text(),
    "severity": choice(rules.SEVERITIES, "Impact. Affects readiness."),
    "priority": choice(rules.PRIORITIES, "Urgency. Never affects readiness."),
    "status": choice(rules.STATUSES),
    "disposition": nullable(choice(rules.DISPOSITIONS)),
    "origin_build_id": integer(),
    "case_code": nullable(text()),
    "created_at": timestamp(),
    "updated_at": timestamp(),
    "revision": integer("Send this back with the next write."),
}
REPORT_PROPERTIES = {
    "title": TITLE,
    "steps": LONG_TEXT,
    "expected": LONG_TEXT,
    "actual": LONG_TEXT,
    "severity": choice(rules.SEVERITIES),
    "priority": choice(rules.PRIORITIES),
}

SCHEMAS = {
    # Requests
    "Registration": body(
        {
            "project": text("A configured project."),
            "build_number": integer(minimum=1, maximum=MAX_BUILD_NUMBER),
            "branch": text(maxLength=200),
            "commit_hash": nullable(
                text("7 to 40 hexadecimal characters, stored in lowercase.", maxLength=40)
            ),
            "platform": choice(PLATFORMS),
            "configuration": choice(CONFIGURATIONS),
            "release_notes": nullable(LONG_TEXT),
            "artifact_path": nullable(
                text("Full path of an exported game folder on this machine. Local mode only.")
            ),
        },
        REGISTRATION,
        optional=("commit_hash", "release_notes", "artifact_path"),
    ),
    "AttemptRequest": body(
        {"revision": REVISION, "result": RESULT, "notes": NOTES},
        {"revision": 0, "result": "Fail", "notes": "Attack ignored after pause"},
        optional=("notes",),
    ),
    "CorrectionRequest": body(
        {
            "revision": REVISION,
            "result": RESULT,
            "notes": NOTES,
            "reason": text("Why the recorded entry was wrong.", maxLength=MAX_TEXT),
        },
        {
            "revision": 9,
            **{name: CORRECTION[name] for name in ("result", "notes", "reason")},
        },
        optional=("notes",),
    ),
    "ApprovalRequest": body(
        {
            "revision": REVISION,
            "acknowledge_warnings": boolean("Must be true when the build is Ready with warnings."),
        },
        {"revision": 12, "acknowledge_warnings": True},
        optional=("acknowledge_warnings",),
    ),
    "RevocationRequest": body(
        {"revision": REVISION, "reason": LONG_TEXT},
        {"revision": 12, "reason": REVOKED["revocation_reason"]},
    ),
    "DefectReport": body(
        {
            "build_id": integer("Build where the problem was seen.", minimum=1),
            "case_code": nullable(
                text("Check that exposed it. Links the latest attempt on that check.")
            ),
            **REPORT_PROPERTIES,
        },
        DEFECT_REPORT,
        optional=("case_code",),
    ),
    "DefectEdit": body(
        {"revision": REVISION, **REPORT_PROPERTIES},
        {"revision": 0, "severity": "Major"},
        optional=tuple(REPORT_PROPERTIES),
    ),
    "ObservationRequest": body(
        {
            "revision": REVISION,
            "build_id": integer("Build that was tested.", minimum=1),
            "outcome": choice(
                (rules.FIX_VERIFIED, rules.REPRODUCED),
                "verified needs a build newer than the last one with the problem.",
            ),
            "notes": text("How it was tested.", maxLength=MAX_TEXT),
        },
        {
            "revision": 1,
            "build_id": 2,
            "outcome": "verified",
            "notes": "Attacked ten times after resuming. Every attack landed.",
        },
    ),
    "LinkRequest": body(
        {
            "build_id": integer("Build where the problem was seen again.", minimum=1),
            "case_code": nullable(text("Failing check on that build.")),
            "notes": nullable(LONG_TEXT),
        },
        {"build_id": 2, "case_code": "TC-005", "notes": "Same lost input with a controller"},
        optional=("case_code", "notes"),
    ),
    "StatusRequest": body(
        {
            "revision": REVISION,
            "status": choice(
                rules.STATUSES,
                "The defect's allowed_statuses lists the moves open to it. Verified and "
                "Reopened need an observation instead.",
            ),
            "claimed_build_id": nullable(
                integer("Build said to hold the fix. Used with Ready for Verification.", minimum=1)
            ),
            "notes": nullable(
                text("Kept in the activity log. Unused with claimed_build_id.", maxLength=MAX_TEXT)
            ),
        },
        {"revision": 0, "status": "Ready for Verification", "claimed_build_id": 2},
        optional=("claimed_build_id", "notes"),
    ),
    "DispositionRequest": body(
        {
            "revision": REVISION,
            "disposition": choice(rules.DISPOSITIONS),
            "reason": LONG_TEXT,
            "duplicate_of": nullable(text("Key of the original. Required for Duplicate.")),
        },
        {
            "revision": 0,
            "disposition": "Duplicate",
            "reason": "Same lost input as the original report",
            "duplicate_of": "SWD-0007",
        },
        optional=("duplicate_of",),
    ),
    "ReopenRequest": body(
        {"revision": REVISION, "reason": LONG_TEXT},
        {"revision": 1, "reason": "Reproduced with a different controller"},
    ),
    "EvidenceUpload": body(
        {
            "file": text(
                f"PNG, JPEG, UTF-8 TXT or LOG, up to {MAX_BYTES // 1024 // 1024} MB. "
                "The contents must match the extension.",
                contentMediaType="application/octet-stream",
            )
        },
        {"file": "attack-after-pause.png"},
    ),
    # Responses
    "BuildSummary": record(BUILD_PROPERTIES, BUILD),
    "BuildList": record(
        {"builds": array(ref("BuildSummary"), "Newest first.")}, {"builds": [BUILD]}
    ),
    "Build": record(
        {
            **BUILD_PROPERTIES,
            "reasons": array(ref("Reason"), "Everything that keeps the build from plain Ready."),
            "items": array(ref("ChecklistItem")),
            "defects": array(ref("BuildDefect"), "Defects that apply to this build."),
            "current_approval": nullable(ref("Approval")),
            "approvals": array(ref("Approval"), "Every sign-off, oldest first."),
            "artifact": nullable(ref("Artifact")),
        },
        {
            **BUILD,
            "reasons": [CRITICAL, FAILED],
            "items": [ITEM],
            "defects": [BUILD_DEFECT],
            "current_approval": None,
            "approvals": [],
            "artifact": None,
        },
    ),
    "Counts": record(
        {name: integer() for name in COUNTS}, COUNTS, "Current results of the required checks."
    ),
    "Reason": record(
        {
            "kind": choice(
                (
                    "critical-defect",
                    "fail",
                    "blocked",
                    "pending",
                    "optional-fail",
                    "optional-blocked",
                    "defect",
                    "no-checks",
                    "no-required-checks",
                )
            ),
            "code": nullable(text("Case code or defect key.")),
            "message": text(),
        },
        FAILED,
    ),
    "ChecklistItem": record(
        {
            "case_code": text(),
            "title": text(),
            "priority": text(),
            "required": boolean("Optional checks can only raise warnings."),
            "steps": text(),
            "expected": text(),
            "result": CURRENT_RESULT,
            "attempts": array(ref("Attempt"), "Oldest first."),
        },
        ITEM,
    ),
    "Attempt": record(
        {
            "sequence": integer(minimum=1),
            "result": {**RESULT, "description": "Effective result, after any correction."},
            "notes": text("Effective notes, after any correction."),
            "recorded_result": {**RESULT, "description": "As first recorded."},
            "recorded_notes": text("As first recorded."),
            "recorded_at": timestamp(),
            "corrections": array(ref("Correction"), "Oldest first."),
            "evidence": array(ref("Evidence")),
        },
        ATTEMPT,
    ),
    "Correction": record(
        {"result": RESULT, "notes": text(), "reason": text(), "recorded_at": timestamp()},
        CORRECTION,
    ),
    "AttemptState": record(
        {**STATE_PROPERTIES, "case_code": text(), "attempt": ref("Attempt")},
        {**BUILD_STATE, "case_code": "TC-005", "attempt": {**ATTEMPT, "evidence": []}},
        "The attempt and the build's state after the write.",
    ),
    "Approval": record(
        {
            "id": integer(),
            "revision": integer("Build revision that was signed off."),
            "approved_at": timestamp(),
            "acknowledged_warnings": array(text()),
            "current": boolean("Unrevoked, and the build has not changed since."),
            "revoked_at": nullable(timestamp()),
            "revocation_reason": nullable(text()),
        },
        APPROVAL,
    ),
    "RevocationState": record(
        {**STATE_PROPERTIES, "approval": ref("Approval")},
        {
            **BUILD_STATE,
            "revision": 13,
            "readiness": "Ready with warnings",
            "reasons": [
                {
                    "kind": "optional-fail",
                    "code": "TC-009",
                    "message": "Optional check TC-009 is Fail",
                }
            ],
            "counts": {**COUNTS, "passed": 9, "failed": 0},
            "approval": REVOKED,
        },
        "The withdrawn sign-off and the build's state after the write.",
    ),
    "Artifact": record(
        {
            "path": text(),
            "fingerprint": text("SHA-256 over every file's path, size and contents."),
            "files": integer(),
            "bytes": integer(),
        },
        {
            "path": "/srv/exports/swordster-1047",
            "fingerprint": FINGERPRINT,
            "files": 212,
            "bytes": 184320512,
        },
        "The exported game folder registered with the build.",
    ),
    "ArtifactCheck": record(
        {
            "status": choice(("none", "match", "changed", "missing")),
            "message": text(),
            "expected_fingerprint": nullable(text()),
            "actual_fingerprint": nullable(text()),
        },
        {
            "status": "match",
            "message": "The export matches its fingerprint.",
            "expected_fingerprint": FINGERPRINT,
            "actual_fingerprint": FINGERPRINT,
        },
    ),
    "Standing": record(
        {
            "unresolved": boolean("Counts against this build."),
            "carried": boolean("Applies only because an earlier build has it."),
            "dispositioned": boolean("Closed with an accepted explanation."),
            "outcome": OUTCOME,
            "from_build_number": integer("Build of the latest observation.", minimum=1),
        },
        STANDING,
        "How one defect stands on one build.",
    ),
    "BuildDefect": record(
        {
            **{n: DEFECT_PROPERTIES[n] for n in ("key", "title", "severity", "priority", "status")},
            "standing": ref("Standing"),
        },
        BUILD_DEFECT,
    ),
    "DefectSummary": record(DEFECT_PROPERTIES, DEFECT_SUMMARY),
    "DefectList": record(
        {"defects": array(ref("DefectSummary"), "Last updated first.")},
        {"defects": [DEFECT_SUMMARY]},
    ),
    "Defect": record(
        {
            **DEFECT_PROPERTIES,
            "steps": text(),
            "expected": text(),
            "actual": text(),
            "origin_build_number": integer(minimum=1),
            "origin_attempt": nullable(integer("Sequence of the failed attempt.", minimum=1)),
            "claimed_build_id": nullable(integer("Build said to hold the fix.")),
            "disposition_reason": nullable(text()),
            "duplicate_of": nullable(text("Key of the original.")),
            "duplicates": array(text(), "Keys closed as duplicates of this one."),
            "allowed_statuses": array(choice(rules.STATUSES), "Moves POST …/status accepts now."),
            "observations": array(ref("Observation"), "Oldest first."),
            "builds": array(ref("DefectBuild"), "Standing on every build it applies to."),
            "evidence": array(ref("Evidence")),
        },
        DEFECT,
    ),
    "Observation": record(
        {
            "build_id": integer(),
            "build_number": integer(minimum=1),
            "case_code": nullable(text()),
            "outcome": OUTCOME,
            "notes": text(),
            "recorded_at": timestamp(),
        },
        DEFECT["observations"][0],
    ),
    "DefectBuild": record(
        {
            "build_id": integer(),
            "build_number": integer(minimum=1),
            "standing": ref("Standing"),
        },
        DEFECT["builds"][0],
    ),
    "Evidence": record(
        {
            "id": integer(),
            "filename": text(),
            "media_type": choice(("image/png", "image/jpeg", "text/plain")),
            "size": integer("Bytes."),
            "sha256": text(),
            "simulated": boolean("Part of the synthetic demo."),
            "created_at": timestamp(),
            "url": text("Where to download the file."),
        },
        EVIDENCE,
    ),
    "Comparison": record(
        {
            "base": ref("BuildSummary"),
            "target": ref("BuildSummary"),
            "groups": array(ref("ComparisonGroup"), "Every group, including empty ones."),
            "defects": array(ref("DefectChange")),
        },
        {
            "base": BUILD,
            "target": FIXED_BUILD,
            "groups": [
                {
                    "id": "fixed",
                    "title": "Fixed checks",
                    "checks": [
                        {
                            "case_code": "TC-005",
                            "title": ITEM["title"],
                            "before": "Fail",
                            "after": "Pass",
                        }
                    ],
                }
            ],
            "defects": [
                {
                    "key": "SWD-0042",
                    "title": DEFECT_REPORT["title"],
                    "severity": "Critical",
                    "before": STANDING,
                    "after": {
                        **STANDING,
                        "unresolved": False,
                        "outcome": "verified",
                        "from_build_number": 1048,
                    },
                    "changed": True,
                }
            ],
        },
    ),
    "ComparisonGroup": record(
        {
            "id": choice(group for group, _title in rules.COMPARISON_GROUPS),
            "title": text(),
            "checks": array(ref("ComparedCheck")),
        },
        {"id": "new-failure", "title": "New failures", "checks": []},
    ),
    "ComparedCheck": record(
        {
            "case_code": text(),
            "title": text(),
            "before": CURRENT_RESULT,
            "after": CURRENT_RESULT,
        },
        {"case_code": "TC-005", "title": ITEM["title"], "before": "Fail", "after": "Pass"},
    ),
    "DefectChange": record(
        {
            "key": text(),
            "title": text(),
            "severity": choice(rules.SEVERITIES),
            "before": nullable(ref("Standing")),
            "after": nullable(ref("Standing")),
            "changed": boolean("Whether it became or stopped being unresolved."),
        },
        {
            "key": "SWD-0042",
            "title": DEFECT_REPORT["title"],
            "severity": "Critical",
            "before": None,
            "after": STANDING,
            "changed": True,
        },
        "Null means the defect does not apply to that build.",
    ),
    "Event": record(
        {
            "id": integer(),
            "at": timestamp(),
            "type": choice(EVENT_TYPES),
            "title": text(),
            "detail": nullable(text()),
            "case_code": nullable(text()),
            "result": nullable(RESULT),
            "build_id": nullable(integer()),
            "build_number": nullable(integer()),
            "defect_key": nullable(text()),
        },
        EVENT,
    ),
    "Activity": record(
        {
            "events": array(ref("Event"), "Newest first."),
            "total": integer("Matching events across all pages."),
            "limit": integer("Limit that was applied.", minimum=1, maximum=MAX_EVENTS),
            "offset": integer(),
        },
        {"events": [EVENT], "total": 57, "limit": 40, "offset": 0},
    ),
    "Error": {
        "type": "object",
        "properties": {
            "error": {
                "type": "object",
                "properties": {
                    "code": text("Stable identifier to branch on."),
                    "message": text("Readable explanation."),
                    "fields": {
                        "type": "object",
                        "additionalProperties": {"type": "string"},
                        "description": "Problem per field. Present on 422.",
                    },
                    "revision": integer("Current revision. Present on stale-revision."),
                },
                "required": ["code", "message"],
            }
        },
        "required": ["error"],
        "examples": [
            {
                "error": {
                    "code": "stale-revision",
                    "message": "This build changed since the page loaded. "
                    "Refresh and review before saving.",
                    "revision": 11,
                }
            }
        ],
    },
}


# --------------------------------------------------------- parameters, errors


def query(name: str, schema: dict, description: str, required: bool = False) -> dict:
    return {
        "name": name,
        "in": "query",
        "required": required,
        "description": description,
        "schema": schema,
    }


BUILD_FILTERS = [
    query("q", text(), "Part of the build number or branch."),
    query("platform", choice(PLATFORMS), "Only this platform."),
    query("readiness", choice(rules.READINESS), "Only this readiness."),
]
DEFECT_FILTERS = [
    query("q", text(), "Words in the key, title, steps, expected or actual text. All must match."),
    query(
        "status",
        choice((*rules.STATUSES, "unresolved")),
        "Only this status. unresolved means neither Verified nor Closed.",
    ),
    query("severity", choice(rules.SEVERITIES), "Only this severity."),
    query("priority", choice(rules.PRIORITIES), "Only this priority."),
    query("build", integer(minimum=1), "Only defects first reported on this build ID."),
]
COMPARISON_BUILDS = [
    query("base", integer(minimum=1), "Build ID to compare from.", required=True),
    query("target", integer(minimum=1), "Build ID to compare to.", required=True),
]
ACTIVITY_FILTERS = [
    query("build", integer(minimum=1), "Only events on this build ID."),
    query("type", choice(EVENT_TYPES), "Only this kind of event."),
    query(
        "limit",
        {**integer(minimum=1), "default": 40},
        f"Events per page. Larger values are capped at {MAX_EVENTS}.",
    ),
    query("offset", {**integer(), "default": 0}, "Events to skip."),
]
PATH_PARAMETERS = {
    "build_id": (integer(), "Build ID.", 1),
    "case_code": (text(), "Check on this build.", "TC-005"),
    "sequence": (integer(), "Attempt number on this check.", 1),
    "key": (text(), "Defect key.", "SWD-0042"),
    "evidence_id": (integer(), "Evidence ID.", 3),
}


def _path_parameters(path: str) -> list[dict]:
    return [
        {
            "name": name,
            "in": "path",
            "required": True,
            "description": description,
            "schema": schema,
            "example": example,
        }
        for name, (schema, description, example) in PATH_PARAMETERS.items()
        if f"{{{name}}}" in path
    ]


def _error(description: str, code: str, message: str, **extra) -> dict:
    return {
        "description": description,
        "content": {
            "application/json": {
                "schema": ref("Error"),
                "example": {"error": {"code": code, "message": message, **extra}},
            }
        },
    }


ERROR_RESPONSES = {
    "MalformedJSON": _error(
        "The body is not a JSON object.", "malformed-json", "The body is not valid JSON."
    ),
    "CrossSite": _error(
        "A browser sent the write from another site.",
        "cross-site-request",
        "This request came from another site, so nothing was saved.",
    ),
    "NotFound": _error(
        "The build, check, attempt, defect or evidence does not exist.",
        "build-not-found",
        "Build 7 does not exist.",
    ),
    "TooLarge": _error(
        "The body or the file is too large.",
        "too-large",
        f"The request is too large. A file can be up to {MAX_BYTES // 1024 // 1024} MB.",
    ),
    "UnsupportedMediaType": _error(
        "The Content-Type is not the one this endpoint reads.",
        "unsupported-media-type",
        "Send the body as application/json.",
    ),
    "InvalidFields": _error(
        "Fields are missing, unknown, of the wrong type or not allowed.",
        "invalid-fields",
        "Some fields need attention.",
        fields={"build_number": "Send a whole number."},
    ),
    "StorageUnavailable": _error(
        "The database is not initialized for this mode.",
        "storage-unavailable",
        "The database is not initialized for demo mode.",
    ),
}


# ---------------------------------------------------------------- operations


def _operation(
    path: str,
    operation_id: str,
    tag: str,
    summary: str,
    success: dict[int, str],
    returns: str | None,
    *,
    description: str | None = None,
    parameters: list[dict] = (),
    sends: str | None = None,
    location: bool = False,
    conflicts: tuple[str, ...] = (),
    storage: bool = True,
) -> dict:
    operation = {"operationId": operation_id, "tags": [tag], "summary": summary}
    if description:
        operation["description"] = description
    path_parameters = _path_parameters(path)
    if path_parameters or parameters:
        operation["parameters"] = [*path_parameters, *parameters]
    errors = READ_ERRORS if storage else {}
    if sends:
        upload = sends == "EvidenceUpload"
        media_type = "multipart/form-data" if upload else "application/json"
        operation["requestBody"] = {
            "required": True,
            "content": {media_type: {"schema": ref(sends)}},
        }
        errors = UPLOAD_ERRORS if upload else WRITE_ERRORS
    elif parameters:
        errors = {**errors, 422: "InvalidFields"}
    if path_parameters or parameters is COMPARISON_BUILDS or sends == "DefectReport":
        errors = {**errors, 404: "NotFound"}

    responses: dict[str, dict] = {}
    for status, meaning in success.items():
        response = responses[str(status)] = {"description": meaning}
        if returns:
            response["content"] = {"application/json": {"schema": ref(returns)}}
        if location:
            response["headers"] = {
                "Location": {"description": "Address of the new record.", "schema": text()}
            }
    if conflicts:
        responses["409"] = {
            "description": "Nothing was saved. Codes: " + ", ".join(conflicts) + ".",
            "content": {"application/json": {"schema": ref("Error")}},
        }
    for status, name in errors.items():
        responses[str(status)] = {"$ref": f"#/components/responses/{name}"}
    operation["responses"] = dict(sorted(responses.items()))
    return operation


BUILD_PATH = "/api/builds/{build_id}"
ATTEMPTS_PATH = BUILD_PATH + "/items/{case_code}/attempts"
DEFECT_PATH = "/api/defects/{key}"
DISPOSITIONED = "defect-dispositioned"

OPERATIONS = [
    (
        "get",
        "/api/builds",
        ("listBuilds", "Builds", "List builds", {200: "Matching builds."}, "BuildList"),
        {"parameters": BUILD_FILTERS},
    ),
    (
        "post",
        "/api/builds",
        ("registerBuild", "Builds", "Register a build", {201: "Registered."}, "Build"),
        {
            "description": "Creates the build and its checklist together. In local mode an "
            "artifact_path is fingerprinted, so later changes to the export are noticed.",
            "sends": "Registration",
            "location": True,
            "conflicts": ("duplicate-build",),
        },
    ),
    (
        "get",
        BUILD_PATH,
        ("getBuild", "Builds", "Read a build", {200: "The build."}, "Build"),
        {},
    ),
    (
        "get",
        BUILD_PATH + "/artifact",
        (
            "checkArtifact",
            "Builds",
            "Check the export",
            {200: "Result of the check."},
            "ArtifactCheck",
        ),
        {"description": "Hashes the registered export again and compares fingerprints."},
    ),
    (
        "post",
        ATTEMPTS_PATH,
        ("recordAttempt", "Checks", "Record an attempt", {201: "Recorded."}, "AttemptState"),
        {
            "description": "Appends a result. Recording again on the same check is a retest.",
            "sends": "AttemptRequest",
            "conflicts": ("stale-revision",),
        },
    ),
    (
        "post",
        ATTEMPTS_PATH + "/{sequence}/corrections",
        ("correctAttempt", "Checks", "Correct an attempt", {201: "Corrected."}, "AttemptState"),
        {
            "description": "Amends a recording mistake. The original entry is kept and no "
            "further attempt is counted.",
            "sends": "CorrectionRequest",
            "conflicts": ("stale-revision",),
        },
    ),
    (
        "post",
        ATTEMPTS_PATH + "/{sequence}/evidence",
        (
            "attachAttemptEvidence",
            "Evidence",
            "Attach evidence to an attempt",
            {201: "Attached."},
            "Evidence",
        ),
        {
            "description": f"Up to {MAX_FILES} files per attempt. Readiness is unaffected.",
            "sends": "EvidenceUpload",
            "location": True,
            "conflicts": ("evidence-limit",),
        },
    ),
    (
        "post",
        BUILD_PATH + "/approvals",
        (
            "approveBuild",
            "Sign-off",
            "Sign off a build",
            {201: "Signed off.", 200: "This revision was already signed off."},
            "Approval",
        ),
        {
            "description": "Readiness is evaluated again before saving. Repeating a sign-off "
            "returns the first record.",
            "sends": "ApprovalRequest",
            "conflicts": (
                "stale-revision",
                "not-eligible",
                "acknowledgement-required",
                "artifact-changed",
                "artifact-missing",
            ),
        },
    ),
    (
        "post",
        BUILD_PATH + "/revocations",
        (
            "revokeApproval",
            "Sign-off",
            "Revoke the current sign-off",
            {201: "Revoked."},
            "RevocationState",
        ),
        {
            "description": "The withdrawn sign-off stays in the history.",
            "sends": "RevocationRequest",
            "conflicts": ("stale-revision", "not-signed-off"),
        },
    ),
    (
        "get",
        "/api/defects",
        ("listDefects", "Defects", "List defects", {200: "Matching defects."}, "DefectList"),
        {"parameters": DEFECT_FILTERS},
    ),
    (
        "post",
        "/api/defects",
        ("reportDefect", "Defects", "Report a defect", {201: "Reported."}, "Defect"),
        {
            "description": "Advances the revision of every build it affects, which ends their "
            "sign-offs.",
            "sends": "DefectReport",
            "location": True,
        },
    ),
    (
        "get",
        DEFECT_PATH,
        ("getDefect", "Defects", "Read a defect", {200: "The defect."}, "Defect"),
        {},
    ),
    (
        "patch",
        DEFECT_PATH,
        ("editDefect", "Defects", "Edit a report", {200: "Saved."}, "Defect"),
        {
            "description": "Fields you leave out keep their values. Only a severity change "
            "affects builds.",
            "sends": "DefectEdit",
            "conflicts": ("stale-revision",),
        },
    ),
    (
        "post",
        DEFECT_PATH + "/observations",
        (
            "observeDefect",
            "Defects",
            "Verify a fix or reproduce the problem",
            {201: "Recorded."},
            "Defect",
        ),
        {
            "description": "A fix verified on one build never clears earlier builds.",
            "sends": "ObservationRequest",
            "conflicts": ("stale-revision", DISPOSITIONED),
        },
    ),
    (
        "post",
        DEFECT_PATH + "/links",
        ("linkDefect", "Defects", "Link another sighting", {201: "Linked."}, "Defect"),
        {
            "description": "Ties an existing report to a build that shows the same problem. "
            "A settled defect is reopened.",
            "sends": "LinkRequest",
            "conflicts": (DISPOSITIONED,),
        },
    ),
    (
        "post",
        DEFECT_PATH + "/status",
        ("setDefectStatus", "Defects", "Move a defect", {200: "Moved."}, "Defect"),
        {
            "description": "Records progress or a claimed fix. Readiness is unaffected.",
            "sends": "StatusRequest",
            "conflicts": ("stale-revision", "status-not-allowed"),
        },
    ),
    (
        "post",
        DEFECT_PATH + "/disposition",
        (
            "dispositionDefect",
            "Defects",
            "Close a report without a fix",
            {200: "Closed."},
            "Defect",
        ),
        {
            "description": "A Critical report marked Cannot Reproduce still blocks sign-off.",
            "sends": "DispositionRequest",
            "conflicts": ("stale-revision", DISPOSITIONED),
        },
    ),
    (
        "post",
        DEFECT_PATH + "/reopen",
        ("reopenDefect", "Defects", "Withdraw a disposition", {200: "Reopened."}, "Defect"),
        {"sends": "ReopenRequest", "conflicts": ("stale-revision", "status-not-allowed")},
    ),
    (
        "post",
        DEFECT_PATH + "/evidence",
        (
            "attachDefectEvidence",
            "Evidence",
            "Attach evidence to a defect",
            {201: "Attached."},
            "Evidence",
        ),
        {
            "description": f"Up to {MAX_FILES} files per defect. Readiness is unaffected.",
            "sends": "EvidenceUpload",
            "location": True,
            "conflicts": ("evidence-limit",),
        },
    ),
    (
        "get",
        "/api/evidence/{evidence_id}",
        ("getEvidence", "Evidence", "Read evidence metadata", {200: "The metadata."}, "Evidence"),
        {"description": "Download the file itself from url."},
    ),
    (
        "get",
        "/api/comparisons",
        ("compareBuilds", "Reporting", "Compare two builds", {200: "Compared."}, "Comparison"),
        {
            "description": "Both builds need the same project, platform and configuration.",
            "parameters": COMPARISON_BUILDS,
            "conflicts": ("not-comparable",),
        },
    ),
    (
        "get",
        "/api/activity",
        ("listActivity", "Reporting", "Read the activity log", {200: "One page."}, "Activity"),
        {"parameters": ACTIVITY_FILTERS},
    ),
    (
        "get",
        "/api/openapi.json",
        ("getOpenAPI", "Reference", "Read this document", {200: "OpenAPI 3.1 JSON."}, None),
        {"storage": False},
    ),
    (
        "get",
        "/api/docs",
        ("getDocs", "Reference", "Read the API reference", {200: "HTML page."}, None),
        {"storage": False},
    ),
]


def _paths() -> dict[str, dict]:
    paths: dict[str, dict] = {}
    for method, path, arguments, options in OPERATIONS:
        paths.setdefault(path, {})[method] = _operation(path, *arguments, **options)
    paths["/api/openapi.json"]["get"]["responses"]["200"]["content"] = {
        "application/json": {"schema": {"type": "object"}}
    }
    paths["/api/docs"]["get"]["responses"]["200"]["content"] = {"text/html": {"schema": text()}}
    return paths


DOCUMENT = {
    "openapi": "3.1.0",
    "info": {
        "title": "BuildGuard API",
        "version": "1.0.0",
        "description": "Register game builds, record checks and defects, and sign builds off. "
        "The API follows the same rules as the pages and answers only on this machine.",
    },
    "servers": [{"url": "/", "description": "This installation"}],
    "tags": [
        {"name": "Builds", "description": "Registered builds, their checklists and exports."},
        {"name": "Checks", "description": "Results of checks on one build."},
        {"name": "Sign-off", "description": "QA approval of one build revision."},
        {"name": "Defects", "description": "Problems tracked across builds."},
        {"name": "Evidence", "description": "Files that support an attempt or a defect."},
        {"name": "Reporting", "description": "Comparisons and history."},
        {"name": "Reference", "description": "This description of the API."},
    ],
    "paths": _paths(),
    "components": {"schemas": SCHEMAS, "responses": ERROR_RESPONSES},
}
