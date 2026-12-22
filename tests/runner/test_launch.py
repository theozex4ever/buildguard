from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from buildguard_runner import cli, launcher
from buildguard_runner.cli import main
from buildguard_runner.fingerprint import fingerprint
from buildguard_runner.launcher import describe_exit
from tests.runner.conftest import READY, assert_dead


def only_attempt(stub) -> dict:
    (attempt,) = stub.attempts
    return attempt


def log_text(attempt) -> str:
    (evidence,) = attempt["evidence"]
    assert evidence["filename"].endswith(".log")
    return evidence["content"]


def test_healthy_launch_is_recorded_with_its_log(launch_game, stub, export, diagnostics, capsys):
    before = fingerprint(export).sha256
    assert launch_game() == 0
    attempt = only_attempt(stub)
    assert (attempt["result"], attempt["revision"]) == ("Pass", 0)
    assert "still running 0.2 s later" in attempt["notes"]
    assert f"Signal line: SYNTHETIC GAME: {READY}" in attempt["notes"]
    log = log_text(attempt)
    assert before in log and READY in log
    record = diagnostics()
    assert record["outcome"]["result"] == "Pass"
    assert record["submission"]["status"] == "recorded"
    assert record["run_id"] in attempt["notes"]
    assert "Recorded as TC-001 attempt 1" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("mode", "kind", "exit_code", "expected"),
    [
        ("crash", "exit-before-ready", 3, "exited with code 3"),
        ("segfault", "exit-before-ready", -signal.SIGSEGV, "was killed by SIGSEGV"),
        ("ready-then-crash", "exit-after-ready", 4, "showed the readiness signal, then exited"),
    ],
)
def test_crashes_are_failures(launch_game, stub, diagnostics, mode, kind, exit_code, expected):
    assert launch_game(mode, options=("--settle", "5")) == 1
    attempt = only_attempt(stub)
    assert attempt["result"] == "Fail"
    assert expected in attempt["notes"]
    outcome = diagnostics()["outcome"]
    assert (outcome["kind"], outcome["exit_code"]) == (kind, exit_code)


def test_failure_notes_quote_the_last_output(launch_game, stub):
    launch_game("crash")
    assert "fatal error, renderer unavailable" in only_attempt(stub)["notes"]


def test_running_process_without_signal_times_out(launch_game, stub):
    assert launch_game("hang", options=("--timeout", "0.4")) == 1
    attempt = only_attempt(stub)
    assert attempt["result"] == "Fail"
    assert "No readiness signal within 0.4 s" in attempt["notes"]


def test_signal_from_a_game_that_buffers_its_output(launch_game, stub):
    """Godot release builds do this. A pipe would hide the signal until the game exits."""
    assert launch_game("buffered", options=("--timeout", "3")) == 0
    assert only_attempt(stub)["result"] == "Pass"
    log = log_text(only_attempt(stub))
    assert READY in log
    assert "\r" not in log and "\x1b" not in log, "terminal codes are left out of the log"


def test_a_game_that_prints_while_quitting_can_finish_saving(tmp_path):
    saved = tmp_path / "saved"
    game = tmp_path / "chatty" / "game.py"
    game.parent.mkdir()
    game.write_text(
        f"""#!{sys.executable}
import os, signal, time
def quit(*_):
    os.write(1, b"x" * 300_000)  # more than a pipe or terminal holds
    open({str(saved)!r}, "w").close()
    os._exit(0)
signal.signal(signal.SIGTERM, quit)
print("ready", flush=True)
while True:
    time.sleep(1)
"""
    )
    game.chmod(0o755)
    outcome = launcher.launch(
        launcher.LaunchPlan(
            export=game.parent,
            fingerprint=fingerprint(game.parent).sha256,
            executable="game.py",
            pattern=re.compile("ready"),
            settle=0.1,
        )
    )
    assert outcome.result == "Pass"
    assert saved.exists(), "the game was killed before it could save"


def test_signal_in_the_game_log(launch_game, stub, export):
    before = fingerprint(export).sha256
    assert launch_game("log", options=("--log-file", "Saved/game.log")) == 0
    assert "===== game log Saved/game.log =====" in log_text(only_attempt(stub))
    # The game wrote beside itself, but only in the working copy.
    assert fingerprint(export).sha256 == before


@pytest.mark.parametrize("mode", ["child", "stubborn"])
def test_whole_process_group_is_stopped(launch_game, tmp_path, monkeypatch, mode):
    monkeypatch.setattr(launcher, "STOP_GRACE", 0.2)
    pids = tmp_path / "pids"
    assert launch_game(mode, "--pid-file", str(pids)) == 0
    found = [int(pid) for pid in pids.read_text().split()]
    assert len(found) == 2
    assert_dead(found)


def test_child_left_by_a_crashed_game_is_stopped(launch_game, export, stub, tmp_path):
    pids = tmp_path / "pids"
    script = export / "orphan.sh"
    script.write_text(f"#!/bin/sh\nsleep 300 &\necho $! > {pids}\nexit 9\n")
    script.chmod(0o755)
    stub.artifact["fingerprint"] = fingerprint(export).sha256
    assert launch_game(executable="orphan.sh") == 1
    assert_dead([int(pids.read_text())])


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM])
def test_interrupting_the_runner_stops_the_game_and_records_nothing(stub, tmp_path, number):
    pids = tmp_path / "pids"
    command = [sys.executable, "-m", "buildguard_runner", "launch", "--url", stub.url]
    command += ["--build", "7", "--executable", "fake_game.py", "--ready-pattern", "never"]
    command += ["--arg=child", "--arg=--pid-file", f"--arg={pids}"]
    environment = {**os.environ, "TMPDIR": str(tmp_path / "tmp")}
    # Tests started in the background ignore SIGINT, and a child would inherit that.
    inherited = signal.signal(signal.SIGINT, signal.default_int_handler)
    runner = subprocess.Popen(
        command, cwd=Path(__file__).parents[2], env=environment, stderr=subprocess.PIPE
    )
    try:
        deadline = time.monotonic() + 15
        while not pids.exists() or len(pids.read_text().split()) < 2:
            assert time.monotonic() < deadline and runner.poll() is None
            time.sleep(0.01)
        runner.send_signal(number)
        _, errors = runner.communicate(timeout=15)
    finally:
        signal.signal(signal.SIGINT, inherited)
        runner.kill()
    assert runner.returncode == 130
    assert b"Interrupted" in errors
    assert_dead([int(pid) for pid in pids.read_text().split()])
    assert stub.posts == 0


