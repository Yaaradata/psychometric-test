# ADR-0004: Deterministic pathway builder

Status: Accepted · 18 Dec 2026

## Context
FR-40 and AC-40 require that the same answers always give the same pathway (100%), checked by a CI test and a nightly replay. The report must be re-explainable later from `test_version`.

## Decision
- `build(profile, kb_snapshot, rules_config) -> container` is a **pure function** in `api/app/builder/`: no clock, randomness, DB access, environment reads or AI. The caller loads the KB snapshot (approved rows at version N) and passes it in.
- Inputs are normalised (sorted lists, canonical enum codes). Ties are broken by explicit keys (score desc, then `career_id` asc). Floating point is avoided: scores are integers, and `0.5 × second_area` is computed as an integer of half-points.
- The output is serialised as canonical JSON (sorted keys, no whitespace, UTF-8). `input_hash = sha256(canonical(profile_codes) + kb_version + rules_version)` and `output_hash = sha256(canonical(container))`.
- `pathway_result` stores the container, both hashes, `kb_version` and `rules_version`. The builder never reads free text (`idea.text`, `goal.roles_text`).
- A preliminary builder run (for the reality-check career, §6.3 item 7) uses the same function.
- Old KB versions stay queryable (rows are superseded, never deleted), so `kb_snapshot(N)` can be rebuilt for replay.

## Consequences
- **+** Determinism is provable by a property test (100 runs → one hash) and a nightly view `v_metric_determinism`.
- **−** Snapshot reconstruction needs `approved_at`/`superseded_at` timestamps or version ranges per row (YAA-25 must model this).

## Alternatives
- AI ranking of careers: rejected (non-deterministic, unexplainable).
- A builder reading live tables directly: rejected (it breaks replay after KB edits).
