"""Read side: what each page, report and API response shows."""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select

from app import rules
from app.db import reading
from app.models import (
    Approval,
    Attempt,
    ChecklistItem,
    Correction,
    Event,
)
from app.services import evidence as evidence_service
from app.services import snapshot
from app.services.common import MAX_INTEGER, Conflict, NotFound, storable
from app.services.snapshot import (
    BuildRecord,
    DefectRecord,
    DefectStanding,
    ItemRecord,
    Snapshot,
)

EVENT_TYPES = ("build", "result", "defect", "signoff")


def workspace() -> Snapshot:
    with reading() as session:
        return snapshot.load(session)


def _build(snap: Snapshot, build_id: int) -> BuildRecord:
    build = snap.builds.get(build_id)
    if build is None:
        raise NotFound("build-not-found", f"Build {build_id} does not exist.")
    return build


# ------------------------------------------------------------------ builds


@dataclass(frozen=True)
class BuildRow:
    build: BuildRecord
    decision: rules.Decision

    def __getattr__(self, name):
        return getattr(self.build, name)

    @property
    def readiness(self) -> str:
        return self.decision.readiness


def list_builds(q: str = "", platform: str = "", readiness: str = "") -> list[BuildRow]:
    """Newest first with ID tie-breaker. Searches number or branch."""
    snap = workspace()
    term = q.strip().lower()
    return [
        BuildRow(b, snap.decision(b))
        for b in snap.newest_builds
        if (not term or term in str(b.number) or term in b.branch.lower())
        and (not platform or b.platform == platform)
        and (not readiness or snap.decision(b).readiness == readiness)
    ]


def _problem(item: ItemRecord) -> str:
    said = "failed" if item.result == "Fail" else "couldn’t be run"
    note = item.current.notes if item.current else ""
    return f"{item.title}: {said}. {note}".strip()


@dataclass(frozen=True)
class NextAction:
    """The single most useful thing to do on a build right now."""

    kind: str  # verify, check, defect, signoff or open
    label: str
    why: str
    code: str | None = None  # case code or defect key


def next_action(snap: Snapshot, build: BuildRecord) -> NextAction:
    decision = snap.decision(build)
    critical = [r for r in decision.blockers if r.kind == "critical-defect"]
    if critical:
        first = snap.standing(snap.defects[critical[0].code], build)
        if first.standing.carried:
            return NextAction(
                "verify",
                f"Verify {first.defect.key} on this build",
                f"Carried from Build {first.from_build.number}. It blocks sign-off until "
                "someone verifies the fix here.",
                first.defect.key,
            )
    failed = next((r for r in decision.blockers if r.kind in ("fail", "blocked")), None)
    if failed:
        item = build.item(failed.code)
        return NextAction("check", f"Review {item.code}", _problem(item), item.code)
    if critical:
        defect = snap.defects[critical[0].code]
        return NextAction("defect", f"Review {defect.key}", f"{defect.title}.", defect.key)
    if decision.pending:
        item = build.item(decision.pending[0].code)
        return NextAction(
            "check",
            f"Continue with {item.code}",
            f"{item.title} is the next required check without a result.",
            item.code,
        )
    if decision.eligible and not build.signed_off:
        count = len(decision.warnings)
        why = (
            f"{count} warning{'s' if count != 1 else ''} to acknowledge first."
            if count
            else "Every required check has passed."
        )
        return NextAction("signoff", "Review sign-off", why)
    return NextAction("open", "Open build", "This build is signed off at its current revision.")


@dataclass(frozen=True)
class CorrectionView:
    result: str
    notes: str
    reason: str
    recorded_at: datetime


@dataclass(frozen=True)
class AttemptView:
    sequence: int
    recorded_result: str
    recorded_notes: str
    recorded_at: datetime
    corrections: tuple[CorrectionView, ...]
    evidence: tuple[evidence_service.EvidenceView, ...]

    @property
    def result(self) -> str:
        return self.corrections[-1].result if self.corrections else self.recorded_result

    @property
    def notes(self) -> str:
        return self.corrections[-1].notes if self.corrections else self.recorded_notes


@dataclass(frozen=True)
class ItemView:
    item: ItemRecord
    attempts: tuple[AttemptView, ...]
    earlier: tuple[tuple[BuildRecord, ItemRecord], ...]  # results on earlier comparable builds
    defects: tuple[DefectRecord, ...]  # tied to this check and applicable or seen here
    needs_report: bool  # a current failure with no unresolved defect linked

    def __getattr__(self, name):
        return getattr(self.item, name)


