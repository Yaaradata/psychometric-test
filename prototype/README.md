# Prototype (round 3: the draft 4 redesign, a responsive website)

One static file: `index.html`. No AI key, no build step and **no outside requests**: the three fonts (Instrument Serif, Hanken Grotesk, JetBrains Mono, all SIL Open Font License, Latin subset) are embedded as base64 (`tools/build_fonts.py`, files in `assets/fonts`). Open it in a browser, or run `python3 -m http.server` in this folder.

Three views, chosen by the address:
- **Student view (default).** What a student sees. No panel, no persona buttons, no Run again, no Fill the rest, no notes.
- **`?demo=1`:** presenter controls (the "How it decided" panel and bar, persona quick-start, Run again, Fill the rest). They are never shown on the distress screen. `Alt+Shift+H` hides the panel and `Alt+Shift+R` switches to the reviewer menu. Both keys work only with `?demo=1` or `?reviewer=1`.
- **`?reviewer=1`:** the reviewer menu (every screen, simulate buttons) and the reviewer notes.

| Part of the script | Marker / file |
|---|---|
| Helpline text (placeholder until Sir decides) | `CONFIG` block, constant `HELPLINE` |
| Knowledge-base rows (all DRAFT) | `KB_DATA` block, generated: `python3 -I prototype/tools/build_data.py <wave1 csv dir> <commit>` |
| Quiz and tie-breaker wording, word for word | `QUIZ_CONTENT` block, generated: `python3 -I prototype/tools/build_quiz.py` from `data/interest_items.csv` and `data/tie_breakers.csv` |
| Logo, signal motif, signal line end (unchanged SVG files) | `ASSETS` block, generated: `python3 -I prototype/tools/build_assets.py` from `assets/` |
| Worry lines, "talk it over" library, nicknames (drafts for team approval) | `CONTENT` block |
| Pathway rules (tech spec 6.3 to 6.6) and the tie rule of 19 Dec 2026 | `ENGINE` block |
| Made-up students | `PERSONAS` block |
| Screens (presentation only) | `BLOCK 7` |

Persona regression: `node prototype/tests/regress.js` runs all personas and the two Release 2 samples on the current rules and data, compares them with `tests/saved_results.json`, and lists every change as persona, field, before, after. It never saves anything. Saving new results is a separate, deliberate step: `node prototype/tests/accept_results.js --i-have-reviewed-the-changes --note "who reviewed and why"`.

Tests (in `tests/`):
- `node prototype/tests/run_tests.js`: rules, personas, fingerprints, distress sentences, wording, quiz text. No packages.
- `node prototype/tests/style_scan.js`: design-system rules in the source. No packages.
- `node prototype/tests/render_tests.js`: report text as a student sees it. Needs `jsdom`.
- `node prototype/tests/browser_tests.js` and `node prototype/tests/flow_tests.js`: real browser, 7 widths, every screen, contrast, focus, A4 print, click-through. Need `playwright` and Chromium.

Round 3 (Part C of the draft 4 review): fewer boxes (borders only on things you can tap), five-dot progress path and "How it works" dots on the brand line, a live report preview on the home page, plain chat with the Y mark and answer pills, one large statement per quiz card (keys 1 to 4), chips on the check screen, a report with a headline, a timeline whose steps open on tap, and three pathways side by side. Transitions are 160 ms and `prefers-reduced-motion` switches all animation off. Printing shows every folded step.
