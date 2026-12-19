# Decision: tie-breaking for career ranking

19 Dec 2026 · decided by Usha. This replaces the approved tech spec's tie-break by career ID.

When rank scores tie, break the tie in this order:

1. **Alternatives only:** prefer a career that does not need the same entrance exam as the main pathway.
2. **Fewer conflicts** with the student's years of study and earn-soon answer. If earn soon = "Yes, quickly", prefer the shorter route.
3. **Subjects:** prefer the career that uses more of the student's liked subjects and tests fewer of their hard subjects.
4. **Last:** a `tie_priority` number in `careers.csv`, set by our team. **Never the career ID.**

Rules:
- No AI in tie-breaking. The engine stays deterministic: the same answers always give the same result.
- **Persona regression check:** after any KB change, re-run all personas and list every result that changed, for team review.
- Divya's expected alternatives: **Nurse or Physiotherapist, plus Psychologist.**

## Persona target updates (19 Dec, Usha: "make it complete and move next")
- Divya: when Psychologist/Counsellor and Special educator tie, Psychologist/Counsellor comes first.
- Arjun: Accounts executive's second area = Lead and sell (BIZ), as in Usha's Release 1 file.
- Sneha: expected result = a design or media career (UI/UX no longer required).
