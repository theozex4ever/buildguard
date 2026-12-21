"""Release decision rules.

Pure functions only: no storage, clock or request state. ``evaluate`` mirrors the
release decision table in BuildGuard_AGENT_PLAN.md section 3 and the M0 prototype's
rules.js. The first matching row determines readiness; every applicable reason
is returned. Defect-based rows arrive with defects in M4.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

RESULTS = ("Pass", "Fail", "Blocked")
PENDING = "Pending"

CONFIGURATION_ERROR = "Configuration error"
BLOCKED = "Blocked"
TESTING = "Testing"
READY_WITH_WARNINGS = "Ready with warnings"
READY = "Ready"
READINESS = (PENDING, TESTING, BLOCKED, READY_WITH_WARNINGS, READY, CONFIGURATION_ERROR)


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
class Reason:
    kind: str
    code: str | None
    message: str


@dataclass(frozen=True)
class Decision:
    readiness: str
    reasons: tuple[Reason, ...]

    @property
    def eligible(self) -> bool:
        return self.readiness in (READY, READY_WITH_WARNINGS)

    @property
    def needs_acknowledgement(self) -> bool:
        return self.readiness == READY_WITH_WARNINGS

    @property
    def warnings(self) -> tuple[Reason, ...]:
        return tuple(r for r in self.reasons if r.kind.startswith("optional-"))


def evaluate(items: Iterable[ItemEvidence]) -> Decision:
    items = list(items)
    for item in items:
        for result in item.results:
            if result not in RESULTS:
                raise ValueError(f"Unknown result {result!r} on {item.code}")

    if not items:
        return Decision(CONFIGURATION_ERROR, (Reason("no-checks", None, "The checklist is empty"),))
    required = [i for i in items if i.required]
    if not required:
        reason = Reason("no-required-checks", None, "The checklist has no required checks")
        return Decision(CONFIGURATION_ERROR, (reason,))

    optional = [i for i in items if not i.required]
    blockers = [
        Reason("fail", i.code, f"Required check {i.code} failed")
        for i in required
        if i.current == "Fail"
    ] + [
        Reason("blocked", i.code, f"Required check {i.code} is blocked")
        for i in required
        if i.current == "Blocked"
    ]
    pending = [
        Reason("pending", i.code, f"Required check {i.code} has no attempt")
        for i in required
        if i.current == PENDING
    ]
    warnings = [
        Reason(f"optional-{i.current.lower()}", i.code, f"Optional check {i.code} is {i.current}")
        for i in optional
        if i.current in ("Fail", "Blocked")
    ]

    if blockers:
        return Decision(BLOCKED, tuple(blockers + pending + warnings))
    if not any(i.results for i in items):
        return Decision(PENDING, tuple(pending))
    if pending:
        return Decision(TESTING, tuple(pending + warnings))
    if warnings:
        return Decision(READY_WITH_WARNINGS, tuple(warnings))
    return Decision(READY, ())
