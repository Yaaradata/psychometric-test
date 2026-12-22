"""Contract check: for every route the app serves, the served OpenAPI must match
api/openapi.yaml (the contract). Routes not built yet are not checked."""

from pathlib import Path
from typing import Any

import yaml
from fastapi.testclient import TestClient

CONTRACT = Path(__file__).resolve().parents[1] / "openapi.yaml"
METHODS = {"get", "post", "put", "patch", "delete"}


def _resolve(node: Any, doc: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            target: Any = doc
            for part in node["$ref"].removeprefix("#/").split("/"):
                target = target[part]
            return _resolve(target, doc)
        return {k: _resolve(v, doc) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve(v, doc) for v in node]
    return node


def _shape(schema: dict[str, Any]) -> dict[str, Any]:
    """Compare what clients depend on: fields, required, and allowed values."""
    out: dict[str, Any] = {}
    if "properties" in schema:
        out["properties"] = {k: _shape(v) for k, v in sorted(schema["properties"].items())}
        out["required"] = sorted(schema.get("required", []))
    if "type" in schema:
        out["type"] = schema["type"]
    values = schema.get("enum") or ([schema["const"]] if "const" in schema else None)
    if values is not None:
        out["values"] = sorted(values, key=str)
    return out


def _normalise_const(shape: dict[str, Any]) -> dict[str, Any]:
    # `const: ok` (contract) and `enum: [ok]` (FastAPI) mean the same: drop the `type` hint when
    # values are given so both forms compare equal.
    if "values" in shape:
        shape.pop("type", None)
    if "properties" in shape:
        shape["properties"] = {k: _normalise_const(v) for k, v in shape["properties"].items()}
    return shape


def _operations(doc: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    doc = _resolve(doc, doc)
    ops = {}
    for path, item in doc["paths"].items():
        for method, op in item.items():
            if method in METHODS:
                ops[(path, method)] = op
    return ops


def _summary(op: dict[str, Any]) -> dict[str, Any]:
    responses = {}
    for code, resp in op.get("responses", {}).items():
        schema = resp.get("content", {}).get("application/json", {}).get("schema")
        responses[str(code)] = _normalise_const(_shape(schema)) if schema else None
    return {"operationId": op.get("operationId"), "responses": responses}


def test_served_routes_match_contract(client: TestClient) -> None:
    contract = _operations(yaml.safe_load(CONTRACT.read_text()))
    served = _operations(client.get("/openapi.json").json())
    assert served, "app serves no documented routes"
    for key, op in served.items():
        assert key in contract, f"{key} is served but not in api/openapi.yaml"
        assert _summary(op) == _summary(contract[key]), f"{key} differs from the contract"


def test_summary_row_matches_the_contract() -> None:
    """`Step.summary` is served as a bare array (`_shape` skips `items`), so the row model is
    compared on its own: field names, required, enums and item types (FE4 review, PR #54)."""
    from app.session.views import SummaryItem

    doc = yaml.safe_load(CONTRACT.read_text())
    raw = doc["components"]["schemas"]["Step"]["properties"]["summary"]["items"]
    row = _resolve(raw, doc)
    model = SummaryItem.model_json_schema()
    assert sorted(model["properties"]) == sorted(row["properties"])
    assert sorted(model.get("required", [])) == sorted(row["required"])
    assert model["properties"]["group"]["enum"] == row["properties"]["group"]["enum"]
    scalar = {"string": "str", "boolean": "bool", "integer": "int"}
    for name, spec in raw["properties"].items():
        ann = str(SummaryItem.model_fields[name].annotation).replace("app.session.views.", "")
        if spec.get("type") == "array":
            item = spec.get("items", {})
            want = item["$ref"].rsplit("/", 1)[-1] if "$ref" in item else scalar[item["type"]]
            assert f"list[{want}]" in ann, (name, ann)
        elif spec.get("type") in scalar:
            assert scalar[spec["type"]] in ann, (name, ann)
