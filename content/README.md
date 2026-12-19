# KB content (AI-drafted, YAA-31)

CSV sheets, one per KB table. Wave 1 = 50 careers (Release 1, stages 1-2) in `wave1/`.
Wave 2 (150 careers, `degree_subjects`, `internship_types`) will go in `wave2/`.

Rules for every row: status `draft`, `ai_drafted=true`, one approval pending
(`facts_approval`, by a team fact checker: Ranjith, Sathish or Usha. No counsellor review, per approved upfront-qa).
No exam dates, cut-offs, salaries, colleges or fees. Exams say "Check the official website for this year's dates".

**Important:** `source_url` values are official-site home pages chosen from the `kb-sources` register.
I did NOT open them (`source_url_opened=no`). The fact checker must open the specific official page,
confirm each fact, then set `checked_on`, `checked_by` and `source_url_opened=yes`.
`nco_code` is `to_lookup` (not yet matched). Eligible 12th group tokens (MATHS_BIO, MATHS_CS, PURE_SCI_BIO, COMMERCE, ARTS, VOCATIONAL, ALL) are
placeholders until the official DGE group list is confirmed.

Regenerate: `python3 -I content/tools/build_wave1.py` (edit `content/tools/data_wave1.py`).

## How `second_area` is set (rule, updated for YAA-39)

Areas are the 10 codes in the framework (BLD, COD, SCI, HLT, PPL, CRT, BIZ, NUM, GOV, NAT).
A career gets a `second_area` only when **both** are true:
1. Work of that area's kind (see "The kind of work" in `docs/brief/framework.md`) is a named, recurring part of the day in `what_the_work_is` or `a_day_in_the_job`, not a one-off or a side effect.
2. It is a different kind of work from the main area, not another way of saying the main area.

Rules of thumb: one second area only (pick the strongest if several); leave it empty when nothing qualifies.
Supervising or managing workers, meeting clients, working in a team, and using CAD or software do **not** count: they match no area on their own.
The decision uses the career text and the framework definitions only, never a persona or a ranking result.
Careers left empty are not weaker careers. If the ranking gives a bonus for a second area, empty-second-area careers are scored lower by the formula, not by the data. The ranking may need to normalise for this.
Fact checker: confirm each second_area against the official source when you open it.
