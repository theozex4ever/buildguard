"""Project-level defects: reports, observations, status, editing and disposition.

A defect write advances the revision of every build whose assessment it changes,
which invalidates that build's sign-off. Editorial changes and claimed fixes do not.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import rules
from app.clock import now
from app.db import transaction
from app.models import Attempt, Build, ChecklistItem, Defect, Observation, Project
from app.services.common import (
    MAX_TITLE,
    Conflict,
    NotFound,
    ValidationError,
    advance_defect,
    clean,
    log,
    parse_revision,
    required_text,
    storable,
    too_long,
)

REPORT_FIELDS = {
    "title": "Give the defect a short title.",
    "steps": "List the steps that lead to the problem.",
    "expected": "Say what should have happened.",
    "actual": "Say what happened instead.",
}


def get_defect_row(session: Session, key: str) -> Defect:
    defect = session.scalar(select(Defect).where(Defect.key == key))
    if defect is None:
        raise NotFound("defect-not-found", f"Defect {key} does not exist.")
    return defect


def _find_build(session: Session, value) -> Build | None:
    text = clean(value)
    if not (text.isascii() and text.isdigit() and len(text) <= 19 and storable(int(text))):
        return None
    return session.get(Build, int(text))


def _line(build: Build) -> tuple:
    return (build.project_id, build.platform, build.configuration)


def _duplicates(session: Session, defect: Defect) -> list[Defect]:
    return list(
        session.scalars(
            select(Defect).where(Defect.duplicate_of_id == defect.id).order_by(Defect.id)
        )
    )


def _problem_builds(session: Session, defect: Defect) -> list[Build]:
    """Builds where the latest observation of this report is the problem itself."""
    latest = dict(
        session.execute(
            select(Observation.build_id, Observation.outcome)
            .where(Observation.defect_id == defect.id)
            .order_by(Observation.id)
        ).all()
    )
    return [session.get(Build, b) for b, o in latest.items() if o != rules.FIX_VERIFIED]


_CURRENT = object()


def _standings(session: Session, defect: Defect, disposition=_CURRENT) -> dict[int, tuple]:
    """Each build's assessment of one defect: (unresolved, severity)."""
    if disposition is _CURRENT:
        disposition = defect.disposition
    builds = session.scalars(select(Build).where(Build.project_id == defect.project_id)).all()
    by_id = {b.id: b for b in builds}
    seen: dict[tuple, list] = {}
    for build_id, outcome in session.execute(
        select(Observation.build_id, Observation.outcome)
        .where(Observation.defect_id == defect.id)
        .order_by(Observation.id)
    ):
        build = by_id[build_id]
        seen.setdefault(_line(build), []).append((build.number, outcome))
    found = {}
    for build in builds:
        pairs = seen.get(_line(build))
        s = pairs and rules.standing(defect.severity, disposition, pairs, build.number)
        if s:
            found[build.id] = (s.unresolved, defect.severity)
    return found


@contextmanager
def _impact(
    session: Session, defect: Defect, observed: int | None = None, created: bool = False
) -> Iterator[None]:
    """Advance every build whose assessment changes inside the block."""
    before = {} if created else _standings(session, defect)
    yield
    session.flush()
    after = _standings(session, defect)
    changed = {b for b in before.keys() | after.keys() if before.get(b) != after.get(b)}
    if observed is not None:
        changed.add(observed)
    if changed:
        session.execute(
            update(Build)
            .where(Build.id.in_(changed))
            .values(revision=Build.revision + 1)
            .execution_options(synchronize_session=False)
        )


def _clean_report(data) -> tuple[dict[str, str], dict[str, str]]:
    values = {name: clean(data.get(name)) for name in (*REPORT_FIELDS, "severity", "priority")}
    errors: dict[str, str] = {}
    for name, missing in REPORT_FIELDS.items():
        limit = {"limit": MAX_TITLE} if name == "title" else {}
        required_text(errors, name, values[name], missing, **limit)
    if values["severity"] not in rules.SEVERITIES:
        errors["severity"] = "Choose a severity."
    if values["priority"] not in rules.PRIORITIES:
        errors["priority"] = "Choose a priority."
    return values, errors


