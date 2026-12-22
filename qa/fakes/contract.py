"""A small OpenAPI 3.1 checker over api/openapi.yaml: enough of JSON Schema for the contract
(type incl. lists, number, null; required, properties, items, enum, const, oneOf, allOf,
min/max, minItems/maxItems, minLength/maxLength, pattern, additionalProperties). `format` and
`contentMediaType` are ignored; any other unknown keyword raises."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

CONTRACT = Path(__file__).resolve().parents[2] / "api" / "openapi.yaml"
_DOC: dict[str, Any] | None = None
_TYPES = {"object": dict, "array": list, "string": str}


def doc() -> dict[str, Any]:
    global _DOC
    if _DOC is None:
        _DOC = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    return _DOC


def schema(name: str) -> dict[str, Any]:
    return {"$ref": f"#/components/schemas/{name}"}


def _ref(node: dict[str, Any]) -> dict[str, Any]:
    target: Any = doc()
    for part in node["$ref"].removeprefix("#/").split("/"):
        target = target[part]
    return target  # type: ignore[no-any-return]


# Keywords errors() enforces, and keywords that carry no rule (annotations). `format` and
# `contentMediaType` are ignored on purpose: the contract uses them as hints, not as checks.
_CHECKED = {
    "$ref", "type", "const", "enum", "oneOf", "allOf", "properties", "required",
    "additionalProperties", "items", "minItems", "maxItems", "minLength", "maxLength",
    "minimum", "maximum", "pattern",
}  # fmt: skip
_IGNORED = {"description", "example", "default", "readOnly", "format", "contentMediaType", "title"}


def _is_type(value: Any, t: str) -> bool:
    if t == "null":
        return value is None
    if t == "boolean":
        return isinstance(value, bool)
    if t in ("integer", "number"):
        if isinstance(value, bool):
            return False
        return isinstance(value, int) if t == "integer" else isinstance(value, (int, float))
    return isinstance(value, _TYPES[t])


def errors(value: Any, node: dict[str, Any], at: str = "$") -> list[str]:
    """Every way `value` breaks `node`; an empty list means it fits the contract.
    Raises ValueError on a schema keyword it does not know, so a rule is never skipped silently."""
    while "$ref" in node:
        node = _ref(node)
    unknown = set(node) - _CHECKED - _IGNORED
    if unknown:
        raise ValueError(f"{at}: contract checker does not support {sorted(unknown)}")
    out: list[str] = []
    for sub in node.get("allOf", []):
        out += errors(value, sub, at)
    if "const" in node and value != node["const"]:
        return [f"{at}: expected {node['const']!r}, got {value!r}"]
    if "enum" in node and value not in node["enum"]:
        return [f"{at}: {value!r} not in {node['enum']}"]
    if "oneOf" in node:
        if not any(not errors(value, n, at) for n in node["oneOf"]):
            return [f"{at}: {value!r} fits none of the oneOf options"]
        return out
    t = node.get("type")
    types = [t] if isinstance(t, str) else list(t or [])
    if types:
        matched = [x for x in types if _is_type(value, x)]
        if not matched:
            return out + [f"{at}: expected {'/'.join(types)}, got {value!r}"]
        types = matched
    if "number" in types or "integer" in types:
        if "minimum" in node and value < node["minimum"]:
            out.append(f"{at}: {value} < {node['minimum']}")
        if "maximum" in node and value > node["maximum"]:
            out.append(f"{at}: {value} > {node['maximum']}")
    if "string" in types:
        if "minLength" in node and len(value) < node["minLength"]:
            out.append(f"{at}: shorter than {node['minLength']}")
        if "maxLength" in node and len(value) > node["maxLength"]:
            out.append(f"{at}: longer than {node['maxLength']}")
        if "pattern" in node and not re.search(node["pattern"], value):
            out.append(f"{at}: {value!r} does not match {node['pattern']}")
    if "object" in types or (not types and isinstance(value, dict) and "properties" in node):
        props = node.get("properties", {})
        if not isinstance(props, dict):
            raise ValueError(f"{at}: properties must be a mapping")
        out += [f"{at}.{k}: required" for k in node.get("required", []) if k not in value]
        for k, v in value.items():
            if k in props:
                out += errors(v, props[k], f"{at}.{k}")
            elif node.get("additionalProperties") is False:
                out.append(f"{at}.{k}: not allowed")
    if "array" in types:
        if "minItems" in node and len(value) < node["minItems"]:
            out.append(f"{at}: fewer than {node['minItems']} items")
        if "maxItems" in node and len(value) > node["maxItems"]:
            out.append(f"{at}: more than {node['maxItems']} items")
        for i, v in enumerate(value):
            out += errors(v, node.get("items", {}), f"{at}[{i}]")
    return out


def operation(method: str, path: str) -> dict[str, Any]:
    return doc()["paths"][path][method.lower()]  # type: ignore[no-any-return]


def request_schema(method: str, path: str) -> dict[str, Any] | None:
    body = operation(method, path).get("requestBody")
    return body["content"]["application/json"]["schema"] if body else None  # type: ignore[no-any-return]


def response_schema(method: str, path: str, status: int) -> dict[str, Any] | None:
    resp = operation(method, path)["responses"].get(str(status))
    if resp is None:
        return None
    while "$ref" in resp:
        resp = _ref(resp)
    content = resp.get("content", {}).get("application/json")
    return content["schema"] if content else None  # type: ignore[no-any-return]
