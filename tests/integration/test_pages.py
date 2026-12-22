"""Every page in every demo scenario, with and without htmx, plus the browser-facing defences."""

import io
import re

import pytest

from app import create_app, demo, services
from app.cli import init_db

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def studio(app):
    with app.app_context():
        demo.load_scenario("studio")
        return services.workspace()


def every_page(snap) -> list[str]:
    paths = ["/", "/builds", "/builds/new", "/defects", "/defects/new", "/compare"]
    paths += [
        "/activity",
        "/settings",
        "/demo",
        "/builds?q=zzz",
        "/defects?q=zzz&severity=Critical",
    ]
    for build in snap.builds.values():
        paths += [f"/builds/{build.id}", f"/builds/{build.id}?check=TC-005&result=Fail"]
        paths += [f"/builds/{build.id}/report", f"/activity?build={build.id}"]
    for key in snap.defects:
        paths += [f"/defects/{key}", f"/defects/{key}/edit"]
    return paths


@pytest.mark.parametrize("scenario", demo.SCENARIOS)
def test_every_page_renders_whole_and_as_a_fragment(app, client, scenario):
    with app.app_context():
        demo.load_scenario(scenario)
        paths = every_page(services.workspace())
    for path in paths:
        whole = client.get(path)
        part = client.get(path, headers={"HX-Request": "true"})
        assert (whole.status_code, part.status_code) == (200, 200), path
        assert whole.text.lstrip().startswith("<!DOCTYPE html>"), path
        assert "<html" not in part.text and 'id="view"' in part.text, path
        # The policy forbids inline code, so any would silently do nothing.
        assert not re.search(r"<script(?![^>]*\bsrc=)|\sstyle=|\son[a-z]+=", whole.text), path


def test_ids_are_unique_on_the_densest_pages(client, studio):
    for path in every_page(studio):
        ids = re.findall(r'\sid="([^"]+)"', client.get(path).text)
        repeated = {i for i in ids if ids.count(i) > 1}
        assert not repeated, (path, repeated)


def test_unknown_addresses_get_a_page_that_leads_back(client, studio):
    for path in ("/builds/999", "/defects/SWD-9999", "/evidence/999", "/nowhere"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert "<h1" in response.text and 'href="/builds"' in response.text


def test_typed_text_is_never_interpreted_as_markup(client, studio):
    build = studio.newest_builds[0]
    hostile = '<img src=x onerror="alert(1)">'
    response = client.post(
        f"/builds/{build.id}/items/TC-004/attempts",
        data={"revision": build.revision, "result": "Fail", "notes": hostile},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert "<img src=x" not in response.text and "&lt;img src=x" in response.text


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://evil.example"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ],
)
@pytest.mark.parametrize("path", ["/builds", "/api/builds", "/demo/scenario"])
def test_another_website_cannot_write(app, client, studio, headers, path):
    response = client.post(path, data={"scenario": "empty"}, headers=headers)
    assert response.status_code == 403
    with app.app_context():
        assert services.workspace().version == studio.version


def test_a_rebound_host_name_is_refused(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_security_headers_are_on_pages_and_errors(client):
    for path in ("/", "/nowhere", "/api/builds"):
        headers = client.get(path).headers
        policy = headers["Content-Security-Policy"]
        assert "unsafe-inline" not in policy and "unsafe-eval" not in policy
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["Cache-Control"] == "no-store"


def test_uploaded_evidence_is_served_inert(client, studio):
    key = next(iter(studio.defects))
    sent = client.post(
        f"/defects/{key}/evidence",
        data={"file": (io.BytesIO(PNG), "shot.png")},
        follow_redirects=True,
    )
    link = re.search(r"/evidence/\d+", sent.text).group()
    response = client.get(link)
    assert (response.status_code, response.data) == (200, PNG)
    assert response.headers["Content-Security-Policy"] == "default-src 'none'; sandbox"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    disguised = client.post(
        f"/defects/{key}/evidence",
        data={"file": (io.BytesIO(b"<script>alert(1)</script>"), "shot.png")},
    )
    assert disguised.status_code == 422


def test_the_markdown_report_states_the_decision(client, studio):
    blocked = next(b for b in studio.newest_builds if studio.decision(b).readiness == "Blocked")
    response = client.get(f"/builds/{blocked.id}/report.md")
    assert response.mimetype == "text/markdown"
    assert str(blocked.number) in response.text and "Blocked" in response.text


def test_state_changes_exactly_when_records_do(client, studio):
    before = client.get("/state").json
    client.get("/builds")
    assert client.get("/state").json == before
    build = studio.newest_builds[0]
    client.post("/demo/elsewhere", data={"build_id": build.id})
    assert client.get("/state").json["version"] > before["version"]


def test_demo_controls_do_not_exist_in_local_mode(tmp_path):
    app = create_app(
        {"MODE": "local", "DATABASE": str(tmp_path / "local.sqlite")}, instance_path=str(tmp_path)
    )
    with app.app_context():
        init_db()
    client = app.test_client()
    assert client.get("/demo").status_code == 404
    assert client.post("/demo/scenario", data={"scenario": "studio"}).status_code == 404
    assert client.post("/demo/elsewhere", data={"build_id": 1}).status_code == 404
    assert "/demo" not in client.get("/").text
