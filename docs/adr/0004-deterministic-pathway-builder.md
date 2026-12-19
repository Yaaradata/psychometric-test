# ADR-0004: Deterministic pathway builder

Status: Accepted · 18 Dec 2026

## Context
FR-40 and AC-40 require that the same answers always give the same pathway (100%), checked by a CI test and a nightly replay. The report must be re-explainable later from `test_version`.

## Decision
- `build(profile, kb_snapshot, rules_config) -> container` is a **pure function** in `api/app/builder/`: no clock, randomness, DB access, environment reads or AI. The caller loads the KB snapshot (approved rows at version N) and passes it in.
- Inputs are normalised (sorted lists, canonical enum codes). Ties are broken by explicit keys: rank score desc, then the career tie rule below. Floating point is avoided: scores are integers, and `0.5 × second_area` is computed as an integer of half-points.
- **Career tie rule** (*changed 19 Dec 2026, decided by Usha*; replaces "then `career_id` asc"; the rank score itself is unchanged). When rank scores tie, compare in this order and stop at the first difference:
  1. Alternatives only: the career that does not need the same entrance exam as the main pathway comes first.
  2. Fewer conflicts with the student's years of study and earn-soon answer comes first. If the earn-soon answer is "Yes, quickly", the shorter route then comes first (a blank duration counts as longest).
  3. More of the student's liked subjects used comes first (matches in `careers.subjects_used`), then fewer of their hard subjects tested (matches in `subjects_used` plus the subjects tested by the career's entrance exams).
  4. Lower `tie_priority` comes first (a number in `careers.csv` set by our team; required and unique among live careers, so this step always decides; loading fails with a clear message if a number is missing or repeated; enforced in the DB by migration 0007).
  Never the career ID, and no AI.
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

Amended 19 Dec 2026 (YAA-52): every live career has a second area (`second_area`, different from `main_area`). The CSV loader stops with a clear message if a second area is blank, e.g. "careers.csv: second_area is blank for CA_DOCTOR. Every career needs a second area." Migration 0008 is the DB backstop. The rank score and the tie rule are unchanged, and there is no special scoring for a missing second area (the alternative of scoring it as main + 0.5 × main was rejected).
