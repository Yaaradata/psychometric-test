import type { RatingKind, Report, ReportApi, SessionView } from "@/lib/report-api";

const DATES = "Check the official website for this year's dates.";

/** Divya's report (golden persona). Titles from prototype/tests/saved_results.json; align with the builder golden when BE8 lands. */
export const divyaReport: Report = {
  report_id: "00000000-0000-4000-8000-000000000001",
  source: "ai",
  test_version: "quiz@1|kb@42|rules@1.0|prompts@1.0",
  parts: {
    part1: { title: "About you", text: "Doctor (MBBS) fits your love of biology and caring for people." },
    part2: { title: "What you enjoy", text: "You enjoy health and people. You have not tried creative work yet." },
    part3: { title: "Your idea, checked", text: "Your idea is a partial fit. Biology is strong, but the exam is very competitive." },
    part4: { title: "Your main pathway", text: "Focus on Biology and Chemistry now, then prepare for NEET (UG)." },
    part5: { title: "Two other pathways", text: "Doctor and Dentist both use NEET (UG). Counsellor starts with a psychology degree." },
    part6: { title: "Your next 3 months", text: "Talk to a doctor about a normal day. Read the NEET (UG) eligibility rules." },
    part7: { title: "Talk it over", text: "What does your family like about this career? What do you like?" },
  },
  pathways: {
    main: {
      career_id: "CA_DOCTOR", title: "Doctor (MBBS)", area: "Health and care",
      steps: [
        { title: "Now in 12th", text: "Focus on Biology and Chemistry. Keep Physics too, as the entrance exam tests all three." },
        { title: "Entrance exam", text: "Prepare for NEET (UG).", exam_dates: true, exam_links: [{ name: "NEET (UG)", url: "https://neet.nta.nic.in" }] },
        { title: "Join the course", text: "NEET UG, then MBBS.", exam_dates: true, exam_links: [{ name: "NEET (UG)", url: "https://neet.nta.nic.in" }] },
        { title: "During your course", text: "Learn patient communication. Shadow doctors where possible. Complete the internship year." },
        { title: "First job", text: "Junior doctor or house surgeon in a hospital or clinic." },
      ],
    },
    alternatives: [
      { career_id: "CA_DENTIST", title: "Dentist (BDS)", area: "Health and care", steps: [
        { title: "Entrance exam", text: "Prepare for NEET (UG).", exam_dates: true, exam_links: [{ name: "NEET (UG)", url: "https://neet.nta.nic.in" }] },
        { title: "Join the course", text: "NEET UG, then BDS.", exam_dates: true, exam_links: [{ name: "NEET (UG)", url: "https://neet.nta.nic.in" }] },
        { title: "First job", text: "Dental surgeon in a clinic or hospital." } ] },
      { career_id: "CA_COUNSELLOR", title: "Counsellor / psychologist", area: "People and society", steps: [
        { title: "Join the course", text: "B.A./B.Sc Psychology, then M.A./M.Sc." },
        { title: "First job", text: "Counsellor trainee or assistant." } ] },
    ],
  },
  interest_scores: [{ area: "HLT", name: "Health and care", score: 100 }, { area: "PPL", name: "People and society", score: 75 }],
  questions: [],
  ratings: {},
  nudge: false,
  resume_code_hint: "7K",
  expires_at: "2026-12-28T00:00:00Z",
};
export const exampleDates = DATES;

/** Shape of the first extra tap step the real nudge endpoint returns. The mock does not clear report.nudge, like the real API. */
export const nudgeView: SessionView = {
  state: "CLARITY_BEFORE",
  mode: "tap_only",
  step: { kind: "question", slot: "nudge.extra", text: "Which of these sounds most like you?", options: [{ value: "a", label: "A" }, { value: "b", label: "B" }] },
  progress: { questions_used: 12, max_questions: 12 },
  expires_at: "2026-12-28T00:00:00Z",
};

/** In-memory fake for every report endpoint. Wire the real client by passing httpReportApi instead. */
export function createMockReportApi(over: Partial<Report> = {}, delayMs = 800): ReportApi {
  let report: Report = { ...divyaReport, ...over, ratings: { ...(over.ratings ?? {}) } };
  const wait = () => new Promise<void>((r) => setTimeout(r, delayMs));
  return {
    build: async () => (await wait(), report),
    get: async () => report,
    rate: async (kind: RatingKind, value: number) => void (report = { ...report, ratings: { ...report.ratings, [kind]: value } }),
    nudge: async () => nudgeView,
  };
}
