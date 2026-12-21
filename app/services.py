"""Build, verification and sign-off services shared by every interface.

Handlers call these functions and translate the errors below into responses.
Each public function runs as one transaction; a raised error leaves no writes.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app import rules
from app.checklists import PROJECTS
from app.db import transaction
from app.models import Approval, Attempt, Build, ChecklistItem, Project, utcnow

PLATFORMS = ("Linux", "Windows")
CONFIGURATIONS = ("Debug", "Release")
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
BUILD_NUMBER_RE = re.compile(r"[0-9]{1,10}", re.ASCII)
MAX_BUILD_NUMBER = 2_147_483_647
REASON_REQUIRED = ("Fail", "Blocked")


class ServiceError(Exception):
    status = 400

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class ValidationError(ServiceError):
    status = 422

    def __init__(self, errors: dict[str, str]):
        super().__init__("invalid-fields", "Some fields need attention")
        self.errors = errors


class NotFound(ServiceError):
    status = 404


class Conflict(ServiceError):
    status = 409


# ---------------------------------------------------------------- projects


def ensure_projects(session: Session) -> None:
    """Create every configured project once; existing rows are left alone."""
    existing = set(session.scalars(select(Project.name)))
    for name, (key, _template) in PROJECTS.items():
        if name not in existing:
            session.add(Project(name=name, key=key))


def project_names() -> list[str]:
    with transaction() as session:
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

    @classmethod
    def from_mapping(cls, data) -> Registration:
        values = {}
        for name in cls.__dataclass_fields__:
            value = data.get(name, "")
            values[name] = "" if value is None else str(value).strip()
        return cls(**values)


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
    elif reg.project not in known_projects:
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


def register_build(data) -> int:
    """Create a build and its checklist snapshot atomically; return the build ID."""
    reg = Registration.from_mapping(data)
    with transaction() as session:
        projects = {p.name: p for p in session.scalars(select(Project))}
        clean = _validate(reg, set(projects))
        project = projects[clean.project]
        build = Build(
            project_id=project.id,
            number=clean.number,
            branch=clean.branch,
            commit_hash=clean.commit_hash,
            platform=clean.platform,
            configuration=clean.configuration,
            release_notes=clean.release_notes,
            created_at=utcnow(),
            revision=0,
        )
        session.add(build)
        try:
            session.flush()
        except IntegrityError as exc:
            raise Conflict(
                "duplicate-build",
                f"{clean.project} build {clean.number} for {clean.platform} "
                f"{clean.configuration} is already registered.",
            ) from exc
        _key, template = PROJECTS[clean.project]
        for check in template:
            session.add(
                ChecklistItem(
                    build_id=build.id,
                    case_code=check.code,
                    title=check.title,
                    priority=check.priority,
                    required=check.required,
                )
            )
        return build.id


# ------------------------------------------------------------- verification


def _load_build(session: Session, build_id: int) -> Build:
    build = session.scalar(
        select(Build)
        .where(Build.id == build_id)
        .options(
            selectinload(Build.project),
            selectinload(Build.items).selectinload(ChecklistItem.attempts),
            selectinload(Build.approvals),
        )
    )
    if build is None:
        raise NotFound("build-not-found", f"Build {build_id} does not exist.")
    return build


def _decide(build: Build) -> rules.Decision:
    return rules.evaluate(
        rules.ItemEvidence(
            code=item.case_code,
            required=item.required,
            results=tuple(a.result for a in item.attempts),
        )
        for item in build.items
    )


def _advance_revision(session: Session, build_id: int, expected: int) -> int:
    """Conditionally move the build to the next revision or raise a stale conflict."""
    moved = session.execute(
        update(Build)
        .where(Build.id == build_id, Build.revision == expected)
        .values(revision=Build.revision + 1)
    ).rowcount
    if moved != 1:
        raise Conflict(
            "stale-revision",
            "This build changed since the page loaded. Refresh and review before saving.",
        )
    return expected + 1


def _parse_revision(value) -> int:
    try:
        revision = int(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError({"revision": "The page revision is missing."}) from None
    if revision < 0:
        raise ValidationError({"revision": "The page revision is invalid."})
    return revision


def record_attempt(build_id: int, case_code: str, data) -> int:
    """Append an attempt and advance the build revision; return the new revision."""
    revision = _parse_revision(data.get("revision"))
    result = str(data.get("result") or "").strip()
    notes = str(data.get("notes") or "").strip()
    errors = {}
    if result not in rules.RESULTS:
        errors["result"] = "Choose Pass, Fail or Blocked."
    elif result in REASON_REQUIRED and not notes:
        errors["notes"] = f"Describe why the check is {result.lower()}."
    if errors:
        raise ValidationError(errors)

    with transaction() as session:
        build = _load_build(session, build_id)
        item = next((i for i in build.items if i.case_code == case_code), None)
        if item is None:
            raise NotFound("item-not-found", f"{case_code} is not on build {build.number}.")
        new_revision = _advance_revision(session, build.id, revision)
        last = session.scalar(select(func.max(Attempt.sequence)).where(Attempt.item_id == item.id))
        session.add(
            Attempt(
                item_id=item.id,
                sequence=(last or 0) + 1,
                result=result,
                notes=notes,
                recorded_at=utcnow(),
            )
        )
        return new_revision


@dataclass
class ApprovalOutcome:
    approval_id: int
    created: bool


def approve(build_id: int, data) -> ApprovalOutcome:
    """Sign off the build at the submitted revision after re-evaluating it here."""
    revision = _parse_revision(data.get("revision"))
    acknowledged = str(data.get("acknowledge_warnings") or "").lower() in ("on", "true", "1")
    with transaction() as session:
        build = _load_build(session, build_id)
        if build.revision != revision:
            raise Conflict(
                "stale-revision",
                "This build changed since the page loaded. Refresh and review before signing off.",
            )
        existing = next(
            (a for a in build.approvals if a.revision == revision and a.revoked_at is None), None
        )
        if existing:
            return ApprovalOutcome(existing.id, created=False)
        decision = _decide(build)
        if not decision.eligible:
            reasons = "; ".join(r.message for r in decision.reasons)
            raise Conflict(
                "not-eligible",
                f"QA sign-off is unavailable while the build is {decision.readiness}"
                + (f": {reasons}." if reasons else "."),
            )
        if decision.needs_acknowledgement and not acknowledged:
            raise Conflict(
                "acknowledgement-required", "Acknowledge the current warnings before signing off."
            )
        approval = Approval(
            build_id=build.id,
            revision=revision,
            approved_at=utcnow(),
            acknowledged_warnings=json.dumps([r.message for r in decision.warnings]),
        )
        session.add(approval)
        session.flush()
        return ApprovalOutcome(approval.id, created=True)


# ------------------------------------------------------------------- reads


@dataclass
class AttemptView:
    sequence: int
    result: str
    notes: str
    recorded_at: object


@dataclass
class ItemView:
    case_code: str
    title: str
    priority: str
    required: bool
    result: str
    attempts: list[AttemptView]


@dataclass
class ApprovalView:
    id: int
    revision: int
    approved_at: object
    acknowledged_warnings: list[str]
    current: bool
    revoked_at: object
    revocation_reason: str | None


@dataclass
class BuildView:
    id: int
    project: str
    number: int
    branch: str
    commit_hash: str | None
    platform: str
    configuration: str
    release_notes: str | None
    created_at: object
    revision: int
    items: list[ItemView]
    decision: rules.Decision
    approvals: list[ApprovalView]

    @property
    def current_approval(self) -> ApprovalView | None:
        return next((a for a in self.approvals if a.current), None)


def get_build(build_id: int) -> BuildView:
    with transaction() as session:
        build = _load_build(session, build_id)
        return BuildView(
            id=build.id,
            project=build.project.name,
            number=build.number,
            branch=build.branch,
            commit_hash=build.commit_hash,
            platform=build.platform,
            configuration=build.configuration,
            release_notes=build.release_notes,
            created_at=build.created_at,
            revision=build.revision,
            items=[
                ItemView(
                    case_code=i.case_code,
                    title=i.title,
                    priority=i.priority,
                    required=i.required,
                    result=i.attempts[-1].result if i.attempts else rules.PENDING,
                    attempts=[
                        AttemptView(a.sequence, a.result, a.notes, a.recorded_at)
                        for a in i.attempts
                    ],
                )
                for i in build.items
            ],
            decision=_decide(build),
            approvals=[
                ApprovalView(
                    id=a.id,
                    revision=a.revision,
                    approved_at=a.approved_at,
                    acknowledged_warnings=json.loads(a.acknowledged_warnings),
                    current=a.revoked_at is None and a.revision == build.revision,
                    revoked_at=a.revoked_at,
                    revocation_reason=a.revocation_reason,
                )
                for a in build.approvals
            ],
        )


@dataclass
class BuildRow:
    id: int
    project: str
    number: int
    branch: str
    platform: str
    configuration: str
    readiness: str
    signed_off: bool


def list_builds() -> list[BuildRow]:
    """Newest first with ID tie-breaker. Filters and counts arrive in M2."""
    with transaction() as session:
        builds = session.scalars(
            select(Build)
            .options(
                selectinload(Build.project),
                selectinload(Build.items).selectinload(ChecklistItem.attempts),
                selectinload(Build.approvals),
            )
            .order_by(Build.created_at.desc(), Build.id.desc())
        ).all()
        return [
            BuildRow(
                id=b.id,
                project=b.project.name,
                number=b.number,
                branch=b.branch,
                platform=b.platform,
                configuration=b.configuration,
                readiness=_decide(b).readiness,
                signed_off=any(
                    a.revoked_at is None and a.revision == b.revision for a in b.approvals
                ),
            )
            for b in builds
        ]