def file_defect(data) -> str:
    """Report a problem seen on one build; return its permanent key.

    With ``case_code`` the report links the latest attempt on that check."""
    values, errors = _clean_report(data)
    case_code = clean(data.get("case_code")) or None
    with transaction() as session:
        build = _find_build(session, data.get("build_id"))
        if build is None:
            errors["build_id"] = "Choose the build where you saw this."
        if errors:
            raise ValidationError(errors)
        attempt_id = None
        if case_code:
            item = session.scalar(
                select(ChecklistItem).where(
                    ChecklistItem.build_id == build.id, ChecklistItem.case_code == case_code
                )
            )
            if item is None:
                raise NotFound("item-not-found", f"{case_code} is not on build {build.number}.")
            attempt_id = session.scalar(
                select(Attempt.id)
                .where(Attempt.item_id == item.id)
                .order_by(Attempt.sequence.desc())
                .limit(1)
            )
        project = session.get(Project, build.project_id)
        moment = now()
        defect = Defect(
            project_id=project.id,
            key=f"{project.key}-{project.next_defect:04d}",
            origin_build_id=build.id,
            origin_attempt_id=attempt_id,
            case_code=case_code,
            status=rules.OPEN,
            created_at=moment,
            updated_at=moment,
            revision=0,
            **values,
        )
        project.next_defect += 1
        session.add(defect)
        session.flush()
        with _impact(session, defect, observed=build.id, created=True):
            _observe(session, defect, build, rules.REPORTED, values["actual"], case_code)
        log(
            session,
            "defect",
            f"{defect.key} reported as {defect.severity}",
            defect.title,
            build_id=build.id,
            defect_id=defect.id,
        )
        return defect.key


def _observe(
    session: Session, defect: Defect, build: Build, outcome: str, notes: str, code: str | None
) -> None:
    session.add(
        Observation(
            defect_id=defect.id,
            build_id=build.id,
            case_code=code,
            outcome=outcome,
            notes=notes,
            recorded_at=now(),
        )
    )


def link_defect(key: str, data) -> None:
    """Associate an existing report with a failure seen on this build."""
    case_code = clean(data.get("case_code")) or None
    notes = clean(data.get("notes"))
    if problem := too_long(notes):
        raise ValidationError({"notes": problem})
    with transaction() as session:
        defect = get_defect_row(session, key)
        build = _find_build(session, data.get("build_id"))
        if build is None or build.project_id != defect.project_id:
            raise ValidationError({"build_id": "Choose the build where you saw this."})
        if defect.disposition:
            raise Conflict(
                "defect-dispositioned",
                f"{key} was closed as {defect.disposition}. Report the new failure separately.",
            )
        if case_code and not session.scalar(
            select(ChecklistItem.id).where(
                ChecklistItem.build_id == build.id, ChecklistItem.case_code == case_code
            )
        ):
            raise NotFound("item-not-found", f"{case_code} is not on build {build.number}.")
        advance_defect(session, defect, defect.revision)
        with _impact(session, defect, observed=build.id):
            fallback = f"Seen on {case_code}." if case_code else "Seen on this build."
            _observe(session, defect, build, rules.REPRODUCED, notes or fallback, case_code)
            if defect.status in (rules.READY_FOR_VERIFICATION, *rules.SETTLED):
                defect.status = rules.REOPENED
        log(
            session,
            "defect",
            f"{key} linked to {case_code}" if case_code else f"{key} seen again",
            notes,
            build_id=build.id,
            defect_id=defect.id,
        )


def set_status(key: str, data) -> None:
    """Record progress or a claimed fix. A claim never changes any build's readiness."""
    revision = parse_revision(data.get("revision"))
    status = clean(data.get("status"))
    notes = clean(data.get("notes"))
    errors: dict[str, str] = {}
    if status not in rules.STATUSES:
        errors["status"] = "Choose a status."
    if problem := too_long(notes):
        errors["notes"] = problem
    if errors:
        raise ValidationError(errors)
    with transaction() as session:
        defect = get_defect_row(session, key)
        if defect.revision == revision and status not in rules.MOVES[defect.status]:
            raise Conflict(
                "status-not-allowed",
                f"{key} is {defect.status}, so it can’t move to {status} directly."
                + (
                    " Record what you saw on a build instead."
                    if status in (rules.VERIFIED, rules.REOPENED)
                    else ""
                ),
            )
        claimed = None
        if status == rules.READY_FOR_VERIFICATION and clean(data.get("claimed_build_id")):
            claimed = _find_build(session, data.get("claimed_build_id"))
            if claimed is None or claimed.project_id != defect.project_id:
                raise ValidationError({"claimed_build_id": "Choose a registered build."})
        advance_defect(session, defect, revision)
        defect.status = status
        if status == rules.READY_FOR_VERIFICATION:
            defect.claimed_build_id = claimed.id if claimed else None
        log(
            session,
            "defect",
            f"{key} moved to {status}",
            f"Fix claimed in Build {claimed.number}. QA has not verified it." if claimed else notes,
            build_id=claimed.id if claimed else defect.origin_build_id,
            defect_id=defect.id,
        )


