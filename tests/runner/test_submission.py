from __future__ import annotations

import pytest


@pytest.mark.parametrize("behaviour", ["save-then-drop", "save-then-500"])
def test_lost_answer_does_not_duplicate_the_attempt(launch_game, stub, behaviour):
    stub.script = [behaviour]
    assert launch_game() == 0
    assert stub.posts == 1
    assert len(stub.attempts) == 1
    assert len(stub.attempts[0]["evidence"]) == 1


def test_request_that_never_arrived_is_sent_again_once(launch_game, stub):
    stub.script = ["drop"]
    assert launch_game() == 0
    assert (stub.posts, len(stub.attempts)) == (2, 1)


def test_stale_revision_is_resubmitted_at_the_current_one(launch_game, stub):
    stub.script = ["other-edit"]
    assert launch_game() == 0
    assert stub.posts == 2
    assert [attempt["revision"] for attempt in stub.attempts] == [1]


@pytest.mark.parametrize("script", [["other-edit"] * 3, ["drop"] * 3, ["drop", "other-edit"]])
def test_gives_up_after_one_resubmission(launch_game, stub, script, diagnostics, capsys):
    stub.script = script
    assert launch_game() == 5
    assert (stub.posts, stub.attempts) == (2, [])
    assert "not recorded after two tries" in capsys.readouterr().err
    assert diagnostics()["outcome"]["result"] == "Pass"
    assert diagnostics()["submission"]["status"] == "unconfirmed"


def test_conflict_with_a_different_export_is_not_resubmitted(launch_game, stub):
    stub.script = ["other-edit"]
    stub.on_attempt = lambda: stub.artifact.update(fingerprint="0" * 64)
    assert launch_game() == 5
    assert (stub.posts, stub.attempts) == (1, [])


def test_server_that_stays_down_leaves_the_run_id_to_look_for(
    launch_game, stub, diagnostics, capsys
):
    stub.script = ["save-then-drop"]
    stub.down_after_post = True
    assert launch_game() == 5
    assert stub.posts == 1
    error = capsys.readouterr().err
    assert "not known whether" in error and diagnostics()["run_id"] in error


def test_refused_evidence_keeps_the_attempt_and_reports_the_problem(
    launch_game, stub, diagnostics, capsys
):
    stub.evidence_script = ["refuse"]
    assert launch_game() == 5
    assert len(stub.attempts) == 1
    assert "result is recorded, but its log is not" in capsys.readouterr().err
    assert diagnostics()["submission"]["sequence"] == 1


def test_lost_evidence_answer_is_checked_not_repeated(launch_game, stub):
    stub.evidence_script = ["save-then-drop"]
    assert launch_game() == 0
    assert len(stub.attempts[0]["evidence"]) == 1


def test_unreachable_server(launch_game, stub, capsys):
    assert launch_game(url="http://127.0.0.1:1") == 5
    assert "No usable answer" in capsys.readouterr().err
    assert launch_game(url="ftp://127.0.0.1") == 2
