# ADR-0009: Mandatory masking before every AI call, log and store

Status: Accepted · 18 Dec 2026

## Context
Test data only. Even so, students may type phone numbers, emails or IDs (GD-7, DP-8), and the approved Q&A requires masking before every AI call. Masking must be impossible to forget.

## Decision
- `safety.mask(text) -> MaskedText` replaces, in order: emails; URLs with query strings; `@handles`; Indian phone numbers (`+91`/`0` prefixes, 10 digits with optional spaces, dashes or dots); any run of ≥ 6 digits, including digits separated by spaces or dashes and Tamil and other Indic digit forms (normalised to ASCII first) → `[hidden]`. Word-form numbers are out of scope (noted in the threat model).
- `MaskedText` is a distinct type (a `NewType` + a runtime marker). The AI gateway, the `turn` repository, `unmatched_idea_log`, `distress_flag` and the logger accept only `MaskedText` for free text. Raw text exists only in the request handler's local scope.
- The masker is versioned (`masker@x.y`), unit-tested with a fixture corpus (English, Tanglish, Tamil script), and its version is recorded in `ai_call`.
- The protected attributes (gender, caste, religion, income) have no slot. If one is volunteered, it is not extracted (the understand schema has no such slot) and is masked only if it matches a pattern. The prompt instructs the model to ignore it.

## Consequences
- **+** The type system and code review make bypasses visible. One place to improve coverage.
- **−** Over-masking (for example a long roll number in an answer) loses a little context, which is acceptable.

## Alternatives
- Masking only at the gateway: rejected (logs and stored turns would hold raw text).
- An NER-based PII model: heavier, and not needed for test data. Revisit for the pilot.
