import type { components } from "./api-types";

export type SessionView = components["schemas"]["SessionView"];
export type Quiz = components["schemas"]["Quiz"];
export type QuizAnswer = components["schemas"]["QuizAnswer"];

/** What QuizFlow needs from the server. The real client and the fake (src/mocks) both implement it. */
export interface QuizApi {
  getQuiz(): Promise<Quiz>;
  submit(answers: QuizAnswer[]): Promise<SessionView>;
}

const CACHE_KEY = "quiz-cache";

/** Quiz items are cached on the device so the quiz still works with no network (FR-30). */
export async function loadQuizCached(api: QuizApi, store: Pick<Storage, "getItem" | "setItem"> = localStorage): Promise<Quiz> {
  try {
    const q = await api.getQuiz();
    store.setItem(CACHE_KEY, JSON.stringify(q));
    return q;
  } catch (e) {
    const cached = store.getItem(CACHE_KEY);
    if (cached) return JSON.parse(cached) as Quiz;
    throw e;
  }
}

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as T;
}

/** A paused session answers 409 SESSION_PAUSED with the S10 view; hand that view on instead of failing, so the quiz shows S10. */
async function viewOrPaused(res: Response): Promise<SessionView> {
  if (res.status === 409) {
    const body = (await res.clone().json().catch(() => null)) as { error?: { code?: string; details?: { view?: SessionView } } } | null;
    if (body?.error?.code === "SESSION_PAUSED" && body.error.details?.view) return body.error.details.view;
  }
  return json<SessionView>(res);
}

export const realQuizApi: QuizApi = {
  getQuiz: async () => json<Quiz>(await fetch("/api/quiz", { credentials: "same-origin" })),
  submit: async (answers) =>
    viewOrPaused(
      await fetch("/api/sessions/me/quiz", {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ answers }),
      }),
    ),
};
