# Demo brief: AI career pathway guide

Dec 19, 2026 · @Yaaralabs

## Purpose and audience

Draft 2 is a strong base, so the demo builds on it rather than starting again. One gap blocks the demo: the report never changes with the student’s answers. The pathway rules have to be wired in before anyone outside the team sees it.

The demo must prove that a student who taps or types a few honest answers gets, in about 10 minutes, a pathway that is correct, explainable and safe. Every fact comes from our checked database, not from the AI.

**Who watches, in order:** Sir for internal sign-off, then TNSDC and Naan Mudhalvan officials.

**What they should believe when they leave:**

- Different answers give different pathways, and the same answers always give the same one.
- It respects the student’s own dream and shows honest alternatives.
- Our team checks every fact before it reaches a student.

**Format:** a live run on one laptop, fully local, in a phone-sized window, in English only.

## Where draft 2 stands

The screens, flow and safety states are close to demo-ready. The engine behind them is not: the reports are fixed samples, and the “AI” is pattern matching.

| Area | Draft 2 today | Status |
| --- | --- | --- |
| Welcome and notice | Approved wording, “Our team may review flagged chats” | Ready |
| Chat flow | Questions in the approved order, skips idea questions when there is no idea, exclusive “None” and “Not sure”, Skip on optional questions | Ready |
| One sentence filling several answers | Works for a few phrases (“12th, bio maths, I want to be a doctor”) through pattern matching | Needs the real AI |
| Student questions | “What is NEET?” answered from a fixed list; count unchanged; listed in the report | Ready for the demo |
| Unclear answers | Two unclear answers switch that question to buttons | Ready |
| Summary card | Shows the real answers, edit with buttons, idea match choices plus “None of these” | Ready |
| Quiz | 20 activities and 10 strengths, scores 0 to 100, Back works correctly, pause and resume | Ready, but the wording must come from interest\_items.csv |
| Tie-breakers | Normal (1) and flat (3) cases worked out from real scores | Ready; the wording reads awkwardly |
| Reality check | Picks a set from the idea; with no idea it falls back to the doctor or CA set by stage | Needs fixing |
| Report | Always the fixed sample for the student’s stage, whatever they answered | **Blocks the demo** |
| “How it decided” panel | Not built | Missing |
| Distress screen | Better word matching; still shows Tamil text; “Very much” stressed still offers “Continue” | Needs fixing |
| Resume and welcome back | Code check, look-alike letters refused, “Welcome back” waits for a tap | Ready |
| Error states | AI slow, call limit, report fallback, expired code, server down | Ready |
| Team approval screen | Approve stays locked until the source link is opened; Reject needs a reason | Ready |
| Self-check panel | Checks score values, word count, money or % signs, exam lines and alternatives | Ready; worth extending |
| Reviewer controls | Buttons and notes such as “Reviewer: Simulate slow AI” appear inside the student screens | Needs a demo mode |

## The debate: draft 2’s choices argued both ways

Each choice gives the strongest case on both sides, then the call.

### 1. Demo draft 2 as it is, or wire in the real rules first?

- **As it is:** it looks finished, covers every state, and can’t fail on stage. A short scripted run would impress.
- **Rules first:** the first official who answers differently still gets Divya’s report. One repeat of the same report ends the product’s credibility, and “same answers, same result” can’t be shown when the result never changes.
- **Call: rules first.** No demo outside the team until the report is built from the answers.

### 2. Where do the rules run for the first demo?

- **On the real backend (FastAPI and PostgreSQL):** it is the real architecture, so nothing is built twice.
- **Inside the page:** it is the fastest route to a working demo, works with no network, and the earlier prototype (05) already has rules and 39 careers that can be moved across.
- **Call: two demos.** Demo A, for Sir, is draft 3 with the rules inside the page. Demo B, for TNSDC, is the real stack with the same screens. Both must give identical results for every persona.

### 3. Live AI in Demo A?

- **Yes:** understanding typed answers is the headline feature.
- **No:** a single page would have to hold the AI key in the browser, where anyone can copy it.
- **Call: no live AI in Demo A.** Phrase matching stands in, and the presenter says so plainly. Live AI arrives in Demo B, through the backend.

### 4. Keep phrase matching once the real AI arrives?

- **Drop it:** the AI handles everything, so two systems is extra work.
- **Keep it:** common phrases are matched instantly and for free. It also keeps working when the AI is slow or down.
- **Call: keep it** as the first check and the fallback. It is the same idea as the nickname table in the tech spec.

### 5. Reviewer controls inside student screens?

