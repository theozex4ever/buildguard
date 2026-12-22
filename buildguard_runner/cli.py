"""Command line for checking a local export and recording its launch.

Exit codes: 0 pass, 1 fail recorded, 2 usage, 3 blocked recorded, 4 fingerprint
mismatch, 5 server or API problem, 130 interrupted.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import signal
import sys
from pathlib import Path

from buildguard_runner.client import CASE_CODE, ApiError, Client, NoAnswer
from buildguard_runner.fingerprint import FingerprintError, fingerprint
from buildguard_runner.launcher import (
    ExportChanged,
    Interrupted,
    LaunchPlan,
    Outcome,
    UnsafePath,
    launch,
    missing_prerequisite,
    resolve_inside,
)
from buildguard_runner.report import Run, default_diagnostics
from buildguard_runner.submit import (
    SubmissionError,
    artifact_of,
    launch_item,
    submit_result,
    upload_evidence,
)

PASS, FAIL, USAGE, BLOCKED, MISMATCH, SERVER, INTERRUPTED = 0, 1, 2, 3, 4, 5, 130
RESULT_CODES = {"Pass": PASS, "Fail": FAIL, "Blocked": BLOCKED}


class UsageError(Exception):
    pass


class Mismatch(Exception):
    pass


def _seconds(minimum_exclusive: bool):
    def parse(text: str) -> float:
        value = float(text)
        if not math.isfinite(value) or value < 0 or (minimum_exclusive and value == 0):
            raise argparse.ArgumentTypeError("use a positive number of seconds")
        return value

    return parse


def _pattern(text: str) -> re.Pattern:
    try:
        pattern = re.compile(text)
    except re.error as exc:
        raise argparse.ArgumentTypeError(f"invalid regular expression: {exc}") from exc
    if pattern.search(""):
        raise argparse.ArgumentTypeError("this pattern matches empty text, so it proves nothing")
    return pattern


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="buildguard-runner",
        description="Verify that a registered local export launches.",
        epilog="Exit codes: 0 pass, 1 fail recorded, 2 usage, 3 blocked recorded, "
        "4 fingerprint mismatch, 5 server problem, 130 interrupted.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    command = commands.add_parser("fingerprint", help="identify an export by its contents")
    command.add_argument("directory", metavar="DIR")
    command.add_argument("--json", action="store_true")
    command.set_defaults(run=run_fingerprint)

    server = argparse.ArgumentParser(add_help=False)
    server.add_argument(
        "--url",
        default=os.environ.get("BUILDGUARD_URL", "http://127.0.0.1:5000"),
        help="BuildGuard address (default: $BUILDGUARD_URL or http://127.0.0.1:5000)",
    )

    command = commands.add_parser("register", parents=[server], help="register an export")
    command.add_argument("directory", metavar="DIR")
    command.add_argument("--project", default="Swordster")
    command.add_argument("--number", required=True, type=int)
    command.add_argument("--branch", required=True)
    command.add_argument("--platform", required=True, choices=("Linux", "Windows"))
    command.add_argument("--configuration", required=True, choices=("Debug", "Release"))
    command.add_argument("--commit", default="")
    command.add_argument("--notes", default="")
    command.set_defaults(run=run_register)

    command = commands.add_parser("launch", parents=[server], help=f"launch and record {CASE_CODE}")
    command.add_argument("--build", required=True, type=int, help="build ID printed by register")
    command.add_argument("--executable", required=True, help="path relative to the export")
    command.add_argument("--ready-pattern", required=True, type=_pattern, metavar="REGEX")
    command.add_argument("--timeout", type=_seconds(True), default=30.0)
    command.add_argument("--settle", type=_seconds(False), default=2.0)
    command.add_argument(
        "--arg", action="append", default=[], help="game argument; write --arg=-name for options"
    )
    command.add_argument("--log-file", help="game log to watch: relative to the export or absolute")
    command.add_argument("--diagnostics", type=Path, help="folder for run records")
    command.add_argument("--requires-display", action="store_true")
    command.add_argument(
        "--dry-run", action="store_true", help="check everything without launching or recording"
    )
    command.set_defaults(run=run_launch)
    return parser


def _client(url: str) -> Client:
    try:
        return Client(url)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc


def run_fingerprint(options) -> int:
    found = fingerprint(Path(options.directory).absolute())
    if options.json:
        print(json.dumps({"sha256": found.sha256, "files": found.files, "bytes": found.bytes}))
    else:
        print(f"SHA-256  {found.sha256}\nFiles    {found.files}\nBytes    {found.bytes}")
    return PASS


def run_register(options) -> int:
    client = _client(options.url)
    local = fingerprint(Path(options.directory).absolute())
    try:
        build = client.register(
            {
                "project": options.project,
                "build_number": options.number,
                "branch": options.branch,
                "commit_hash": options.commit,
                "platform": options.platform,
                "configuration": options.configuration,
                "release_notes": options.notes,
                "artifact_path": local.root,
            }
        )
    except NoAnswer as exc:
        raise NoAnswer(
            f"{exc}\nThe build may have been registered. Check the build list before retrying; "
            "a duplicate would be refused."
        ) from exc
    print(f"Registered build {options.number}. Build ID: {build['id']}")
    print(f"SHA-256 {local.sha256} ({local.files} files, {local.bytes} bytes)")
    return PASS


def _plan(options, build: dict) -> LaunchPlan:
    artifact = artifact_of(build)
    if not artifact.get("path") or not artifact.get("fingerprint"):
        raise UsageError(f"Build {options.build} has no export attached. Register one first.")
    export = Path(artifact["path"])
    resolve_inside(export, options.executable)
    if options.log_file and not Path(options.log_file).expanduser().is_absolute():
        resolve_inside(export, options.log_file)
    return LaunchPlan(
        export=export,
        fingerprint=artifact["fingerprint"],
        executable=options.executable,
        pattern=options.ready_pattern,
        timeout=options.timeout,
        settle=options.settle,
        args=tuple(options.arg),
        log_file=options.log_file,
        requires_display=options.requires_display,
    )


def _diagnostics(options, plan: LaunchPlan) -> Path:
    folder = (options.diagnostics or default_diagnostics()).expanduser().resolve()
    if folder.is_relative_to(plan.export.resolve()):
        raise UsageError("Keep diagnostics outside the export, or they would change its contents.")
    return folder


def _verify(plan: LaunchPlan) -> None:
    try:
        actual = fingerprint(plan.export).sha256
    except FingerprintError as exc:
        raise Mismatch(f"The registered export can’t be identified. {exc}") from exc
    if actual != plan.fingerprint:
        raise Mismatch(
            "The export changed after registration.\n"
            f"  registered {plan.fingerprint}\n  found      {actual}"
        )


def run_launch(options) -> int:
    if os.name != "posix":
        raise UsageError("Launching is supported on Linux only.")
    client = _client(options.url)
    build = client.build(options.build)
    plan = _plan(options, build)
    if launch_item(build) is None:
        raise UsageError(f"Build {options.build} has no {CASE_CODE} check to record against.")
    diagnostics = _diagnostics(options, plan)
    _verify(plan)
    if options.dry_run:
        return _dry_run(plan)
    try:
        run = Run(build, plan, diagnostics)
    except OSError as exc:
        raise UsageError(f"Can’t write diagnostics to {diagnostics}: {exc.strerror}.") from exc
    print(f"Launching {plan.executable} from build {build.get('build_number')} ...", flush=True)
    try:
        outcome = launch(plan)
    except (Interrupted, ExportChanged) as exc:
        run.save(None, {"status": "not-sent", "reason": str(exc) or "interrupted"})
        raise
    return _record(client, run, outcome)


def _dry_run(plan: LaunchPlan) -> int:
    problem = missing_prerequisite(plan)
    if problem:
        print(f"Would be Blocked: {problem.summary}")
    else:
        print(f"Export matches. Would run: {json.dumps([plan.executable, *plan.args])}")
    print("Dry run: nothing was launched or recorded.")
    return BLOCKED if problem else PASS


def _record(client: Client, run: Run, outcome: Outcome) -> int:
    print(f"{outcome.result}: {outcome.summary}")
    print(f"Diagnostics: {run.folder}")
    # Saved first, so the evidence survives whatever happens to the submission.
    submission = {"status": "unconfirmed"}
    _save(run, outcome, submission)
    try:
        sequence = submit_result(client, run.build, outcome.result, run.notes(outcome), run.id)
        submission = {"status": "recorded", "sequence": sequence, "evidence": "unconfirmed"}
        print(f"Recorded as {CASE_CODE} attempt {sequence}.")
        try:
            upload_evidence(client, run.build["id"], sequence, run.evidence_name, run.log(outcome))
        except (ApiError, NoAnswer) as exc:
            raise SubmissionError(f"The result is recorded, but its log is not. {exc}") from exc
        submission["evidence"] = run.evidence_name
    except (ApiError, NoAnswer, SubmissionError) as exc:
        submission["error"] = str(exc)
        raise
    finally:
        _save(run, outcome, submission)
    return RESULT_CODES[outcome.result]


def _save(run: Run, outcome: Outcome, submission: dict) -> None:
    try:
        run.save(outcome, submission)
    except OSError as exc:  # a full disk must not lose the result as well
        print(f"buildguard-runner: diagnostics not saved: {exc}", file=sys.stderr)


def _terminated(_number, _frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    options = _parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    previous = signal.signal(signal.SIGTERM, _terminated)  # so temporary copies are removed
    try:
        return options.run(options)
    except (UsageError, UnsafePath, FingerprintError) as exc:
        code, message = USAGE, str(exc)
    except (Mismatch, ExportChanged) as exc:
        code = MISMATCH
        message = (
            f"{exc}\nNothing was launched or recorded. Register the changed files as a new build."
        )
    except (ApiError, NoAnswer, SubmissionError) as exc:
        code, message = SERVER, str(exc)
    except (Interrupted, KeyboardInterrupt):
        code = INTERRUPTED
        message = "Interrupted. Check the build before running again if a result was being sent."
    finally:
        signal.signal(signal.SIGTERM, previous)
    print(f"buildguard-runner: {message}", file=sys.stderr)
    return code
