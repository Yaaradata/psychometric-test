# ADR-0008: KB row versioning, single approval, approved-only reads

Status: Accepted · 18 Dec 2026

## Context
KB-1…KB-4 and B-3: one approval per row from a fact checker (Ranjith, Sathish, Usha), with no counsellor or logic-reviewer role. An edit creates a new draft; the old version stays live until the new one is approved. Students and prompts must only ever see approved rows (PW-11, AC-65). Builder replay needs old snapshots (ADR-0004).

## Decision
- Every KB table uses **row versioning:** the key is `(id, version)`, with columns `status ∈ {draft, approved, rejected, superseded}`, `ai_drafted`, `source_name`, `source_url`, `source_url_opened`, `checked_by`, `checked_on`, `approved_by`, `approved_at`, `superseded_at`, `release ∈ {R1, R2}`, and `kb_version_from`/`kb_version_to` (the snapshot range for which the row was live).
- **Approve** (fact-checker role only, in one transaction): set the draft to `approved`; set the previous approved version to `superseded`; bump `kb_snapshot`; write `audit_log`. Approval requires `source_url_opened = true` and a passing validation (no dates, fees, salaries or colleges; references resolve to approved rows or rows approved in the same batch).
- **Four-eyes, still one approval (threat model E2, C2):** the approver must differ from the draft's `created_by` **and** its last editor (`updated_by`). Otherwise the API returns `403 SELF_APPROVAL`. This keeps B-3 (one approval per row) but never by the author. With three fact checkers this is always satisfiable; the weekly audit review lists any role changes.
- **Approval integrity in the database (threat model T14, R2, I6, C10; schema owned by the Data Architect, YAA-25):**
  - A trigger on every KB table refuses a row entering `status = 'approved'` unless `approved_by` is non-null, references an active `admin_user` holding `fact_checker`, differs from `created_by`/`updated_by`, and an `audit_log` row for that `(table, id, version)` with action `kb_approve` exists in the same transaction (deferred constraint trigger). Direct SQL, seed scripts and migrations therefore cannot publish rows. CI test: seeding produces zero approved rows; a bare `UPDATE … SET status='approved'` fails.
  - `audit_log` is **append-only** for `app_admin` (INSERT and SELECT only; no UPDATE, DELETE or TRUNCATE). Approvals, rejections, imports, edits, role changes, config changes and failed logins are all audited.
  - `distress_flag` has **no foreign key to `session`** and no session ID column; it carries only a random flag ID, level, source, masked excerpt (≤ 200 chars around the hit), stage and the date (no time of day).
- **Reads:** student and AI paths read through `kb_live_<table>` views (approved, release ≤ `APP_RELEASE`). The `app_student` DB role has SELECT only on these views. An in-process cache is keyed by `kb_snapshot`.
- **Import:** CSV → drafts (never approved), with a per-row validation report. Re-importing an unchanged row is a no-op (content hash). Import never modifies an approved row; it creates new draft versions.
- **Import limits (threat model T15, C5):** file ≤ 2 MB (`413 PAYLOAD_TOO_LARGE`), ≤ 5,000 rows, UTF-8 only (else `422`). Cells starting with `= + - @ \t \r` are neutralised with a leading `'` in every CSV export (T6).
- **Injection and source checks at import and edit (threat model T9, T13, C11):** every text field is scanned for instruction-like patterns (case-insensitive: `ignore (all|any|previous|above)`, `disregard`, `system:`, `assistant:`, `user:`, `you are now`, `</`, `{"`, `<|`, `###`) and for any URL other than the row's own `source_url`. A hit is a **blocking warning** (`INSTRUCTION_LIKE_TEXT`, `OFF_SOURCE_URL`): the row can be approved only if the fact checker explicitly clears each warning code in the approve request (`cleared_warnings`); otherwise `422 WARNINGS_NOT_CLEARED`. The clearance is recorded in the audit row.
- **Distress terms (T16):** deleting or weakening a `distress_terms` row needs the `admin` role in addition to the fact-checker approval; the distress regression corpus runs in CI against the approved list export.
- Quiz items, tie-breakers, banned phrases, distress terms, worry lines, action templates, talk-it-over questions, the report template and the distress screen text are **KB tables** under the same flow (FR-54).

## Consequences
- **+** Live content can't change without an attributed approval by someone other than the author, and the database enforces it even outside the API. Old reports are reproducible.
- **+** Prompt-injection text in a KB row cannot reach a prompt without a named fact checker consciously clearing it.
- **−** Batch approvals of 50 careers plus their references are many clicks. The admin UI supports multi-select approve, but each row is still individually attributed.
- **−** A fact checker who drafts rows cannot publish them; another fact checker must. Usha, Ranjith and Sathish cover each other.

Amended 18 Dec 2026 (YAA-34): four-eyes (C2), DB-level approval integrity, append-only audit log and `distress_flag` without FK (C10), import limits (C5) and the injection/URL check (C11).

## Alternatives
- A boolean `approved` flag with in-place edits: rejected (it breaks replay and the "old version stays live" rule).
- Git-only content: rejected (fact checkers need a UI, and the audit must be per row).