def _last_seen(session: Session, defect: Defect, line: tuple) -> int | None:
    """Highest build number in one line where this problem was observed.

    What its duplicates saw counts: they report the same problem."""
    rows = session.scalars(
        select(Build)
        .join(Observation, Observation.build_id == Build.id)
        .where(Observation.defect_id == defect.id, Observation.outcome != rules.FIX_VERIFIED)
    )
    found = [b.number for b in rows if _line(b) == line]
    found += [_last_seen(session, d, line) for d in _duplicates(session, defect)]
    return max((n for n in found if n is not None), default=None)


def observe_defect(key: str, data) -> str:
    """Verify a fix on a later build, or record that the problem persists.

    Returns the new status. Verification needs a build newer than the last one
    where the problem was seen, and never changes earlier builds."""
    revision = parse_revision(data.get("revision"))
    outcome = clean(data.get("outcome"))
    notes = clean(data.get("notes"))
    errors: dict[str, str] = {}
    if outcome not in (rules.FIX_VERIFIED, rules.REPRODUCED):
        errors["outcome"] = "Choose what you saw."
    required_text(
        errors,
        "notes",
        notes,
        "Describe how you tested it. This is your evidence.",
    )
    with transaction() as session:
        defect = get_defect_row(session, key)
        build = _find_build(session, data.get("build_id"))
        if build is None or build.project_id != defect.project_id:
            errors["build_id"] = "Choose the build you tested."
        elif outcome == rules.FIX_VERIFIED:
            seen = _last_seen(session, defect, _line(build))
            if seen is None or build.number <= seen:
                errors["build_id"] = (
                    f"Choose a build newer than {seen}. A fix can’t be verified on a build "
                    "that has the problem."
                    if seen
                    else "The problem was never seen on this platform and configuration."
                )
        if errors:
            raise ValidationError(errors)
        if defect.disposition:
            raise Conflict(
                "defect-dispositioned",
                f"{key} was closed as {defect.disposition}. Reopen it before recording more.",
            )
        advance_defect(session, defect, revision)
        with _impact(session, defect, observed=build.id):
            _observe(session, defect, build, outcome, notes, defect.case_code)
            defect.status = rules.VERIFIED if outcome == rules.FIX_VERIFIED else rules.REOPENED
        log(
            session,
            "defect",
            f"{key} verified fixed on Build {build.number}"
            if outcome == rules.FIX_VERIFIED
            else f"{key} still reproduces on Build {build.number}",
            notes,
            build_id=build.id,
            defect_id=defect.id,
        )
        return defect.status


def edit_defect(key: str, data) -> None:
    """Edit the report. Only a severity change can affect a build's assessment."""
    revision = parse_revision(data.get("revision"))
    values, errors = _clean_report(data)
    if errors:
        raise ValidationError(errors)
    with transaction() as session:
        defect = get_defect_row(session, key)
        changed = [n for n, v in values.items() if getattr(defect, n) != v]
        if defect.revision == revision and not changed:
            return
        advance_defect(session, defect, revision)
        previous = defect.severity
        with _impact(session, defect):
            for name, value in values.items():
                setattr(defect, name, value)
            if "severity" in changed and (gap := _hidden_by_edit(session, defect)):
                raise ValidationError({"severity": gap})
        if "severity" in changed:
            title = f"{key} severity changed from {previous} to {defect.severity}"
        else:
            title = f"{key} report edited"
        log(
            session,
            "defect",
            title,
            "Changed " + ", ".join(changed) + "." if changed else None,
            build_id=defect.origin_build_id,
            defect_id=defect.id,
        )


