"""Local exports are identified by their contents and rechecked before sign-off."""

import shutil

import pytest

from app import services
from app.services import Conflict, ValidationError
from tests.services import helpers as h


@pytest.fixture
def local(local_app):
    with local_app.app_context():
        yield


@pytest.fixture
def export(tmp_path):
    root = tmp_path / "Swordster-1047"
    (root / "data").mkdir(parents=True)
    (root / "swordster.x86_64").write_bytes(b"\x7fELF game")
    (root / "data" / "arena.pck").write_bytes(b"arena")
    return root


def test_an_unchanged_export_can_be_signed_off(local, export):
    b = h.passing(artifact_path=str(export))
    registered = h.build(b)
    assert (registered.artifact_files, registered.artifact_bytes) == (2, 14)
    assert services.check_artifact(b).status == "match"
    assert h.approve(b).created


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda root: (root / "data" / "arena.pck").write_bytes(b"ARENA"), "artifact-changed"),
        (lambda root: (root / "extra.txt").write_text("new"), "artifact-changed"),
        (lambda root: (root / "data" / "arena.pck").unlink(), "artifact-changed"),
        (shutil.rmtree, "artifact-missing"),
    ],
    ids=["edited", "added", "deleted", "removed"],
)
def test_a_different_export_cannot_be_signed_off(local, export, change, code):
    b = h.passing(artifact_path=str(export))
    before = h.dump()
    change(export)
    with pytest.raises(Conflict) as caught:
        h.approve(b)
    assert (caught.value.status, caught.value.code) == (409, code)
    assert h.dump() == before


def test_demo_mode_refuses_exports(export):
    with pytest.raises(ValidationError) as caught:
        h.register(artifact_path=str(export))
    assert list(caught.value.errors) == ["artifact_path"]
    assert services.workspace().builds == {}


@pytest.mark.parametrize(
    "path",
    ["relative/folder", "/no/such/export", "~no-such-user/export", "/" + "n" * 300],
    ids=["relative", "absent", "unknown home", "name too long"],
)
def test_an_unreadable_export_path_is_a_field_error(local, path):
    with pytest.raises(ValidationError) as caught:
        h.register(artifact_path=path)
    assert list(caught.value.errors) == ["artifact_path"]
    assert services.workspace().builds == {}
