# ADR-0003: Code drives, AI talks

Status: Accepted · 18 Dec 2026

## Context
The older `docs/brief/system-design.md` let AI choose questions from a bank. The approved brief and tech spec (§1, §4.3) reverse this: hard limits (2 attempts, 12 + 1, never re-ask, 6:00, ≤ 25 words, off-topic ×2) must hold exactly and be testable, and AI must never decide what to ask or when to stop.

## Decision
The **conversation controller** is a deterministic state machine in code (`api/app/conversation/`). It owns the slot catalogue (QF-9 priority, allowed values, stage applicability, skip rules), slot state, counters, the conversation clock and the session mode. AI is called through the gateway for two things only:
1. **word**: phrase the question for the slot code has chosen; code checks it and otherwise uses standard wording;
2. **understand**: *propose* `{slot, value, confidence}` items, a classification, an optional KB-grounded reply and a distress flag. Code accepts an item only if the slot applies to the stage, the value is in the allowed list, and confidence ≥ 0.7.

All thresholds live in one config module (`rules_config`) whose version is part of `test_version`. The controller is unit-testable without AI: the gateway is an interface with a deterministic fake for tests.

## Consequences
- **+** Every limit in §10.2 is enforced and testable. AI failure only ever changes wording quality, never the flow.
- **+** Supersedes the "AI job 2: pick deeper questions" design in `docs/brief/system-design.md`.
- **−** Less adaptive questioning than the older design. This is accepted by the approved spec.

## Alternatives
- AI-chosen questions (older design): rejected because the hard limits can't be guaranteed or tested.
- An agent with tools: rejected for the same reason, and it would make prompt injection worse.