@dataclass(frozen=True)
class ApprovalView:
    id: int
    revision: int
    approved_at: datetime
    acknowledged_warnings: list[str]
    current: bool
    revoked_at: datetime | None
    revocation_reason: str | None


@dataclass(frozen=True)
class EventView:
    id: int
    at: datetime
    type: str
    title: str
    detail: str | None
    case_code: str | None
    result: str | None
    build: BuildRecord | None
    defect: DefectRecord | None


def _events(session, snap: Snapshot, *where, limit: int, offset: int = 0) -> list[EventView]:
    query = select(Event).where(*where).order_by(Event.id.desc()).limit(limit).offset(offset)
    return [
        EventView(
            e.id,
            e.at,
            e.type,
            e.title,
            e.detail,
            e.case_code,
            e.result,
            snap.builds.get(e.build_id),
            snap.defects_by_id.get(e.defect_id),
        )
        for e in session.scalars(query)
    ]


@dataclass(frozen=True)
class BuildPage:
    snap: Snapshot
    build: BuildRecord
    decision: rules.Decision
    action: NextAction
    items: tuple[ItemView, ...]
    standings: tuple[DefectStanding, ...]
    approvals: tuple[ApprovalView, ...]  # oldest first
    earlier: list[BuildRecord]
    linkable: tuple[DefectRecord, ...]  # open defects a failure here can be linked to
    events: list[EventView]
    event_count: int

    def __getattr__(self, name):
        return getattr(self.build, name)

    @property
    def current_approval(self) -> ApprovalView | None:
        return next((a for a in self.approvals if a.current), None)

    def item(self, code: str) -> ItemView | None:
        return next((i for i in self.items if i.code == code), None)


def _attempts(session, build: BuildRecord) -> dict[int, tuple[AttemptView, ...]]:
    rows = session.scalars(
        select(Attempt)
        .join(ChecklistItem, ChecklistItem.id == Attempt.item_id)
        .where(ChecklistItem.build_id == build.id)
        .order_by(Attempt.item_id, Attempt.sequence)
    ).all()
    ids = [a.id for a in rows]
    corrections: dict[int, list[CorrectionView]] = defaultdict(list)
    if ids:
        for c in session.scalars(
            select(Correction).where(Correction.attempt_id.in_(ids)).order_by(Correction.id)
        ):
            corrections[c.attempt_id].append(
                CorrectionView(c.result, c.notes, c.reason, c.recorded_at)
            )
    files = evidence_service.for_owner(session, attempt_ids=ids)
    grouped: dict[int, list[AttemptView]] = defaultdict(list)
    for a in rows:
        grouped[a.item_id].append(
            AttemptView(
                a.sequence,
                a.result,
                a.notes,
                a.recorded_at,
                tuple(corrections[a.id]),
                tuple(files.get(a.id, ())),
            )
        )
    return {item_id: tuple(found) for item_id, found in grouped.items()}


def _approvals(session, build: BuildRecord) -> tuple[ApprovalView, ...]:
    return tuple(
        ApprovalView(
            a.id,
            a.revision,
            a.approved_at,
            json.loads(a.acknowledged_warnings),
            a.revoked_at is None and a.revision == build.revision,
            a.revoked_at,
            a.revocation_reason,
        )
        for a in session.scalars(
            select(Approval).where(Approval.build_id == build.id).order_by(Approval.id)
        )
    )


def get_build(build_id: int, event_limit: int = 8) -> BuildPage:
    with reading() as session:
        snap = snapshot.load(session)
        build = _build(snap, build_id)
        attempts = _attempts(session, build)
        earlier = snap.earlier(build)
        standings = snap.standings(build)
        unresolved = {s.defect.id for s in standings if s.standing.unresolved}
        applicable = {s.defect.id for s in standings}
        items = []
        for item in build.items:
            seen_here = {
                d.id: d
                for d in snap.defects.values()
                if any(o.build_id == build.id and o.case_code == item.code for o in d.observations)
            }
            linked = {
                **seen_here,
                **{
                    s.defect.id: s.defect
                    for s in standings
                    if s.defect.case_code == item.code and s.defect.id in applicable
                },
            }
            before = tuple(
                (b, i)
                for b in earlier
                if (i := b.item(item.code)) is not None and i.current is not None
            )
            items.append(
                ItemView(
                    item,
                    attempts.get(item.id, ()),
                    before[:4],
                    tuple(sorted(linked.values(), key=lambda d: d.key)),
                    item.result == "Fail" and not (seen_here.keys() & unresolved),
                )
            )
        return BuildPage(
            snap=snap,
            build=build,
            decision=snap.decision(build),
            action=next_action(snap, build),
            items=tuple(items),
            standings=standings,
            approvals=_approvals(session, build),
            earlier=earlier,
            linkable=tuple(
                d for d in snap.recent_defects if d.project == build.project and not d.disposition
            ),
            events=_events(session, snap, Event.build_id == build_id, limit=event_limit),
            event_count=session.scalar(
                select(func.count()).select_from(Event).where(Event.build_id == build_id)
            ),
        )


