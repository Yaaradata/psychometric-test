# Prototype (Demo A, draft 3)

One static file: `index.html`. No build step, no AI key, no network calls. Open it in a browser (or `python3 -m http.server` in this folder).
Demo mode is on by default (reviewer menu, notes, simulate buttons and the PROTOTYPE tag are hidden; the "How it decided" panel shows beside the phone).
`Alt+Shift+R` toggles demo mode. `Alt+Shift+H` hides the panel. `?reviewer=1` starts in reviewer mode.

| Part of the script | Marker |
|---|---|
| Helpline text (placeholder until Sir decides) | `CONFIG` block, constant `HELPLINE` |
| Knowledge-base rows (all DRAFT) | `KB_DATA` block, generated: `python3 -I prototype/tools/build_data.py <wave1 csv dir> <commit>` |
| Quiz and tie-breaker wording (swap-in for interest_items.csv / tie_breakers.csv) | `QUIZ_CONTENT` block |
| Worry lines, "talk it over" library, nicknames (drafts for team approval) | `CONTENT` block |
| Pathway rules (tech spec 6.3 to 6.6) | `ENGINE` block |
| Made-up students | `PERSONAS` block |

Tests (no packages needed): `node prototype/tests/run_tests.js`
