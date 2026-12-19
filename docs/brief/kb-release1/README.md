# Release 1 knowledge base: AI career pathway guide (Tamil Nadu, 12th students)

This is the full content the product runs on for Release 1. It covers studying 12th and finished 12th, with 50 careers across all 10 interest areas and all 7 12th groups. It contains no student data and no sample students.

## Status rule (read first)

Every fact row is `status = draft` and `ai_drafted = Y`. Nothing goes live until one team member (Ranjith, Sathish or Usha) does three things:

1. Opens the row's `source_url`.
2. Confirms the fact and sets `source_url_opened = yes`, `checked_by` and `checked_on`.
3. Approves the row in the admin tool.

Team-written rows (reality checks, actions, worry lines, talk-it-over questions, safety lists) have `source_name = Team-written`. They are approved the same way, without a source link.

## Files

| File | Rows | What it holds | Used by |
| --- | --- | --- | --- |
| careers.csv | 50 | Career, main and second interest area, eligible 12th groups, years until earning, summary, first jobs, growth | Eligibility, ranking, idea check, report |
| courses.csv | 56 | Degrees, diplomas, ITI trades and later courses, with years, eligible groups, Tamil Nadu admission route and exam links | Pathway steps, report |
| career_courses.csv | 91 | Which courses lead to which careers (main, alternative, after the degree) | Builder |
| entrance_exams.csv | 33 | Entrance exams and marks-based admission routes, with subjects tested, a high-competition flag and a 2-sentence answer for student questions | Concerns, student questions, exam lines |
| pathway_steps.csv | 350 | 7 steps per career from 12th to first job, tagged by phase and semester slot | Main pathway (part 4) and alternatives (part 5) |
| skills.csv, career_skills.csv | 190, 250 | Skills to build per career (core or useful) | Report, next actions |
| internship_types.csv | 150 | Kinds of internship per career | Report |
| deep_dive_sets.csv | 251 | 5 or 6 reality-check questions per career (Yes / Not sure / No), each with a concern code | Reality check (A-5, IQ-7, KB-8) |
| career_aliases.csv | 325 | Nicknames and Tanglish words mapped to careers (for example YouTuber, maruthuvar, IAS) | Free-text idea matching (QF-8) |
| action_templates.csv | 300 | Exactly 3 next-3-month actions per career for each stage | Report part 6 (PW-6) |
| worry_lines.csv | 7 | One kind sentence and one action per worry | Report part 6 (PW-5) |
| talk_it_over_questions.csv | 17 | Questions with triggers (idea source, fit, worries) | Report part 7 (PW-7) |
| interest_areas.csv | 10 | The 10 areas | Quiz, report |
| interest_items.csv | 30 | 20 activities and 10 strength questions, in display order | Interest quiz |
| tie_breakers.csv | 10 | One either/or statement per area | Tie-breakers |
| group_subjects.csv | 45 | Subjects in each 12th group | Liked and hard subject buttons |
| question_options.csv | 91 | Every button list for the conversation, quiz and ratings, with exclusive options marked | Conversation controller |
| report_template.csv | 21 | Fixed sentences with slots for the backup report | Template fallback (PW-12) |
| glossary.csv | 24 | Short answers to common terms (ITI, TNEA, counselling, B.Ed) | Student questions (QF-12) |
| banned_phrases.csv | 41 | Words the AI must never show | Output checks (GD-6) |
| distress_terms.csv | 45 | Phrases at two levels, stress and self-harm, matched as whole phrases | Distress detection (GD-1) |
| distress_test_sentences.csv | 215 | 207 ordinary sentences that must not trigger, and 8 that must | Automated test |
| degrees.csv | 48 | Degree picker for college students | Release 2 only |
| VALIDATION.md | – | Results of the automatic checks | Team |

Every fact table carries the standard columns: `version, status, ai_drafted, source_name, source_url, source_url_opened, checked_by, checked_on, approved_by, approved_at`.

## Codes

- **Careers** `CA_…`, **courses** `CO_…`, **exams** `EX_…`, **skills** `SK_…`, **reality checks** `DD_…`, **actions** `ACT_…`.
- **12th groups:** `maths_bio, maths_cs, pure_sci_bio, commerce, arts, vocational, other`. `ALL` means every group.
- **Interest areas:** `BLD, COD, SCI, HLT, PPL, CRT, BIZ, NUM, GOV, NAT`.
- **Exam kind:** `exam` (a test) or `marks_based` (admission on 12th marks, such as TNEA). This backs the "No exam, admission by 12th marks" button.
- **Step phase:** `in_12th, admission, course, during_college, first_job, growth`. The `when_tag` (`sem_any, summer, final_sem`) feeds the semester plan.
- **Reality-check concern codes:** `long_study, hard_subject, exam_competition, work_conditions, people, earning, own_choice, fit`.

## What the automatic checks confirm (see VALIDATION.md)

- 0 errors. All IDs link up.
- Every career has a main course reachable from every 12th group it lists.
- Every career has steps for each phase, at least 4 skills, 2 internship types, 5 or 6 reality-check questions, 3 or more nicknames, and 3 actions per stage.
- No student-facing text contains a percentage, money, a year, a month name or a banned phrase.
- The distress list raises no false alarm on 207 ordinary sentences (including "coding skills", "I studied", "blood pressure", "my bike keeps breaking down", "I'm scared of blood") and catches all 8 distress sentences.
- 3 warnings are expected: research scientist, environmental scientist and psychologist need a master's, so their years until earning are longer than the first degree.

## Facts checked against sources while drafting

These Tamil Nadu admission routes were checked against official pages or several sources:

- B.Sc Nursing and B.Pharm are by 12th marks, with no NEET.
- Veterinary science (TANUVAS) is by 12th marks in Biology, Physics and Chemistry, with some seats filled nationally through NEET.
- Agriculture and forestry (TNAU) and fisheries (TNJFU) are by 12th marks, with no entrance exam.
- 5-year law (TNDALU) is by 12th marks; the National Law Universities use CLAT.
- Diploma direct second-year entry is open after 12th.
- B.Arch uses NATA or JEE Main Paper 2.
- The NDA Army wing accepts any 12th group; the Navy and Air Force wings need Physics, Chemistry and Maths.

Each row still needs a team member's check before it goes live.

## Judgement calls to review during fact checks

- `years_to_earn` is approximate and used only for the long-study and earn-soon concerns. Where training pays a stipend (CA articleship, NDA), the number counts time to a full job.
- The group subject lists follow the usual Tamil Nadu groups. Confirm them against the official Directorate of Government Examinations list (QF-1).
- The Tanglish distress terms (for example `saaganum`, `romba pressure`) need a native speaker's check.
- BCA lists Commerce as eligible because many colleges accept Business Maths. Each college sets its own rule, and the course row says so.

## Not included (Release 2)

Degree subjects for each degree, internship types for college stages, and actions for stages 3 and 4. The degree picker (degrees.csv) is included so the Release 2 build can start.
