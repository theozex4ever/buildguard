from __future__ import annotations

import re

from buildguard_runner.logs import HEAD_BYTES, TAIL_BYTES, Capture, LogFollower

READY = re.compile("ready$")


def follow(path):
    return LogFollower(path, Capture("log", READY))


def test_signal_split_across_reads_and_wrapped_in_colour():
    capture = Capture("output", READY)
    capture.feed(b"\x1b[32mgame re")
    capture.feed(b"ady\x1b[0m\r\nnext")
    assert capture.matched_line == "game ready"


def test_unfinished_line_counts_only_once_output_pauses():
    capture = Capture("output", READY)
    capture.feed(b"game ready")
    assert capture.matched_line is None
    capture.feed(b" to crash\n")
    capture.idle()
    assert capture.matched_line is None
    capture.feed(b"ready")
    capture.idle()
    assert capture.matched_line == "ready"


def test_capture_is_bounded_and_keeps_both_ends():
    capture = Capture("output", READY)
    capture.feed(b"first\n")
    for _ in range(40):
        capture.feed(b"x" * 63 * 1024 + b"\n")
    capture.feed(b"\xff\x00 last\n")
    text = capture.text()
    assert len(text) < HEAD_BYTES + TAIL_BYTES + 100
    assert text.startswith("first\n") and text.endswith("�� last\n")
    assert "bytes left out" in text
    assert capture.last_lines(1) == ["�� last"]


def test_text_from_an_earlier_run_is_ignored(tmp_path):
    log = tmp_path / "game.log"
    log.write_text("old run ready\n")
    follower = follow(log)
    assert not follower.poll()
    with log.open("a") as handle:
        handle.write("new run ready\n")
    assert follower.poll()
    assert follower.capture.text() == "new run ready\n"


def test_rewritten_and_replaced_logs_are_read_from_the_start(tmp_path):
    log = tmp_path / "game.log"
    log.write_text("old\n")
    follower = follow(log)
    log.write_text("longer new content\n")
    assert follower.poll()
    log.unlink()
    log.write_text("replaced: ready\n")
    assert follower.poll()
    assert follower.capture.matched_line == "replaced: ready"


def test_log_that_appears_later(tmp_path):
    follower = follow(tmp_path / "game.log")
    assert not follower.poll()
    (tmp_path / "game.log").write_text("ready\n")
    assert follower.poll()
    assert follower.capture.matched_line == "ready"
