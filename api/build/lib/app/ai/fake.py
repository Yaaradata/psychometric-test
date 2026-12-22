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
    http_calls: int = 0  # model calls made, counting the retry (a gateway attempt each)

    def script(self, job: str, *replies: dict[str, Any] | Failure) -> FakeGateway:
        if job not in c.JOBS:
            raise ValueError(f"unknown AI job {job!r}")
        self.scripts[job].extend(replies)
        return self

    async def run(self, req: AiRequest) -> AiOutcome:
        check_request(req)
        self.calls.append(req)
        queue = self.scripts[req.job]
        first = queue.popleft() if queue else Failure(c.ERROR, 1)
        if isinstance(first, Failure):
            return self._failed(req, first.status, first.attempts, ())
        out, errs = self._check(req, first)
        if out is not None:
            self.http_calls += 1
            return AiOutcome(True, out, c.OK, 1, c.FALLBACK_NONE, None, (), 1)
        # Like the gateway: an invalid reply is retried once. The retry takes the next scripted
        # reply if there is one (so a test can script "bad, then good").
        self.http_calls += 1
        if not queue:
            self.http_calls += 1
            return self._failed(req, c.INVALID, 2, errs)
        second = queue.popleft()
        self.http_calls += 1
        if isinstance(second, Failure):
            return self._failed(req, second.status, 2, ())
        out, errs = self._check(req, second)
        if out is not None:
            return AiOutcome(True, out, c.OK, 2, c.FALLBACK_NONE, None, (), 2)
        return self._failed(req, c.INVALID, 2, errs)

    @staticmethod
    def _check(
        req: AiRequest, reply: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, tuple[str, ...]]:
        """(output, ()) when the reply passes the schema and the job checks, else (None, errors).
        Job-check errors are returned as-is; schema errors start with `schema:`."""
        output = dict(reply)
        if req.output_model is not None:
            try:
                output = req.output_model.model_validate(output).model_dump(mode="json")
            except ValidationError as e:
                return None, tuple(
                    f"schema:{'.'.join(map(str, x['loc']))}:{x['type']}" for x in e.errors()
                )
        if req.validate is not None:
            errs = tuple(req.validate(output))
            if errs:
                return None, errs
        return output, ()

    async def record_skip(self, req: AiRequest, *, status: str, fallback: str) -> None:
        check_request(req)
        if status not in c.SKIPPED or fallback not in c.FALLBACKS:
            raise ValueError("record_skip: bad status or fallback")
        self.skips.append((req, status, fallback))

    @staticmethod
    def _failed(req: AiRequest, status: str, attempts: int, errs: tuple[str, ...]) -> AiOutcome:
        tap = None
        code = "job_check" if status == c.INVALID else None
        soft = req.soft_check_failure(status, code, errs)
        if req.job in c.CONVERSATION_JOBS and not soft:
            tap = _TAP_FOR_SKIP.get(status, c.TAP_AI_FAILURES)
        fallback = req.fallback_for(status, code, errs)
        return AiOutcome(False, None, status, attempts, fallback, tap, errs, attempts or 1)


__all__ = ["FakeGateway", "Failure", "fail"]
