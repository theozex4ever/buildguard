"""Release decision rules.

Pure functions only: no storage, clock or request state. ``evaluate`` mirrors the
release decision table in BuildGuard_AGENT_PLAN.md section 3. The first matching
row determines readiness; every applicable reason is returned.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

RESULTS = ("Pass", "Fail", "Blocked")
REASON_REQUIRED = ("Fail", "Blocked")
PENDING = "Pending"

CONFIGURATION_ERROR = "Configuration error"
BLOCKED = "Blocked"
TESTING = "Testing"
READY_WITH_WARNINGS = "Ready with warnings"
READY = "Ready"
READINESS = (PENDING, TESTING, BLOCKED, READY_WITH_WARNINGS, READY, CONFIGURATION_ERROR)

CRITICAL = "Critical"
SEVERITIES = (CRITICAL, "Major", "Minor", "Cosmetic")
PRIORITIES = ("Urgent", "High", "Medium", "Low")

OPEN = "Open"
IN_PROGRESS = "In Progress"
READY_FOR_VERIFICATION = "Ready for Verification"
VERIFIED = "Verified"
REOPENED = "Reopened"
CLOSED = "Closed"
STATUSES = (OPEN, IN_PROGRESS, READY_FOR_VERIFICATION, VERIFIED, REOPENED, CLOSED)
SETTLED = (VERIFIED, CLOSED)

DUPLICATE = "Duplicate"
CANNOT_REPRODUCE = "Cannot Reproduce"
DISPOSITIONS = (DUPLICATE, "As Designed", CANNOT_REPRODUCE, "Environment Issue")

# Observation outcomes. The first two are evidence of the problem.
REPORTED = "reported"
REPRODUCED = "reproduced"
FIX_VERIFIED = "verified"

# Statuses a tester may set directly. Verified and Reopened need an observation.
MOVES = {
    OPEN: (IN_PROGRESS, READY_FOR_VERIFICATION),
    REOPENED: (IN_PROGRESS, READY_FOR_VERIFICATION),
    IN_PROGRESS: (READY_FOR_VERIFICATION,),
    READY_FOR_VERIFICATION: (IN_PROGRESS,),
    VERIFIED: (CLOSED,),
    CLOSED: (),
}


@dataclass(frozen=True)
class ItemEvidence:
    """One checklist item and its effective attempt results, oldest first."""

    code: str
    required: bool
    results: tuple[str, ...] = ()

    @property
    def current(self) -> str:
        return self.results[-1] if self.results else PENDING


@dataclass(frozen=True)
class DefectEvidence:
    """One defect that is unresolved on the build being evaluated."""

    key: str
    title: str
    severity: str


@dataclass(frozen=True)
class Reason:
    """Why a build is not simply Ready. ``code`` is a case code or defect key."""

    kind: str
    code: str | None
    message: str


@dataclass(frozen=True)
class Counts:
    required: int = 0
    passed: int = 0
    failed: int = 0
    blocked: int = 0
    pending: int = 0


@dataclass(frozen=True)
class Decision:
    readiness: str
    reasons: tuple[Reason, ...]
    counts: Counts = field(default_factory=Counts)

    @property
    def eligible(self) -> bool:
        return self.readiness in (READY, READY_WITH_WARNINGS)

    @property
    def needs_acknowledgement(self) -> bool:
        return self.readiness == READY_WITH_WARNINGS

    def _of(self, *kinds: str) -> tuple[Reason, ...]:
        return tuple(r for r in self.reasons if r.kind in kinds)

    @property
    def blockers(self) -> tuple[Reason, ...]:
        return self._of("critical-defect", "fail", "blocked", "no-checks", "no-required-checks")

    @property
    def pending(self) -> tuple[Reason, ...]:
        return self._of("pending")

    @property
    def warnings(self) -> tuple[Reason, ...]:
        return self._of("optional-fail", "optional-blocked", "defect")


def evaluate(items: Iterable[ItemEvidence], defects: Iterable[DefectEvidence] = ()) -> Decision:
    items = list(items)
    defects = list(defects)
    for item in items:
        for result in item.results:
            if result not in RESULTS:
                raise ValueError(f"Unknown result {result!r} on {item.code}")
    for defect in defects:
        if defect.severity not in SEVERITIES:
            raise ValueError(f"Unknown severity {defect.severity!r} on {defect.key}")

    required = [i for i in items if i.required]
    failed = [i for i in required if i.current == "Fail"]
    stopped = [i for i in required if i.current == "Blocked"]
    untested = [i for i in required if i.current == PENDING]
    counts = Counts(
        required=len(required),
        passed=len(required) - len(failed) - len(stopped) - len(untested),
        failed=len(failed),
        blocked=len(stopped),
        pending=len(untested),
    )

    blockers = (
        [
            Reason("critical-defect", d.key, f"{d.key} is an unresolved Critical defect")
            for d in defects
            if d.severity == CRITICAL
        ]
        + [Reason("fail", i.code, f"Required check {i.code} failed") for i in failed]
        + [Reason("blocked", i.code, f"Required check {i.code} is blocked") for i in stopped]
    )
    pending = [
        Reason("pending", i.code, f"Required check {i.code} has no attempt") for i in untested
    ]
    warnings = [
        Reason(f"optional-{i.current.lower()}", i.code, f"Optional check {i.code} is {i.current}")
        for i in items
        if not i.required and i.current in REASON_REQUIRED
    ] + [
        Reason("defect", d.key, f"{d.key} is unresolved: {d.title} ({d.severity})")
        for d in defects
        if d.severity != CRITICAL
    ]

    if not required:
        reason = (
            Reason("no-required-checks", None, "The checklist has no required checks")
            if items
            else Reason("no-checks", None, "The checklist is empty")
        )
        return Decision(CONFIGURATION_ERROR, (reason, *blockers, *warnings), counts)
    if blockers:
        return Decision(BLOCKED, tuple(blockers + pending + warnings), counts)
    if not any(i.results for i in items):
        return Decision(PENDING, tuple(pending + warnings), counts)
    if pending:
        return Decision(TESTING, tuple(pending + warnings), counts)
    if warnings:
        return Decision(READY_WITH_WARNINGS, tuple(warnings), counts)
    return Decision(READY, (), counts)


# ------------------------------------------------------------ defect standing


@dataclass(frozen=True)
class Standing:
    """How one defect stands on one build."""

    carried: bool  # applies here only because an earlier build has it
    outcome: str  # latest applicable observation
    from_number: int  # build number of that observation
    dispositioned: bool
    unresolved: bool


def is_dispositioned(severity: str, disposition: str | None) -> bool:
    """A Critical report that nobody can reproduce is still a blocker."""
    if not disposition:
        return False
    return not (disposition == CANNOT_REPRODUCE and severity == CRITICAL)


def standing(
    severity: str,
    disposition: str | None,
    observations: Sequence[tuple[int, str]],
    build_number: int,
) -> Standing | None:
    """How a defect stands on a build, or None when it does not apply.

    ``observations`` are (build number, outcome) pairs, oldest first, limited to
    builds with the same project, platform and configuration. Only evidence from
    this build or earlier ones counts, so a fix verified on 1048 never clears 1047.
    """
    latest: tuple[int, str] | None = None
    for number, outcome in observations:
        if number <= build_number and (latest is None or number >= latest[0]):
            latest = (number, outcome)
    if latest is None:
        return None
    number, outcome = latest
    carried = number != build_number
    dispositioned = is_dispositioned(severity, disposition)
    unresolved = not dispositioned and outcome != FIX_VERIFIED
    if carried and not (unresolved and severity == CRITICAL):
        return None
    return Standing(carried, outcome, number, dispositioned, unresolved)


# ----------------------------------------------------------------- comparison

COMPARISON_GROUPS = (
    ("new-failure", "New failures"),
    ("persistent", "Persistent failures"),
    ("newly-blocked", "Newly blocked"),
    ("still-blocked", "Still blocked"),
    ("fixed", "Fixed checks"),
    ("newly-passing", "Newly passing"),
    ("untested", "Untested"),
    ("unchanged", "Unchanged passes"),
)


def comparison_group(before: str, after: str) -> str:
    if after == PENDING:
        return "untested"
    if after == "Fail":
        return "persistent" if before == "Fail" else "new-failure"
    if after == "Blocked":
        return "still-blocked" if before == "Blocked" else "newly-blocked"
    if before == "Pass":
        return "unchanged"
    return "fixed" if before == "Fail" else "newly-passing"
