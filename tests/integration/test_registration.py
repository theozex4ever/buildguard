"""Registration validation through the HTML form (REG cases arrive in Selenium at M3)."""

import pytest

from tests.integration.helpers import BUILD_1047, build_id_from, register


def field_value(page, name):
    import re

    match = re.search(rf'name="{name}" value="([^"]*)"', page.html)
    return match.group(1) if match else None


def test_valid_registration_links_to_the_build_with_a_fresh_checklist(server, browser):
    response, page = register(browser, server, commit_hash="A1B2C3D", branch="  develop  ")
    build_id = build_id_from(response.url)
    assert "Registered Swordster build 1047" in page.text("notice")
    assert page.has("item-TC-005") and len(page.found) and page.text("result-TC-005") == "Pending"
    assert "a1b2c3d" in page.html  # commit normalized to lowercase
    listing = browser.get(f"{server}/").text
    assert f"/builds/{build_id}" in listing


def test_missing_branch_keeps_the_valid_input(server, browser):
    response, page = register(browser, server, branch="  ", release_notes="Keep me")
    assert response.status_code == 422
    assert page.has("error-branch")
    assert field_value(page, "build_number") == "1047"
    assert field_value(page, "commit_hash") == "a1b2c3d"
    assert "Keep me" in page.html


def test_malformed_commit_and_unsupported_values_are_rejected(server, browser):
    response, page = register(
        browser,
        server,
        commit_hash="xyz123",
        platform="macOS",
        configuration="Shipping",
        build_number="-4",
    )
    assert response.status_code == 422
    for name in ("commit_hash", "platform", "configuration", "build_number"):
        assert page.has(f"error-{name}"), name


def test_duplicate_build_is_a_conflict_and_creates_nothing(server, browser):
    register(browser, server)
    response, page = register(browser, server)
    assert response.status_code == 409
    assert "already registered" in page.text("form-alert")
    listing = browser.get(f"{server}/").text
    assert listing.count('data-testid="build-row-') == 1


def test_same_number_on_another_platform_is_a_different_build(server, browser):
    first, _ = register(browser, server)
    second, _ = register(browser, server, platform="Windows")
    assert second.status_code == 200
    assert build_id_from(first.url) != build_id_from(second.url)
    assert BUILD_1047["build_number"] in second.text


@pytest.mark.parametrize("number", ["0", "²", "١٠٤٧", "2147483648", "9223372036854775808", "1e3"])
def test_out_of_range_or_non_ascii_build_numbers_are_rejected(server, browser, number):
    response, page = register(browser, server, build_number=number)
    assert response.status_code == 422
    assert page.has("error-build_number")
    assert field_value(page, "branch") == "develop"
    assert field_value(page, "commit_hash") == "a1b2c3d"
