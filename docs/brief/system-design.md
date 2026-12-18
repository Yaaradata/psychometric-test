# AI-assisted career test: prototype system design

Dec 18, 2026 · @Yaaralabs

## Bottom line

Sir chose **option 2: AI-assisted**. The prototype is a mobile-first web app where:

1. The student answers **5 intake questions**.
2. **AI reads the intake** to understand where the student is and what they’re thinking of.
3. AI **chooses the next questions** from our approved question bank, going deeper where it matters.
4. A **fixed scoring engine** (no AI) scores the answers and finds matching careers, courses and colleges from our database.
5. **AI writes the report** in simple words, giving **2 clear directions** with reasons.

**The golden rule:** AI chooses and explains, but never invents. It can only pick questions from our bank and recommend careers and courses from our database. The scores always come from fixed rules, so every result can be explained.

**Prototype scope:** students who have just finished 12th, English only, Tamil Nadu data, 12 to 15 minutes. College students come next, using the same system with different question sets.

## How the student moves through the test

*Diagram: AI picks and explains; fixed rules score (student flow · 8 steps, 4 with AI)*

A student answers about **50 to 55 questions in 12 to 15 minutes**: 5 intake, 20 core, 14 strengths and priorities, 10 to 14 chosen by AI, plus a “how clear are you” question at the start and the end. The 20 core questions are the same for everyone, so every student’s scores can be compared fairly; the AI-chosen questions add depth for each student.

## System architecture

*Diagram: Students only talk to the backend; AI sits behind it (system architecture · app, backend, data, AI)*

| Component | What it does |
| --- | --- |
| **Student app** | Mobile-first web app. Shows one question at a time, a progress bar, and the final report. Works on low-end phones and slow internet |
| **Test flow controller** | The brain of the session. Knows which step the student is on, asks the AI service for the next questions, sends answers for scoring, and saves everything |
| **AI service** | The only part that talks to the AI model. Holds the 4 prompts, checks every AI reply against our rules, logs every call, and falls back to fixed rules if the AI fails |
| **Scoring and matching** | Fixed rules, no AI. Turns answers into area scores, then finds matching careers, courses and colleges from the content database |
| **Content database** | Our question bank, 10 interest areas, careers, courses, Tamil Nadu colleges and the links between them (from the earlier database design) |
| **Student database** | Each student’s session, answers, scores, AI decisions and final report |
| **Admin panel** (not drawn) | A simple internal screen where our team adds and approves questions, careers and courses. Nothing reaches students until a person approves it |
| **LLM API** | An external AI model, called only by the AI service. Students never talk to it directly |

## The four AI jobs

Each AI job gets a fixed input, must return a fixed JSON shape, and is checked by code before anything is used. If a check fails, the system retries once, then falls back to fixed rules, so the student never gets stuck.

| AI job | Input | Output | Checks before use | Fallback |
| --- | --- | --- | --- | --- |
| **1. Understand the intake** | The 5 intake answers, plus the 10 closest careers from our database to whatever the student typed | Stage, whether the career idea is clear, vague or missing, matched career IDs, 2 or 3 starting areas, and one clarifying question if the idea is vague | Career IDs must come from the 10 given; areas must be among our 10 codes | Treat as “no career idea” and run the standard flow |
| **2. Pick deeper questions** | Area scores after the core 20, strengths, priorities, the career idea, and the list of questions this student is allowed to see | 10 to 14 question IDs, with a short reason for each | IDs must be from the allowed list; the count must be within budget; the idea’s deep-dive set and any needed tie-breakers must be included | Fixed rules pick: the third activity for the top areas, the deep-dive set and the tie-breakers |
| **3. Write the report** | Final scores, top areas, the top 5 matched careers, eligible courses, the nearest colleges, priorities, and how well the idea fits | 2 directions, each with careers, courses, plain-English reasons and things to explore, plus a note on the student’s own idea | Only IDs and facts that were given; no promises such as “best career”; no salaries or numbers we didn’t supply; simple reading level | A ready-made template report filled from the same data |
| **4. Answer questions** (optional) | The student’s question, their report, and matching records from our database | A short answer using only those records | Stays on careers and courses; points personal or emotional worries to a counsellor | “I don’t have that information yet. Please ask your college career cell.” |

