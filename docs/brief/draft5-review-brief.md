# Draft 4 review: what to fix before the demo (draft 5 brief)

19 Dec 2026 · Usha. Reviewed in Chrome at 360, 390, 768, 1280 and 1440px, with a real click-through and every persona run.

Draft 4 replaces draft 3. Retire draft 3 (phone-frame file: old colours, "Hi!"/"Thanks!", unapproved quiz wording, ties by career ID).

**Keep:** YaaraLabs tokens; no shadows, gradients or emoji; same answers → same fingerprint; the tie rule with plain-English reasons; the KB load check; zero false alarms on the 207 ordinary distress sentences.

**Order:** Part A (data and logic) first, then Part B, then Part C (redesign).
Inputs: `kb-release1/` (24 CSVs) and `data/career-fact-check-sheet-flagged.xlsx` (last column: verified fixes with official sources).

## Part A: data and logic (blocks the demo)
1. **Nicknames.** Only 10 loaded; "engineer", "teacher", "police", "army", "collector", "IPS", "farmer", "government job" return "not in my list", and "veterinary doctor" matches Doctor (MBBS). Import all 325 rows of career_aliases.csv mapped to wave-1 IDs (mapping in kb-merge-decision.md). A longer title match ("veterinary doctor") must win over the generic "doctor" rule.
2. **Reality-check sets.** Only 29 of 59 careers have one. Import deep_dive_sets.csv for the rest.
3. **The 10 flagged fixes, once Ranjith confirms:**
   - Veterinarian: TANUVAS admits on 12th marks, not NEET; course 5.5 years; remove BVSc from the NEET answer text.
   - Lawyer: add the TNDALU route (5-year LLB on 12th marks); CLAT only for the NLUs.
   - Agricultural officer, Horticulturist: remove MATHS_CS.
   - School teacher: add ITEP (4 years, via NCET).
   - Armed forces officer: Army any group; Navy and Air Force need PCM.
   - Nurse, Pharmacist, Physiotherapist: add the TN 12th-marks counselling route.
   - Environmental consultant: limit groups to science, or add an Arts/Commerce route. Today Karthik (Vocational, below 60, earn quickly) is told to take CUET and a B.Sc.
   - Pharmacist length: stored as 2 years (D.Pharm) but B.Pharm is 4. Split them or use 4.
4. **Rank score bias.** 27 of 59 careers have no second area and lose up to 50 points, so Accounts executive (105) can never beat Bank officer (142.5) for Arjun. Either give every career a second area, or score a missing one as main area + 0.5 × main area. **Report which was chosen.**
5. **Tie priority.** Current numbers follow how many 12th groups a career accepts, so every health tie goes to Pharmacist (40) over Nurse (57) and Physiotherapist (58). Set tie_priority on purpose, per area, and **list the order used.**
6. **Step wording that contradicts itself (19 careers).** For marks-based routes, title the step "Admission", not "Entrance exam" (e.g. "Prepare for ITI admission (no entrance exam)", "Prepare for TNEA counselling (process, not an exam)"). "Join the course: NEET UG, then MBBS" → "MBBS". Bank officer lists the exam before the degree: steps follow real order.
7. **Distress gaps** (add to the test set, rerun the full 215-sentence test): false alarms "I could die of embarrassment", "no one would notice if I left the class"; missed "I can't cope with this" → level 1.
8. **Student questions:** add "What is ITI?".
9. **Source links:** 48 of 59 careers point to the ncs.gov.in homepage. Each career needs the specific official page from the fact-check sheet.
10. **Self-check targets.** Divya: other options Nurse or Physiotherapist, plus Counsellor/psychologist. Arjun: main pathway Accounts executive or Chartered accountant. All 5 personas pass after items 1–5.

## Part B: screen bugs
1. Header "Start" is on every screen (including distress) and wipes a half-finished quiz with no warning. Show "Start" on the home page only; during the flow the header shows progress; ask before clearing any answers.
2. Demo mode is on by default on a public site. Default to the student view; presenter controls only with `?demo=1`; never on the distress screen.
3. Fonts load from Google, so offline falls back to Georgia/Arial. Bundle Instrument Serif, Hanken Grotesk and JetBrains Mono inside the file.
4. Check-your-answers: "Career idea" shows the whole typed sentence (show only the idea); the same subject can be both enjoyed and hardest (remove the first answer's picks from the second list).
5. Chat counter starts at "Question 4" after a typed sentence fills answers. Count only questions actually asked.
6. Quiz order always shows the same area first. Use the CSV's display_order (a mixed order is coming).

## Part C: redesign (after Part A)
Polished, elegant, interactive website inside the YaaraLabs system (square corners, purple only accent, no shadows or gradients). Elegance from type, white space, thin lines, the brand motif and motion, not more boxes.

- **Everywhere:** fewer boxes (thin rules and spacing; borders only on tappable things). Say each note once: one footnote per report for "Check the official website for this year's dates", marked by a small symbol on each exam step; the draft notice as one line at the report foot; no repeated lines ("No name or phone needed", "New student"). Five-dot progress path on the brand line in the header during the flow. 150–200ms transitions between screens and on taps; respect prefers-reduced-motion.
- **Home:** motif draws itself in on load; one main button; "How it works" as three dots on the brand line; replace the 7 text tiles with a live preview of a real report section.
- **Chat:** bot text plain on the page with the small Y mark, no boxes; student answers as purple-tint pills on the right. Laptop: options directly under the question. Phone: answer area at most a third of the screen; text box behind a "Type instead" link; "Done" only after something is picked.
- **Quiz:** one large serif statement; options 2×2 on laptop, stacked on phone; tapped option fills purple then the card slides on; keys 1–4 on laptop; progress as 30 small marks in three groups. Tie-breaker: two large side-by-side choices on laptop.
- **Check your answers:** three groups (About you, Your idea, Your plans); answers as chips; tap a chip to change it; no Edit buttons.
- **Report:** headline section ("Your main pathway: Doctor (MBBS)", fit label, two other options beside it); main pathway as a timeline on the brand line (left→right on laptop, top→bottom on phone); step details open on tap; laptop compares the three pathways side by side; interest bars fill in as the report appears; phone has a sticky bottom bar with "Save as PDF" and "Your code"; one "New student" button.
- **Presenter panel (demo mode only):** explanation first, persona buttons at the bottom.

## Done means
- All 5 personas pass the self-check; each run twice gives the same fingerprint.
- Typing engineer, teacher, police, army, collector, vet and government job each finds a real career.
- Distress: zero false alarms on the full test set; the three cases in A7 behave correctly.
- No presenter controls without `?demo=1`. Works fully offline with the right fonts.
- Screenshots of home, chat, quiz, check-your-answers, report and distress at 390px and 1440px; every screen looks intentional at both.
- A short list of what changed against each numbered item above.
