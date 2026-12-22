from __future__ import annotations

import json
import os
import shutil

import pytest

from buildguard_runner.cli import main
from buildguard_runner.fingerprint import FingerprintError, fingerprint


@pytest.fixture
def game(tmp_path):
    root = tmp_path / "game"
    (root / "data").mkdir(parents=True)
    (root / "game.bin").write_bytes(b"\x7fELF")
    (root / "data" / "level.pak").write_bytes(b"level one")
    return root


def test_copy_with_other_times_and_permissions_matches(game, tmp_path):
    before = fingerprint(game)
    copy = tmp_path / "elsewhere"
    shutil.copytree(game, copy)
    os.utime(copy / "game.bin", (1, 1))
    (copy / "game.bin").chmod(0o700)
    after = fingerprint(copy)
    assert after.sha256 == before.sha256
    assert (after.files, after.bytes) == (2, 13)


def test_creation_order_does_not_matter(tmp_path):
    for name, order in (("one", "abc"), ("two", "cab")):
        (tmp_path / name).mkdir()
        for letter in order:
            (tmp_path / name / letter).write_text(letter)
    assert fingerprint(tmp_path / "one").sha256 == fingerprint(tmp_path / "two").sha256


@pytest.mark.parametrize(
    "change",
    [
        lambda root: (root / "game.bin").write_bytes(b"\x7fELG"),
        lambda root: (root / "game.bin").rename(root / "game2.bin"),
        lambda root: (root / "data" / "level.pak").rename(root / "level.pak"),
        lambda root: (root / "extra.txt").write_text(""),
        lambda root: (root / "game.bin").unlink(),
    ],
    ids=["same-size content", "rename", "move", "empty extra file", "deletion"],
)
def test_any_change_to_files_changes_the_fingerprint(game, change):
    before = fingerprint(game).sha256
    change(game)
    assert fingerprint(game).sha256 != before


def test_file_name_cannot_imitate_another_entry(tmp_path):
    """One file whose name spells out a second entry differs from two real files."""
    two, one = tmp_path / "two", tmp_path / "one"
    two.mkdir()
    one.mkdir()
    (two / "a").write_bytes(b"")
    (two / "b").write_bytes(b"")
    empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    (one / f"a 0 {empty}\n1:b").write_bytes(b"")
    assert fingerprint(one).sha256 != fingerprint(two).sha256


def test_folder_without_files_is_refused(tmp_path):
    (tmp_path / "empty" / "nested").mkdir(parents=True)
    with pytest.raises(FingerprintError, match="has no files"):
        fingerprint(tmp_path / "empty")


@pytest.mark.parametrize("target", ["game.bin", "data", "/etc/hostname", "missing"])
def test_symbolic_links_are_refused(game, target):
    (game / "link").symlink_to(target)
    with pytest.raises(FingerprintError, match="link is a symbolic link"):
        fingerprint(game)


def test_special_files_are_refused_without_opening_them(game):
    os.mkfifo(game / "pipe")
    with pytest.raises(FingerprintError, match="pipe is not a regular file"):
        fingerprint(game)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read everything")
def test_folder_that_can_be_listed_but_not_entered(game):
    (game / "data").chmod(0o400)
    try:
        with pytest.raises(FingerprintError, match="Can’t read"):
            fingerprint(game)
    finally:
        (game / "data").chmod(0o700)


@pytest.mark.parametrize("path", ["relative", "/no/such/folder", "~no-such-user-here/x"])
def test_unusable_paths(path):
    with pytest.raises(FingerprintError):
        fingerprint(path)


def test_command_prints_the_fingerprint(game, capsys):
    expected = fingerprint(game)
    assert main(["fingerprint", str(game), "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "sha256": expected.sha256,
        "files": 2,
        "bytes": 13,
    }
    assert main(["fingerprint", str(game)]) == 0
    assert expected.sha256 in capsys.readouterr().out
    assert main(["fingerprint", str(game / "missing")]) == 2