**Example: AI job 1, for a student who typed “I want to be a doctor”**

```json
{
  "stage": "just_finished_12th",
  "idea_status": "clear",
  "matched_career_ids": ["CAR_DOCTOR_MBBS"],
  "related_career_ids": ["CAR_PHYSIO", "CAR_NURSE", "CAR_PHARMACIST"],
  "starting_areas": ["HLT", "SCI"],
  "clarifying_question": null
}
```

The flow controller then adds the doctor deep-dive set (blood and injuries, years of study, NEET, night shifts, patients or lab, biology and chemistry) to the questions the AI can choose from.

## How the adaptive questions work

The question bank is split into pools. Every student gets the same core; AI picks from the other pools.

| Pool | What’s in it | Size for the prototype | Who picks |
| --- | --- | --- | --- |
| **Core** | 2 activities per area | 20 | Fixed: everyone sees these |
| **Extra activities** | 3 more activities per area | 30 | AI |
| **Career deep dives** | 6 to 8 questions for each popular career idea (doctor, engineer, software developer, CA, lawyer, teacher, government officer, and so on) | 20 careers, about 140 questions | AI (required when the idea is clear) |
| **Tie-breakers** | Either/or questions between two areas | 2 pairs for each of the 45 area pairs, 90 in total | AI (required when the top two areas are within 1 point) |
| **Clarifiers** | One multiple-choice question when the career idea is vague | Written by AI from a template, with options limited to real career IDs | AI |

**Rules the code enforces on AI job 2:**

1. A clear career idea means the whole deep-dive set for that career must be included.
2. If the top two areas are within 1 point, at least one tie-breaker for that pair must be included.
3. The rest is filled with extra activities, mostly from the top 3 areas plus any area where the student is “strong” but has “never tried” the activities.
4. 10 to 14 questions in total, none repeated, all allowed for this student’s stage.

**Example of a vague idea:** a student types “something with computers”. AI asks one clarifier: “Which sounds closest to you? Building apps / Fixing computers and networks / Working with data / Designing graphics and videos.” Each option links to a real career in our database, and the matching deep-dive set is added.

AI job 2 runs **once**, after the core, strengths and priorities, so each student needs only 3 or 4 AI calls in total. That keeps it fast and low-cost.

## Scoring and matching (fixed rules, no AI)

AI picks the questions and writes the words, but **which careers and courses a student gets is decided by fixed rules**, so any result can be explained and checked.

| Step | Rule |
| --- | --- |
| **Area score** | Love it = 2, Okay = 1, Not for me = 0, Never tried = 0. Each area’s score is the average across its questions, shown as 0 to 100. Using the average keeps it fair when AI asks more questions in some areas |
| **Idea fit** | Each deep-dive question has a “fits the career” answer. Idea fit combines the share of those answers with the idea career’s match score: **strong, partial or low** |
| **Career match** | Main area score counts double, plus the other areas, plus a small bonus if the student rated themselves “strong” in the main area |
| **Eligibility** | Courses are shown only if the student’s 12th group qualifies. Careers needing an entrance exam carry a label, such as “needs NEET” |
| **Priorities** | Earning soon, staying near home and years of study change the order and add labels. They never remove an option |
| **The 2 directions** | Direction 1 is the best-matched career and its related careers. Direction 2 is the best match from a **different** area, or the student’s own idea if its fit is strong or partial. This keeps the two directions genuinely different |
| **Colleges** | For each course: colleges in the student’s district first, then nearby districts, showing government colleges as well as private ones |

## Data and APIs

**Database:** we keep the tables from the earlier design (*Our India-first career test: framework, questions and database*) and add these for AI and sessions:

| Table | What it holds | Key fields |
| --- | --- | --- |
| **question** (extra fields) | Which pool each question belongs to | pool (core, extra, deep\_dive, tiebreak, clarifier), career\_id for deep dives, fits\_answer |
| **test\_session** | One student’s run of the test | session\_id, student\_id, stage, current step, test version, start and finish time |
| **session\_question** | Which questions this student saw and why | session\_id, question\_id, order, chosen\_by (core, AI or fallback), AI reason |
| **ai\_call** | Every AI call, for checking and debugging | session\_id, AI job, prompt version, model, input, output, passed checks or not, fallback used, time taken, cost |
| **report** | The final report | session\_id, the 2 directions (career and course IDs), AI-written text, whether the template was used |

