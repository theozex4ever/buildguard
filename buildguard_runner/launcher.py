"""Start an exported game, wait for its readiness signal and stop it again.

A started process proves nothing. Only the signal, followed by the process still
running after the settle period, is a Pass.
"""

from __future__ import annotations

import contextlib
import os
import re
import selectors
import shutil
import signal
import subprocess
import tempfile
import termios
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from buildguard_runner.fingerprint import FingerprintError, fingerprint
from buildguard_runner.logs import READ_SIZE, Capture, LogFollower

TICK = 0.02
STOP_GRACE = 3.0
DRAIN_LIMIT = 1.0  # a surviving child can write forever
STOP_SIGNALS = ("SIGINT", "SIGTERM", "SIGHUP")


class UnsafePath(ValueError):
    """The path leads outside the export."""


class ExportChanged(Exception):
    """The files about to run are not the registered ones."""


class CopyFailed(Exception):
    """This machine can't hold a working copy of the export."""


class Interrupted(Exception):
    """The operator stopped the runner. The game has already been terminated."""


@dataclass(frozen=True)
class LaunchPlan:
    export: Path
    fingerprint: str
    executable: str
    pattern: re.Pattern
    timeout: float = 30
    settle: float = 2
    args: tuple[str, ...] = ()
    log_file: str | None = None
    requires_display: bool = False


@dataclass
class Outcome:
    result: str  # Pass, Fail or Blocked
    kind: str
    summary: str
    exit_code: int | None = None
    elapsed: float = 0
    ready_after: float | None = None
    matched_line: str | None = None
    captures: list[Capture] = field(default_factory=list)


def blocked(kind: str, summary: str) -> Outcome:
    return Outcome("Blocked", kind, summary)


def resolve_inside(root: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    if not relative or "\x00" in relative or path.is_absolute() or ".." in path.parts:
        raise UnsafePath(f"{relative!r} must be a path inside the export folder.")
    resolved = (root / path).resolve()
    if resolved == root.resolve() or not resolved.is_relative_to(root.resolve()):
        raise UnsafePath(f"{relative!r} must be a path inside the export folder.")
    return resolved


def missing_prerequisite(plan: LaunchPlan) -> Outcome | None:
    executable = resolve_inside(plan.export, plan.executable)
    if not executable.is_file():
        return blocked("missing-executable", f"{plan.executable} is not a file in the export.")
    if not os.access(executable, os.X_OK):
        return blocked(
            "not-executable", f"{plan.executable} has no execute permission for this user."
        )
    if plan.requires_display and not (
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
    ):
        return blocked("no-display", "The game needs a display and none is available here.")
    return None


@contextlib.contextmanager
def working_copy(plan: LaunchPlan) -> Iterator[Path]:
    """A verified throwaway copy, so a game that writes beside itself can't alter the export."""
    with tempfile.TemporaryDirectory(prefix="buildguard-run-", ignore_cleanup_errors=True) as temp:
        copy = Path(temp).resolve() / "export"
        try:
            _copy_export(plan.export, copy)
            # Hashing the copy means the files checked are exactly the files run.
            copied = fingerprint(copy).sha256
        except (OSError, shutil.Error, FingerprintError) as exc:
            raise CopyFailed(f"The export could not be copied for the run: {exc}") from exc
        if copied != plan.fingerprint:
            raise ExportChanged("The export changed while it was being copied.")
        yield copy


def _copy_export(export: Path, copy: Path) -> None:
    needed = sum(path.stat().st_size for path in export.rglob("*") if path.is_file())
    free = shutil.disk_usage(copy.parent).free
    if needed >= free:
        raise OSError(f"{copy.parent} has {free} bytes free and the export needs {needed}")
    shutil.copytree(export, copy, symlinks=True)


@contextlib.contextmanager
def _stop_requests() -> Iterator[list[int]]:
    """Collect stop signals instead of raising, so cleanup can't be cut short."""
    received: list[int] = []
    previous = {}
    try:
        for name in STOP_SIGNALS:
            number = getattr(signal, name)
            if signal.getsignal(number) is signal.SIG_IGN:
                continue  # started under nohup or in the background
            previous[number] = signal.signal(number, lambda got, _frame: received.append(got))
        yield received
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)


def _signal_group(group: int, number: int) -> bool:
    try:
        os.killpg(group, number)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _discard_output(terminal: int) -> None:
    with contextlib.suppress(OSError):  # nothing to read, or nobody left to write
        for _ in range(100):  # a game can write forever
            if not os.read(terminal, READ_SIZE):
                return


def _group_gone(process: subprocess.Popen, terminal: int, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        _discard_output(terminal)  # a full terminal would block a game that is saving
        process.poll()  # reap the leader; as a zombie it would keep the group alive
        if not _signal_group(process.pid, 0):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)


def stop_group(process: subprocess.Popen, terminal: int) -> None:
    """Terminate everything in the game's process group, including after the leader exits."""
    _signal_group(process.pid, signal.SIGTERM)
    if not _group_gone(process, terminal, STOP_GRACE):
        _signal_group(process.pid, signal.SIGKILL)
        _group_gone(process, terminal, 5)


