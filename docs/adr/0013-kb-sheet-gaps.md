# ADR-0013: KB sheet columns the tables could not hold (wave 1)

Status: Proposed (CTO review on the PR) · 21 Dec 2026 · YAA-104 · Migration `0010_kb_sheet_gaps`

## Context
The KB loader (PR #18, YAA-59, `api/app/kb/spec.py`) reads `content/wave1/*.csv` into the KB tables from migrations 0003, 0007 and 0008. It found data that those tables cannot store. Today it prints these gaps and drops the data. The prototype engine (`prototype/index.html`, `prototype/tools/build_data.py`) uses most of this data, so the backend engine chain (YAA-60 onward) needs it in the database.

The Data Architect agent is in an error state, so the Solution Architect made these decisions. They are all additive. The only loosened rule is that `worry_lines.concern_code` may now be NULL.

## Decisions

| # | Sheet data | Decision | Where |
|---|---|---|---|
| 1 | `entrance_exams.csv` `kind`, `high_competition`, `student_answer` | **Store all three.** `kind text NOT NULL DEFAULT 'exam'` CHECK in (`exam`, `marks_based`). `high_competition boolean` NULL. Y maps to true, N to false, blank to NULL ("not set"). `student_answer text` NULL, 1–400 chars. | 0010 |
| 2 | `worry_lines.csv` 7 `worry_code`s vs 5 `concern_code`s | **Separate column, no mapping.** The 5 codes are *pathway-fit concerns* that the builder works out (hard subject, long study ...). The 7 codes are *worries the student picks* (marks, money_fees, family_expectations, dont_know_options, competition, near_home, other). They are different things, so one cannot be mapped onto the other. New columns: `worry_code` (CHECK on the 7 codes), `label` (≤ 60), `action` (≤ 300). `concern_code` becomes nullable. Exactly one of the two codes must be set (`num_nonnulls = 1`). At most one live line per `worry_code`, checked at COMMIT. The CHECK on the 5 concern codes stays as it is. | 0010 |
| 3a | `career_aliases.csv` `ranks` | **No column.** The rank only orders the careers within one alias. The loader sorts `maps_to_career_ids` by rank before saving (as `build_data.py` does), so **array order is the rank**. It checks that ranks are 1..n with no repeats and one rank per id. If `ranks` is blank, the sheet order is kept. | loader |
| 3b | `deep_dive_sets.csv` `old_concern_tag` | **Not stored.** It is the tag from before the draft-4 retag (provenance only). `concern_tag` is the live value. The content team may drop the column from the sheet. The loader keeps listing it as "not stored". | none |
| 3c | `banned_phrases.csv` `reason` | **Store it.** `reason text` NULL, 1–300 chars. It is for reviewers and the admin tool, and the student UI does not show it. | 0010 |
| 4 | `distress_terms.language` has no sheet column | **New sheet column `language`** (`en` / `ta` / `tanglish`). The loader requires it and fails on a blank or unknown value. It no longer defaults to `en`. No DB change: the column and its CHECK already exist. Proposed values for the current 45 terms: `tanglish` for *saaga poren, saaganum, sethuruven, sethu poiduven, romba pressure, romba tension*, and `en` for the other 39. The list has **no Tamil-script terms yet**, which is a gap against SEC-30. The safety reviewer (Security & Compliance) confirms these values and owns adding Tamil-script terms. | sheet + loader |
| 5 | `courses.eligible_12th_groups` = `DEGREE_REQUIRED` | **Explicit flag.** Leaving the course "open to no 12th group" is correct, because MBA, M.Sc, MSW, LLB-3, B.Ed and B.Ed Special Ed cannot be entered straight from school. But a silent empty list cannot be told apart from missing data. New column `needs_degree_first boolean NOT NULL DEFAULT false`, with CHECK `NOT needs_degree_first OR eligible_12th_groups = '{}'`. The loader sets it when the cell is `DEGREE_REQUIRED`. The builder can then show these courses as "after a degree" steps (stage 3/4 students, R2 degree flows). | 0010 |
| 6 | `glossary.csv` | **New KB table `glossary` in R1.** The prototype answers "what is ITI?" from it (`answerQuestion`), and that student-question answer is in R1. Columns: `term` (1–80), `student_answer` (1–400), plus the full ADR-0008 governance set copied from an existing KB table. It is registered with `kb_register` (guard, approval trigger, `kb_live_glossary`), added to `kb_tables` (now 22) and to `KbTableName` in the OpenAPI, and given the 0006 grants. At most one live entry per term (case-insensitive), checked at COMMIT. | 0010 |
| 7 | `pathway_steps.csv` rows with `step_no` 101+ | **Confirmed: skip them.** They copy the `next_3_months_stage1/2` lines of `action_templates.csv` line for line, and `action_templates` is the source the builder uses. `step_no` keeps its CHECK of 1–20. The loader keeps skipping them and reports the count. It fails if a 101+ row does **not** match an action template, so the copy cannot drift. The content team may remove these rows from the sheet. | loader |

### Supporting pieces
- **`kb_rebuild_live_view(table)`**: rebuilds `kb_live_<table>` with the 0003 column rule and the 0006 grants. 0010 uses it for the four changed tables. It is kept (owner-only, like `kb_register`) so later migrations can reuse it. 0007 inlined the same code.
- **Content freeze:** `kb_row_guard` compares whole rows with `to_jsonb`, so it covers the new columns automatically and no trigger changes.
- **Down migration:** it restores the 0009 schema. Values in the new columns and all glossary rows are lost, as in 0007 down. It is **refused while any worry line exists**, because `concern_code` goes back to NOT NULL and those rows would have no code left.

## Consequences
- **+** The engine chain (YAA-60+) can read exam kind, competition and answers, student worry lines, glossary answers and degree-first courses from the approved KB. Nothing the prototype uses is dropped any more.
- **+** Every rule has a DB backstop (CHECKs, deferred one-live-row exclusions), and the loader checks first with clear messages, as with 0007 and 0008.
- **−** `high_competition` NULL is a third state. Until the content team sets Y/N on every exam, the engine needs a fallback. The prototype treats blank as high for NEET UG, JEE Main, CLAT UG, UPSC CSE, NDA and CAT. The backend must keep that list in one place and log when it is used. Follow-up for the content team: fill Y on those six and N elsewhere, so that the fallback can be removed.
- **−** `worry_lines` now holds two kinds of line. Readers must filter on `worry_code IS NOT NULL` or `concern_code IS NOT NULL`.

## Alternatives
- **Widen the `concern_code` CHECK to 12 codes** (gap 2). Rejected: it mixes builder output with student input under one name, and the 5 concern lines would still need `label` and `action` columns they do not use.
- **`ranks smallint[]` column** (gap 3a). Rejected: it duplicates what array order already says, and every reader would have to zip two arrays.
- **Keep `DEGREE_REQUIRED` as a pseudo 12th-group code** (gap 5). Rejected: `valid_group_codes` and every group filter would have to special-case it.
- **Put glossary answers in `question_options` or `talk_it_over_questions`** (gap 6). Rejected: different shape and lifecycle. A small dedicated table keeps the approval and live-view rules uniform.

## Follow-ups
- Backend: load the new columns and table in `api/app/kb/spec.py`, plus the loader rules for 3a, 4 and 7 (a separate task, after PR #18).
- Security & Compliance: confirm the `language` values and add Tamil-script distress terms (SEC-30).
- Content: `high_competition` Y/N for every exam. Optional: drop `old_concern_tag` and the 101+ pathway rows from the sheets.