**API endpoints** (student app to backend):

| Endpoint | What it does |
| --- | --- |
| `POST /sessions` | Start a test and record consent |
| `POST /sessions/{id}/intake` | Save the 5 intake answers, run AI job 1, and return a clarifier or the core questions |
| `GET /sessions/{id}/next` | Get the next batch of questions |
| `POST /sessions/{id}/answers` | Save answers. After the strengths and priorities step, run AI job 2 |
| `POST /sessions/{id}/finish` | Run scoring and matching, then AI job 3, and save the report |
| `GET /sessions/{id}/report` | Show the report |
| `POST /sessions/{id}/ask` | AI job 4: a question about the report |
| `/admin/...` | Add, edit and approve questions, careers, courses and colleges |

## Safety, privacy and testing the AI

**Privacy**

- Collect as little as possible: no name or phone number needed to take the test. If TNSDC needs login, keep identity in a separate table.
- Send the AI **only answers and codes**, never names, phone numbers or other personal details.
- Some just-finished-12th students are 17, so a parent’s consent step is needed before they start. Confirm the exact consent rules under India’s data protection law with TNSDC.
- Keep data on servers in India.
- Don’t ask for or use gender, caste or religion in scoring or in AI prompts, so suggestions can’t be biased by them.

**Safety rules in every prompt**

- Use only the careers, courses and facts provided.
- Never say “best career”, “guaranteed” or “you can’t do this”.
- Present the family’s preference respectfully, alongside the student’s own results.
- If a student writes something worrying (stress, pressure, self-harm), stop the career talk and show a message pointing them to a counsellor and a helpline.

**Testing the AI before students see it**

| Test | How |
| --- | --- |
| **Test students** | 50 made-up student profiles (doctor idea, vague idea, no idea, ties, commerce group, arts group…) run through all 4 AI jobs after every prompt change |
| **Automatic checks** | Every AI reply must pass the JSON and rule checks; target: over 98% pass without fallback |
| **Human review** | Our team reads the 50 reports: are the 2 directions sensible, kind and clear? |
| **Same answers, same result** | Run the same profile 5 times; the careers and courses must not change (only the wording may) |
| **Tracing** | Log every AI call in Langfuse to see prompts, replies, failures, time and cost |
| **Pilot review** | Read the first 100 real reports before opening it widely |

## Final tech stack

| Part | Choice | Why |
| --- | --- | --- |
| **Database** | **PostgreSQL 16: local in Docker now, AWS or GCP later** | One Postgres database for content and student data. Docker keeps the local setup identical to the server, so moving to AWS (RDS or EC2) or GCP (Cloud SQL) is only a connection change. Choose a Mumbai region when deploying, to keep data in India. Add the pgvector extension later for embeddings |
| **Backend** | Python with FastAPI, in a Docker container on AWS Mumbai | Simple, good for AI work, and near the database |
| **Student app** | Next.js (React), mobile-first | Reuses the prototype screens; works on low-end phones |
| **AI gateway** | **OpenRouter** | One API key for many models from different companies, in the same OpenAI-style format, so we can test and switch models without changing code |
| **AI output** | OpenRouter structured outputs (JSON Schema, strict) | The model must return JSON matching our exact schema. Only some models support it, so we pin models that do |
| **AI privacy** | OpenRouter Zero Data Retention setting turned on | Requests then go only to providers that don’t store prompts. We also send only answers and codes, never names or phone numbers |
| **Tracing** | Langfuse | It works with OpenRouter, either automatically through OpenRouter’s Broadcast setting or through the SDK. We use the SDK so each student’s session shows as one trace |
| **Career idea matching** | Postgres text search first; embeddings with pgvector later | Good enough for the prototype |
| **Content editing** | A shared Google Sheet, imported by a script | The fastest way for the team to write questions and careers |

**Which AI models:** use 2 tiers and pin exact model versions.