class _Watch:
    """Output and state of one running game."""

    def __init__(
        self,
        process: subprocess.Popen,
        terminal: int,
        plan: LaunchPlan,
        output: Capture,
        follower: LogFollower | None,
    ):
        self.process = process
        self.terminal = terminal
        self.plan = plan
        self.output = output
        self.follower = follower
        self.captures = [output] + ([follower.capture] if follower else [])
        self.selector = selectors.DefaultSelector()
        self.selector.register(terminal, selectors.EVENT_READ)

    def read(self, wait: float) -> bool:
        """Read one chunk per source; return whether anything arrived."""
        if not self.selector.get_map():
            time.sleep(wait)
            got_output = False
        else:
            got_output = bool(self.selector.select(wait)) and self._read_output()
        got_log = bool(self.follower and self.follower.poll())
        if not got_output:
            self.output.idle()
        if self.follower and not got_log:
            self.follower.capture.idle()
        return got_output or got_log

    def _read_output(self) -> bool:
        try:
            data = os.read(self.terminal, READ_SIZE)
        except BlockingIOError:
            return False
        except OSError:  # EIO: every process holding the other end has gone
            data = b""
        if not data:
            self.selector.unregister(self.terminal)
            return False
        self.output.feed(data)
        return True

    def drain(self) -> None:
        deadline = time.monotonic() + DRAIN_LIMIT
        while self.read(0) and time.monotonic() < deadline:
            pass

    @property
    def matched_line(self) -> str | None:
        return next((c.matched_line for c in self.captures if c.matched_line is not None), None)

    def run(self, stop_requests: list[int]) -> Outcome:
        started = time.monotonic()
        ready_after = None
        while True:
            self.read(TICK)
            elapsed = time.monotonic() - started
            if stop_requests:
                raise Interrupted
            code = self.process.poll()
            if code is not None:
                self.drain()
            if (
                ready_after is None
                and self.matched_line is not None
                and elapsed <= self.plan.timeout
            ):
                ready_after = elapsed
            if code is not None:
                return self._exited(code, elapsed, ready_after)
            if ready_after is None and elapsed > self.plan.timeout:
                return self._timed_out(elapsed)
            if ready_after is not None and elapsed - ready_after >= self.plan.settle:
                return self._healthy(elapsed, ready_after)

    def _exited(self, code: int, elapsed: float, ready_after: float | None) -> Outcome:
        how = describe_exit(code)
        if ready_after is None:
            kind = "exit-before-ready"
            summary = f"The game {how} after {elapsed:.1f} s, before the readiness signal."
        else:
            kind = "exit-after-ready"
            summary = (
                f"The game showed the readiness signal, then {how} after {elapsed:.1f} s, "
                f"inside the {self.plan.settle:g} s settle period."
            )
        return Outcome(
            "Fail", kind, summary, code, elapsed, ready_after, self.matched_line, self.captures
        )

    def _timed_out(self, elapsed: float) -> Outcome:
        summary = (
            f"No readiness signal within {self.plan.timeout:g} s. "
            "The process was still running and was stopped."
        )
        return Outcome("Fail", "timeout", summary, None, elapsed, captures=self.captures)

    def _healthy(self, elapsed: float, ready_after: float) -> Outcome:
        summary = (
            f"The readiness signal appeared after {ready_after:.1f} s and the game was "
            f"still running {self.plan.settle:g} s later."
        )
        return Outcome(
            "Pass", "ready", summary, None, elapsed, ready_after, self.matched_line, self.captures
        )


def describe_exit(code: int) -> str:
    # A shell launcher reports its child's fatal signal as 128 + number.
    number = -code if code < 0 else code - 128
    try:
        name = signal.Signals(number).name
    except ValueError:
        return f"exited with code {code}" if code >= 0 else f"was killed by signal {number}"
    if code < 0:
        return f"was killed by {name}"
    return f"exited with code {code} (what a launch script reports after {name})"


def _log_path(copy: Path, log_file: str) -> Path:
    path = Path(log_file).expanduser()
    return path if path.is_absolute() else resolve_inside(copy, log_file)


def launch(plan: LaunchPlan) -> Outcome:
    """Run the game once from a verified copy. The registered export is never written to."""
    if problem := missing_prerequisite(plan):
        return problem
    try:
        with working_copy(plan) as copy:
            return _run(plan, copy)
    except CopyFailed as exc:
        return blocked("copy-failed", str(exc))


def _open_terminal() -> tuple[int, int]:
    """A pseudo-terminal for the game's output, as (our end, the game's end).

    Many engines, including Godot release builds, hold output back when it goes to a pipe,
    so the readiness signal of a healthy game would arrive only after it was stopped."""
    ours, theirs = os.openpty()
    os.set_blocking(ours, False)
    settings = termios.tcgetattr(theirs)
    settings[1] &= ~termios.OPOST  # keep the bytes exactly as written
    termios.tcsetattr(theirs, termios.TCSANOW, settings)
    return ours, theirs


def _run(plan: LaunchPlan, copy: Path) -> Outcome:
    output = Capture("stdout and stderr", plan.pattern)
    follower = None
    if plan.log_file:
        follower = LogFollower(
            _log_path(copy, plan.log_file), Capture(f"game log {plan.log_file}", plan.pattern)
        )
    ours, theirs = _open_terminal()
    try:
        return _run_attached(plan, copy, output, follower, ours, theirs)
    finally:
        os.close(ours)


def _run_attached(
    plan: LaunchPlan,
    copy: Path,
    output: Capture,
    follower: LogFollower | None,
    ours: int,
    theirs: int,
) -> Outcome:
    with _stop_requests() as stop_requests:
        try:
            process = subprocess.Popen(
                [str(resolve_inside(copy, plan.executable)), *plan.args],
                cwd=copy,
                stdin=subprocess.DEVNULL,
                stdout=theirs,
                stderr=theirs,
                start_new_session=True,
            )
        except OSError as exc:
            return blocked(
                "cannot-start", f"The system could not start {plan.executable}: {exc.strerror}."
            )
        finally:
            os.close(theirs)
        try:
            return _Watch(process, ours, plan, output, follower).run(stop_requests)
        finally:
            stop_group(process, ours)
