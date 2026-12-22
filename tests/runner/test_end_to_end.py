"""The runner against the real application in local mode, with the synthetic export."""

from __future__ import annotations

import re
import threading

import pytest
import requests
from werkzeug.serving import make_server

from app import create_app
from app.cli import init_db
from buildguard_runner import cli
from buildguard_runner.cli import main
from buildguard_runner.client import Client, NoAnswer
from tests.runner.conftest import READY


@pytest.fixture
def server(tmp_path):
    app = create_app(
        {"MODE": "local", "DATABASE": str(tmp_path / "local.sqlite")},
        instance_path=str(tmp_path / "instance"),
    )
    with app.app_context():
        init_db()
    httpd = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    thread.join(5)
    httpd.server_close()
    app.extensions["buildguard.engine"].dispose()


@pytest.fixture
def register(server, export, capsys):
    def run(number=1047) -> int:
        argv = ["register", str(export), "--url", server, "--number", str(number)]
        argv += ["--branch", "develop", "--platform", "Linux", "--configuration", "Debug"]
        assert main(argv) == 0
        return int(re.search(r"Build ID: (\d+)", capsys.readouterr().out)[1])

    return run


@pytest.fixture
def launch(server):
    def run(build_id: int, *game_args: str) -> int:
        argv = ["launch", "--url", server, "--build", str(build_id), "--settle", "0.1"]
        argv += ["--executable", "fake_game.py", "--ready-pattern", READY]
        return main([*argv, *(f"--arg={value}" for value in game_args)])

    return run


def launch_check(server: str, build_id: int) -> dict:
    build = requests.get(f"{server}/api/builds/{build_id}", timeout=10).json()
    return next(item for item in build["items"] if item["case_code"] == "TC-001")


def test_failure_then_pass_keeps_both_attempts_and_logs(server, register, launch):
    build_id = register()
    assert launch(build_id, "crash") == 1
    state = requests.get(f"{server}/api/builds/{build_id}", timeout=10).json()
    assert state["readiness"] == "Blocked"
    assert launch(build_id) == 0

    check = launch_check(server, build_id)
    assert check["result"] == "Pass"
    attempts = sorted(check["attempts"], key=lambda attempt: attempt["sequence"])
    assert [attempt["result"] for attempt in attempts] == ["Fail", "Pass"]
    assert "exited with code 3" in attempts[0]["notes"]
    for attempt in attempts:
        (evidence,) = attempt["evidence"]
        log = requests.get(server + evidence["url"], timeout=10).content.decode()
        assert "SYNTHETIC GAME: starting" in log
        assert evidence["simulated"] is False


def test_changed_export_needs_a_new_build(server, register, launch, export):
    original = register()
    with (export / "fake_game.py").open("a") as handle:
        handle.write("# patched\n")
    assert launch(original) == 4
    assert launch_check(server, original)["attempts"] == []
    assert launch(register(1048)) == 0


def test_edit_during_the_run_is_resolved_against_the_latest_revision(
    server, register, launch, monkeypatch
):
    build_id = register()
    real = cli.launch

    def launch_while_someone_records(plan):
        url = f"{server}/api/builds/{build_id}/items/TC-002/attempts"
        body = {"revision": 0, "result": "Pass", "notes": ""}
        assert requests.post(url, json=body, timeout=10).status_code == 201
        return real(plan)

    monkeypatch.setattr(cli, "launch", launch_while_someone_records)
    assert launch(build_id) == 0
    assert len(launch_check(server, build_id)["attempts"]) == 1


def test_lost_answer_is_found_in_the_real_history(server, register, launch, monkeypatch):
    build_id = register()
    real = Client.record_attempt

    def save_and_lose(*args):
        real(*args)
        raise NoAnswer("connection reset")

    monkeypatch.setattr(Client, "record_attempt", save_and_lose)
    assert launch(build_id) == 0
    (attempt,) = launch_check(server, build_id)["attempts"]
    assert len(attempt["evidence"]) == 1


def test_duplicate_registration_shows_the_server_reason(server, register, export, capsys):
    register()
    argv = ["register", str(export), "--url", server, "--number", "1047", "--branch", "develop"]
    assert main([*argv, "--platform", "Linux", "--configuration", "Debug"]) == 5
    assert "already registered" in capsys.readouterr().err
    assert main([*argv, "--platform", "Windows", "--configuration", "Debug", "--commit", "x"]) == 5
    assert "commit_hash: Use 7 to 40" in capsys.readouterr().err
