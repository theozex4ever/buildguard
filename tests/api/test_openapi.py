"""The OpenAPI document matches the app, and the reference page renders it."""

import re

import pytest

from app.openapi import DOCUMENT, SCHEMAS
from tests.api import contract

OPERATIONS = [
    (method, path, operation)
    for path, methods in DOCUMENT["paths"].items()
    for method, operation in methods.items()
]


def test_every_route_is_documented_and_every_documented_route_exists(app):
    registered = {
        (method, re.sub(r"<(?:[^:<>]+:)?(\w+)>", r"{\1}", rule.rule))
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api")
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    assert registered == {(method.upper(), path) for method, path, _op in OPERATIONS}


def test_document_is_served_as_json(api):
    response = api.request("GET", "/openapi.json", 200)
    assert response.get_json() == DOCUMENT
    assert response.get_json()["openapi"].startswith("3.1")


def test_operation_ids_are_unique_and_tags_are_declared():
    ids = [op["operationId"] for *_route, op in OPERATIONS]
    assert len(ids) == len(set(ids))
    assert {tag for *_route, op in OPERATIONS for tag in op["tags"]} == {
        tag["name"] for tag in DOCUMENT["tags"]
    }


@pytest.mark.parametrize("name", SCHEMAS)
def test_schema_examples_are_valid(name):
    schema = SCHEMAS[name]
    assert set(schema["required"]) <= set(schema["properties"])
    for example in schema["examples"]:
        found = contract.problems(schema, example)
        if name == "DefectEdit":
            assert example.keys() < schema["properties"].keys()
        assert found == []


def test_error_examples_are_valid():
    for response in DOCUMENT["components"]["responses"].values():
        content = response["content"]["application/json"]
        assert contract.problems(content["schema"], content["example"]) == []


def test_path_parameters_are_declared():
    for _method, path, operation in OPERATIONS:
        declared = [p["name"] for p in operation.get("parameters", []) if p["in"] == "path"]
        assert sorted(declared) == sorted(re.findall(r"\{(\w+)\}", path))


def test_every_reference_resolves_and_every_schema_is_used():
    used = set()

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                assert contract.resolve(node)
                used.add(node["$ref"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(DOCUMENT)
    for section, entries in DOCUMENT["components"].items():
        assert {f"#/components/{section}/{name}" for name in entries} <= used


def test_docs_page_lists_every_operation_and_obeys_the_csp(api):
    response = api.request("GET", "/docs", 200)
    html = response.get_data(as_text=True)
    for _method, path, operation in OPERATIONS:
        assert f'id="{operation["operationId"]}"' in html
        assert f"<code>{path}</code>" in html
    for name in SCHEMAS:
        assert f'id="schema-{name}"' in html
    assert "<script" not in html
    assert "<style" not in html
    assert not re.search(r"\s(style|on\w+)=", html)
    assert not re.search(r'(src|href)="(https?:)?//', html)
    assert "style-src 'self'" in response.headers["Content-Security-Policy"]
    assert 'href="/"' in html


def test_docs_page_links_and_ids_are_sound(app, api):
    html = api.request("GET", "/docs", 200).get_data(as_text=True)
    ids = re.findall(r'\sid="([^"]+)"', html)
    assert len(ids) == len(set(ids))
    assert set(re.findall(r'href="#([^"]+)"', html)) <= set(ids)
    for sheet in re.findall(r'<link rel="stylesheet" href="([^"]+)"', html):
        assert app.test_client().get(sheet).status_code == 200
