"""Bind the real gateway to one session for the `report` job.

`run_report` talks to the job-level `types.Gateway` (`call`, one HTTP attempt per call, no session).
`AiGateway.run(AiRequest)` is the session-aware one: it applies the kill switch, the hourly
breaker, the one reserved report call and the one retry inside the 35 s bound, and writes the
`ai_call` rows. This adapter makes exactly one `run` per `call`. The gateway has already retried, so
a failure is returned as not retryable and `run_report` goes straight to the template.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.ai import contracts as c
from app.ai.jobs.report import ReportOutput
from app.ai.prompts import Prompt
from app.ai.types import OK, GatewayResult


class SessionReportGateway:
    def __init__(self, gateway: c.Gateway, prompt: Prompt, session_id: UUID) -> None:
        self._gw, self._prompt, self._sid = gateway, prompt, session_id

    async def call(
        self, *, job: str, slot: str, attempt: int, system: str, user: dict[str, Any],
        schema: dict[str, Any], version: str,
    ) -> GatewayResult:  # fmt: skip
        req = c.AiRequest(
            job=c.REPORT,
            session_id=self._sid,
            prompt=self._prompt,
            user=user,
            output_model=ReportOutput,
            fallback=c.FALLBACK_TEMPLATE,
        )
        out = await self._gw.run(req)
        if out.ok and out.output is not None:
            return GatewayResult(OK, dict(out.output))
        return GatewayResult(out.status, None, retryable=False)
