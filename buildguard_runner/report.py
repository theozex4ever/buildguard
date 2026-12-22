"""Notes, evidence log and local diagnostics for one run."""

from __future__ import annotations

import json
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

from buildguard_runner.launcher import LaunchPlan, Outcome
from buildguard_runner.logs import printable


def default_diagnostics() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state) / "buildguard-runner"


class Run:
    """Identity and files of one run. Diagnostics stay outside the export."""

    def __init__(self, build: dict, plan: LaunchPlan, diagnostics: Path):
        self.id = secrets.token_hex(6)
        self.build = build
        self.plan = plan
        self.started = datetime.now(UTC)
        self.folder = diagnostics / f"{self.started:%Y%m%dT%H%M%SZ}-{self.id}"
        self.folder.mkdir(parents=True)
        self.evidence_name = f"launch-{self.id}.log"

    def notes(self, outcome: Outcome) -> str:
        lines = [f"Automated launch check: {outcome.summary}"]
        if outcome.matched_line:
            lines.append(f"Signal line: {outcome.matched_line.strip()[:200]}")
        if outcome.result == "Fail":
            for capture in outcome.captures:
                last = capture.last_lines()
                heading = f"Last lines of {capture.label}:"
                lines += [heading, *last] if last else [f"No {capture.label} text was captured."]
        lines.append(f"Runner run {self.id}")
        return printable("\n".join(lines))

    def log(self, outcome: Outcome) -> bytes:
        plan = self.plan
        parts = [
            f"BuildGuard runner {self.id}",
            f"Started: {self.started:%Y-%m-%d %H:%M:%S} UTC",
            f"Build: {self.build.get('build_number')} (ID {self.build['id']})",
            f"Export SHA-256: {plan.fingerprint}",
            f"Command: {json.dumps([plan.executable, *plan.args], ensure_ascii=False)}",
            f"Readiness pattern: {plan.pattern.pattern}",
            f"Result: {outcome.result}. {outcome.summary}",
        ]
        for capture in outcome.captures:
            parts += ["", f"===== {capture.label} =====", capture.text()]
        return "\n".join(parts).encode("utf-8", "replace")

    def save(self, outcome: Outcome | None, submission: dict) -> None:
        plan = self.plan
        record = {
            "run_id": self.id,
            "started_at": self.started.isoformat(),
            "build_id": self.build["id"],
            "build_number": self.build.get("build_number"),
            "export": str(plan.export),
            "fingerprint": plan.fingerprint,
            "executable": plan.executable,
            "arguments": list(plan.args),
            "ready_pattern": plan.pattern.pattern,
            "timeout_seconds": plan.timeout,
            "settle_seconds": plan.settle,
            "log_file": plan.log_file,
            "outcome": None,
            "submission": submission,
        }
        if outcome:
            record["outcome"] = {
                "result": outcome.result,
                "kind": outcome.kind,
                "summary": outcome.summary,
                "exit_code": outcome.exit_code,
                "elapsed_seconds": round(outcome.elapsed, 3),
                "ready_after_seconds": outcome.ready_after and round(outcome.ready_after, 3),
                "matched_line": outcome.matched_line,
            }
            (self.folder / "launch.log").write_bytes(self.log(outcome))
        (self.folder / "run.json").write_text(json.dumps(record, indent=2) + "\n")
