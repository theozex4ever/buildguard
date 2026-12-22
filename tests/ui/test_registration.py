"""Registering a build through the form (REG-01 to REG-05)."""

import pytest

from app import services
from tests.services import helpers as records

BUILD_1047 = {"build_number": "1047", "branch": "develop", "commit_hash": "a1b2c3d"}


def stored_builds() -> list[tuple[int, str]]:
    return [(b.number, b.target) for b in services.workspace().newest_builds]


@pytest.mark.smoke
def test_reg_01_valid_registration_opens_a_pending_build(register_page, build_page, dashboard):
    register_page.register(**BUILD_1047, platform="Linux", configuration="Debug")

    assert build_page.number() == "1047"
    assert build_page.readiness() == "Pending"
    assert set(build_page.results().values()) == {"Pending"}
    assert len(build_page.codes()) == 10
    assert not build_page.can_sign_off()
    dashboard.open()
    assert dashboard.builds() == [("1047", "Linux Debug")]


def test_reg_02_missing_branch_is_refused_and_the_rest_is_kept(register_page, build_page):
    register_page.register(
        build_number="1047", commit_hash="a1b2c3d", platform="Windows", release_notes="Input fix."
    )

    assert register_page.field_errors() == {"branch": "Enter the branch."}
    register_page.wait_for_focus("register-branch")
    assert register_page.value("build_number") == "1047"
    assert register_page.value("commit_hash") == "a1b2c3d"
    assert register_page.value("platform") == "Windows"
    assert register_page.value("release_notes") == "Input fix."
    assert stored_builds() == []

    register_page.fill(branch="develop")
    register_page.submit()
    assert build_page.number() == "1047"
    assert stored_builds() == [(1047, "Windows Debug")]


def test_reg_03_duplicate_is_refused_and_links_to_the_existing_build(register_page, build_page):
    existing = records.register(1047)

    register_page.register(**BUILD_1047)

    assert register_page.error_code() == "duplicate-build"
    assert register_page.value("branch") == "develop"
    assert stored_builds() == [(1047, "Linux Debug")]
    register_page.follow(
        f'[data-testid="register-form"] a[href="/builds/{existing}"]',
        '[data-testid="build-number"]',
    )
    assert build_page.id() == existing


@pytest.mark.parametrize("commit", ["a1b2c3", "not-hexadecimal", "a" * 41])
def test_reg_04_malformed_commit_is_refused(register_page, commit):
    register_page.register(**{**BUILD_1047, "commit_hash": commit})

    assert register_page.field_errors() == {"commit_hash": "Use 7 to 40 hexadecimal characters."}
    assert register_page.value("commit_hash") == commit
    assert stored_builds() == []


def test_reg_05_same_number_on_another_platform_is_a_separate_build(register_page, build_page):
    linux = records.register(1047)
    records.record(linux, "TC-005", "Fail", "Attack ignored after pause.")

    register_page.register(**BUILD_1047, platform="Windows")

    assert build_page.id() != linux
    assert build_page.readiness() == "Pending"
    assert stored_builds() == [(1047, "Windows Debug"), (1047, "Linux Debug")]


def test_unfinished_registration_survives_a_reload(register_page):
    register_page.open()
    register_page.fill(build_number="1047", branch="fix/input-map", platform="Windows")

    register_page.reload()

    assert register_page.value("build_number") == "1047"
    assert register_page.value("branch") == "fix/input-map"
    assert register_page.value("platform") == "Windows"
