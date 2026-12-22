# Data model: AI career pathway guide (stages 1–4)

Data Architect · YAA-25 / YAA-37 · 18 Dec 2026. Contract: `main` @ `57acbcd` (architecture, ADR-0001…0012, `api/openapi.yaml` 1.1.0) and Q&A rev 4. Migrations: `db/migrations/0001…0007` (plain SQL, up + down), run by Alembic (`db/alembic/`). Tests: `db/tests/`.

## 1. ERD

Cross-row KB references (`career_id`, `course_ids`, …) are ids, not FKs, because the targets are versioned. The admin service checks that they resolve to approved rows (ADR-0008). `distress_flag` and the three review logs deliberately have **no link** to `session`.

```mermaid
erDiagram
  session ||--o{ session_event : logs
  session ||--o{ turn : "client_seq (idempotent)"
  session ||--o{ slot_state : "slot answers + attempts"
  session ||--o| confirmation_round : has
  session ||--o| profile : "brief JSON + version"
  session ||--o{ quiz_response : answers
  session ||--o{ interest_score : "per area"
  session ||--o{ pathway_result : "builder output"
  session ||--o| report : "7 parts"
  pathway_result ||--o| report : "built from"
  session ||--o{ rating : "clarity / sounds like you"
  session |o--o{ ai_call : "per attempt"
  interest_area ||--o{ interest_score : ""
  interest_area ||--o{ careers : main_area
  twelfth_group ||--o{ group_subjects : ""
  admin_user ||--o{ admin_session : ""
  admin_user ||--o{ audit_log : actor
  admin_user ||--o{ careers : "created_by / updated_by / approved_by"
  careers ||--o{ kb_snapshot : "approval bumps"
  distress_flag {
    uuid flag_id PK
    text level
    text source
    varchar200 masked_excerpt
    text stage
    text question
    date created_on
  }
  session {
    uuid id PK
    bytea token_hash UK
    bytea resume_code_hash UK
    text state
    text mode
    timestamptz last_activity_at
    timestamptz expires_at
  }
  careers {
    text id PK
    int version PK
    text status
    text release
    uuid created_by FK
    uuid_array editors
    uuid approved_by FK
    bigint kb_version_from
    bigint kb_version_to
    text_array subjects_used
    int tie_priority
  }
  audit_log {
    bigint id PK
    bigint txid
    uuid actor_admin_id FK
    text action
    text target_table
    text target_id
    int target_version
  }
```

## 2. Tables

### 2.1 Reference and config (migration 0001)
| Table | Notes |
|---|---|
| `interest_area` | 10 fixed codes BLD…NAT, seeded by the migration (reference data, not KB). |
| `twelfth_group` | 12th groups, including **Pure Science** (`pure_sci_bio`, Q&A rev 4). Lower-case codes match the `education.group` slot values; the CSV importer lower-cases `MATHS_BIO` etc. `valid_group_codes()` backs the array CHECKs (`'all'` allowed alone). |
| `app_config` | One row: `helpline_block_id`, `updated_by`. Hard limits and security settings live in code and env, not here. |

### 2.2 Admin and audit (0002)
| Table | Notes |
|---|---|
| `admin_user` | `username`, argon2id `password_hash`, `roles ⊆ {editor, fact_checker, safety_reviewer, admin}` (1–4 roles), `active`. A trigger (with an advisory lock) allows **at most 5 active users**. No contact data. |
| `admin_session` | sha256 token and CSRF hashes, a 12-h absolute cap (CHECK), `revoked_at`. |
| `audit_log` | Append-only. A BEFORE INSERT trigger (`audit_log_stamp`) always sets `at = now()` and `txid = txid_current()`, overwriting anything the caller sends, so an approval can be tied to its transaction and a forged `txid` can't satisfy C10. `action` is the `AuditEntry` enum. A `kb_approve` row must carry the actor and `(target_table, target_id, target_version)`. BEFORE UPDATE/DELETE/TRUNCATE triggers refuse changes for **every** role, including the owner. |

