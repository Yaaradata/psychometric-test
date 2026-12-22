"""Scenario runner: drives a student through the API in steps.

A step is served by the real app when the app has that route (method + path), and by
`FakeEndpoints` with the step's canned `reply` when it does not. Real steps assert real behaviour
(status, shape and the step's `expect` values). Fake steps assert only that the request and the
canned reply fit api/openapi.yaml. They do not test behaviour. `Result.fake_steps` lists them so
the report can say so.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from fakes import contract
from fakes.endpoints import FakeEndpoints

from harness import ORIGIN, Harness  # isort: skip


@dataclass
class Step:
    name: str
    method: str
    path: str
    body: Any = None
    status: int = 200
    schema: str | None = None  # response schema name in components.schemas
    reply: Any = None  # canned reply used when no real route exists
    fake: bool = False  # serve from the canned reply even if the route exists (behaviour not merged)
    expect: dict[str, Any] = field(default_factory=dict)  # dotted path -> value, real steps only


@dataclass
class Result:
    real_steps: list[str] = field(default_factory=list)
    fake_steps: list[str] = field(default_factory=list)


def _get(body: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        body = body[int(part)] if isinstance(body, list) else body[part]
    return body


def _is_real(harness: Harness, method: str, path: str) -> bool:
    """The served OpenAPI lists exactly the routes the app has (same source test_contract uses)."""
    served = harness.client.app.openapi()["paths"]
    return any(
        method.lower() in ops and re.fullmatch(re.sub(r"\{[^/]+\}", "[^/]+", p), path)
        for p, ops in served.items()
    )


def run(harness: Harness, steps: list[Step]) -> Result:
    result, fakes, token = Result(), FakeEndpoints(), ""
    for s in steps:
        if not s.fake and _is_real(harness, s.method, s.path):
            headers = {**ORIGIN, **({"X-Session": token} if token else {})}
            r = harness.client.request(s.method, s.path, headers=headers, json=s.body)
            status, body = r.status_code, (r.json() if r.content else None)
            if s.path == "/api/sessions" and s.method == "POST":
                m = re.search(r"cg_session=([^;]+)", r.headers["set-cookie"])
                assert m, f"{s.name}: no session cookie"
                token = m.group(1)
                harness.client.cookies.clear()
            result.real_steps.append(s.name)
        else:
            assert token, f"{s.name}: a fake step needs a session from an earlier step"
            fake = fakes.handle(s.method, s.path, s.body, s.reply, status=s.status)
            status, body = fake.status_code, fake.body
            result.fake_steps.append(s.name)
        assert status == s.status, f"{s.name}: status {status}, wanted {s.status}: {body}"
        want = contract.response_schema(s.method, s.path, s.status)
        assert want is not None, f"{s.name}: the contract has no {s.status} JSON reply"
        bad = contract.errors(body, want)
        assert not bad, f"{s.name}: reply breaks the contract: {bad}"
        if s.schema:  # optional cross-check against a named schema
            bad = contract.errors(body, contract.schema(s.schema))
            assert not bad, f"{s.name}: reply breaks {s.schema}: {bad}"
        if s.name in result.real_steps:
            for dotted, want in s.expect.items():
                assert _get(body, dotted) == want, f"{s.name}: {dotted}"
    return result
