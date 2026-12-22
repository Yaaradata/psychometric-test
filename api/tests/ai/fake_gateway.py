"""FakeGateway: scripted responses per job, no network (ai-call-design §11)."""

from __future__ import annotations

from typing import Any

from app.ai.types import OK, GatewayResult


class FakeGateway:
    def __init__(self, script: dict[str, list[GatewayResult | dict[str, Any]]]) -> None:
        self.script = {k: list(v) for k, v in script.items()}
        self.calls: list[dict[str, Any]] = []

    async def call(self, *, job: str, **kw: Any) -> GatewayResult:
        self.calls.append({"job": job, **kw})
        nxt = self.script[job].pop(0)
        return nxt if isinstance(nxt, GatewayResult) else GatewayResult(OK, nxt)
