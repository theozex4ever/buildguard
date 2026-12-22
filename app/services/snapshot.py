"""Read model: one immutable picture of the workspace.

Lists, the overview, comparisons and release decisions all need every build's
current results and defect standings. ``Snapshot`` loads them in a handful of
set-based queries and evaluates each decision at most once.

Every write appends to the activity log, so the newest event ID identifies the
workspace state. A committed snapshot is cached under that ID and reused until
the next write by any process. The ID is read in the same transaction as the
data, so a cached snapshot can never describe a different state.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property

from flask import current_app
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import rules
from app.db import in_write_transaction
from app.models import (
    Approval,
    Attempt,
    Build,
    ChecklistItem,
    Correction,
    Defect,
    Event,
    Observation,
    Project,
)


@dataclass(frozen=True, slots=True)
class CurrentResult:
    attempt_id: int
    sequence: int
    result: str
    notes: str
    recorded_at: datetime
    corrected: bool


@dataclass(frozen=True, slots=True)
class ItemRecord:
    id: int
    code: str
    title: str
    short: str
    priority: str
    required: bool
    steps: str
    expected: str
    current: CurrentResult | None

    @property
    def result(self) -> str:
        return self.current.result if self.current else rules.PENDING


@dataclass(frozen=True, eq=False)
class BuildRecord:
    id: int
    project: str
    number: int
    branch: str
    commit_hash: str | None
    platform: str
    configuration: str
    release_notes: str | None
    created_at: datetime
    revision: int
    artifact_path: str | None
    artifact_fingerprint: str | None
    artifact_files: int | None
    artifact_bytes: int | None
    items: tuple[ItemRecord, ...]
    signed_off: bool  # an unrevoked sign-off matches the current revision
    ever_signed_off: bool

    @property
    def target(self) -> str:
        return f"{self.platform} {self.configuration}"

    @property
    def line(self) -> tuple[str, str, str]:
        """Builds in one line are comparable and share carried defects."""
        return (self.project, self.platform, self.configuration)

    def item(self, code: str | None) -> ItemRecord | None:
        return next((i for i in self.items if i.code == code), None)


@dataclass(frozen=True, slots=True)
class ObservationRecord:
    build_id: int
    case_code: str | None
    outcome: str
    notes: str
    recorded_at: datetime


@dataclass(frozen=True, eq=False)
class DefectRecord:
    id: int
    key: str
    project: str
    origin_build_id: int
    origin_attempt_id: int | None
    case_code: str | None
    title: str
    steps: str
    expected: str
    actual: str
    severity: str
    priority: str
    status: str
    claimed_build_id: int | None
    disposition: str | None
    disposition_reason: str | None
    duplicate_of_id: int | None
    created_at: datetime
    updated_at: datetime
    revision: int
    observations: tuple[ObservationRecord, ...] = field(default=())

    @property
    def settled(self) -> bool:
        return self.status in rules.SETTLED

    @property
    def open_critical(self) -> bool:
        """Critical work that still needs someone, across all builds."""
        if self.severity != rules.CRITICAL or self.status == rules.VERIFIED:
            return False
        if self.disposition:
            return not rules.is_dispositioned(self.severity, self.disposition)
        return self.status != rules.CLOSED


@dataclass(frozen=True, slots=True)
class DefectStanding:
    defect: DefectRecord
    standing: rules.Standing
    from_build: BuildRecord  # build of the latest applicable observation


class Snapshot:
    def __init__(self, builds: list[BuildRecord], defects: list[DefectRecord], version: int):
        self.version = version
        self.builds = {b.id: b for b in builds}
        self.defects = {d.key: d for d in defects}
        self.defects_by_id = {d.id: d for d in defects}
        self._lines: dict[tuple, list[BuildRecord]] = defaultdict(list)
        for b in sorted(builds, key=lambda b: b.number):
            self._lines[b.line].append(b)
        self._by_number = {(b.line, b.number): b for b in builds}
        self._line_defects: dict[tuple, list[tuple[DefectRecord, tuple]]] = defaultdict(list)
        for d in defects:
            seen: dict[tuple, list] = defaultdict(list)
            for o in d.observations:
                b = self.builds[o.build_id]
                seen[b.line].append((b.number, o.outcome))
            for line, pairs in seen.items():
                self._line_defects[line].append((d, tuple(pairs)))
        self._standings: dict[int, tuple[DefectStanding, ...]] = {}
        self._decisions: dict[int, rules.Decision] = {}

    @cached_property
    def newest_builds(self) -> tuple[BuildRecord, ...]:
        """Newest first with ID tie-breaker."""
        return tuple(sorted(self.builds.values(), key=lambda b: (b.created_at, b.id), reverse=True))

    @cached_property
    def recent_defects(self) -> tuple[DefectRecord, ...]:
        return tuple(
            sorted(self.defects.values(), key=lambda d: (d.updated_at, d.id), reverse=True)
        )

    @cached_property
    def open_critical(self) -> tuple[DefectRecord, ...]:
        """Includes a fix verified on one target while the newest build of another is blocked."""
        blocking = {
            s.defect.key
            for builds in self._lines.values()
            for s in self.standings(builds[-1])
            if s.standing.unresolved and s.defect.severity == rules.CRITICAL
        }
        return tuple(d for d in self.recent_defects if d.open_critical or d.key in blocking)

    def earlier(self, build: BuildRecord) -> list[BuildRecord]:
        """Earlier comparable builds, nearest first."""
        return [b for b in reversed(self._lines[build.line]) if b.number < build.number]

    def later(self, build: BuildRecord) -> list[BuildRecord]:
        return [b for b in self._lines[build.line] if b.number > build.number]

    def standing(self, defect: DefectRecord, build: BuildRecord) -> DefectStanding | None:
        return next((s for s in self.standings(build) if s.defect is defect), None)

    def standings(self, build: BuildRecord) -> tuple[DefectStanding, ...]:
        """Defects that apply to a build: unresolved first, then by severity and key."""
        if build.id not in self._standings:
            found = self.line_standings(build.line, build.number)
            self._standings[build.id] = found
        return self._standings[build.id]

    def line_standings(self, line: tuple, number: int) -> tuple[DefectStanding, ...]:
        """Also answers for a build that is not registered yet."""
        found = []
        for defect, pairs in self._line_defects.get(line, ()):
            s = rules.standing(defect.severity, defect.disposition, pairs, number)
            if s:
                found.append(DefectStanding(defect, s, self._by_number[(line, s.from_number)]))
        found.sort(
            key=lambda e: (
                not e.standing.unresolved,
                rules.SEVERITIES.index(e.defect.severity),
                e.defect.key,
            )
        )
        return tuple(found)

    def decision(self, build: BuildRecord) -> rules.Decision:
        if build.id not in self._decisions:
            self._decisions[build.id] = rules.evaluate(
                (
                    rules.ItemEvidence(i.code, i.required, (i.current.result,) if i.current else ())
                    for i in build.items
                ),
                (
                    rules.DefectEvidence(s.defect.key, s.defect.title, s.defect.severity)
                    for s in self.standings(build)
                    if s.standing.unresolved
                ),
            )
        return self._decisions[build.id]


def load(session: Session) -> Snapshot:
    """The current snapshot, reusing the cached one when nothing has changed."""
    version = session.scalar(select(func.max(Event.id))) or 0
    if in_write_transaction():
        # May include uncommitted rows, so it is neither read from nor added to the cache.
        return _build(session, version)
    cache = current_app.extensions.setdefault("buildguard.snapshot", {})
    found = cache.get("current")
    if found is None or found.version != version:
        found = cache["current"] = _build(session, version)
    return found


def _build(session: Session, version: int) -> Snapshot:
    projects = {pid: name for pid, name in session.execute(select(Project.id, Project.name))}

    latest = (
        select(Attempt.item_id, func.max(Attempt.sequence).label("sequence"))
        .group_by(Attempt.item_id)
        .subquery()
    )
    corrected = (
        select(Correction.attempt_id, func.max(Correction.id).label("id"))
        .group_by(Correction.attempt_id)
        .subquery()
    )
    current: dict[int, CurrentResult] = {}
    for row in session.execute(
        select(
            Attempt.item_id,
            Attempt.id,
            Attempt.sequence,
            Attempt.result,
            Attempt.notes,
            Attempt.recorded_at,
            Correction.result,
            Correction.notes,
        )
        .join(
            latest,
            (latest.c.item_id == Attempt.item_id) & (latest.c.sequence == Attempt.sequence),
        )
        .outerjoin(corrected, corrected.c.attempt_id == Attempt.id)
        .outerjoin(Correction, Correction.id == corrected.c.id)
    ):
        item_id, attempt_id, sequence, result, notes, at, fixed, fixed_notes = row
        current[item_id] = CurrentResult(
            attempt_id,
            sequence,
            fixed or result,
            fixed_notes if fixed else notes,
            at,
            bool(fixed),
        )

    items: dict[int, list[ItemRecord]] = defaultdict(list)
    for row in session.execute(
        select(
            ChecklistItem.build_id,
            ChecklistItem.id,
            ChecklistItem.case_code,
            ChecklistItem.title,
            ChecklistItem.short,
            ChecklistItem.priority,
            ChecklistItem.required,
            ChecklistItem.steps,
            ChecklistItem.expected,
        ).order_by(ChecklistItem.case_code)
    ):
        items[row[0]].append(ItemRecord(*row[1:], current.get(row[1])))

    approvals = {
        build_id: revision
        for build_id, revision in session.execute(
            select(Approval.build_id, func.max(Approval.revision))
            .where(Approval.revoked_at.is_(None))
            .group_by(Approval.build_id)
        )
    }
    ever = set(session.scalars(select(Approval.build_id).distinct()))

    builds = [
        BuildRecord(
            id=b.id,
            project=projects[b.project_id],
            number=b.number,
            branch=b.branch,
            commit_hash=b.commit_hash,
            platform=b.platform,
            configuration=b.configuration,
            release_notes=b.release_notes,
            created_at=b.created_at,
            revision=b.revision,
            artifact_path=b.artifact_path,
            artifact_fingerprint=b.artifact_fingerprint,
            artifact_files=b.artifact_files,
            artifact_bytes=b.artifact_bytes,
            items=tuple(items[b.id]),
            signed_off=approvals.get(b.id) == b.revision,
            ever_signed_off=b.id in ever,
        )
        for b in session.execute(select(Build.__table__))
    ]

    observations: dict[int, list[ObservationRecord]] = defaultdict(list)
    for row in session.execute(
        select(
            Observation.defect_id,
            Observation.build_id,
            Observation.case_code,
            Observation.outcome,
            Observation.notes,
            Observation.recorded_at,
        ).order_by(Observation.id)
    ):
        observations[row[0]].append(ObservationRecord(*row[1:]))
    defects = [
        DefectRecord(
            **{k: v for k, v in d._mapping.items() if k != "project_id"},
            project=projects[d.project_id],
            observations=tuple(observations[d.id]),
        )
        for d in session.execute(select(Defect.__table__))
    ]
    return Snapshot(builds, defects, version)
