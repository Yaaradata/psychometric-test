# Prototype (draft 4: a responsive website)

One static file: `index.html`. No AI key and no build step. It loads three fonts from Google Fonts (Instrument Serif, Hanken Grotesk, JetBrains Mono) and falls back to Georgia, Arial and Menlo when offline. Open it in a browser, or run `python3 -m http.server` in this folder.
Demo mode is on by default (reviewer menu, notes, simulate buttons hidden; the "How it decided" panel shows as a rail on wide screens and a drawer elsewhere).
`Alt+Shift+R` toggles demo mode. `Alt+Shift+H` hides the panel. `?reviewer=1` starts in reviewer mode.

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
