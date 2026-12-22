"""Canned replies for the unmerged endpoints, in the style of the AI FakeGateway: the scenario
supplies the reply, the fake checks the request against the contract and hands the reply back.
It never decides anything, so a step served by it proves contract shape only."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fakes import contract


@dataclass(frozen=True)
class FakeResponse:
    status_code: int
    body: Any


class FakeEndpoints:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def handle(
        self, method: str, path: str, body: Any, reply: Any, *, status: int = 200
    ) -> FakeResponse:
        self.calls.append((method, path))
        req = contract.request_schema(method, path)
        if req is not None:
            bad = contract.errors(body, req)
            assert not bad, f"fake {method} {path}: request breaks the contract: {bad}"
        return FakeResponse(status, reply)
