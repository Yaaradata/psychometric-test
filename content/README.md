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

## `subjects_used` and `tie_priority` (YAA-40, provisional)
Two columns at the END of `wave1/careers.csv` (after `checked_by`; all other columns unchanged). Use the same format for the Release 1 files.
Used by the ranking tie-break (Usha, 19 Dec 2026): when rank scores tie, compare (1) alternative that does not share the main pathway's entrance exam, (2) fewer conflicts with years of study / earn-soon (shorter route if "Yes, quickly"; blank duration counts as longest), (3) more liked subjects in `subjects_used`, then fewer hard subjects tested (`subjects_used` plus the career's exam `subjects_tested`), (4) lower `tie_priority`. Never career ID, no AI.

- `subjects_used`: 12th-standard subjects the career and its usual course build on, separated by `|`. Only names from the prototype's SUBJ lists (listed in `tools/data_subjects.py` as `SUBJECT_VOCAB`); exact spelling and case. Empty when no listed subject can be supported (10 careers: teacher, counsellor, social worker, special educator, graphic/UX designer, animator, video editor, digital marketer, sales executive, police SI). Basis per career is in `wave1/careers_subjects_basis.csv` (course syllabus or exam `subjects_tested`). AI-drafted, status draft / pending: the fact checker confirms against the syllabus.
- `tie_priority`: required, unique whole number, lower wins. **PROVISIONAL, team to set.** Draft rule used for all 59: (a) careers open to more 12th groups first (ALL counts as 6); (b) then more entry routes (more `course_ids`) first; (c) career_id order only to keep the numbers distinct inside a group of exact ties on (a) and (b). The aim is "how widely the course is open to students in Tamil Nadu". Real Tamil Nadu seat availability is not in the KB. Numbers were not tuned to any test persona. The engine must never use career_id: the loader should fail with a clear message if any `tie_priority` is missing or repeated.
- Regenerate: `python3 -I content/tools/build_wave1.py` (data in `tools/data_subjects.py`).