- **Fast, low-cost model** for AI jobs 1, 2 and 4 (intake, picking questions, chat): a small model such as Claude Haiku, Gemini Flash or a GPT “mini” class model.
- **Stronger model** for AI job 3 (writing the report), where quality matters most: a Claude Sonnet, Gemini Pro or GPT class model.

In week 3, run all 50 test students through 2 or 3 candidate models and pick on quality, schema pass rate, speed and cost. OpenRouter makes this a config change.

**One caution:** OpenRouter’s models run on servers outside India. That’s fine for the prototype because no personal details are sent. If TNSDC later requires everything inside India, we swap to a model hosted in India without changing the rest of the system.

## How one student’s test runs end to end

| # | What happens | Where |
| --- | --- | --- |
| 1 | The student opens the link. The app calls `POST /sessions` and a new session row is created | App → FastAPI → Postgres |
| 2 | The student answers the 5 intake questions; they’re saved | App → FastAPI → Postgres |
| 3 | The backend finds the 10 closest careers to the typed idea (text search), then calls **AI job 1** through OpenRouter with a strict JSON schema | FastAPI → OpenRouter |
| 4 | The reply is checked: career IDs from the list, valid area codes. The call is logged in `ai_call` and traced in Langfuse. If the check fails: retry once, then fall back to rules | FastAPI → Postgres, Langfuse |
| 5 | The 20 core questions are served from the content database, a few per screen; each answer is saved straight away, so a dropped connection loses nothing | App ↔ FastAPI ↔ Postgres |
| 6 | After strengths and priorities, **AI job 2** picks 10 to 14 more question IDs. The code checks them against the rules, then serves them | FastAPI → OpenRouter |
| 7 | The student finishes. **Scoring and matching** (plain Python and SQL, no AI) calculate area scores, the 2 directions, eligible courses and the nearest colleges | FastAPI ↔ Postgres |
| 8 | **AI job 3** (the stronger model) writes the report from those results only. It is checked, saved and shown. The student sees a “preparing your report” screen for a few seconds | FastAPI → OpenRouter → App |
| 9 | Optional: the student asks questions about the report (**AI job 4**) | App → FastAPI → OpenRouter |

In total: 3 or 4 AI calls per student, about 50 database reads and writes, and one Langfuse trace per session.

## Start here: first steps

**The first step is the data, not the code.** Everything (AI prompts, scoring, the report) depends on the question bank and the career and course tables, so start there while the accounts are set up.

**This week:**

1. **Get Sir’s OK** on this stack and a monthly AI budget.
2. **Create the accounts:** PostgreSQL running locally in Docker; an OpenRouter account with Zero Data Retention on and a spending limit; a Langfuse project; and one GitHub repository with folders for `app/`, `api/`, `prompts/` and `content/`.
3. **Write the database schema** as SQL migrations: the content tables (areas, questions, careers, courses, colleges, links) and the session tables (sessions, answers, AI calls, reports).
4. **Start the content sheet:** 10 areas, 20 core and 30 extra questions, 5 career deep dives, 45 tie-breakers, about 50 careers, about 40 courses, and colleges for 3 or 4 districts from the AISHE directory, TNGASA and TNEA lists.
5. **Test the prompts before any screens:** in a notebook, write the 4 prompts and their JSON schemas, and run them on 10 test students through OpenRouter.

**Then the 6-week build:**

| Week | Work |
| --- | --- |
| 1 | Accounts, schema, and content loaded |
| 2 | Backend: sessions, the API, and scoring and matching |
| 3 | AI service: 4 prompts, checks and fallbacks; compare 2 or 3 models on 50 test students |
| 4 | Student app: intake, questions and the report, from the existing prototype |
| 5 | Internal testing, then a wording test with 20 to 30 students |
| 6 | Fixes, then a demo to Sir and TNSDC |

## Open decisions

1. **AI model and provider:** which LLM API we use, and the budget per student.
2. **Login:** does TNSDC want students to log in (for example with a Naan Mudhalvan ID), or can the test be open?
3. **Where it lives:** a standalone app, or inside the college initiative platform next to the student portfolio?
4. **Consent:** the exact parent consent process for 17-year-olds.
5. **Data ownership:** who owns student answers and reports: Yaaralabs, TNSDC, or both?
6. **Prototype districts:** which 3 or 4 districts’ colleges to load first.