def test_changed_export_is_refused(launch_game, stub, export, tmp_path, capsys):
    pids = tmp_path / "pids"
    with (export / "fake_game.py").open("a") as handle:
        handle.write("# patched\n")
    assert launch_game("healthy", "--pid-file", str(pids)) == 4
    assert not pids.exists()
    assert stub.posts == 0
    error = capsys.readouterr().err
    assert stub.artifact["fingerprint"] in error and "Register the changed files" in error


def test_missing_export_is_refused(launch_game, stub, export):
    export.rename(export.with_name("moved"))
    assert launch_game() == 4
    assert stub.posts == 0


def test_export_changed_while_copying_is_refused(launch_game, stub, monkeypatch, tmp_path):
    real = launcher._copy_export

    def copy_then_change(export, copy):
        real(export, copy)
        (copy / "fake_game.py").write_text("#!/bin/sh\n")

    monkeypatch.setattr(launcher, "_copy_export", copy_then_change)
    assert launch_game() == 4
    assert stub.posts == 0


@pytest.mark.parametrize(
    ("executable", "expected"),
    [("missing.bin", "is not a file"), ("README.md", "has no execute permission")],
)
def test_unusable_executable_is_blocked(launch_game, stub, executable, expected):
    assert launch_game(executable=executable) == 3
    attempt = only_attempt(stub)
    assert attempt["result"] == "Blocked"
    assert expected in attempt["notes"]
    assert "Result: Blocked" in log_text(attempt)


def test_file_the_system_cannot_run_is_blocked(launch_game, stub, export):
    (export / "game.bin").write_bytes(b"\x00\x01 no known executable format")
    (export / "game.bin").chmod(0o755)
    stub.artifact["fingerprint"] = fingerprint(export).sha256
    assert launch_game(executable="game.bin") == 3
    assert "could not start game.bin" in only_attempt(stub)["notes"]


def test_missing_display_is_blocked(launch_game, stub, monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert launch_game(options=("--requires-display",)) == 3
    assert "needs a display" in only_attempt(stub)["notes"]


def test_no_room_for_the_working_copy_is_blocked(launch_game, stub, monkeypatch):
    monkeypatch.setattr(launcher.shutil, "disk_usage", lambda _p: SimpleNamespace(free=10))
    assert launch_game() == 3
    assert "10 bytes free" in only_attempt(stub)["notes"]


@pytest.mark.parametrize("path", ["../outside.sh", "/bin/true", "a/../../x", ".", ""])
def test_executable_outside_the_export_is_refused(launch_game, stub, path):
    assert launch_game(executable=path) == 2
    assert stub.posts == 0


def test_relative_log_file_and_diagnostics_are_kept_in_their_place(launch_game, stub, export):
    assert launch_game(options=("--log-file", "../other.log")) == 2
    assert launch_game(options=("--diagnostics", str(export / "runs"))) == 2
    assert not (export / "runs").exists()
    assert stub.posts == 0


@pytest.mark.parametrize("pattern", ["(", ".*", "^", "ready|"])
def test_patterns_that_prove_nothing_are_refused(launch_game, stub, pattern):
    with pytest.raises(SystemExit) as stopped:
        launch_game(options=("--ready-pattern", pattern))
    assert stopped.value.code == 2


def test_build_without_an_export(launch_game, stub, capsys):
    stub.artifact = None
    assert launch_game() == 2
    assert "no export attached" in capsys.readouterr().err


def test_dry_run_neither_launches_nor_records(launch_game, stub, tmp_path, capsys):
    pids = tmp_path / "pids"
    assert launch_game("healthy", "--pid-file", str(pids), options=("--dry-run",)) == 0
    assert launch_game(executable="missing.bin", options=("--dry-run",)) == 3
    assert not pids.exists() and stub.posts == 0
    assert "nothing was launched or recorded" in capsys.readouterr().out


def test_register_sends_the_resolved_folder(stub, export, capsys, monkeypatch):
    monkeypatch.chdir(export.parent)
    argv = ["register", "export", "--url", stub.url, "--number", "1047", "--branch", "develop"]
    assert main([*argv, "--platform", "Linux", "--configuration", "Debug"]) == 0
    assert stub.registered["artifact_path"] == str(export)
    assert stub.registered["project"] == "Swordster"
    assert "Build ID: 7" in capsys.readouterr().out


def test_exit_descriptions():
    assert describe_exit(0) == "exited with code 0"
    assert describe_exit(-9) == "was killed by SIGKILL"
    assert "after SIGSEGV" in describe_exit(139)
    assert describe_exit(255) == "exited with code 255"


def test_unknown_build(launch_game, stub, capsys):
    argv = ["launch", "--url", stub.url, "--build", "8", "--executable", "x"]
    assert main([*argv, "--ready-pattern", "x"]) == cli.SERVER
    assert "build-not-found" in capsys.readouterr().err
