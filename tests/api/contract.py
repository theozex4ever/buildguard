"""Checks API traffic against the OpenAPI document with the JSON Schema subset it uses."""

from __future__ import annotations

import re

from app.openapi import DOCUMENT

TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "integer": int,
    "null": type(None),
}
KEYWORDS = {
    *("$ref", "anyOf", "type", "enum", "format", "minimum", "maximum", "maxLength", "items"),
    *("properties", "required", "additionalProperties"),
    *("description", "examples", "default", "contentMediaType"),  # annotations
}


def resolve(node: dict) -> dict:
    while "$ref" in node:
        found = DOCUMENT
        for part in node["$ref"].removeprefix("#/").split("/"):
            found = found[part]
        node = found
    return node


def _is(value, name: str) -> bool:
    if isinstance(value, bool):
        return name == "boolean"
    return isinstance(value, TYPES[name])


def problems(schema: dict, value, where: str = "body") -> list[str]:
    schema = resolve(schema)
    assert schema.keys() <= KEYWORDS, f"checker does not know {schema.keys() - KEYWORDS}"
    if "anyOf" in schema:
        tried = [problems(option, value, where) for option in schema["anyOf"]]
        return [] if [] in tried else min(tried, key=len)
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(value, name) for name in names):
            return [f"{where}: {value!r} is not {names}"]
    if value is None:
        return []
    found = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{where}: {value!r} is not in {schema['enum']}")
    if value < schema.get("minimum", value) if isinstance(value, int) else False:
        found.append(f"{where}: {value} is below the minimum")
    if value > schema.get("maximum", value) if isinstance(value, int) else False:
        found.append(f"{where}: {value} is above the maximum")
    if isinstance(value, str):
        if len(value) > schema.get("maxLength", len(value)):
            found.append(f"{where}: too long")
        if schema.get("format") == "date-time" and not re.fullmatch(
            r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value
        ):
            found.append(f"{where}: {value!r} is not a UTC timestamp")
    if isinstance(value, list):
        for index, entry in enumerate(value):
            found += problems(schema["items"], entry, f"{where}[{index}]")
    if isinstance(value, dict) and "properties" in schema:
        found += [f"{where}: no {name}" for name in schema.get("required", ()) if name not in value]
        for name, entry in value.items():
            if name in schema["properties"]:
                found += problems(schema["properties"][name], entry, f"{where}.{name}")
            else:
                found.append(f"{where}: {name} is not documented")
    return found


def operation_for(method: str, path: str) -> dict | None:
    """The documented operation serving a concrete path; literal segments win."""
    path = path.split("?")[0]
    for template in sorted(DOCUMENT["paths"], key=lambda t: t.count("{")):
        if re.fullmatch(re.sub(r"\{\w+\}", "[^/]+", template), path):
            return DOCUMENT["paths"][template].get(method.lower())
    return None


def check(method: str, path: str, response) -> None:
    """Status, media type and body must all be documented for this operation."""
    operation = operation_for(method, path)
    if operation is None:  # unknown route or method: only the error shape is promised
        assert response.status_code in (404, 405)
        schema = {"$ref": "#/components/schemas/Error"}
    else:
        documented = operation["responses"].get(str(response.status_code))
        assert documented, f"{method} {path} answered undocumented {response.status_code}"
        documented = resolve(documented)
        assert response.mimetype in documented["content"]
        schema = documented["content"][response.mimetype]["schema"]
        assert ("Location" in response.headers) == ("headers" in documented)
    if response.mimetype == "application/json":
        assert problems(schema, response.get_json()) == []
