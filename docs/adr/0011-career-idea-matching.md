# ADR-0011: Career idea matching

Status: Accepted · 18 Dec 2026

## Context
Free-text ideas (C3, S4-3), including Tamil and Tanglish ("naan doctor aaganum"), must map to at most 3 approved career IDs, confirmed by the student (FR-19, QF-8). Unmatched ideas are logged without a session ID.

## Decision
1. **Code first:** normalise (lowercase, strip punctuation, transliteration-insensitive) → exact match on `careers.title` / `career_aliases.alias_text`, then `pg_trgm` similarity ≥ 0.45 → the top 3.
2. **Then AI:** the `understand` call gets a shortlist of ≤ 15 candidate `{career_id, title}` (trigram top-15 plus same-group popular careers) and may return `suggested_career_ids`. Code drops any ID not in the shortlist and not live.
3. If nothing is left → `unmatched` + an `unmatched_idea_log` row (masked text, stage, group, timestamp) + "not in our list yet" in report part 3.
4. The matched IDs are shown in the confirmation round as up to 3 choices + "None of these".

## Consequences
- **+** Most ideas match without AI (saves budget); AI can't introduce unknown IDs.
- **−** Trigram matching on transliterated Tamil is imperfect. The alias table is the main lever, and the monthly log review feeds new aliases.

## Alternatives
- Embeddings with pgvector: better recall, but they need an embedding provider. Defer to the pilot.
