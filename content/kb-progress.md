# kb-progress (updated 2026-12-18)
One approval per row (team fact checker). Wave 1 rows, all draft, 0 approved:
careers 50 | pathway_steps 732 (incl. 400 "next 3 months" templates) | courses 43 | entrance_exams 21 | skills 43 | deep_dive_sets 120 | career_aliases 5. Wave 2 not started.

## Wave 1b (YAA-39, 2026-12-19)
Added 9 ITI / polytechnic careers (Electrician, Fitter, Welder, Motor vehicle mechanic, RAC technician, Computer operator (COPA), and diploma Mechanical / Civil / Electrical-Electronics technicians), with 9 courses, 2 admission "exams" (EX_ITI_ADM, EX_POLY_ADM), 7 skills, 6-question reality-check sets, pathway steps and 5 aliases.
Totals now: careers 59 | pathway_steps 867 | courses 52 | entrance_exams 23 | skills 50 | deep_dive_sets 174 | career_aliases 10. All draft, facts approval pending, source_url_opened=no.
`years_until_earning` proposals (fact checker must confirm on the official pages): Chartered accountant `4.5 years including practical training` (was "Varies by route"); Company secretary `5 years including practical training` (was "Varies by route").
Source URLs: DGT (dgt.gov.in), TN Dept of Employment and Training, TN DOTE, ICAI, ICSI home pages. Not opened by our team.
Open for fact checker: ITI trade entry rule (10th pass?), lateral entry to diploma after 12th Vocational, current ICAI articleship (2 years under the 2023 scheme) and ICSI training (15 vs 21 months) figures.

## YAA-42 fixes (2026-12-19): 6 careers Usha confirmed wrong or incomplete
Career ids unchanged (59). All rows still draft / pending / source_url_opened=no. Totals: careers 59 | courses 53 (+CO_ITEP) | entrance_exams 26 (+EX_TANUVAS_ADMISSION, EX_TNDALU_ADMISSION, EX_NCET) | pathway_steps 867 | deep_dive_sets 174.
- CA_VET: admission on 12th marks at TANUVAS (EX_TANUVAS_ADMISSION), NEET kept as second route for the national quota seats. BVSc & AH 5.5 years (4.5 + 1 internship).
- CA_LAWYER: TNDALU 5-year LLB on 12th marks, no entrance test (EX_TNDALU_ADMISSION); CLAT kept as second route (National Law Universities only).
- CA_AGRI_OFFICER, CA_HORTICULTURIST (and CO_BSC_AGRI, CO_BSC_HORT): MATHS_CS removed. VOCATIONAL unchanged (TNAU brochure: only the Tamil Nadu Vocational stream with Biology and Agricultural subjects, 5% of seats).
- CA_TEACHER: added CO_ITEP (4 years after 12th) and EX_NCET (NTA) next to degree + B.Ed + TN TET.
- CA_ARMED_FORCES: note that NDA Army wing takes any 12th group; Air Force, Navy and Naval Academy entries need Physics, Chemistry and Maths (EX_NDA row and step 1).
Rule added to the generator: exam ids in `MARKS_ROUTES` (build_wave1.py) are admission on marks, not exams. Their entrance steps are titled "How you get admission" and never say "prepare". Ids ending `_ADM` / `_ADMISSION` mark this kind of route.
Source pages (exact, opened 2026-12-19 by the KB agent; a team fact checker still has to open and confirm): see `source_url` on each row.
