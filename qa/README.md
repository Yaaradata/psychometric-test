# QA suites

Plan: task document `test-plan` on YAA-90. Matrix: `qa/traceability.csv` (also the `traceability` document).

- `qa/suites/<area>/test_*.py`: cross-module pytest suites. Every test is marked `@pytest.mark.ac("AC-nn")` or `@pytest.mark.gate("G-nn")`.
- `qa/e2e/scenarios/`: the four brief examples and Tamil/Tanglish, through the API with FakeGateway.
- `qa/e2e/browser/`: Playwright specs. `qa/perf/`: the 200-session run.
- `qa/tools/check_traceability.py`: CI structure check. `--strict` is the release exit check (no pending rows).

A suite is added after its module merges. Until then its row shows as "pending" in the checker output; a test written early is committed with `skip(reason="blocked by BEn")`.

Run: `python3 -I qa/tools/check_traceability.py` (no packages needed).
