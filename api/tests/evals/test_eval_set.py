"""CI gate for the AI eval set: every recorded profile must pass its replay, except the
documented known gaps (they are reported by `python -m tests.evals.harness`)."""

from __future__ import annotations

from tests.evals.harness import JOBS, load_profiles, render, run_all, summary, unexpected_failures


async def test_fifty_distinct_profiles() -> None:
    profiles = load_profiles()
    assert len(profiles) == 50
    assert len({p["id"] for p in profiles}) == 50
    assert all(any(j in p for j in JOBS) for p in profiles)


async def test_all_jobs_covered() -> None:
    by = summary(await run_all())
    assert set(by) == set(JOBS)
    assert all(n >= 10 for _, n in by.values())


async def test_replay_has_no_unexpected_failures() -> None:
    results = await run_all()
    assert not unexpected_failures(results), "\n" + render(results, len(load_profiles()))