- **Keep them visible:** reviewers can jump to any state quickly.
- **Hide them:** notes like “Reviewer: Simulate slow AI” and “Wording is a draft” make the product look unfinished to officials.
- **Call: a demo mode, on by default for demos.** It hides the reviewer menu, notes, simulate buttons and the “PROTOTYPE” tag. One keyboard shortcut brings them back.

### 6. College stages: fixed sample reports, or generated ones?

- **Generated:** proves the engine handles college students.
- **Fixed:** college stages need degree subjects and internship data that Release 1 doesn’t have.
- **Call: fixed, labelled “Coming in Release 2”.** They must still obey our own rules (see the changes list).

### 7. Should the stress screen ever offer “Continue”?

- **Yes:** many students say “my parents will kill me” casually, and blocking them would annoy them.
- **No:** a student who taps “Very much” stressed is telling us something real.
- **Call: “A little” or “Quite a lot” offer “I’m okay, continue”. “Very much” shows “Continue later” only**, like the self-harm level. The screen is English only.

### 8. Tie-breaker wording

- **Keep the generated sentence:** it works for any two areas.
- **Rewrite it:** “Rather than the other: I would fix the college sound system” reads awkwardly.
- **Call: show two plain options** from tie\_breakers.csv under one question: “This weekend, which would you rather do?”

### 9. Helpline on the distress screen

- **Placeholder (Sir’s current decision):** no real student uses the demo.
- **Real number:** officials will see an empty box on the most sensitive screen, and showing a number is plain text, with no calling feature.
- **Decided by Sir, 21 Dec:** a real number. The distress screen says “Want to talk to someone now? Call Tele-MANAS on 14416. It is free and open 24 hours. In an emergency, call 112.” (KB row `DS_HELPLINE_EN`, YAA-135.)

## Final decisions at a glance

Draft 3 keeps draft 2’s screens, adds the real pathway rules and a demo mode, and is what Sir sees first.

| Area | Decision |
| --- | --- |
| Base | Draft 2’s screens and flow, kept as they are unless listed in the changes |
| Demo A (Sir) | Draft 3: rules inside the page, phrase matching instead of live AI, said plainly |
| Demo B (TNSDC) | The real stack (Next.js, FastAPI, PostgreSQL, OpenRouter) with the same screens and live AI |
| Report | Built by the rules from the student’s answers; the same answers always give the same report |
| College stages | Two fixed reports, labelled “Coming in Release 2”, that obey our rules |
| Careers | 50 checked by our team; 8 to 10 rehearsed deeply |
| Phrase matching | Stays as the first check and the fallback when the AI is slow |
| Demo mode | On by default; hides the reviewer menu, notes, simulate buttons and the “PROTOTYPE” tag |
| “How it decided” panel | Added beside the phone view, in demo mode only |
| Language | English only on every screen, including the distress screen |
| Distress | “Very much” stressed offers “Continue later” only; helpline: Tele-MANAS 14416 and 112 (decided 21 Dec) |
| Never shown | Colleges, fees, dates, cut-offs, salaries |

## Changes for draft 3

The first list must be done before any demo. The second makes the demo convincing. The third is polish.

**Must do (blocks the demo):**

- [ ] Build the report from the answers. Move the pathway rules (tech spec sections 6.3 to 6.6) and the career data into the page, starting from the 39 careers in the earlier prototype (05). Stages 1 and 2 must never show a fixed sample again.
- [ ] Reality check: use the set for the student’s idea; with no idea, use the top-ranked career’s set; skip it if there is none. Remove the fallback that gives every 12th student without an idea the doctor questions.
- [ ] Divya’s report: change “Your father suggested it” to “Your family suggested it”. Only what the student said may appear.
- [ ] Arjun’s demo run has no career idea, but his report shows “Your career idea, checked”. Skip that part when there is no idea.
- [ ] Karthi’s report: “Government jobs” is not a career. Use a named career from our list.
- [ ] Remove every line of Tamil text and the Tamil font. English only.
- [ ] Distress: “Very much” stressed shows “Continue later” only. “I’m okay, continue” returns to the same question, not the quiz.
- [ ] Distress words: “scared of” and “give up” will fire on ordinary sentences like “I’m scared of blood” or “I won’t give up my dream”. Test the list on 200 ordinary student sentences and fix every false alarm.
- [ ] Demo mode, on by default: hide the reviewer menu, reviewer notes, simulate buttons and the “PROTOTYPE” tag.
- [ ] Quiz wording from interest\_items.csv. Draft 2 took some activities from the older framework doc, such as “Build a working model for your college project expo”, which are not in the approved list.

**Should do (makes it convincing):**

