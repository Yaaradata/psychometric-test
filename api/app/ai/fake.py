"""`FakeGateway`: scripted AI replies for other modules' tests (no network, no database).

    fake = FakeGateway()
    fake.script("word", {"text": "..."})              # next word call returns this output
    fake.script("understand", fail("timeout"))         # next understand call fails like 2 timeouts
    outcome = await fake.run(req)
    assert fake.calls[0].job == "word"

It keeps the gateway's contract so a job's tests stay honest:
* the same request check as `AiGateway` (unknown job, prompt/job mismatch, **unmasked text or an
  identifier in the input raises**);
* the output is validated with the request's Pydantic model and job checks; a scripted output
  that fails them gives `ok=False, status="invalid"` and the fallback, like the real gateway;
* a failed conversation call reports `tap_only_reason`, and `cap`/`breaker`/`disabled` skips
  can be scripted.
An unscripted call fails with `error` (the job's fallback path), so a missing script is visible.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.ai import contracts as c
from app.ai.contracts import AiOutcome, AiRequest
from app.ai.gateway import check_request

_TAP_FOR_SKIP = {
    c.SKIPPED_BUDGET: c.TAP_CAP,
    c.SKIPPED_BREAKER: c.TAP_BREAKER,
    c.SKIPPED_DISABLED: c.TAP_AI_DISABLED,
}


@dataclass(frozen=True, slots=True)
class Failure:
    """A scripted failure. `status` is an ai_call status other than `ok`."""

    status: str
    attempts: int = 2


def fail(status: str = c.TIMEOUT) -> Failure:
    if status == c.OK or status not in {
        c.TIMEOUT, c.ERROR, c.INVALID, c.REJECTED_PROVIDER, *c.SKIPPED
    }:  # fmt: skip
        raise ValueError(f"fail(): not a failure status: {status!r}")
    return Failure(status, 0 if status in c.SKIPPED else 2)


@dataclass
class FakeGateway:
    scripts: dict[str, deque[dict[str, Any] | Failure]] = field(
        default_factory=lambda: defaultdict(deque)
    )
    calls: list[AiRequest] = field(default_factory=list)
    skips: list[tuple[AiRequest, str, str]] = field(default_factory=list)

    def script(self, job: str, *replies: dict[str, Any] | Failure) -> FakeGateway:
        if job not in c.JOBS:
            raise ValueError(f"unknown AI job {job!r}")
        self.scripts[job].extend(replies)
        return self

    async def run(self, req: AiRequest) -> AiOutcome:
        check_request(req)
        self.calls.append(req)
        n = len(self.calls)
        queue = self.scripts[req.job]
        reply: dict[str, Any] | Failure = queue.popleft() if queue else Failure(c.ERROR, 1)
        if isinstance(reply, Failure):
            return self._failed(req, reply.status, reply.attempts, (), n)
        output = dict(reply)
        if req.output_model is not None:
            try:
                output = req.output_model.model_validate(output).model_dump(mode="json")
            except ValidationError as e:
                errs = tuple(
                    f"schema:{'.'.join(map(str, x['loc']))}:{x['type']}" for x in e.errors()
                )
                return self._failed(req, c.INVALID, 2, errs, n)
        if req.validate is not None:
            errs = tuple(req.validate(output))
            if errs:
                return self._failed(req, c.INVALID, 2, errs, n)
        return AiOutcome(True, output, c.OK, 1, c.FALLBACK_NONE, None, (), (n,))

    async def record_skip(self, req: AiRequest, *, status: str, fallback: str) -> int:
        check_request(req)
        if status not in c.SKIPPED or fallback not in c.FALLBACKS:
            raise ValueError("record_skip: bad status or fallback")
        self.skips.append((req, status, fallback))
        return -len(self.skips)

    @staticmethod
    def _failed(
        req: AiRequest, status: str, attempts: int, errs: tuple[str, ...], n: int
    ) -> AiOutcome:
        tap = None
        if req.job in c.CONVERSATION_JOBS:
            tap = _TAP_FOR_SKIP.get(status, c.TAP_AI_FAILURES)
        return AiOutcome(False, None, status, attempts, req.fallback_value(), tap, errs, (n,))


__all__ = ["FakeGateway", "Failure", "fail"]
