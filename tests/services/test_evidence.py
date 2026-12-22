"""Evidence files: limits, content checks, names and storage."""

from pathlib import Path

import pytest

from app import services
from app.services import Conflict, NotFound, ValidationError, evidence
from tests.services import helpers as h

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16


@pytest.fixture
def key():
    return h.report(h.register())


def stored(app):
    root = Path(app.config["EVIDENCE_DIR"])
    return sorted(p.name for p in root.iterdir()) if root.exists() else []


@pytest.mark.parametrize(
    ("name", "content", "media_type"),
    [
        ("shot.png", PNG, "image/png"),
        ("SHOT.JPG", JPEG, "image/jpeg"),
        ("shot.jpeg", JPEG, "image/jpeg"),
        ("run.log", "naïve ✓\n".encode(), "text/plain"),
        ("notes.txt", b"plain", "text/plain"),
    ],
)
def test_supported_files_are_stored_unchanged(key, name, content, media_type):
    view, path = evidence.open_file(evidence.attach(name, content, defect_key=key))
    assert (view.media_type, view.size, path.read_bytes()) == (media_type, len(content), content)


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("game.png", b"MZ\x90\x00" + b"\x00" * 60),
        ("game.txt", b"MZ\x90\x00" + b"\x00" * 60),
        ("shot.log", PNG),
        ("shot.jpg", PNG),
        ("shot.png", JPEG),
        ("nul.txt", b"looks fine\x00until here"),
        ("wide.txt", "utf-16".encode("utf-16")),
        ("logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>"),
        ("page.html", b"<script>alert(1)</script>"),
        ("page.png", b"<script>alert(1)</script>"),
        ("shot.png.exe", PNG),
        ("empty.txt", b""),
        ("noextension", b"text"),
        (".png", PNG),
        ("", b"text"),
    ],
)
def test_disguised_or_unsupported_files_are_refused(app, key, name, content):
    with pytest.raises(ValidationError) as caught:
        evidence.attach(name, content, defect_key=key)
    assert "file" in caught.value.errors
    assert stored(app) == []
    assert services.get_defect(key).evidence == []


def test_the_size_limit_is_inclusive(key):
    limit = b"x" * evidence.MAX_BYTES
    evidence.attach("full.log", limit, defect_key=key)
    with pytest.raises(ValidationError):
        evidence.attach("over.log", limit + b"x", defect_key=key)


def test_each_owner_has_its_own_file_limit(key):
    b = h.defect(key).origin_build_id
    h.record(b)
    for n in range(evidence.MAX_FILES):
        evidence.attach(f"{n}.txt", b"%d" % n, defect_key=key)
    with pytest.raises(Conflict) as caught:
        evidence.attach("one-more.txt", b"more", defect_key=key)
    assert caught.value.code == "evidence-limit"
    evidence.attach("first.txt", b"0", attempt=(b, "TC-005", 1))


@pytest.mark.parametrize(
    ("given", "saved"),
    [
        ("../../etc/passwd.txt", "passwd.txt"),
        (r"C:\Users\qa\..\shot.txt", "shot.txt"),
        ("/etc/cron.d/x.log", "x.log"),
        ("gnp\u202e.txt", "gnp_.txt"),  # right-to-left override
        ("a\r\nSet-Cookie: x.txt", "a__Set-Cookie_ x.txt"),
        ('"><b>.txt', "___b_.txt"),
        ("メニュー é.txt", "メニュー é.txt"),
        ("lone\ud800.txt", "lone_.txt"),
        ("n" * 300 + ".TXT", "n" * 100 + ".txt"),
    ],
)
def test_file_names_are_made_safe(app, key, given, saved):
    view, path = evidence.open_file(evidence.attach(given, b"text", defect_key=key))
    assert view.filename == saved
    assert path.parent == Path(app.config["EVIDENCE_DIR"])
    assert path.name == view.sha256


def test_identical_contents_are_stored_once(app, key):
    ids = {evidence.attach(name, b"same", defect_key=key) for name in ("a.txt", "b.log")}
    assert len(ids) == 2
    assert len(stored(app)) == 1


def test_a_missing_stored_file_is_reported_and_restored_by_a_new_upload(key):
    found = evidence.attach("run.log", b"line", defect_key=key)
    _, path = evidence.open_file(found)
    path.unlink()
    with pytest.raises(NotFound) as caught:
        evidence.open_file(found)
    assert caught.value.code == "evidence-missing"
    assert services.get_defect(key).evidence[0].preview is None
    evidence.attach("again.log", b"line", defect_key=key)
    assert evidence.open_file(found)[1].read_bytes() == b"line"


def test_evidence_belongs_to_the_exact_attempt(key):
    b = h.defect(key).origin_build_id
    h.record(b, "TC-005", "Fail", "First.")
    h.record(b, "TC-005", "Pass", "Second.")
    evidence.attach("first.log", b"boom", attempt=(b, "TC-005", 1))
    first, second = services.get_build(b).item("TC-005").attempts
    assert [(e.filename, e.preview) for e in first.evidence] == [("first.log", "boom")]
    assert second.evidence == ()
    for owner in ((b, "TC-005", 3), (b, "TC-001", 1), (b + 1, "TC-005", 1)):
        with pytest.raises(NotFound):
            evidence.attach("x.log", b"x", attempt=owner)