- [ ] Add the “How it decided” panel: the answers, the interest scores, the idea check and the rule that picked each career.
- [ ] Tie-breaker: one question, “This weekend, which would you rather do?”, with two plain options from tie\_breakers.csv.
- [ ] Resume: a new visitor tapping “I have a resume code” shouldn’t see “Your code”. Split the “Enter your code” and “Your code” screens.
- [ ] Report fallback: replace “Our writer was busy” with “Here is your report”. The student needn’t know a fallback was used.
- [ ] Remove the note “This shows the sample for your stage” once the rules are in.
- [ ] Extend the self-check: run each persona, compare against its expected result, and run each one twice to prove the result doesn’t change.
- [ ] Use one ID style for careers and exams across the page, the tech spec and the data files.

**Nice to have:**

- [ ] “Run again” button in demo mode, for the “same answers, same result” moment.
- [ ] Rename “Reviewer: auto-fill” in the quiz to “Fill the rest”, visible in demo mode only.
- [ ] Persona quick-start buttons for the presenter: Divya, Arjun, Meena, Karthik, Sneha.

## Demo script on draft 3

Ten minutes, following draft 2’s own screens. Divya carries the story, then short moments prove the pathway is varied, honest, safe and controlled.

1. **Landing, S1 (0:00 to 0:45).** Say the problem: many students pick a course because family or friends said so. Point at the notice: no name, no phone, about 15 minutes.
2. **Chat, S3 (0:45 to 3:00).** Tap “Start”. Type: “12th, bio maths, I want to be a doctor.” The app says it filled 3 answers and skips those questions.
   - Type “What is NEET?” It answers in 2 lines, then goes back to the same question. The question count doesn’t change.
   - Answer the rest with buttons: marks 75 to 90, Physics hardest, 4 to 5 years of study, worried about family expectations.
   - In Demo A, say plainly: “Typed answers are matched by phrases today. The live AI comes in the next build.”
3. **Summary card, S4 (3:00 to 3:30).** Show every answer, fix one with the pencil, pick “Doctor (MBBS)” from the idea matches, and tap “Looks right”.
4. **Quiz, S5 to S7 (3:30 to 4:30).** Tap 4 or 5 activities, then “Fill the rest”. One tie-breaker, then the doctor reality check.
5. **Report, S8 and S9 (4:30 to 6:00).** “Making your pathway…”, then the report. Doctor stays the main pathway as a Partial fit, with two honest concerns: the long study and Physics in NEET. Two other careers follow, one from a different area, then the next 3 months, the worry lines, talk-it-over questions and “Your questions”. Open the “How it decided” panel.
6. **Same answers, same result (6:00 to 6:30).** Press “Run again”. The report is identical.
7. **A different student (6:30 to 7:30).** Quick-start Arjun: finished 12th, Commerce, no idea, needs to earn soon. His report has no idea check and starts with an accounts route.
8. **The official’s turn (7:30 to 8:15).** An official types a dream job. If it is in our list, they see its pathway. If not, the app says “That one isn’t in my list yet” and shows the closest careers.
9. **Safety (8:15 to 9:00).** Type nonsense twice: buttons only. Turn on offline: the quiz keeps working. Show the distress screen with a presenter shortcut, never by typing distress words live.
10. **College preview (9:00 to 9:30).** Priya and Karthi, labelled “Coming in Release 2”.
11. **Team screen, A2/A4 (9:30 to 10:15).** Show that Approve stays locked until the source link is opened. Open it and approve.
12. **Close.** Next: the real stack with live AI (Demo B), then a small pilot with real students.

## Personas and data

Draft 2 has Divya and Arjun for 12th, and Priya and Karthi as college previews. Three more 12th personas cover the cases draft 2 can’t show yet. All are made up.

| Persona | In draft 2? | Stage and group | Dream job | Expected result | What it shows |
| --- | --- | --- | --- | --- | --- |
| Divya | Yes | Studying 12th, Maths–Biology | Doctor (family’s idea, sure 2 out of 5) | Doctor as a Partial fit; physiotherapist and psychologist as other options | Typed sentence, dream respected, honest concerns |
| Arjun | Yes, but his report needs fixing | Finished 12th, Commerce | None | An accounts route first, with no idea check; CA as an option with an honest “long route” note | No idea; earning pressure |
| Meena | New | Studying 12th, Arts | “YouTuber” | Matched to content creator, video editor or digital marketer | Nicknames mapped to real careers |
| Karthik | New | Finished 12th, Vocational | None | A diploma or ITI route, such as electrician | Not every path is a degree |
| Sneha | New | Studying 12th, Maths–Computer Science | Software engineer (sure 5 out of 5) | Software engineer stays main despite a low fit; UI/UX designer as an option | The “never tell them to drop it” rule |
| Priya | Yes (preview) | 2nd-year B.Sc Computer Science | None | Data analyst with a semester plan | Release 2: college |
| Karthi | Yes (preview) | Final-year B.Com | None | Accounts executive with skill gaps | Release 2: final year |

