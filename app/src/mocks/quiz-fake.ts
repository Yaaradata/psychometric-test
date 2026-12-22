// Fake server for the quiz screens (YAA-77). Swap for realQuizApi in src/app/quiz/page.tsx when the backend lands.
// Items and tie-breaker wording come from the KB CSVs, word for word. Reality-check questions are DRAFT placeholders.
import data from "./quiz-items.json";
import type { Quiz, QuizAnswer, QuizApi, SessionView } from "@/lib/quiz-client";

const POINTS: Record<string, number> = { love: 2, okay: 1 };
const RC_QUESTIONS = [
  "Can you study this subject for several years?",
  "Are you fine with long hours on your feet or at a desk?",
  "Can your family cover the cost of the course?",
];
const TB_QUESTION = "This weekend, which would you rather do?";
const base = (): Pick<SessionView, "mode" | "progress" | "expires_at"> => ({
  mode: "tap_only",
  progress: { questions_used: 0, max_questions: 12 },
  expires_at: "2099-01-01T00:00:00Z",
});

export function createQuizFake(items: Quiz["items"] = data.items as Quiz["items"]): QuizApi {
  const given = new Map<string, string>();
  const areas = Object.keys(data.tie_breakers) as (keyof typeof data.tie_breakers)[];
  let pairs: [string, string][] = [];
  let tbDone = 0;
  let rcDone = 0;

  const scores = () => {
    const sc = Object.fromEntries(areas.map((a) => [a, 0])) as Record<string, number>;
    for (const it of items) if (it.kind === "activity" && it.area) sc[it.area] += POINTS[given.get(it.item_id) ?? ""] ?? 0;
    for (const a of areas) sc[a] = (sc[a] / 4) * 100;
    return sc;
  };
  const plan = (): [string, string][] => {
    const sc = scores();
    const o = [...areas].sort((x, y) => sc[y] - sc[x] || areas.indexOf(x) - areas.indexOf(y));
    const hi = areas.filter((a) => sc[a] >= 67).length;
    if (sc[o[0]] < 67 || hi >= 5) return [[o[0], o[1]], [o[2], o[3]], [o[0], o[2]]];
    return sc[o[0]] - sc[o[1]] <= 25 ? [[o[0], o[1]]] : [];
  };
  const tbStep = (): SessionView => ({
    ...base(),
    state: "TIE_BREAK",
    step: {
      kind: "tie_breaker",
      item_id: `TB-${tbDone + 1}`,
      text: TB_QUESTION,
      step_no: tbDone + 1,
      step_total: pairs.length,
      options: pairs[tbDone].map((a, i) => ({ value: i ? "b" : "a", label: data.tie_breakers[a as keyof typeof data.tie_breakers] })),
    },
  });
  const rcStep = (): SessionView => ({
    ...base(),
    state: "REALITY_CHECK",
    step: {
      kind: "reality_check",
      item_id: `RC-${rcDone + 1}`,
      career_id: "fake-career",
      career_title: "Sample career",
      text: RC_QUESTIONS[rcDone],
      step_no: rcDone + 1,
      step_total: RC_QUESTIONS.length,
      options: [
        { value: "yes", label: "Yes" },
        { value: "not_sure", label: "Not sure" },
        { value: "no", label: "No" },
      ],
    },
  });
  const building = (): SessionView => ({ ...base(), state: "BUILDING", step: { kind: "building" } });

  return {
    getQuiz: async () => ({ quiz_version: data.quiz_version, items }),
    submit: async (answers: QuizAnswer[]) => {
      for (const a of [...answers].sort((x, y) => x.client_seq - y.client_seq)) {
        if (a.item_id.startsWith("TB-")) tbDone++;
        else if (a.item_id.startsWith("RC-")) rcDone++;
        else given.set(a.item_id, String(a.value));
      }
      if (given.size < items.length) return { ...base(), state: "QUIZ", step: { kind: "quiz_item" } };
      if (!pairs.length && tbDone === 0) pairs = plan();
      if (tbDone < pairs.length) return tbStep();
      return rcDone < RC_QUESTIONS.length ? rcStep() : building();
    },
  };
}