def carried_blockers(project: str, platform: str, configuration: str, number: int | None = None):
    """Unresolved Critical defects a new build would inherit, before it is registered."""
    snap = workspace()
    found = snap.line_standings((project, platform, configuration), number or 2**63)
    return [s for s in found if s.standing.unresolved and s.standing.carried]


# ---------------------------------------------------------------- overview


@dataclass(frozen=True)
class Overview:
    snap: Snapshot
    latest: BuildRow | None
    action: NextAction | None
    trail: list[BuildRecord]  # latest build and earlier comparable ones
    critical: tuple[DefectRecord, ...]
    waiting: list[BuildRow]
    eligible: list[BuildRow]
    events: list[EventView]


def overview() -> Overview:
    with reading() as session:
        snap = snapshot.load(session)
        rows = [BuildRow(b, snap.decision(b)) for b in snap.newest_builds]
        latest = rows[0] if rows else None
        return Overview(
            snap=snap,
            latest=latest,
            action=next_action(snap, latest.build) if latest else None,
            trail=[latest.build, *snap.earlier(latest.build)[:4]] if latest else [],
            critical=snap.open_critical,
            waiting=[r for r in rows if r.readiness in (rules.PENDING, rules.TESTING)],
            eligible=[r for r in rows if r.decision.eligible and not r.build.signed_off],
            events=_events(session, snap, limit=7),
        )


# ----------------------------------------------------------------- defects


def list_defects(
    q: str = "", status: str = "", severity: str = "", priority: str = "", build: str = ""
) -> list[DefectRecord]:
    """Last updated first. ``status`` also accepts ``unresolved``."""
    words = q.lower().split()

    def mentions(d: DefectRecord) -> bool:
        text = f"{d.key} {d.title} {d.steps} {d.expected} {d.actual}".lower()
        return all(word in text for word in words)

    return [
        d
        for d in workspace().recent_defects
        if mentions(d)
        and (not status or (not d.settled if status == "unresolved" else d.status == status))
        and (not severity or d.severity == severity)
        and (not priority or d.priority == priority)
        and (not build or str(d.origin_build_id) == build)
    ]


@dataclass(frozen=True)
class DefectPage:
    snap: Snapshot
    defect: DefectRecord
    origin: BuildRecord
    origin_attempt: int | None  # sequence of the attempt the report came from
    claimed: BuildRecord | None
    duplicate_of: DefectRecord | None
    duplicates: tuple[DefectRecord, ...]
    effects: list[tuple[BuildRecord, DefectStanding]]  # by build number
    candidates: list[BuildRecord]  # builds an observation can be recorded on
    later: list[BuildRecord]  # builds newer than the last one with the problem, newest first
    last_seen: BuildRecord
    evidence: list[evidence_service.EvidenceView]
    events: list[EventView]
    moves: tuple[str, ...]

    def __getattr__(self, name):
        return getattr(self.defect, name)


def _with_duplicates(snap: Snapshot, defect: DefectRecord) -> list[DefectRecord]:
    """The report and everything closed as a duplicate of it, directly or through another."""
    found = [defect]
    for report in found:
        found += [d for d in snap.defects.values() if d.duplicate_of_id == report.id]
    return found


