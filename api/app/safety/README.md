# `app.safety`

Spec: FR-50, FR-51, §4.7, §11.1–11.3 · ADR-0009 · `docs/ai-call-design.md` §4, §7, §10 · threat model §5.1, SEC-10/13/20/30.

| File | What it does |
|---|---|
| `masker.py` | `mask(text) -> MaskedText`: phones, emails (also `[at]` / ` at ` forms), URLs with a query string, social links, `@handles` and digit runs of 6 or more (Indic and full-width digits normalised first) → `[hidden]`. `require_masked(x, where=...)` is the check the AI gateway, the `turn` repository, the log tables and the logger use: it refuses a plain `str`. `MASKER_VERSION` goes into `ai_call.masker_version`. |
| `distress.py` | `check(text, terms)` returns a `DistressResult` (level 2 self-harm or abuse, 1 stress, 0 none). It is a port of the prototype's `distressKind`. `terms` are the approved KB `distress_terms` rows. `combine(word_list, ai_flag)` picks the higher level and gives `distress_flag.source`. |
| `distress_patterns.py` | The prototype's pattern rules, **generated**. See "Changing the distress patterns" below. |
| `textnorm.py` | `fold()`: NFKC, zero-width (`Cf`) characters removed, digits to ASCII. First step of `mask()`, `distress.normalise()` and `check_output()` (fancy fonts, full-width, circled and superscript digits, `＠`). |
| `screen.py` | `screen_typed_text(raw, terms)` runs mask and then the distress check. If `ai_allowed` is False, pause the session and make **no** AI call. |
| `guardrails.py` | Checks every student-facing string: banned phrases (KB), the no-number check (no dates, ₹/Rs/INR, %, digits next to marks/rank/cut-off/salary/fee, no college names, no links or HTML), KB-ID and KB-title checks, word and character budgets, and the exam dates line (`insert_exam_dates_line` puts it in, `exam_line_violations` checks it). |
| `logging.py`, `http.py`, `errors.py`, `paths.py` | Request safety (YAA-58). `logging.scrub` now runs `mask()` first. |

## The order for every typed message

1. `screened = screen_typed_text(raw, kb.distress_terms)`. The raw text stays inside the request handler.
2. If `not screened.ai_allowed`: set `PAUSED_DISTRESS` with `screened.distress.db_level` and write `distress_flag` (`masked_excerpt = screen.excerpt(screened.text)`, `source = "word_list"`). Stop here, with no AI call.
3. Otherwise make the `understand` call with `screened.text`. Then run `distress.combine(screened.distress, ai.distress)` and pause if the result is not none.
4. Every AI string shown to the student goes through `guardrails.check_output(...)` (after `insert_exam_dates_line` for report text). Any violation means retry once, then fall back.

## Matching the prototype

`api/tests/safety/` holds the prototype's sentence files, copied byte for byte from `prototype/tests/`. Release gate: all 226 distress sentences caught at the right level, 0 false alarms in 625 ordinary sentences, the team's pack of 215 with 0 wrong, and all 45 KB terms caught at their own level. A one-off differential run of the JS prototype against this port over 9,621 sentence variants (case, punctuation, "if…", "haha…", curly quotes, a phone number added) gave 0 differences.

KB `distress_terms.match_type`: `regex` terms are compiled as they are. `word` and `substring` both use the prototype's whole-phrase match on the normalised text, which is what the approved prototype did.

## Changing the distress patterns

Edit the prototype first, so it and the API cannot drift apart. Then run, from the repo root:

```
node api/tools/extract_distress_patterns.js prototype/index.html > /tmp/rx.json
python3 api/tools/port_distress_patterns.py /tmp/rx.json api/app/safety/distress_patterns.py
ruff format api/app/safety/distress_patterns.py
```

The only change from the JS source: the variable-width look-behind in the `too much pressure` / `so much pressure` rules is rewritten as six fixed-width look-behinds, which Python's `re` needs. The meaning is the same. Add the sentence that motivated the change to the matching corpus file.

## Notes from the PR #17 review (YAA-100)

- `check_output(..., container_ids=None)` adds a `kb_check_skipped` violation: the KB-ID and KB-title checks did not run, so the text is not safe. A caller with no KB facts in the string passes `container_ids=()` on purpose. `safe_or_none` takes the same required argument.
- `personal_detail` violation: the text holds a phone number, e-mail, handle or digit run of 6 or more (`masker.contains_unmasked_detail`).
- The link rule needs a label of 2+ characters before the top-level domain, so `B.Com` / `M.Com` pass while `careers.ai`, `nta.ac.in` and any `domain.tld/` do not. `javascript:` is a link.
- The college check ignores KB exam names, KB titles and `GuardrailRules.kb_phrases` (for example an exam's `used_for`: "MBA at IIMs").
- Tamil: `distress.normalise` keeps the Tamil Unicode block, so a Tamil term in the KB works and a Tamil-only message is not an empty string. The shipped word list has no Tamil terms, so Tamil text is only caught by the AI flag. A term that normalises to an empty string (emoji only, punctuation only) raises `ValueError` at load / `_prepare`.
- `combine()` treats an unknown AI flag as `self_harm`.
- `logging.scrub` keeps ISO dates / timestamps and UUIDs.
- Known: `B.Sc. Nursing` still counts as two sentences for the exam dates line (a full stop followed by a space ends a sentence).

## Known gaps (accepted for test data, threat model §5.1)

The masker does not catch numbers written as words, mixed letter-digit numbers, names, schools or addresses. Abuse ("my father beats me") uses the self-harm screen because the spec has no wording of its own for it yet (an open item carried over from the prototype).
