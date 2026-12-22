# KB content (AI-drafted, YAA-31)

CSV sheets, one per KB table. Wave 1 = 59 careers in `wave1/` (the single career list, Usha 19 Dec 2026).
Wave 2 (150 careers, `degree_subjects`, `internship_types`) will go in `wave2/`.

**Approval status (owner decision, 22 Dec 2026):** the `content/wave1` facts were fact-checked and approved by Ranjith, so local and e2e/browser setups load them as approved (`KB_SEED=wave1`, or `python -m app.kb.load content/wave1 --release R1 --author <editor> --approve-all-as <fact_checker>`; the loader refuses unless `APP_ENV` is `dev` or `test`). **Production approval still goes through the admin tool by a fact checker.** The files themselves stay as drafts: the sheets below describe what the loader reads.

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

## Release 1 pack import (YAA-43, 19 Dec 2026)
Usha's Release 1 pack (`pack_r1/pack_*.csv`, unchanged copies) fills what wave 1 was missing. Run `python3 -I content/tools/build_wave1.py && python3 -I content/tools/import_pack.py` (the import reads the wave-1 base and refuses to run twice). Full counts, the wave-2 rows left out, nickname clashes, the old-tag mapping, gaps and validation are in `pack_r1/IMPORT_NOTES.md`. `careers.csv`, `courses.csv`, `pathway_steps.csv` are untouched by the import; the later career-fact corrections are in the section below.

Pack career IDs map to wave-1 IDs (CA_PSYCHOLOGIST to CA_COUNSELLOR, CA_BANK_OFFICER to CA_BANK_PO, CA_DIGITAL_MKT to CA_DIGITAL_MARKETER, CA_UIUX to CA_UX_DESIGNER, CA_GRAPHIC_DES to CA_GRAPHIC_DESIGNER, CA_HOTEL_MGR to CA_HOTEL_MANAGER, CA_ACCOUNTANT to CA_ACCOUNTS_EXEC, CA_DEFENCE_OFFICER to CA_ARMED_FORCES, CA_AUTO_TECH to CA_MOTOR_MECHANIC, CA_ENV_SCI to CA_ENV_CONSULTANT). 39 careers covered; the 11 wave-2 careers are left out.

New or changed files in `wave1/` (all rows draft, ai_drafted true, `facts_approval` pending, `source_url_opened` / `checked_by` as in the pack, which is empty):
- `deep_dive_sets.csv`: 196 pack questions replace the old set for the 39 covered careers; old sets kept for 8 careers (48 rows). `concern_tag` is now always one of the pack codes (long_study, hard_subject, exam_competition, work_conditions, people, earning, own_choice, fit); the old tag is in the new last column `old_concern_tag`.
- `career_aliases.csv`: the 10 wave-1 rows kept, plus 249 pack words (one row per word, several careers joined by `|`; new last column `ranks` is aligned with `maps_to_career_ids`). 4 pack rows clash with wave-1 words and were skipped (listed in the notes).
- `action_templates.csv` (new): 234 rows, exactly 3 per career per stage (`studying_12th`, `finished_12th`) for 39 careers.
- `worry_lines.csv` (7), `talk_it_over_questions.csv` (17), `banned_phrases.csv` (41): new, copied from the pack, no career link.
- `entrance_exams.csv`: new columns `kind` (exam or marks_based), `high_competition`, `student_answer`. The 4 routes already in wave 1 (EX_TNEA, EX_TNAU_ADM, EX_POLY_ADM, EX_ITI_ADM) keep their IDs and rows and gain the pack's `high_competition` and `student_answer`. 5 new marks_based rows (EX_TN_MEDICAL_COUNSELLING, EX_TNGASA, EX_TANUVAS_ADMISSION, EX_TNJFU_ADMISSION, EX_TNDALU_ADMISSION), not linked to any career. Other rows have `kind=exam` and empty `high_competition` / `student_answer` (pack kind=exam rows were not imported).
- Safety lists, additions only: `distress_terms.csv` (45 terms, levels `stress` and `self_harm`, including Tamil in English letters) and `distress_test_sentences.csv` (215: 207 `no_alert`, 8 `alert`). The prototype's own distress patterns in `index.html` are broader and **must stay**; the loader must add these terms to them, never replace them. Check done on the current prototype: it does not yet catch 4 self-harm Tamil terms (saaga poren, saaganum, sethuruven, sethu poiduven) or 16 stress terms (for example "so stressed", "romba pressure", "depressed"), and misses 2 pack alert sentences ("I can't cope with this", "romba pressure ah iruku"). It raises no false alarm on the 207 ordinary sentences.

Careers still without content (not written in this task): 12 with no reality check, 12 with no nicknames, 20 with no actions. Lists are in `pack_r1/IMPORT_NOTES.md`.

## Draft 4 review fixes (YAA-44, 19 Dec 2026) - these replace the two sections above where they differ
- `second_area`: **no blanks.** Every career has a second area, set by one rule: the kind of work a working day uses most after the main area. See `draft4-fixes-notes.md` for each of the 27 new ones.
- `tie_priority`: set on purpose, core of the area first, unique 1 to 59, never career ID. Order and one line of reasoning per area are in `draft4-fixes-notes.md`.
- Steps are rewritten for all 59 careers: marks-based routes are titled `Admission` (step_type `admission`), real exams `Entrance exam` (step_type `entrance`), job exams after a degree `Selection exam` (step_type `selection_exam`). `Join the course` names only the course. Degree comes before a job exam. The `next_3_months` rows now copy `action_templates` (3 per stage). The prototype reads step_type, so it must be updated for `admission` and `selection_exam`.
- Reality checks and actions written for the careers the pack did not cover; nicknames added; `glossary.csv` started with ITI; 44 of 48 ncs.gov.in links replaced (4 left, listed in draft4-fixes-notes.md). Regenerate with `python3 -I content/tools/draft4_fixes.py` after `build_wave1.py` and `import_pack.py`.

## Career-fact corrections (YAA-44 proposal, applied in YAA-119, 21 Dec 2026)
10 careers corrected: Vet, Lawyer, Agricultural officer, Horticulturist, School teacher, Armed forces, Nurse, Pharmacist route, Physiotherapist, Environmental consultant (science groups only). Files: `careers.csv`, `courses.csv`, `entrance_exams.csv`, `pathway_steps.csv`; script `tools/corrections_held.py` (run after `draft4_fixes.py`).
**Approved by the owner on 21 Dec 2026 (09:26), in place of Ranjith's review.** This approves applying the corrections, not the row facts: every changed row stays `draft`, `facts_approval` pending, `source_url_opened=no`. Nurse, Physiotherapist and Pharmacist routes come from the Release 1 pack row EX_TN_MEDICAL_COUNSELLING; no official page was opened for them, so the fact checker must open it.

## Distress screen text (YAA-135)

`wave1/distress_screen_text.csv` holds the distress screen wording (table `distress_screen_text`: `level` stress / self_harm / any, `part` pause_text / helpline_block / welcome_back / buttons). Helpline decided by the owner on 21 Dec: `DS_HELPLINE_EN` = "Want to talk to someone now? Call Tele-MANAS on 14416. It is free and open 24 hours. In an emergency, call 112." Not AI-drafted; status draft until a fact checker opens the Tele-MANAS source and approves it. The table has no language column, so the Tamil row uses the id suffix `_TA` and needs Usha's Tamil check before it is merged.