def get_defect(key: str) -> DefectPage:
    with reading() as session:
        snap = snapshot.load(session)
        defect = snap.defects.get(key)
        if defect is None:
            raise NotFound("defect-not-found", f"Defect {key} does not exist.")
        origin = snap.builds[defect.origin_build_id]
        duplicates = tuple(d for d in snap.defects.values() if d.duplicate_of_id == defect.id)
        seen = [
            snap.builds[o.build_id]
            for report in _with_duplicates(snap, defect)
            for o in report.observations
            if o.outcome != rules.FIX_VERIFIED and snap.builds[o.build_id].line == origin.line
        ]
        last_seen = max(seen, key=lambda b: b.number)
        # Any target: the problem may turn up on a platform where nobody has reported it.
        candidates = [b for b in snap.newest_builds if b.project == origin.project]
        effects = [
            (b, s)
            for b in sorted(snap.builds.values(), key=lambda b: (b.number, b.id))
            if (s := snap.standing(defect, b))
        ]
        return DefectPage(
            snap=snap,
            defect=defect,
            origin=origin,
            origin_attempt=session.scalar(
                select(Attempt.sequence).where(Attempt.id == defect.origin_attempt_id)
            )
            if defect.origin_attempt_id
            else None,
            claimed=snap.builds.get(defect.claimed_build_id),
            duplicate_of=snap.defects_by_id.get(defect.duplicate_of_id),
            duplicates=duplicates,
            effects=effects,
            candidates=candidates,
            later=list(reversed(snap.later(last_seen))),
            last_seen=last_seen,
            evidence=evidence_service.for_owner(session, defect_id=defect.id).get(defect.id, []),
            events=_events(session, snap, Event.defect_id == defect.id, limit=50),
            moves=() if defect.disposition else rules.MOVES[defect.status],
        )


# ----------------------------------------------------------------- compare


@dataclass(frozen=True)
class ComparisonRow:
    code: str
    title: str
    before: ItemRecord
    after: ItemRecord


@dataclass(frozen=True)
class ComparisonGroup:
    id: str
    title: str
    rows: list[ComparisonRow] = field(default_factory=list)


@dataclass(frozen=True)
class DefectChange:
    defect: DefectRecord
    before: rules.Standing | None
    after: rules.Standing | None

    @property
    def changed(self) -> bool:
        def state(s):
            return None if s is None else s.unresolved

        return state(self.before) != state(self.after)


@dataclass(frozen=True)
class Comparison:
    base: BuildRecord
    target: BuildRecord
    base_decision: rules.Decision
    target_decision: rules.Decision
    groups: list[ComparisonGroup]  # every group, including empty ones
    defects: list[DefectChange]

    def group(self, group_id: str) -> ComparisonGroup:
        return next(g for g in self.groups if g.id == group_id)


def compare(base_id: int, target_id: int) -> Comparison:
    """Matching case codes on two builds with the same project, platform and configuration."""
    snap = workspace()
    base, target = _build(snap, base_id), _build(snap, target_id)
    if base.line != target.line or base.id == target.id:
        raise Conflict(
            "not-comparable",
            "Choose two different builds with the same project, platform and configuration.",
        )
    rows: dict[str, list[ComparisonRow]] = defaultdict(list)
    for after in target.items:
        before = base.item(after.code)
        if before:
            rows[rules.comparison_group(before.result, after.result)].append(
                ComparisonRow(after.code, after.title, before, after)
            )
    before_standings = {s.defect.key: s.standing for s in snap.standings(base)}
    after_standings = {s.defect.key: s.standing for s in snap.standings(target)}
    return Comparison(
        base=base,
        target=target,
        base_decision=snap.decision(base),
        target_decision=snap.decision(target),
        groups=[ComparisonGroup(g, title, rows[g]) for g, title in rules.COMPARISON_GROUPS],
        defects=[
            DefectChange(snap.defects[k], before_standings.get(k), after_standings.get(k))
            for k in sorted(before_standings.keys() | after_standings.keys())
        ],
    )


# ---------------------------------------------------------------- activity


@dataclass(frozen=True)
class ActivityPage:
    events: list[EventView]
    total: int


def activity(
    build_id: int | None = None, event_type: str = "", limit: int = 40, offset: int = 0
) -> ActivityPage:
    if build_id and not storable(build_id):
        return ActivityPage([], 0)
    offset = min(max(offset, 0), MAX_INTEGER)
    with reading() as session:
        snap = snapshot.load(session)
        where = []
        if build_id:
            where.append(Event.build_id == build_id)
        if event_type:
            where.append(Event.type == event_type)
        return ActivityPage(
            _events(session, snap, *where, limit=limit, offset=offset),
            session.scalar(select(func.count()).select_from(Event).where(*where)),
        )


# --------------------------------------------------------------- live state


def build_revision(build_id: int) -> int:
    snap = workspace()
    return _build(snap, build_id).revision


def version() -> int:
    with reading() as session:
        return session.scalar(select(func.max(Event.id))) or 0
