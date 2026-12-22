"""KB read service with a fake source: immutability, caching, version bump, replay (YAA-60)."""

from __future__ import annotations

from typing import Any

import pytest

from app.kb.read import KB_TABLES, KbReadService, KbSnapshot, SnapshotNotFound
from app.kb.read.source import SnapshotMissing


def _row(i: str, **kw: Any) -> dict[str, Any]:
    return {"id": i, "version": 1, "release": "R1", "kb_version_from": 1, **kw}


class FakeSource:
    """Snapshots keyed by number; `bump()` adds a newer one."""

    def __init__(self) -> None:
        self.snaps: dict[int, dict[str, list[dict[str, Any]]]] = {
            1: {"careers": [_row("CA_B", tags=["x", "y"]), _row("CA_A")]}
        }
        self.loads: list[int | None] = []
        self.version_calls = 0

    def bump(self, raw: dict[str, list[dict[str, Any]]]) -> int:
        n = max(self.snaps) + 1
        self.snaps[n] = raw
        return n

    async def current_version(self) -> int:
        self.version_calls += 1
        return max(self.snaps)

    async def load(self, version: int | None) -> tuple[int, dict[str, list[dict[str, Any]]]]:
        self.loads.append(version)
        n = max(self.snaps) if version is None else version
        if n not in self.snaps:
            raise SnapshotMissing(n)
        return n, self.snaps[n]


class Clock:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def _svc(src: FakeSource, clock: Clock, **kw: Any) -> KbReadService:
    return KbReadService(src, "R1", recheck_s=2.0, clock=clock, **kw)


async def test_snapshot_has_every_kb_table_sorted_by_id() -> None:
    src, clock = FakeSource(), Clock()
    snap = await _svc(src, clock).current()
    assert set(snap.tables) == set(KB_TABLES)
    assert [r["id"] for r in snap.careers] == ["CA_A", "CA_B"]
    assert snap.courses == () and snap.glossary == () and snap.report_template == ()
    assert snap.by_id("careers", "CA_B") is not None and snap.by_id("careers", "nope") is None


async def test_snapshot_is_deeply_immutable() -> None:
    snap = await _svc(FakeSource(), Clock()).current()
    row = snap.careers[1]
    with pytest.raises(TypeError):
        row["title"] = "x"  # type: ignore[index]
    assert row["tags"] == ("x", "y")  # list became a tuple
    with pytest.raises(AttributeError):
        row["tags"].append("z")
    with pytest.raises(AttributeError):
        snap.version = 9  # type: ignore[misc]
    with pytest.raises(TypeError):
        snap.tables["careers"] = ()  # type: ignore[index]


async def test_loading_twice_gives_equal_objects() -> None:
    src = FakeSource()
    a = await _svc(src, Clock()).current()
    b = await _svc(src, Clock()).current()  # separate service: two real loads
    assert a is not b
    assert a == b
    assert KbSnapshot.build(1, "R1", src.snaps[1]) == a


async def test_cached_until_recheck_then_one_cheap_version_call() -> None:
    src, clock = FakeSource(), Clock()
    svc = _svc(src, clock)
    first = await svc.current()
    assert await svc.current() is first
    assert src.loads == [None] and src.version_calls == 1
    clock.t += 3  # past recheck window, version unchanged: no reload
    assert await svc.current() is first
    assert src.loads == [None] and src.version_calls == 2


async def test_version_bump_reloads_and_old_snapshot_stays_replayable() -> None:
    src, clock = FakeSource(), Clock()
    svc = _svc(src, clock)
    v1 = await svc.current()
    src.bump({"careers": [_row("CA_A", version=2, kb_version_from=2)]})
    assert await svc.current() is v1  # still inside the recheck window
    clock.t += 3
    v2 = await svc.current()
    assert v2.version == 2 and v2 is not v1
    assert [r["version"] for r in v2.careers] == [2]
    assert await svc.at(1) is v1  # replay from cache
    assert [r["id"] for r in v1.careers] == ["CA_A", "CA_B"]


async def test_at_rebuilds_an_evicted_snapshot_equal_to_the_original() -> None:
    src, clock = FakeSource(), Clock()
    svc = _svc(src, clock, max_cached=2)
    v1 = await svc.current()
    for _ in range(3):
        src.bump({"careers": [_row("CA_Z")]})
        clock.t += 3
        await svc.current()
    assert len(svc._cache) == 2
    rebuilt = await svc.at(1)
    assert rebuilt is not v1 and rebuilt == v1


async def test_newest_snapshot_is_never_evicted() -> None:
    src, clock = FakeSource(), Clock()
    svc = _svc(src, clock, max_cached=1)
    assert (await svc.current()).version == 1
    src.bump({})
    src.bump({})
    await svc.at(2)  # a replay with room for one: must not push out the newest
    assert svc._newest == 1 and 1 in svc._cache


async def test_unknown_snapshot_raises_not_found() -> None:
    with pytest.raises(SnapshotNotFound):
        await _svc(FakeSource(), Clock()).at(42)


def test_build_rejects_non_kb_tables() -> None:
    with pytest.raises(ValueError):
        KbSnapshot.build(1, "R1", {"admin_user": []})


def test_kb_read_package_never_imports_the_admin_pool() -> None:
    import pathlib

    root = pathlib.Path(__file__).resolve().parents[1] / "app" / "kb" / "read"
    for f in root.glob("*.py"):
        src = f.read_text()
        assert "admin_engine" not in src and "database_url_admin" not in src, f.name