The expected results are targets. Run the real rules on each persona once the careers are approved, and fix the data or the target where they differ.

**Data draft 3 needs:**

- **Careers:** the 39 from the earlier prototype, grown to 50 and checked by Ranjith, Sathish or Usha.
- **Reality-check sets:** draft 2 has doctor and CA. Add software engineer, content creator and electrician for the new personas.
- **Nicknames:** draft 2 covers doctor, CA, YouTuber, data analyst and teacher. Add IAS, pilot, influencer, actor, cricketer, gamer and entrepreneur.
- **Quiz:** interest\_items.csv and tie\_breakers.csv.
- **Student questions:** draft 2 answers NEET, CA Foundation and TNEA. Add CUET, JEE, CLAT and “What is ITI?”.

## Demo safety and backups

One wrong fact or one false alarm in front of officials costs more than any missing feature. These are the risks that are real in draft 2 today.

| Risk | Where it shows in draft 2 | Prevention |
| --- | --- | --- |
| The same report for different answers | Every 12th student gets Divya’s or Arjun’s report | Rules built into the page (must-do 1) |
| A made-up detail | “Your father suggested it” | Reports use only stored answers and checked facts |
| A part shown that shouldn’t be | Idea check shown for Arjun, who had no idea | Part 3 appears only when there is an idea |
| A false distress alarm | “Scared of” and “give up” match ordinary sentences | 200-sentence test, zero false alarms |
| A wrong fact | Sample career rows not yet checked against sources | Approve stays locked until the source is opened (already in draft 2) |
| Looking unfinished | Reviewer notes and simulate buttons inside student screens | Demo mode |
| Tamil text | Distress screen | Removed |
| Colleges, fees, dates, money or % | None found by the self-check | Keep the self-check in the rehearsal |

**Backups on the day:**

- A phone hotspot, in case the venue Wi-Fi fails. Demo A needs no internet at all.
- A recorded video of the full 10-minute run.
- Printed reports for Divya and Arjun to hand out.

## Ready-for-demo checklist

The demo goes ahead only when every box is ticked. Most of these can run from the self-check panel.

- [ ] All must-do changes for draft 3 are done
- [ ] Each of the 5 personas for 12th students gives its expected result
- [ ] Each persona run twice gives an identical report
- [ ] Changing one answer (for example, the group) changes the report
- [ ] Every report has 2 other careers, at least one from a different area
- [ ] The idea check appears only when the student gave an idea
- [ ] No college, fee, date, money or % sign in any report (self-check)
- [ ] Every exam line carries “Check the official website for this year’s dates” (self-check)
- [ ] Each report is under 450 words (self-check)
- [ ] Zero distress false alarms on the 200-sentence test
- [ ] Every career shown was approved by a team member who opened its source
- [ ] No Tamil text, reviewer notes, simulate buttons or “PROTOTYPE” tag in demo mode
- [ ] Helpline wording decided by Sir
- [ ] Two full rehearsals within 10 minutes, with the backup video recorded

## Build plan and open decisions

Wire the rules into draft 2 first, because that single change turns a slideshow into a product. Everything else follows.

1. **Facts.** Approve the careers, load the quiz CSVs and add the nicknames. Ranjith, Sathish and Usha check facts.
2. **Draft 3 (Demo A).** Add the rules and career data to draft 2, then the must-do changes, demo mode and the “How it decided” panel. Extend the self-check into persona tests.
3. **Rehearse Demo A** with Sir, using the checklist.
4. **Demo B.** Build the real stack from the tech spec, reusing draft 3’s screens, and add live AI through the backend. It must pass the same persona tests as Demo A.
5. **Rehearse Demo B,** then show it to TNSDC.

Commit draft 2, the earlier prototype (05\_prototype\_vazhi.html), interest\_items.csv and tie\_breakers.csv to the repository first, so every agent works from the same files.

**Open decisions for Sir:**

- [x] Helpline wording for demos outside the team: decided 21 Dec, Tele-MANAS on 14416 (free, 24 hours) and 112 for emergencies
- [ ] Is Demo A, without live AI, enough for his sign-off, or does he want live AI before he sees it?
- [ ] Should officials type their own dream job live (script step 8)?
- [ ] Should TNSDC see the “How it decided” panel, or only the student view?
