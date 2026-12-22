from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest

from buildguard_runner import client as client_module
from buildguard_runner.cli import main
from buildguard_runner.fingerprint import fingerprint
from tests.runner.stub import StubServer

FAKE_EXPORT = Path(__file__).parents[2] / "examples" / "fake_export"
READY = "title screen ready"


@pytest.fixture(autouse=True)
def fast_and_contained(tmp_path, monkeypatch):
    """No waiting between read retries, and no files outside the test folder."""
    monkeypatch.setattr(client_module.time, "sleep", lambda _s, real=time.sleep: real(0.001))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    (tmp_path / "tmp").mkdir()
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "tmp"))
    yield
    assert not list((tmp_path / "tmp").glob("buildguard-run-*")), "a working copy was left behind"


@pytest.fixture
def export(tmp_path) -> Path:
    return Path(shutil.copytree(FAKE_EXPORT, tmp_path / "export"))


@pytest.fixture
def stub(export):
    found = fingerprint(export)
    server = StubServer(
        {
            "path": found.root,
            "fingerprint": found.sha256,
            "files": found.files,
            "bytes": found.bytes,
        }
    )
    yield server
    server.close()


@pytest.fixture
def launch_game(stub):
    """Run `launch` in this process against the stub and return its exit code."""

    def run(*game_args, options=(), executable="fake_game.py", url=None):
        settings = {"--ready-pattern": READY, "--timeout": "15", "--settle": "0.2"}
        argv = ["launch", "--url", url or stub.url, "--build", "7", "--executable", executable]
        for name, value in settings.items():
            if name not in options:
                argv += [name, value]
        argv += [f"--arg={value}" for value in game_args]
        return main([*argv, *options])

    return run


@pytest.fixture
def diagnostics(tmp_path):
    """The single run record written by the test."""

    def read() -> dict:
        (record,) = (tmp_path / "state").rglob("run.json")
        return json.loads(record.read_text())

    return read


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except (ProcessLookupError, FileNotFoundError):
        return False
    return state != "Z"  # dead and waiting to be reaped


def assert_dead(pids: list[int]) -> None:
    deadline = time.monotonic() + 5
    while any(alive(pid) for pid in pids):
        assert time.monotonic() < deadline, f"still running: {[p for p in pids if alive(p)]}"
        time.sleep(0.01)
