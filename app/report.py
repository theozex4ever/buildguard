"""Shareable Markdown summary of one build, ready to paste into chat or a ticket."""

from __future__ import annotations

from app.services.pages import BuildPage
from app.web import format_utc


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|") or "—"


def markdown(page: BuildPage) -> str:
    build, decision = page.build, page.decision
    counts = decision.counts
    lines = [
        f"# {build.project} build {build.number}, {build.target}",
        "",
        f"**{decision.readiness}.** {counts.passed} of {counts.required} required checks passed.",
        "",
        f"- Branch: `{build.branch}`" + (f" at `{build.commit_hash}`" if build.commit_hash else ""),
        f"- Registered: {format_utc(build.created_at)}",
        f"- Evidence revision: {build.revision}",
    ]
    if build.artifact_fingerprint:
        lines.append(f"- Export SHA-256: `{build.artifact_fingerprint}`")
    approval = page.current_approval
    if approval:
        lines.append(
            f"- QA sign-off: {format_utc(approval.approved_at)} at revision {approval.revision}"
        )
        lines += [f"  - Acknowledged: {w}" for w in approval.acknowledged_warnings]
    else:
        lines.append("- QA sign-off: none for this revision")
    blockers = [r.message for r in decision.blockers]
    if blockers:
        lines += ["", "## Blocking sign-off", "", *(f"- {m}" for m in blockers)]
    lines += [
        "",
        "## Checks",
        "",
        "| Check | Required | Result | Attempts | Note |",
        "|---|---|---|---:|---|",
    ]
    for item in page.items:
        note = item.current.notes if item.current else ""
        lines.append(
            f"| {item.code} {_cell(item.title)} | {'Yes' if item.required else 'No'} "
            f"| {item.result} | {len(item.attempts)} | {_cell(note)} |"
        )
    if page.standings:
        lines += ["", "## Defects on this build", ""]
        for s in page.standings:
            state = (
                "unresolved"
                if s.standing.unresolved
                else s.defect.disposition.lower()
                if s.standing.dispositioned
                else "verified on this build"
            )
            lines.append(f"- {s.defect.key} {s.defect.title} ({s.defect.severity}, {state})")
    lines += [
        "",
        "_QA sign-off records an assessment of this build. It doesn’t authorize a release._",
        "",
    ]
    return "\n".join(lines)