def _hidden_by_edit(session: Session, defect: Defect) -> str | None:
    """Why this severity would hide what a duplicate saw, on either side of the link.

    An original speaks for its duplicates: it must rate Critical if one does, and stand
    unresolved on every build where one saw the problem. A milder defect is not carried to
    later builds, so a downgrade can break the second rule too. Dispositions are ignored,
    because reopening the original restores it."""
    original = defect.duplicate_of_id and session.get(Defect, defect.duplicate_of_id)
    if original and defect.severity == rules.CRITICAL != original.severity:
        return (
            f"This report is a duplicate of {original.key}, which is {original.severity}. "
            f"Make {original.key} Critical first."
        )
    standing = _standings(session, defect, disposition=None)
    for duplicate in _duplicates(session, defect):
        if duplicate.severity == rules.CRITICAL != defect.severity:
            return (
                f"{duplicate.key} is a Critical duplicate that relies on this report. "
                "Reassess its severity or reopen it first."
            )
        for build in _problem_builds(session, duplicate):
            if not standing.get(build.id, (False, ""))[0]:
                return (
                    f"Its duplicate {duplicate.key} was seen on Build {build.number}, and a "
                    f"{defect.severity} defect isn’t carried there. Record that {defect.key} "
                    f"reproduces on Build {build.number} first."
                )
    return None


def _uncovered(session: Session, defect: Defect, original: Defect) -> str | None:
    """Why the original can't stand in for this report, if some build would lose its record.

    Without this, closing a Critical report against one seen elsewhere would clear a build
    where nobody has verified anything."""
    if defect.severity == rules.CRITICAL != original.severity:
        return (
            f"{original.key} is {original.severity}, so it can’t stand in for a Critical report. "
            "Correct one of the severities first."
        )
    covering = _standings(session, original)
    for build_id, (unresolved, _) in sorted(_standings(session, defect).items()):
        if not unresolved:
            continue
        holds, _ = covering.get(build_id, (False, ""))
        build = session.get(Build, build_id)
        where = f"Build {build.number}, {build.platform} {build.configuration}"
        if not holds:
            return (
                f"{original.key} isn’t unresolved on {where}, but this report is. "
                f"Record that {original.key} reproduces there first."
            )
    return None


def disposition_defect(key: str, data) -> None:
    """Close a report without a fix, with a documented explanation."""
    revision = parse_revision(data.get("revision"))
    kind = clean(data.get("disposition"))
    reason = clean(data.get("reason"))
    errors: dict[str, str] = {}
    if kind not in rules.DISPOSITIONS:
        errors["disposition"] = "Choose how you assessed this report."
    required_text(errors, "reason", reason, "Explain the assessment.")
    with transaction() as session:
        defect = get_defect_row(session, key)
        original = None
        if kind == rules.DUPLICATE:
            original_key = clean(data.get("duplicate_of")).upper()
            original = session.scalar(select(Defect).where(Defect.key == original_key))
            if original is None or original.project_id != defect.project_id:
                errors["duplicate_of"] = "Choose the original defect."
            elif original.id == defect.id or original.duplicate_of_id is not None:
                errors["duplicate_of"] = "Choose the original, not a duplicate or this report."
            elif gap := _uncovered(session, defect, original):
                errors["duplicate_of"] = gap
        if errors:
            raise ValidationError(errors)
        if defect.disposition:
            raise Conflict("defect-dispositioned", f"{key} is already {defect.disposition}.")
        advance_defect(session, defect, revision)
        with _impact(session, defect):
            defect.disposition = kind
            defect.disposition_reason = reason
            defect.duplicate_of_id = original.id if original else None
            defect.status = rules.CLOSED
        log(
            session,
            "defect",
            f"{key} closed as {kind}",
            reason,
            build_id=defect.origin_build_id,
            defect_id=defect.id,
        )


def reopen_defect(key: str, data) -> None:
    """Withdraw a disposition so the report counts again."""
    revision = parse_revision(data.get("revision"))
    reason = clean(data.get("reason"))
    errors: dict[str, str] = {}
    required_text(errors, "reason", reason, "Say why this needs another look.")
    if errors:
        raise ValidationError(errors)
    with transaction() as session:
        defect = get_defect_row(session, key)
        if defect.revision == revision and not defect.disposition:
            raise Conflict(
                "status-not-allowed",
                f"{key} has no disposition. Record what you saw on a build to reopen it.",
            )
        advance_defect(session, defect, revision)
        with _impact(session, defect):
            defect.disposition = None
            defect.disposition_reason = None
            defect.duplicate_of_id = None
            defect.status = rules.REOPENED
        log(
            session,
            "defect",
            f"{key} reopened",
            reason,
            build_id=defect.origin_build_id,
            defect_id=defect.id,
        )
