"""A small OpenAPI 3.1 checker over api/openapi.yaml: enough of JSON Schema for the contract
(type, required, properties, items, enum, const, oneOf, min/max, pattern, additionalProperties)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

CONTRACT = Path(__file__).resolve().parents[2] / "api" / "openapi.yaml"
_DOC: dict[str, Any] | None = None
_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool}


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


def errors(value: Any, node: dict[str, Any], at: str = "$") -> list[str]:
    """Every way `value` breaks `node`; an empty list means it fits the contract."""
    while "$ref" in node:
        node = _ref(node)
    out: list[str] = []
    if "const" in node and value != node["const"]:
        return [f"{at}: expected {node['const']!r}, got {value!r}"]
    if "enum" in node and value not in node["enum"]:
        return [f"{at}: {value!r} not in {node['enum']}"]
    if "oneOf" in node:
        if not any(not errors(value, n, at) for n in node["oneOf"]):
            return [f"{at}: {value!r} fits none of the oneOf options"]
        return []
    t = node.get("type")
    if t == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return [f"{at}: expected integer, got {value!r}"]
        if "minimum" in node and value < node["minimum"]:
            out.append(f"{at}: {value} < {node['minimum']}")
        if "maximum" in node and value > node["maximum"]:
            out.append(f"{at}: {value} > {node['maximum']}")
    elif t in _TYPES and not isinstance(value, _TYPES[t]):
        return [f"{at}: expected {t}, got {type(value).__name__}"]
    if t == "string":
        if "maxLength" in node and len(value) > node["maxLength"]:
            out.append(f"{at}: longer than {node['maxLength']}")
        if "pattern" in node and not re.search(node["pattern"], value):
            out.append(f"{at}: {value!r} does not match {node['pattern']}")
    if t == "object" or "properties" in node:
        props = node.get("properties", {})
        out += [f"{at}.{k}: required" for k in node.get("required", []) if k not in value]
        for k, v in value.items():
            if k in props:
                out += errors(v, props[k], f"{at}.{k}")
            elif node.get("additionalProperties") is False:
                out.append(f"{at}.{k}: not allowed")
    if t == "array":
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
