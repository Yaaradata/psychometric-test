"""KB read service: one immutable KbSnapshot per snapshot version, cached, reloaded on a bump.

`current()` asks the database for the newest snapshot number (one cheap call, at most every
`recheck_s` seconds) and reloads only when it changed. `at(n)` rebuilds any past snapshot for
replay; the newest few are kept so a burst of replays does not hit the database each time.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable

from opentelemetry import metrics, trace

from app.kb.read.snapshot import KbSnapshot
from app.kb.read.source import KbSource, SnapshotMissing

_tracer = trace.get_tracer("career-guide-api")
_meter = metrics.get_meter("career-guide-api")
_loads = _meter.create_counter("kb.snapshot.loads", description="KB snapshots loaded from the DB")
_hits = _meter.create_counter("kb.snapshot.cache_hits", description="KB snapshot cache hits")


class SnapshotNotFound(LookupError):
    """Asked for a snapshot number the database has not reached."""


class KbReadService:
    def __init__(
        self,
        source: KbSource,
        release: str,
        *,
        recheck_s: float = 2.0,
        max_cached: int = 8,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._source = source
        self._release = release
        self._recheck_s = recheck_s
        self._max_cached = max(1, max_cached)
        self._clock = clock
        self._cache: OrderedDict[int, KbSnapshot] = OrderedDict()
        self._newest: int | None = None
        self._checked_at = float("-inf")
        self._lock = asyncio.Lock()

    async def current(self) -> KbSnapshot:
        """The newest snapshot, reloaded when the version has been bumped."""
        now = self._clock()
        if self._newest is not None and now - self._checked_at < self._recheck_s:
            return self._hit(self._newest)
        async with self._lock:
            now = self._clock()
            if self._newest is not None and now - self._checked_at < self._recheck_s:
                return self._hit(self._newest)
            version = await self._source.current_version()
            if version in self._cache:
                snap = self._hit(version)
            else:
                snap = await self._load(None)
            self._newest = snap.version
            self._checked_at = now
            return snap

    async def at(self, version: int) -> KbSnapshot:
        """Snapshot N, rebuilt from the database if it is not cached (replay)."""
        if version in self._cache:
            return self._hit(version)
        async with self._lock:
            if version in self._cache:
                return self._hit(version)
            return await self._load(version)

    def _hit(self, version: int) -> KbSnapshot:
        _hits.add(1)
        self._cache.move_to_end(version)
        return self._cache[version]

    async def _load(self, version: int | None) -> KbSnapshot:
        with _tracer.start_as_current_span("kb.snapshot.load") as span:
            span.set_attribute("kb.release", self._release)
            try:
                n, raw = await self._source.load(version)
            except SnapshotMissing as exc:
                raise SnapshotNotFound(f"KB snapshot {exc.args[0]} does not exist") from exc
            snap = KbSnapshot.build(n, self._release, raw)
            span.set_attribute("kb.version", n)
            span.set_attribute("kb.rows", sum(len(t) for t in snap.tables.values()))
        _loads.add(1)
        self._cache[n] = snap
        self._cache.move_to_end(n)
        while len(self._cache) > self._max_cached:
            oldest = next(iter(self._cache))
            if oldest == self._newest and len(self._cache) > 1:
                self._cache.move_to_end(oldest)  # never evict the newest
                continue
            del self._cache[oldest]
        return snap