### 2.3 Knowledge base (0003)
These are the 22 tables in `KbTableName` (21 from 0003, `glossary` from 0010). Each has the ADR-0008 columns: `id, version` (PK), `status` (draft/approved/rejected/superseded), `release` (R1/R2), `ai_drafted`, `source_name`, `source_url`, `source_url_opened`, `checked_by`, `checked_on`, `content_sha`, `rejected_reason`, `created_by`, `updated_by`, `editors`, `approved_by`, `approved_at`, `superseded_at`, `kb_version_from`, `kb_version_to`, plus timestamps.

| Table | Specific columns |
|---|---|
| `careers` | title (trigram index), main area and **second area** (both required; `second_area` must differ from `main_area`; the loader rejects a blank one and migration 0008 enforces it in the DB, see ADR-0004), `eligible_12th_groups`, what_the_work_is, a_day_in_the_job, typical_start, years_until_earning, nco_code, course/exam/skill ids, **`subjects_used`** (text[]) and **`tie_priority`** (int) from 0007 (see §2.3.1) |
| `career_aliases` | **new:** alias_text (trigram index), `maps_to_career_ids` (1–3, **in rank order**: the loader sorts by the sheet's `ranks`; ADR-0013), note |
| `courses` | name, aliases, level, duration_years, eligible groups, entrance_exam_ids, regulator_or_body, **`needs_degree_first`** (0010; sheet `DEGREE_REQUIRED`, then eligible groups must be empty; ADR-0013) |
| `entrance_exams` | name, conducting_body, used_for, subjects_tested, eligibility_basics, dates_note (defaults to "Check the official website…"), **`kind`** (`exam` / `marks_based`), **`high_competition`** (bool, NULL = not set), **`student_answer`** (≤ 400) from 0010 (ADR-0013) |
| `pathway_steps` | career_id, step_no, step_type, applies_to_stages, title, text, course_or_skill_ids, exam_ids, **`next_3_months`** (≤ 5 template lines, Q&A rev 4) |
| `skills` | name, interest_area, where_to_learn |
| `deep_dive_sets` | career_id, q_no, question, options (2–5), fits_answer, concern_tag |
| `group_subjects` | group_code → `twelfth_group`, subjects |
| `degrees` | name (trigram index), aliases, level, duration, field |
| `degree_subjects` | degree_id, subject, year_no, interest_area, skill_ids (R2) |
| `internship_types` | name, description, interest_areas, career_ids, degree_ids (R2) |
| `interest_items` | kind (activity/strength), area, pool (core/extra), text, sort_order |
| `tie_breakers` | area_a ≠ area_b, choice_a, choice_b |
| `action_templates` | applies_to_stages, trigger_code, text |
| `worry_lines` | exactly one of concern_code (the `concerns` enum) or **`worry_code`** (the 7 student worries, 0010), text, **`label`** and **`action`** (required with worry_code); one live line per worry_code (ADR-0013) |
| `talk_it_over_questions` | topic, applies_to_stages, text |
| `banned_phrases` | phrase, match_type, applies_to ⊆ {word, understand, report}, **`reason`** (0010, for reviewers) |
| `distress_terms` | term, level (stress/self_harm), language (en/ta/tanglish; from the sheet's `language` column, ADR-0013), match_type |
| `report_template` | part_no 1–7, applies_to_stages, template_text |
| `question_options` | **exam button lists:** question_code (`S1-3`, `S2-3`, `S4-5`), slot, `options` JSON array of `{code, label, exam_id?}` |
| `distress_screen_text` | level, part (pause_text/helpline_block/welcome_back/buttons), text |
| `glossary` | **new in 0010:** term (1–80, one live entry per term, case-insensitive), student_answer (≤ 400); answers "what is X?" (ADR-0013) |

**Approval integrity (C2, C10):**
- **`kb_row_guard`** (BEFORE INSERT/UPDATE/DELETE):
  - Rows are inserted only as `draft`.
  - The allowed status changes are draft→approved, draft→rejected and approved→superseded. Anything else is refused.
  - Approving cannot change content or authorship.
  - On a draft edit, `created_by` and `created_at` are immutable and `updated_by` is required (the api sets it to the signed-in admin).
  - `editors` (uuid[]) is maintained by the guard only: `{created_by}` (plus `updated_by` if different) on insert, then each draft edit appends its `updated_by`. Caller-supplied values are ignored.
  - Once a row leaves `draft` it is immutable. An edit is a new draft version.
  - Only drafts can be deleted.
  - On approval, the guard sets `approved_at`, bumps `kb_snapshot`, sets `kb_version_from`, and supersedes the previously live version in the same step (setting its `kb_version_to`).
- **`kb_approval_check`** is a DEFERRABLE INITIALLY DEFERRED constraint trigger that runs at COMMIT. It refuses the approval unless all of these hold:
  - `approved_by` is an active `fact_checker`.
  - `approved_by` is not `created_by`, not `updated_by`, and not in `editors`, so nobody who ever wrote or edited that version can approve it (`SELF_APPROVAL`).
  - `source_url_opened` is true and `checked_on` is set.
  - A `kb_approve` audit row exists for `(table, id, version)`, written by the approver with `txid = txid_current()`.
- Partial unique indexes allow at most **one approved** and **one draft** version per id.
- **`kb_live_<table>`** views return approved rows with `release ≤ kb_app_release()`. That function reads `app.release`, which the api sets per connection from `APP_RELEASE`; if unset, it defaults to R1. The views exclude the governance and authorship columns and run with the owner's rights, so `app_student` needs no grant on the base tables.
- `kb_current_snapshot()` gives the cache key. `kb_register(table)` attaches all of the above to a new KB table.
- **Replay of snapshot N** (ADR-0004): select rows where `kb_version_from ≤ N AND (kb_version_to IS NULL OR kb_version_to > N)`.

#### 2.3.1 Career tie rule columns (0007; changed 19 Dec 2026, decided by Usha)
The pathway builder's career tie rule (tech spec §6.5, ADR-0004) needs two `careers` columns:
- **`subjects_used`** `text[] NOT NULL DEFAULT '{}'`: the subjects the career uses, named as in `group_subjects` / `degree_subjects`. No NULL or blank entries. Step 3 counts the student's liked subjects found here. It counts hard subjects found here or in the subjects tested by the career's entrance exams.
- **`tie_priority`** `integer`, ≥ 1: step 4, where the lower number comes first. Our team sets it in `careers.csv`.

**"Required and unique among the live careers of one KB version" on a versioned table:**
- The live careers are exactly the rows with `status = 'approved'`, and there is at most one per id. Snapshot N is the approved set at the commit that made N the newest snapshot. So keeping the approved set valid at every commit keeps every snapshot that a session can record valid.
- `careers_tie_priority_live`: `CHECK (status <> 'approved' OR tie_priority IS NOT NULL)`. A draft may leave the number empty, but the approval fails without it. After approval the content is frozen: `kb_row_guard` compares whole rows, so the new columns are covered automatically.
- `careers_tie_priority_unique_live`: `EXCLUDE USING btree (tie_priority WITH =) WHERE (status = 'approved') DEFERRABLE INITIALLY DEFERRED`. This is partial uniqueness, checked at COMMIT, so:
  - one approval batch can swap two careers' numbers;
  - a new version can keep its old number, because the old version is superseded in the same transaction;
  - drafts, rejected rows and superseded rows are not checked;
  - R1 and R2 share one numbering, so each release's live view is unique.
- The CSV loader checks first and fails with a clear message when a number is missing or repeated. These constraints are the database backstop.
- **Existing databases:** careers approved before 0007 have no number and can't be edited. In that case the CHECK is added `NOT VALID`, and the migration logs a WARNING with the count. New approvals are still checked. Once new versions that carry a number have replaced those rows, run `ALTER TABLE careers VALIDATE CONSTRAINT careers_tie_priority_live`. On a fresh database it is validated straight away.
- `kb_live_careers` is rebuilt to expose both columns, with the same grants (`app_student`, `app_admin`: SELECT).

### 2.4 Session and flow (0004): no personal data
| Table | Notes |
|---|---|
| `session` | `token_hash` (sha256, NULL = revoked) and `resume_code_hash` (HMAC, unique), both 32-byte CHECKs, so a raw code can't be stored. Also: `state` (SessionState), `mode` + `mode_reason`, `stage`, `current_slot`, `last_seq`, the counters (questions ≤ 13, AI calls ≤ 20 + `report_call_used`, student questions ≤ 3, off-topic ≤ 2), `paused_from_state`/`distress_level`/`resume_armed_at` (C3), `test_version` and `trace_ref`. `expires_at = last_activity_at + 7 days`, recomputed by a trigger on every write. Resume codes are 6 characters from the look-alike-free alphabet; they're generated and validated in the api, and only the HMAC is stored. |
| `session_event` | State changes, mode switches with a reason, fallbacks, distress, revoke, resume. |
| `turn` | One row per student write, PK `(session_id, client_seq)`, holding the stored `response` for replay (ADR-0012). Free text is held only as `text_masked`. |
| `slot_state` | Slot answers saved per answer: status, **attempts (≤ 2)**, value (codes), filled_by, confidence, clarifier_used, confirmed. |
| `confirmation_round` | Summary shown, up to 3 idea choices, the choice (or `none`), corrections, confirmed_at. |
| `profile` | The brief's profile JSON plus **one** `profile_version` string. |
| `quiz_response` | Activity, strength, tie-breaker and reality-check answers. CHECKs pair each kind with its values and fix activity points at **love 2 / okay 1 / not_for_me 0 / never_tried 0**. |
| `interest_score` | Per area: raw/max points, score 0–100, band, rank (unique per session), **`worth_exploring`**, tie_break. |
| `pathway_result` | Container JSON, `input_hash`, `output_hash`, `kb_version`, `rules_version`. At most one `final` result per session. |
| `report` | `source` (ai/template) and a generated **`template_fallback`** flag, test_version, parts, questions, nudge. |
| `rating` | `clarity_before`, `clarity_after`, `sounds_like_you` (1–5; the last value wins). |

### 2.5 Logs and ops (0005)
| Table | Notes |
|---|---|
| `ai_call` | The fields from ai-call-design §9. `input_masked`/`output` are nulled after 30 days. `session_id` is ON DELETE SET NULL. `app_admin` can't read `session_id`, `trace_ref` or the masked text, so a distress excerpt can't be linked to a session through this table (C10/I6). |
| `rate_limit` | PK `(bucket, key_hash, window_start)`. `key_hash` is a 32-byte HMAC; no IPs are stored. |
| `security_event` | kind, window, count. Unique `(kind, window_start)` gives one row per window. No IPs and no session ids. |
| `distress_flag` | Random `flag_id`, level, source, `masked_excerpt varchar(200)`, stage, question, **`created_on date`** (no time of day), reviewed/reviewed_on. **No session id and no FK.** |
| `unmatched_idea_log`, `missing_degree_log`, `student_question_log` | Masked text plus stage (and group, slot, answered flag, kb_ids_used where relevant). **No session id.** |

## 3. Roles and grants (0006), checked exactly by `test_grants_are_exactly_as_specified`
| | `app_student` | `app_admin` |
|---|---|---|
| KB base tables | none | SELECT, INSERT, UPDATE (no DELETE) |
| `kb_live_*` views | SELECT | SELECT |
| `session`, `slot_state`, `confirmation_round`, `profile`, `quiz_response`, `interest_score`, `rating` | SELECT, INSERT, UPDATE | none |
| `turn`, `pathway_result`, `report` | SELECT, INSERT (+ UPDATE `report.nudge`) | none |
| `session_event` | INSERT | none |
| `ai_call` | INSERT | SELECT on a column list (everything except `session_id`, `trace_ref`, `input_masked`, `output`), UPDATE (`input_masked`, `output`) for the purge |
| `rate_limit` | SELECT, INSERT, UPDATE | SELECT, INSERT, UPDATE, DELETE |
| `security_event` | INSERT | SELECT, INSERT, DELETE |
| `distress_flag` | INSERT | SELECT, DELETE, UPDATE (`reviewed`, `reviewed_on`) |
| unmatched idea / missing degree / student question logs | INSERT | SELECT |
| `admin_user` / `admin_session` | none | SELECT, INSERT, UPDATE / + DELETE |
| `audit_log` | none | **SELECT, INSERT only** |
| `interest_area`, `twelfth_group` | SELECT | SELECT |
| `app_config` | SELECT | SELECT, UPDATE |
| `kb_snapshot`, `kb_tables` | none (`kb_current_snapshot()` instead) | SELECT |

**Beyond the literal `schema-inputs` list (please confirm in review):**
- `app_student`: SELECT on `rate_limit`, needed to read `locked_until` and for `INSERT … ON CONFLICT DO UPDATE`.
- `app_admin`:
  - INSERT/UPDATE on `rate_limit`: the admin-login limiter runs on admin routes.
  - INSERT on `security_event`, for `admin_lockout`.
  - UPDATE on `distress_flag(reviewed, reviewed_on)`, for `markFlagReviewed`.
  - SELECT on the logs, for the exports.

Roles are created NOLOGIN. DevOps (YAA-29) gives them LOGIN and passwords from `DATABASE_URL_STUDENT` / `DATABASE_URL_ADMIN`, and should set `ALTER ROLE app_student SET app.release = '<APP_RELEASE>'` (or the api sets it per connection).

## 4. Personal data
No column stores a name, phone, email, address, gender, caste, religion, income, date of birth or IP. `test_no_personal_data_columns_anywhere` scans every column. Free text is stored only after masking, in `*_masked` columns, `distress_flag.masked_excerpt` and `ai_call.input_masked`. Masking is enforced by type in the api (ADR-0009); the DB can't detect it. `admin_user.username` is the only person-linked field, and it belongs to team accounts.

## 5. Seed and fixture strategy
- **Migrations seed only reference data**: the 10 interest areas, the 12th groups and the `app_config` row.
- **`db/seed/dev_seed.sql`**: obviously fake dev data, all KB rows `draft`, and 3 fake admin users with placeholder hashes that can't log in. The trigger makes publishing through a seed impossible. CI runs it after up/down/up.
- **Real content**: `content/wave1|wave2` CSVs go through the admin import (`importKbSheet`) as drafts and are approved by fact checkers in the UI. The importer lower-cases group tokens and maps `facts_approval`/`source_url_opened=no` to `source_url_opened=false`. There is no SQL path to `approved`.
- **Tests**: once per run, a template database is migrated to head. Each test gets `CREATE DATABASE … TEMPLATE`, so it can COMMIT (deferred triggers fire) and stays isolated. Data is built in code by `make_admin`, `make_career`, `approve` and `audit_approve` in `db/tests/conftest.py`; there are no shared fixture files to drift. Role tests use `SET ROLE app_student|app_admin`. `TEST_DATABASE_URL` must be a throwaway superuser connection (local Docker or the CI service), never the shared PostgreSQL.
- **Backend/QA tests** (YAA-28) can reuse the template pattern. Approved KB fixtures are made the same way the service does it: insert a draft, then approve it as a different fact checker together with a `kb_approve` audit row, in one transaction.

## 6. Open points (for the BA's next Q&A round; nothing here blocks the build)
1. `distress_flag.outcome` (in the flagged-sessions response) is **not stored**. Recording continue/later after the pause would need a link back to the flag, which C10 forbids. Options: drop `outcome` from the API, or count outcomes only in `session_event` (`distress_resume` + reason). Proposal: the latter.
2. Purge rules for `turn`, `profile` and expired sessions wait on DP-3 (pilot gate P4). Proposal: `app_admin` gets a DELETE on `session` (cascades) once the rule is decided.
3. `v_metric_*` views (architecture §7): done in migration 0009 (YAA-92), see [metrics.md](metrics.md). Aggregates only, `SELECT` for `app_admin` only. Migration 0009 also adds `determinism_replay` for the nightly replay job (BE8/BE14), with no grants yet.
