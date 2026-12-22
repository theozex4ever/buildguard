"""Short verbs for driving the services. Every write reads the current revision first."""

from __future__ import annotations

from dataclasses import asdict

from sqlalchemy import text

from app import services
from app.checklists import SWORDSTER
from app.db import transaction

REQUIRED = [c.code for c in SWORDSTER if c.required]
OPTIONAL = "TC-009"


def register(number=1047, platform="Linux", configuration="Debug", **extra) -> int:
    return services.register_build(
        {
            "project": "Swordster",
            "build_number": number,
            "branch": "develop",
            "commit_hash": "a1b2c3d",
            "platform": platform,
            "configuration": configuration,
            **extra,
        }
    )


def build(build_id):
    return services.workspace().builds[build_id]


def revision(build_id) -> int:
    return build(build_id).revision


def defect(key):
    return services.workspace().defects[key]


def decision(build_id):
    return services.workspace().decision(build(build_id))


def readiness(build_id) -> str:
    return decision(build_id).readiness


def signed_off(build_id) -> bool:
    return build(build_id).signed_off


def record(build_id, code="TC-005", result="Pass", notes="Observed."):
    return services.record_attempt(
        build_id, code, {"revision": revision(build_id), "result": result, "notes": notes}
    )


def pass_all(build_id, codes=REQUIRED):
    for code in codes:
        record(build_id, code)


def passing(number=1047, *args, **kwargs) -> int:
    build_id = register(number, *args, **kwargs)
    pass_all(build_id)
    return build_id


def correct(build_id, code="TC-005", sequence=1, result="Pass", notes="Fine.", reason="Misread."):
    return services.correct_attempt(
        build_id,
        code,
        sequence,
        {"revision": revision(build_id), "result": result, "notes": notes, "reason": reason},
    )


def approve(build_id, acknowledge=True):
    return services.approve(
        build_id, {"revision": revision(build_id), "acknowledge_warnings": acknowledge}
    )


def revoke(build_id, reason="Wrong export."):
    return services.revoke(build_id, {"revision": revision(build_id), "reason": reason})


REPORT = {
    "title": "Attack is ignored after pausing",
    "steps": "Pause, resume, attack.",
    "expected": "The attack lands.",
    "actual": "Nothing happens.",
    "severity": "Critical",
    "priority": "High",
}


def report(build_id, severity="Critical", **extra) -> str:
    return services.file_defect({**REPORT, "severity": severity, "build_id": build_id, **extra})


def link(key, build_id, **extra):
    services.link_defect(key, {"build_id": build_id, "case_code": "TC-005", **extra})


def move(key, status, **extra):
    services.set_status(key, {"revision": defect(key).revision, "status": status, **extra})


def observe(key, build_id, outcome="verified", notes="Tried it twenty times."):
    return services.observe_defect(
        key,
        {
            "revision": defect(key).revision,
            "build_id": build_id,
            "outcome": outcome,
            "notes": notes,
        },
    )


def edit(key, **changes):
    d = defect(key)
    current = {name: getattr(d, name) for name in REPORT}
    services.edit_defect(key, {**current, "revision": d.revision, **changes})


def close_as(key, kind="As Designed", reason="Explained.", **extra):
    services.disposition_defect(
        key,
        {"revision": defect(key).revision, "disposition": kind, "reason": reason, **extra},
    )


def reopen(key, reason="Seen by another tester."):
    services.reopen_defect(key, {"revision": defect(key).revision, "reason": reason})


def dump() -> dict[str, list[tuple]]:
    """Every row of every table, including the counter behind event IDs."""
    with transaction() as session:
        names = session.scalars(text("SELECT name FROM sqlite_master WHERE type = 'table'")).all()
        return {
            name: [tuple(r) for r in session.execute(text(f"SELECT * FROM {name}"))]
            for name in names
        }


def describe(snap) -> dict:
    """A snapshot as plain data, including the decisions derived from it."""
    return {
        "builds": {i: asdict(b) for i, b in snap.builds.items()},
        "defects": {k: asdict(d) for k, d in snap.defects.items()},
        "decisions": {i: snap.decision(b) for i, b in snap.builds.items()},
    }
