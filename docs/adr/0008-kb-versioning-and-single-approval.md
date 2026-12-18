# ADR-0008: KB row versioning, single approval, approved-only reads

Status: Accepted · 18 Dec 2026

## Context
KB-1…KB-4 and B-3: one approval per row from a fact checker (Ranjith, Sathish, Usha), with no counsellor or logic-reviewer role. An edit creates a new draft; the old version stays live until the new one is approved. Students and prompts must only ever see approved rows (PW-11, AC-65). Builder replay needs old snapshots (ADR-0004).

## Decision
- Every KB table uses **row versioning:** the key is `(id, version)`, with columns `status ∈ {draft, approved, rejected, superseded}`, `ai_drafted`, `source_name`, `source_url`, `source_url_opened`, `checked_by`, `checked_on`, `approved_by`, `approved_at`, `superseded_at`, `release ∈ {R1, R2}`, and `kb_version_from`/`kb_version_to` (the snapshot range for which the row was live).
- **Approve** (fact-checker role only, in one transaction): set the draft to `approved`; set the previous approved version to `superseded`; bump `kb_snapshot`; write `audit_log`. Approval requires `source_url_opened = true` and a passing validation (no dates, fees, salaries or colleges; references resolve to approved rows or rows approved in the same batch).
- **Reads:** student and AI paths read through `kb_live_<table>` views (approved, release ≤ `APP_RELEASE`). The `app_student` DB role has SELECT only on these views. An in-process cache is keyed by `kb_snapshot`.
- **Import:** CSV → drafts (never approved), with a per-row validation report. Re-importing an unchanged row is a no-op (content hash).
- Quiz items, tie-breakers, banned phrases, distress terms, worry lines, action templates, talk-it-over questions, the report template and the distress screen text are **KB tables** under the same flow (FR-54).

## Consequences
- **+** Live content can't change without an attributed approval. Old reports are reproducible.
- **−** Batch approvals of 50 careers plus their references are many clicks. The admin UI supports multi-select approve, but each row is still individually attributed.

## Alternatives
- A boolean `approved` flag with in-place edits: rejected (it breaks replay and the "old version stays live" rule).
- Git-only content: rejected (fact checkers need a UI, and the audit must be per row).
