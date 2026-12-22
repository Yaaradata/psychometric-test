"""Rate limiter on fixed windows (FR-04, ADR-0010, threat model C13).

The generic counter API (`acquire`, `release`, `bump`) is what the AI hourly breaker (AI2) reuses
with bucket `ai_global`. The named helpers below it are the limits this product sets.

Design notes
* `acquire` reserves a slot *before* the work and is atomic, so parallel requests can never take
  more than `limit` slots, and a guess is counted even if the request is still running.
* A correct resume code is given back (`release`): only wrong codes use up the 5.
* The lock outlives the window (it is `now + 15 min`, taken at the failing try), so it is looked
  up across windows with `locked_until`.
* Nothing here logs or stores an IP or a username; keys are HMACs (keys.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from opentelemetry import trace

from app.config import Settings
from app.ratelimit import keys
from app.ratelimit.store import RateLimitStore, window_floor
from app.session.clock import Clock

_tracer = trace.get_tracer("career-guide-api")

# Buckets: names fixed by the CHECK on rate_limit.bucket.
RESUME_IP = "resume_ip"
RESUME_WRONG_GLOBAL = "resume_wrong_global"
ADMIN_LOGIN = "admin_login"
SESSION_CREATE_IP = "session_create_ip"
AI_GLOBAL = "ai_global"

RESUME_LIMIT, RESUME_WINDOW, RESUME_LOCK = 5, timedelta(minutes=15), timedelta(minutes=15)
ADMIN_LIMIT, ADMIN_WINDOW, ADMIN_LOCK = 5, timedelta(minutes=15), timedelta(minutes=15)
SESSION_LIMIT, SESSION_WINDOW = 30, timedelta(hours=1)
GLOBAL_WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after: int = 0  # seconds, for the Retry-After header when not allowed
    window_start: datetime | None = None  # the window a slot was taken in (for `release`)


def _retry(until: datetime, now: datetime) -> int:
    return max(1, int((until - now).total_seconds() + 0.999))


class RateLimiter:
    def __init__(self, store: RateLimitStore, settings: Settings, clock: Clock) -> None:
        self._store = store
        self._secret = settings.rate_limit_key.get_secret_value()
        self._session_limit = settings.session_create_ip_limit
        self._global_threshold = settings.resume_global_alert_threshold
        self._clock = clock

    # ------------------------------------------------------------ generic counter API (AI2)

    async def acquire(self, bucket: str, key: bytes, *, limit: int, window: timedelta) -> Decision:
        """Take one slot in the current window, or say how long until the next window."""
        now = self._clock()
        ws = window_floor(now, window)
        with _tracer.start_as_current_span("ratelimit.acquire") as span:
            span.set_attribute("ratelimit.bucket", bucket)
            taken = await self._store.reserve(bucket, key, ws, limit)
            span.set_attribute("ratelimit.allowed", taken is not None)
        if taken is None:
            return Decision(False, _retry(ws + window, now))
        return Decision(True, window_start=ws)

    async def release(self, bucket: str, key: bytes, decision: Decision) -> None:
        if decision.allowed and decision.window_start is not None:
            await self._store.release(bucket, key, decision.window_start)

    async def bump(self, bucket: str, key: bytes, *, window: timedelta) -> int:
        return await self._store.bump(bucket, key, window_floor(self._clock(), window))

    async def lock(self, bucket: str, key: bytes, *, window: timedelta, lock: timedelta) -> None:
        now = self._clock()
        await self._store.lock(bucket, key, window_floor(now, window), now + lock)

    async def locked_for(self, bucket: str, key: bytes) -> int:
        """Seconds left on a lock for this key, 0 when not locked."""
        now = self._clock()
        until = await self._store.locked_until(bucket, key, now)
        return _retry(until, now) if until else 0

    # ------------------------------------------------------------ session creation (D5)

    async def session_create(self, ip: str | None) -> Decision:
        """30 per IP per hour. The 31st is refused until the hour rolls over."""
        key = keys.ip_key(self._secret, ip)
        return await self.acquire(
            SESSION_CREATE_IP, key, limit=self._session_limit, window=SESSION_WINDOW
        )

    # ------------------------------------------------------------ resume code (S1, AC-04)

    async def resume_attempt(self, ip: str | None) -> Decision:
        """Call BEFORE looking the code up. Takes one of the 5 slots (so parallel guesses are
        counted at once); `resume_wrong` or `resume_ok` settles it."""
        key = keys.ip_key(self._secret, ip)
        left = await self.locked_for(RESUME_IP, key)
        if left:
            return Decision(False, left)
        return await self.acquire(RESUME_IP, key, limit=RESUME_LIMIT, window=RESUME_WINDOW)

    async def resume_ok(self, ip: str | None, attempt: Decision) -> None:
        """The code was right (including a right code on an expired session): not a wrong try."""
        await self.release(RESUME_IP, keys.ip_key(self._secret, ip), attempt)

    async def resume_wrong(self, ip: str | None, attempt: Decision) -> None:
        """The code was wrong or badly formed. The 5th wrong try starts the 15-min lock. Also
        counts toward the all-IP counter, which writes one `security_event` per window."""
        now = self._clock()
        key = keys.ip_key(self._secret, ip)
        if (
            attempt.window_start is not None
            and await self._store.count(RESUME_IP, key, attempt.window_start) >= RESUME_LIMIT
        ):
            await self.lock(RESUME_IP, key, window=RESUME_WINDOW, lock=RESUME_LOCK)
        total = await self.bump(
            RESUME_WRONG_GLOBAL, keys.global_key(self._secret), window=GLOBAL_WINDOW
        )
        if total >= self._global_threshold:
            await self._store.security_event(
                "resume_bruteforce_suspected",
                now,
                window_floor(now, GLOBAL_WINDOW),
                total,
                {"bucket": RESUME_WRONG_GLOBAL, "threshold": self._global_threshold},
            )

    # ------------------------------------------------------------ admin login (S5, D4)

    async def admin_login_attempt(self, username: str, ip: str | None) -> Decision:
        """5 failures per (account, IP) per 15 min, then 15 min locked. Call before checking the
        password; `admin_login_failed` / `admin_login_ok` settle it."""
        key = keys.user_ip_key(self._secret, username, ip)
        left = await self.locked_for(ADMIN_LOGIN, key)
        if left:
            return Decision(False, left)
        return await self.acquire(ADMIN_LOGIN, key, limit=ADMIN_LIMIT, window=ADMIN_WINDOW)

    async def admin_login_failed(self, username: str, ip: str | None, attempt: Decision) -> None:
        key = keys.user_ip_key(self._secret, username, ip)
        if (
            attempt.window_start is not None
            and await self._store.count(ADMIN_LOGIN, key, attempt.window_start) >= ADMIN_LIMIT
        ):
            await self.lock(ADMIN_LOGIN, key, window=ADMIN_WINDOW, lock=ADMIN_LOCK)
            now = self._clock()
            await self._store.security_event(
                "admin_lockout",
                now,
                window_floor(now, ADMIN_WINDOW),
                ADMIN_LIMIT,
                {"bucket": ADMIN_LOGIN},
            )

    async def admin_login_ok(self, username: str, ip: str | None) -> None:
        await self._store.clear(ADMIN_LOGIN, keys.user_ip_key(self._secret, username, ip))
