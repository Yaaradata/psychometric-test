# Decision: one career list (wave-1, 59 careers), filled from Usha's Release 1 pack

19 Dec 2026 · decided by Usha

- **Keep wave-1's 59 careers as the single list.** The app runs on its IDs, and it covers more ITI and diploma trades.
- **Import from Usha's Release1_knowledge_base.zip into wave-1:** reality-check sets, aliases (nicknames), action templates, worry lines, talk-it-over questions, distress terms and tests, and the marks-based admission routes: EX_TNEA, EX_TN_MEDICAL_COUNSELLING, EX_TNGASA, EX_TNAU_ADMISSION, EX_TANUVAS_ADMISSION, EX_TNJFU_ADMISSION, EX_TNDALU_ADMISSION, EX_POLY_ADMISSION, EX_ITI_ADMISSION.
- **ID mapping (Usha's ID → wave-1 ID):** CA_PSYCHOLOGIST → CA_COUNSELLOR · CA_BANK_OFFICER → CA_BANK_PO · CA_DIGITAL_MKT → CA_DIGITAL_MARKETER · CA_UIUX → CA_UX_DESIGNER · CA_GRAPHIC_DES → CA_GRAPHIC_DESIGNER · CA_HOTEL_MGR → CA_HOTEL_MANAGER · CA_ACCOUNTANT → CA_ACCOUNTS_EXEC · CA_DEFENCE_OFFICER → CA_ARMED_FORCES · CA_AUTO_TECH → CA_MOTOR_MECHANIC · CA_ENV_SCI → CA_ENV_CONSULTANT
- **Wave 2 (later):** the other 21 careers in Usha's pack, e.g. Siddha doctor, medical lab technologist, dietitian, fisheries, forest officer, TNPSC Group 4, PE teacher, fashion designer, entrepreneur, AI engineer.
- **Flagged rows:** `data/career-fact-check-sheet-flagged.xlsx`, last column, 10 rows with official links. Fix them once Ranjith confirms. Clear errors: Veterinary doctor (TN admission via TANUVAS on 12th marks; NEET only for a small national quota) and Lawyer (TN 5-year LLB admits on 12th marks, not only CLAT). Also: agriculture and horticulture wrongly list Maths–CS (Biology required); missing TN admission routes for nursing, pharmacy and physiotherapy.

## Usha's check of the 10 flagged rows (19 Dec)
Confirmed errors, fix now (Ranjith to confirm only where noted):
- **Veterinary doctor:** TANUVAS selects on qualifying-exam marks, not NEET. Course is 5½ years (4½ + 1-year internship).
- **Lawyer:** TNDALU 5-year LLB admits purely on qualifying-exam merit, no entrance test. CLAT only for National Law Universities.
- **Agricultural officer, Horticulturist:** remove Maths–Computer Science. TNAU needs PCB plus a fourth subject, or Physics, Chemistry, Botany, Zoology. Ranjith to check the current TNAU prospectus.
- **School teacher:** add ITEP (4-year dual-major UG; admission by NTA's National Common Entrance Test).
- **Defence officer:** add a note: Army wing doesn't require PCM; Navy, Air Force and Indian Naval Academy entries do.

Partly confirmed (Ranjith to confirm in this year's prospectus): **Nurse, Pharmacist, Physiotherapist.** TN selection site lists B.Sc Nursing, B.Pharm and B.P.T in one counselling; admission on 12th marks is so far only from secondary sources.

Team decision open: **Environmental consultant** lists all 12th groups, but its only course needs a science group. Limit the groups, or add an Arts/Commerce route.

Ranjith: treat these 10 rows as done except the prospectus check for the 3 health careers, and spend his time on the other 49.

## Import scope (19 Dec, Usha)
Source: `kb-release1/`. Import into wave-1 using the ID mapping above: deep_dive_sets, career_aliases, action_templates, worry_lines, talk_it_over_questions, distress_terms, distress_test_sentences, banned_phrases, and the marks-based exams in entrance_exams.csv (reuse existing wave-1 IDs where the route already exists, e.g. EX_TNAU_ADM). Keep wave-1's career facts as they are; apply only the corrections in `data/career-fact-check-sheet-flagged.xlsx` (last column) after Ranjith confirms. The careers not in wave-1 stay out (wave 2).
