"""Global hourly circuit breaker (threat model D5, C6; ai-call-design §2; ADR-0002, ADR-0010).

Counts every gateway HTTP attempt (all jobs, all sessions) in a fixed 1-hour window, bucket
`ai_global`, on the BE6 Postgres counters. `acquire()` takes a slot before the attempt; at the
limit it refuses, and the first refusal in a window writes one `security_event`
(`ai_breaker_open`). A slot is given back (`release`) when no HTTP call follows (for example the
session's own budget was used up), so the breaker counts attempts, not intentions.
"""

from __future__ import annotations

import hmac
from datetime import timedelta
from hashlib import sha256
from typing import Final

from app.ratelimit import AI_GLOBAL, Decision, RateLimiter, RateLimitStore
from app.ratelimit.store import window_floor
from app.session.clock import Clock

WINDOW: Final = timedelta(hours=1)
_DOMAIN: Final = "rl-ai-global"  # domain-separated like ratelimit/keys.py (C13)


class Breaker:
    def __init__(
        self,
        limiter: RateLimiter,
        store: RateLimitStore,
        *,
        limit: int,
        rate_limit_key: str,
        clock: Clock,
    ) -> None:
        self._limiter = limiter
        self._store = store
        self._limit = limit
        self._key = hmac.new(rate_limit_key.encode(), _DOMAIN.encode(), sha256).digest()
        self._clock = clock

    async def acquire(self) -> Decision:
        d = await self._limiter.acquire(AI_GLOBAL, self._key, limit=self._limit, window=WINDOW)
        if not d.allowed:
            now = self._clock()
            await self._store.security_event(
                "ai_breaker_open",
                now,
                window_floor(now, WINDOW),
                self._limit,
                {"bucket": AI_GLOBAL, "limit": self._limit},
            )
        return d

    async def release(self, decision: Decision) -> None:
        await self._limiter.release(AI_GLOBAL, self._key, decision)
