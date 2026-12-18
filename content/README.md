# KB content (AI-drafted, YAA-31)

CSV sheets, one per KB table. Wave 1 = 50 careers (Release 1, stages 1-2) in `wave1/`.
Wave 2 (150 careers, `degree_subjects`, `internship_types`) will go in `wave2/`.

Rules for every row: status `draft`, `ai_drafted=true`, two approvals pending
(`facts_approval` by a team member against official sources; `pathway_logic_approval` by the external counsellor).
No exam dates, cut-offs, salaries, colleges or fees. Exams say "Check the official website for this year's dates".

**Important:** `source_url` values are official-site home pages chosen from the `kb-sources` register.
I did NOT open them (`source_url_opened=no`). The fact checker must open the specific official page,
confirm each fact, then set `checked_on`, `checked_by` and `source_url_opened=yes`.
`nco_code` is `to_lookup` (not yet matched). Eligible 12th group tokens (SCI_BIO, SCI_MATHS, COMMERCE, ARTS, ANY...) are
placeholders until the official DGE group list is confirmed.

Regenerate: `python3 -I content/tools/build_wave1.py` (edit `content/tools/data_wave1.py`).
