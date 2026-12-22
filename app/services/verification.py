"""Registration, attempts, corrections and QA sign-off.

Handlers call these functions and translate ServiceError into responses. Each
public function runs as one transaction; a raised error leaves no writes.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import rules
from app.checklists import PROJECTS
from app.clock import now
from app.db import reading, transaction
from app.models import Approval, Attempt, Build, ChecklistItem, Correction, Project
from app.services import snapshot
from app.services.common import (
    Conflict,
    NotFound,
    ValidationError,
    advance_build,
    clean,
    flag,
    log,
    parse_revision,
    required_text,
    storable,
    too_long,
)
from buildguard_runner.fingerprint import Fingerprint, FingerprintError, fingerprint

PLATFORMS = ("Linux", "Windows")
CONFIGURATIONS = ("Debug", "Release")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
BUILD_NUMBER_RE = re.compile(r"[0-9]{1,10}", re.ASCII)
MAX_BUILD_NUMBER = 2_147_483_647


# ---------------------------------------------------------------- projects


def ensure_projects(session: Session) -> None:
    """Create every configured project once; existing rows are left alone."""
    existing = set(session.scalars(select(Project.name)))
    for name, (key, _template) in PROJECTS.items():
        if name not in existing:
            session.add(Project(name=name, key=key))


def project_names() -> list[str]:
    with reading() as session:
        return list(session.scalars(select(Project.name).order_by(Project.name)))


# ------------------------------------------------------------- registration


@dataclass
class Registration:
    project: str = ""
    build_number: str = ""
    branch: str = ""
    commit_hash: str = ""
    platform: str = ""
    configuration: str = ""
    release_notes: str = ""
    artifact_path: str = ""

    @classmethod
    def from_mapping(cls, data) -> Registration:
        return cls(**{name: clean(data.get(name)) for name in cls.__dataclass_fields__})


@dataclass
class CleanRegistration:
    project: str
    number: int
    branch: str
    commit_hash: str | None
    platform: str
    configuration: str
    release_notes: str | None
    errors: dict[str, str] = field(default_factory=dict)


def _validate(reg: Registration, known_projects: set[str]) -> CleanRegistration:
    errors: dict[str, str] = {}
    if not reg.project:
        errors["project"] = "Choose a project."
    elif reg.project not in known_projects or reg.project not in PROJECTS:
        errors["project"] = "Choose a configured project."

    number = 0
    if not reg.build_number:
        errors["build_number"] = "Enter a build number."
    elif not BUILD_NUMBER_RE.fullmatch(reg.build_number) or not (
        0 < int(reg.build_number) <= MAX_BUILD_NUMBER
    ):
        errors["build_number"] = f"Use a whole number from 1 to {MAX_BUILD_NUMBER}."
    else:
        number = int(reg.build_number)

    if not reg.branch:
        errors["branch"] = "Enter the branch."
    elif len(reg.branch) > 200:
        errors["branch"] = "Use 200 characters or fewer."

    commit = reg.commit_hash.lower() or None
    if commit and not COMMIT_RE.fullmatch(commit):
        errors["commit_hash"] = "Use 7 to 40 hexadecimal characters."

    if reg.platform not in PLATFORMS:
        errors["platform"] = "Choose Linux or Windows."
    if reg.configuration not in CONFIGURATIONS:
        errors["configuration"] = "Choose Debug or Release."

    if problem := too_long(reg.release_notes):
        errors["release_notes"] = problem
    if reg.artifact_path and current_app.config["MODE"] != "local":
        errors["artifact_path"] = "Exports can be attached only in local mode."

    if errors:
        raise ValidationError(errors)
    return CleanRegistration(
        project=reg.project,
        number=number,
        branch=reg.branch,
        commit_hash=commit,
        platform=reg.platform,
        configuration=reg.configuration,
        release_notes=reg.release_notes or None,
    )


def _fingerprint(path: str) -> Fingerprint:
    try:
        return fingerprint(path)
    except FingerprintError as exc:
        raise ValidationError({"artifact_path": str(exc)}) from exc
    except OSError as exc:
        raise ValidationError({"artifact_path": f"Can’t read it: {exc.strerror}."}) from exc


def register_build(data) -> int:
    """Create a build and its checklist snapshot atomically; return the build ID.

    A local export is hashed before the transaction so slow storage never holds a lock."""
    reg = Registration.from_mapping(data)
    with reading() as session:
        cleaned = _validate(reg, set(session.scalars(select(Project.name))))
    export = _fingerprint(reg.artifact_path) if reg.artifact_path else None

    with transaction() as session:
        project = session.scalar(select(Project).where(Project.name == cleaned.project))
        build = Build(
            project_id=project.id,
            number=cleaned.number,
            branch=cleaned.branch,
            commit_hash=cleaned.commit_hash,
            platform=cleaned.platform,
            configuration=cleaned.configuration,
            release_notes=cleaned.release_notes,
            created_at=now(),
            revision=0,
        )
        if export:
            build.artifact_path = export.root
            build.artifact_fingerprint = export.sha256
            build.artifact_files = export.files
            build.artifact_bytes = export.bytes
        session.add(build)
        try:
            session.flush()
        except IntegrityError as exc:
            raise Conflict(
                "duplicate-build",
                f"{cleaned.project} build {cleaned.number} for {cleaned.platform} "
                f"{cleaned.configuration} is already registered.",
            ) from exc
        _key, template = PROJECTS[cleaned.project]
        session.add_all(
            ChecklistItem(
                build_id=build.id,
                case_code=check.code,
                title=check.title,
                priority=check.priority,
                required=check.required,
                short=check.short,
                steps=check.steps,
                expected=check.expected,
            )
            for check in template
        )
        log(
            session,
            "build",
            f"Build {build.number} registered",
            build.release_notes,
            build_id=build.id,
        )
        return build.id


# ------------------------------------------------------------- verification


def get_build_row(session: Session, build_id: int) -> Build:
    # Revisions advance by direct updates, so a row loaded earlier in this unit of work is stale.
    build = session.get(Build, build_id, populate_existing=True) if storable(build_id) else None
    if build is None:
        raise NotFound("build-not-found", f"Build {build_id} does not exist.")
    return build


def _get_item(session: Session, build: Build, case_code: str) -> ChecklistItem:
    item = session.scalar(
        select(ChecklistItem).where(
            ChecklistItem.build_id == build.id, ChecklistItem.case_code == case_code
        )
    )
    if item is None:
        raise NotFound("item-not-found", f"{case_code} is not on build {build.number}.")
    return item


def _clean_outcome(data) -> tuple[str, str, dict[str, str]]:
    result = clean(data.get("result"))
    notes = clean(data.get("notes"))
    errors = {}
    if result not in rules.RESULTS:
        errors["result"] = "Choose Pass, Fail or Blocked."
    elif result in rules.REASON_REQUIRED and not notes:
        errors["notes"] = (
            "Describe what happened before saving a Fail."
            if result == "Fail"
            else "Say what stopped the test before saving Blocked."
        )
    if problem := too_long(notes):
        errors["notes"] = problem
    return result, notes, errors


@dataclass(frozen=True)
class AttemptOutcome:
    attempt_id: int
    sequence: int
    result: str
    revision: int


def record_attempt(build_id: int, case_code: str, data) -> AttemptOutcome:
    """Append an attempt and advance the build revision."""
    revision = parse_revision(data.get("revision"))
    result, notes, errors = _clean_outcome(data)
    if errors:
        raise ValidationError(errors)

    with transaction() as session:
        build = get_build_row(session, build_id)
        item = _get_item(session, build, case_code)
        new_revision = advance_build(session, build.id, revision)
        last = session.scalar(select(func.max(Attempt.sequence)).where(Attempt.item_id == item.id))
        attempt = Attempt(
            item_id=item.id,
            sequence=(last or 0) + 1,
            result=result,
            notes=notes,
            recorded_at=now(),
        )
        session.add(attempt)
        session.flush()
        verb = "retested" if attempt.sequence > 1 else "recorded"
        log(
            session,
            "result",
            f"{case_code} {verb} as {result}",
            notes,
            build_id=build.id,
            case_code=case_code,
            result=result,
        )
        return AttemptOutcome(attempt.id, attempt.sequence, result, new_revision)


def correct_attempt(build_id: int, case_code: str, sequence: int, data) -> int:
    """Amend a recording mistake. The original entry stays; no execution is added."""
    revision = parse_revision(data.get("revision"))
    result, notes, errors = _clean_outcome(data)
    reason = clean(data.get("reason"))
    required_text(errors, "reason", reason, "Say why the recorded entry was wrong.")
    if errors:
        raise ValidationError(errors)

    with transaction() as session:
        build = get_build_row(session, build_id)
        item = _get_item(session, build, case_code)
        attempt = (
            session.scalar(
                select(Attempt).where(Attempt.item_id == item.id, Attempt.sequence == sequence)
            )
            if storable(sequence)
            else None
        )
        if attempt is None:
            raise NotFound("attempt-not-found", f"{case_code} has no attempt {sequence}.")
        effective = attempt.corrections[-1] if attempt.corrections else attempt
        if (effective.result, effective.notes) == (result, notes):
            raise ValidationError({"result": "Change the result or the note to correct it."})
        new_revision = advance_build(session, build.id, revision)
        session.add(
            Correction(
                attempt_id=attempt.id,
                result=result,
                notes=notes,
                reason=reason,
                recorded_at=now(),
            )
        )
        log(
            session,
            "result",
            f"{case_code} attempt {sequence} corrected to {result}",
            reason,
            build_id=build.id,
            case_code=case_code,
            result=result,
        )
        return new_revision


# ----------------------------------------------------------------- sign-off


@dataclass(frozen=True)
class ArtifactCheck:
    """Whether the registered export still has the contents that were tested."""

    status: str  # none, match, changed or missing
    message: str
    expected: str | None = None
    actual: str | None = None

    @property
    def ok(self) -> bool:
        return self.status in ("none", "match")


def check_artifact(build_id: int) -> ArtifactCheck:
    with reading() as session:
        build = get_build_row(session, build_id)
        path, expected = build.artifact_path, build.artifact_fingerprint
    if not path:
        return ArtifactCheck("none", "No export is attached to this build.")
    try:
        actual = fingerprint(path).sha256
    except (FingerprintError, OSError) as exc:
        return ArtifactCheck("missing", f"The registered export can’t be read. {exc}", expected)
    if actual != expected:
        return ArtifactCheck(
            "changed",
            "The exported files changed after registration. "
            "Register them as a new build; results here describe the original files.",
            expected,
            actual,
        )
    return ArtifactCheck("match", "The export matches its fingerprint.", expected, actual)


@dataclass(frozen=True)
class ApprovalOutcome:
    approval_id: int
    created: bool


def approve(build_id: int, data) -> ApprovalOutcome:
    """Sign off the build at the submitted revision after re-evaluating it here."""
    revision = parse_revision(data.get("revision"))
    acknowledged = flag(data.get("acknowledge_warnings"))
    artifact = check_artifact(build_id)  # hashing stays outside the write lock
    with transaction() as session:
        build = get_build_row(session, build_id)
        if build.revision != revision:
            raise Conflict(
                "stale-revision",
                "This build changed since the page loaded. Refresh and review before signing off.",
            )
        existing = session.scalar(
            select(Approval).where(Approval.build_id == build_id, Approval.revision == revision)
        )
        if existing:
            return ApprovalOutcome(existing.id, created=False)
        snap = snapshot.load(session)
        decision = snap.decision(snap.builds[build_id])
        if not decision.eligible:
            reasons = "; ".join(r.message for r in decision.reasons)
            raise Conflict(
                "not-eligible",
                f"QA sign-off is unavailable while the build is {decision.readiness}"
                + (f": {reasons}." if reasons else "."),
            )
        if not artifact.ok:
            raise Conflict(f"artifact-{artifact.status}", artifact.message)
        if decision.needs_acknowledgement and not acknowledged:
            raise Conflict(
                "acknowledgement-required", "Acknowledge the current warnings before signing off."
            )
        warnings = [r.message for r in decision.warnings]
        approval = Approval(
            build_id=build.id,
            revision=revision,
            approved_at=now(),
            acknowledged_warnings=json.dumps(warnings),
        )
        session.add(approval)
        count = len(warnings)
        log(
            session,
            "signoff",
            f"QA sign-off approved for Build {build.number}",
            f"{count} warning{'s' if count != 1 else ''} acknowledged" if count else None,
            build_id=build.id,
        )
        session.flush()
        return ApprovalOutcome(approval.id, created=True)


def revoke(build_id: int, data) -> int:
    """Withdraw the current sign-off with a reason; return the new revision."""
    revision = parse_revision(data.get("revision"))
    reason = clean(data.get("reason"))
    errors: dict[str, str] = {}
    required_text(errors, "reason", reason, "Say why you are withdrawing this sign-off.")
    if errors:
        raise ValidationError(errors)
    with transaction() as session:
        build = get_build_row(session, build_id)
        new_revision = advance_build(session, build.id, revision)
        approval = session.scalar(
            select(Approval).where(
                Approval.build_id == build_id,
                Approval.revision == revision,
                Approval.revoked_at.is_(None),
            )
        )
        if approval is None:
            raise Conflict("not-signed-off", "This build has no current sign-off to revoke.")
        approval.revoked_at = now()
        approval.revocation_reason = reason
        log(
            session,
            "signoff",
            f"QA sign-off revoked for Build {build.number}",
            reason,
            build_id=build.id,
        )
        return new_revision
