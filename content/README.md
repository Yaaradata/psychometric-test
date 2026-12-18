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
