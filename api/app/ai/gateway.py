"""The AI gateway (ai-call-design §2-4, §9; ADR-0002, ADR-0005, ADR-0007, ADR-0009).

`AiGateway.run(req)` makes one logical AI call:

0. **Input check** (`inputs.check_input`): free text must be `MaskedText`, nothing the masker
   hides, no identifiers. A violation raises; nothing is sent, spent or stored.
1. **Kill switch** `AI_ENABLED=false` → `skipped_disabled`, no HTTP call.
2. Per attempt, after waiting 3 s before attempt 2:
   a. **Hourly breaker** (`ai_global`, Postgres counters) → `skipped_breaker`, no HTTP call.
   b. **Per-session budget**: word/understand take one of the 20 calls (each attempt counts);
      report takes its one reserved slot on attempt 1 (its retry is inside the slot).
      Used up → `skipped_budget`, and the breaker slot is given back.
   c. **HTTP** with the per-attempt deadline (8 s conversation, 30 s report).
   d. **Provider check**: the serving provider must be on the allow-list, else the reply is
      discarded unread (`rejected_provider`).
   e. **Parse → schema** (the job's Pydantic model, extra keys rejected) → **job checks**.
   f. One **`ai_call` row**, written after the checks with the final status.
3. **Retry once** on timeout, network error, 429/5xx, non-JSON, wrong provider, schema or job
   check failure. No retry on 400/401/402/403 (logged at error level). The report retry runs only
   if it can still finish inside the 35 s user-facing bound.
4. **Fallback**: two failures (or one non-retryable) → `ok=False` with the caller's fallback; for
   word/understand the session goes `tap_only` (`ai_failures`). Kill switch, breaker and cap also
   switch it (`ai_disabled`, `breaker`, `cap`). The report never changes the session mode.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Final, Protocol
from uuid import UUID

from opentelemetry import trace
from pydantic import ValidationError

from app.ai import contracts as c
from app.ai.contracts import AiOutcome, AiRequest
from app.ai.inputs import check_input
from app.ai.openrouter import (
    HttpReply,
    Transport,
    TransportError,
    TransportTimeout,
    build_body,
    canonical_json,
)
from app.ai.store import AiCallRow, AiStore, Reservation
from app.ai.tracing import NoopTracer, Tracer
from app.config import Settings
from app.ratelimit import Decision
from app.safety.masker import MASKER_VERSION, mask

log = logging.getLogger("app.ai")
_otel = trace.get_tracer("career-guide-api")

NO_RETRY_STATUS: Final = frozenset({400, 401, 402, 403})
MAX_CALL_CAP: Final = 20  # the CHECK on session.ai_calls_used


class BreakerLike(Protocol):
    async def acquire(self) -> Decision: ...

    async def release(self, decision: Decision) -> None: ...


@dataclass(frozen=True, slots=True)
class GatewayConfig:
    ai_enabled: bool = True
    call_cap: int = 20
    timeout_conversation_s: float = 8.0
    timeout_report_s: float = 30.0
    model_conversation: str = ""
    model_report: str = ""
    provider_allowlist: tuple[str, ...] = ()
    provider: str = "openrouter"  # transport name, for log lines only
    retry_delay_s: float = 3.0
    report_bound_s: float = 35.0
    min_report_retry_s: float = 5.0  # a report retry with less time than this left is skipped

    @classmethod
    def from_settings(cls, s: Settings) -> GatewayConfig:
        anth = s.ai_provider == "anthropic"
        return cls(
            ai_enabled=s.ai_enabled,
            call_cap=min(max(s.ai_call_cap, 0), MAX_CALL_CAP),
            timeout_conversation_s=s.ai_timeout_conversation_s,
            timeout_report_s=s.ai_timeout_report_s,
            model_conversation=(
                s.anthropic_model_conversation if anth else s.openrouter_model_conversation
            ).strip(),
            model_report=(s.anthropic_model_report if anth else s.openrouter_model_report).strip(),
            provider_allowlist=s.provider_allowlist(),
            provider=s.ai_provider,
        )


@dataclass(frozen=True, slots=True)
class _Attempt:
    """What one HTTP attempt produced, before its row is written."""

    status: str
    retryable: bool = True
    output: dict[str, Any] | None = None  # validated output (ok) or raw output (invalid)
    model_used: str | None = None
    provider_used: str | None = None
    http_status: int | None = None
    error_code: str | None = None
    validation_errors: tuple[str, ...] = ()
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_usd: float | None = None


class AiGateway:
    def __init__(
        self,
        *,
        config: GatewayConfig,
        transport: Transport,
        store: AiStore,
        breaker: BreakerLike,
        tracer: Tracer | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self._transport = transport
        self._store = store
        self._breaker = breaker
        self._tracer = tracer or NoopTracer()
        self._sleep = sleep
        self._monotonic = monotonic

    async def aclose(self) -> None:
        await self._transport.aclose()

    # ------------------------------------------------------------------ public API

    async def run(self, req: AiRequest) -> AiOutcome:
        check_request(req)
        cfg, job = self.config, req.job
        conversation = job in c.CONVERSATION_JOBS
        fallback = req.fallback_value()
        rows: list[int] = []

        if not cfg.ai_enabled:
            return await self._skip(req, 1, c.SKIPPED_DISABLED, c.TAP_AI_DISABLED, None, rows)

        model = self._model(job)
        config_problem = _config_problem(model, cfg.provider_allowlist)
        if config_problem:
            log.error("ai gateway not configured: %s (job=%s)", config_problem, job)
            att = _Attempt(c.ERROR, retryable=False, error_code=config_problem)
            await self._write(req, 1, att, None, fallback)
            rows.append(1)
            return await self._fail(req, att, 0, rows)

        started = self._monotonic()
        reservation: Reservation | None = None
        last: _Attempt | None = None
        attempts = 0
        timeout = cfg.timeout_conversation_s if conversation else cfg.timeout_report_s
        for attempt in (1, 2):
            if attempt == 2:
                await self._sleep(cfg.retry_delay_s)
            gate = await self._breaker.acquire()
            if not gate.allowed:
                return await self._skip(
                    req, attempt, c.SKIPPED_BREAKER, c.TAP_BREAKER, reservation, rows, attempts
                )
            if conversation or attempt == 1:
                got = await self._reserve(req)
                if got is None:
                    await self._breaker.release(gate)
                    return await self._skip(
                        req, attempt, c.SKIPPED_BUDGET, c.TAP_CAP, reservation, rows, attempts
                    )
                reservation = got
                if attempt == 1:
                    self._tracer.start_session_trace(str(reservation.trace_ref))

            attempts += 1
            last = await self._attempt(req, attempt, model, timeout, reservation)
            retry_timeout = self._retry_timeout(job, started, timeout)
            can_retry = attempt == 1 and last.retryable and retry_timeout is not None
            final = last.status == c.OK or not can_retry
            row_fallback = (
                c.FALLBACK_NONE
                if last.status == c.OK or not final
                else req.fallback_for(last.status, last.error_code, last.validation_errors)
            )
            await self._write(req, attempt, last, reservation, row_fallback)
            rows.append(attempt)
            if last.status == c.OK:
                return AiOutcome(True, last.output, c.OK, attempts, c.FALLBACK_NONE, None, (),
                                 len(rows))  # fmt: skip
            if final:
                break
            timeout = retry_timeout or timeout
        assert last is not None
        return await self._fail(req, last, attempts, rows)

    async def record_skip(self, req: AiRequest, *, status: str, fallback: str) -> None:
        check_request(req)
        if status not in c.SKIPPED:
            raise ValueError(f"record_skip: status must be one of {sorted(c.SKIPPED)}")
        if fallback not in c.FALLBACKS:
            raise ValueError("record_skip: unknown fallback")
        await self._write(req, 1, _Attempt(status, retryable=False), None, fallback)

    # ------------------------------------------------------------------ steps

    def _model(self, job: str) -> str:
        cfg = self.config
        return cfg.model_conversation if job in c.CONVERSATION_JOBS else cfg.model_report

    async def _reserve(self, req: AiRequest) -> Reservation | None:
        if req.job in c.CONVERSATION_JOBS:
            return await self._store.reserve_conversation_call(req.session_id, self.config.call_cap)
        return await self._store.reserve_report_call(req.session_id)

    def _retry_timeout(self, job: str, started: float, timeout: float) -> float | None:
        """The timeout for attempt 2, or None when a report retry cannot fit the 35 s bound."""
        if job in c.CONVERSATION_JOBS:
            return timeout
        cfg = self.config
        left = cfg.report_bound_s - (self._monotonic() - started) - cfg.retry_delay_s
        if left < cfg.min_report_retry_s:
            return None
        return min(cfg.timeout_report_s, left)

    async def _attempt(
        self, req: AiRequest, attempt: int, model: str, timeout: float, res: Reservation | None
    ) -> _Attempt:
        body = build_body(
            req.prompt, req.user, model=model, allowlist=self.config.provider_allowlist
        )
        ctx = self._tracer.span(
            req.job,
            {"session_ref": str(res.trace_ref) if res else None, "attempt": attempt,
             "slot": req.slot, "model": model, "prompt_sha": req.prompt.sha},
        )  # fmt: skip
        with _otel.start_as_current_span("ai.attempt") as span:
            span.set_attribute("ai.job", req.job)
            span.set_attribute("ai.attempt", attempt)
            t0 = self._monotonic()
            try:
                reply = await self._transport.post(body, timeout=timeout)
            except TransportTimeout:
                out = _Attempt(c.TIMEOUT, error_code="timeout")
            except TransportError as e:
                out = _Attempt(c.ERROR, error_code=f"network:{e}"[:60])
            else:
                out = self._read(req, reply)
            out = replace(out, latency_ms=max(0, int((self._monotonic() - t0) * 1000)))
            span.set_attribute("ai.status", out.status)
            if out.http_status is not None:
                span.set_attribute("http.status_code", out.http_status)
        self._tracer.end(ctx, out.output if out.status == c.OK else None, out.status)
        return out

    def _read(self, req: AiRequest, reply: HttpReply) -> _Attempt:
        code = reply.status
        if code in NO_RETRY_STATUS:
            log.error(
                "%s refused the call: http %s (job=%s); check key/credit",
                self.config.provider, code, req.job,
            )  # fmt: skip
            return _Attempt(c.ERROR, retryable=False, http_status=code, error_code=f"http_{code}")
        if code == 429 or code >= 500:
            return _Attempt(c.ERROR, http_status=code, error_code=f"http_{code}")
        if not 200 <= code < 300:
            log.error("%s: unexpected http %s (job=%s)", self.config.provider, code, req.job)
            return _Attempt(c.ERROR, retryable=False, http_status=code, error_code=f"http_{code}")
        try:
            data = json.loads(reply.text)
        except ValueError:
            return _Attempt(c.INVALID, http_status=code, error_code="non_json_body",
                            validation_errors=("non_json_body",))  # fmt: skip
        if not isinstance(data, dict):
            return _Attempt(c.INVALID, http_status=code, error_code="non_json_body",
                            validation_errors=("non_json_body",))  # fmt: skip
        model_used = _str_or_none(data.get("model"))
        provider = _str_or_none(data.get("provider"))
        tokens_in, tokens_out, cost = _usage(data.get("usage"))
        meta: dict[str, Any] = {
            "http_status": code,
            "model_used": model_used,
            "provider_used": provider,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "cost_usd": cost,
        }

        # 0. Provider check, before reading the content (threat model I8).
        if provider is None or provider not in self.config.provider_allowlist:
            return _Attempt(c.REJECTED_PROVIDER, error_code="provider_not_allowed",
                            validation_errors=("provider_not_allowed",), **meta)  # fmt: skip
        if isinstance(data.get("error"), dict):
            return _Attempt(c.ERROR, error_code="upstream_error", **meta)

        # 1. Parse the model's JSON.
        raw = _content(data)
        if raw is None:
            return _Attempt(c.INVALID, error_code="no_content", validation_errors=("no_content",),
                            **meta)  # fmt: skip
        parsed = extract_json(raw)
        if parsed is _NO_JSON:
            # A masked, short head of the reply, so a non_json row can be debugged (YAA-199).
            head = str(mask(" ".join(raw.split())[:RAW_HEAD_CHARS]))
            return _Attempt(c.INVALID, error_code="non_json",
                            validation_errors=("non_json", f"raw:{head}"), **meta)  # fmt: skip
        if not isinstance(parsed, dict):
            return _Attempt(c.INVALID, error_code="non_json", validation_errors=("not_object",),
                            output={"_raw": parsed}, **meta)  # fmt: skip

        # 1b. Schema (Pydantic model mirroring schema.json; extra keys rejected).
        output = parsed
        if req.output_model is not None:
            try:
                output = req.output_model.model_validate(parsed).model_dump(mode="json")
            except ValidationError as e:
                errs = tuple(
                    f"schema:{'.'.join(str(p) for p in x['loc'])}:{x['type']}" for x in e.errors()
                )[:20]
                return _Attempt(c.INVALID, error_code="schema", validation_errors=errs,
                                output=parsed, **meta)  # fmt: skip

        # 2. Job checks.
        if req.validate is not None:
            try:
                job_errs = tuple(str(x) for x in req.validate(output))[:20]
            except Exception:  # a crashing check must not crash the turn
                log.exception("ai job check crashed (job=%s)", req.job)
                job_errs = ("job_check_crashed",)
            if job_errs:
                return _Attempt(c.INVALID, error_code="job_check", validation_errors=job_errs,
                                output=parsed, **meta)  # fmt: skip
        return _Attempt(c.OK, output=output, **meta)

    async def _skip(
        self,
        req: AiRequest,
        attempt: int,
        status: str,
        reason: str,
        reservation: Reservation | None,
        rows: list[int],
        attempts: int = 0,
    ) -> AiOutcome:
        fallback = req.fallback_value()
        att = _Attempt(status, retryable=False)
        await self._write(req, attempt, att, reservation, fallback)
        rows.append(attempt)
        tap = await self._tap_only(req, reason)
        return AiOutcome(False, None, status, attempts, fallback, tap, (), len(rows))

    async def _fail(
        self, req: AiRequest, last: _Attempt, attempts: int, rows: list[int]
    ) -> AiOutcome:
        soft = req.soft_check_failure(last.status, last.error_code, last.validation_errors)
        tap = None if soft else await self._tap_only(req, c.TAP_AI_FAILURES)
        fb = req.fallback_for(last.status, last.error_code, last.validation_errors)
        return AiOutcome(False, None, last.status, attempts, fb, tap, last.validation_errors,
                         len(rows))  # fmt: skip

    async def _tap_only(self, req: AiRequest, reason: str) -> str | None:
        if req.job not in c.CONVERSATION_JOBS:
            return None
        await self._store.set_tap_only(req.session_id, reason)
        return reason

    async def _write(
        self, req: AiRequest, attempt: int, a: _Attempt, res: Reservation | None, fallback: str
    ) -> None:
        doc = canonical_json(req.user)
        row = AiCallRow(
            session_id=req.session_id,
            trace_ref=res.trace_ref if res else None,
            job=req.job,
            slot=req.slot,
            attempt=attempt,
            model_requested=self._model(req.job),
            model_used=a.model_used,
            provider_used=a.provider_used,
            prompt_version=req.prompt.version,
            prompt_sha=req.prompt.sha,
            masker_version=MASKER_VERSION,
            input_masked=json.loads(doc),
            input_sha=hashlib.sha256(doc.encode("utf-8")).hexdigest(),
            # The output is stored masked as well: a model can echo or invent a phone number.
            output=_mask_tree(a.output) if a.status != c.REJECTED_PROVIDER else None,
            status=a.status,
            http_status=a.http_status,
            error_code=a.error_code,
            validation_errors=a.validation_errors,
            latency_ms=a.latency_ms,
            tokens_in=a.tokens_in,
            tokens_out=a.tokens_out,
            cost_usd=a.cost_usd,
            fallback=fallback,
        )
        await self._store.insert_call(row)


# ---------------------------------------------------------------------- helpers


def check_request(req: AiRequest) -> None:
    if req.job not in c.JOBS:
        raise ValueError(f"unknown AI job {req.job!r}")
    if req.prompt.job != req.job:
        raise ValueError(f"prompt is for {req.prompt.job!r}, not {req.job!r}")
    if req.fallback is not None and req.fallback not in c.FALLBACKS:
        raise ValueError(f"unknown fallback {req.fallback!r}")
    check_input(req.user, session_id=req.session_id)


def _config_problem(model: str, allowlist: tuple[str, ...]) -> str | None:
    if not model:
        return "model_not_configured"
    if not allowlist:
        return "provider_allowlist_empty"
    return None


def _str_or_none(v: Any) -> str | None:
    return v if isinstance(v, str) and v else None


def _int_or_none(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _usage(u: Any) -> tuple[int | None, int | None, float | None]:
    if not isinstance(u, Mapping):
        return None, None, None
    cost = u.get("cost")
    ok_cost = isinstance(cost, int | float) and not isinstance(cost, bool) and cost >= 0
    return (
        _int_or_none(u.get("prompt_tokens")),
        _int_or_none(u.get("completion_tokens")),
        float(cost) if ok_cost and cost is not None else None,
    )


_NO_JSON: Final = object()
RAW_HEAD_CHARS: Final = 200


def extract_json(raw: str) -> Any:
    """The model's JSON value, or `_NO_JSON`.

    Accepts plain JSON, JSON in one surrounding code fence, and one complete JSON object after a
    preamble (and before a closing fence / whitespace). Anything else, including a truncated
    object or trailing prose, is rejected: partial JSON is never accepted.
    """
    text = raw.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    start = text.find("{")
    if start < 0:
        return _NO_JSON
    try:
        value, end = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return _NO_JSON
    if text[end:].strip() not in ("", "```"):
        return _NO_JSON
    return value


def _content(data: Mapping[str, Any]) -> str | None:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], Mapping):
        return None
    msg = choices[0].get("message")
    content = msg.get("content") if isinstance(msg, Mapping) else None
    return content if isinstance(content, str) else None


def _mask_tree(v: Any) -> Any:
    if isinstance(v, str):
        return str(mask(v))
    if isinstance(v, Mapping):
        return {k: _mask_tree(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_mask_tree(x) for x in v]
    return v


def session_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))
