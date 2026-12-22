import type { Page, Route } from "@playwright/test";
import quizItems from "../src/mocks/quiz-items.json";
import { mockStep } from "../src/mocks/confirm";
import { divyaReport } from "../src/mocks/report";
import type { components } from "../src/lib/api-types";

type SessionView = components["schemas"]["SessionView"];
type Step = components["schemas"]["Step"];

const view = (step: Step, extra: Partial<SessionView> = {}): SessionView => ({
  state: "CONVERSATION", mode: "ai", step, progress: { questions_used: 3, max_questions: 12 }, last_seq: 3, expires_at: "2099-01-01T00:00:00Z", ...extra,
});
const opts = (...l: string[]) => l.map((x) => ({ value: x.toLowerCase().replace(/\W+/g, "_"), label: x }));
const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });

export type Screen = {
  name: string;
  path: string;
  /** What GET /api/sessions/me answers; undefined = 401 (no session on this device). */
  session?: SessionView;
  /** Extra stubbed routes. */
  routes?: (page: Page) => Promise<void>;
  /** Taps to reach the state to audit (after load). */
  act?: (page: Page) => Promise<void>;
};

const longList = opts("Class 10", "Class 11", "Class 12", "Diploma", "ITI", "Degree first year", "Degree second year", "Degree final year", "Post graduate", "Working", "Other");
const clickFirst = async (page: Page, sel: string) => { await page.locator(sel).first().click(); };

export const SCREENS: Screen[] = [
  { name: "landing", path: "/" },
  { name: "landing: have a code", path: "/", act: async (p) => { await p.getByRole("button", { name: /code/i }).first().click(); } },
  { name: "chat: tap question", path: "/chat", session: view({ kind: "question", slot: "education.stage", text: "Where are you now?", allow_text: true, options: opts("In Class 12", "In college", "Working") }) },
  { name: "chat: long option list", path: "/chat", session: view({ kind: "question", slot: "education.stage", text: "Which year are you in?", allow_text: true, multi: false, options: longList }) },
  { name: "chat: tap only", path: "/chat", session: view({ kind: "question", slot: "education.group", text: "Which group did you study in 12th?", allow_text: false, options: opts("Maths–Biology", "Commerce", "Arts", "Other") }, { mode: "tap_only" }) },
  { name: "chat: Other words", path: "/chat", session: view({ kind: "question", slot: "education.group.other", text: "What did you study in 12th? Type your group or main subjects.", allow_text: true, allow_skip: true, options: [] }) },
  { name: "check your answers", path: "/check", session: view(mockStep() as Step, { state: "CONFIRMATION" }) },
  { name: "quiz: activity", path: "/quiz", session: view({ kind: "quiz_item" }, { state: "QUIZ" }) },
  {
    name: "quiz: strength", path: "/quiz", session: view({ kind: "quiz_item" }, { state: "QUIZ" }),
    act: async (p) => { for (let i = 0; i < 40 && !(await p.getByText(/strong/i).first().isVisible().catch(() => false)); i++) await clickFirst(p, "[role=radio], .opts button, button.opt"); },
  },
  { name: "welcome back", path: "/", session: view({ kind: "welcome_back" }, { state: "QUIZ" }), act: async (p) => { await p.getByRole("button", { name: /code/i }).first().click(); } },
  { name: "distress: stress", path: "/chat", session: view({ kind: "distress", distress: { level: "stress", message: "That sounds heavy. You can pause here.", helpline_block: "Tele-MANAS 14416 (free, 24x7)" } }, { state: "PAUSED_DISTRESS" }) },
  { name: "distress: self-harm", path: "/chat", session: view({ kind: "distress", distress: { level: "self_harm", message: "You are not alone. Please talk to someone now.", helpline_block: "Tele-MANAS 14416 (free, 24x7)", choices: ["later"] } }, { state: "PAUSED_DISTRESS" }) },
  { name: "error: session gone", path: "/chat" },
  { name: "building", path: "/report", routes: async (p) => { await p.route("**/api/sessions/me/report", async (r) => { await new Promise((x) => setTimeout(x, 4000)); await json(r, divyaReport); }); } },
  { name: "report: divya", path: "/report", routes: async (p) => { await p.route("**/api/sessions/me/report", (r) => json(r, divyaReport)); }, act: async (p) => { await p.getByRole("heading", { level: 1 }).first().waitFor(); } },
];

/** Stubs the whole API in the browser: every screen is reachable without a database. */
export async function stubApi(page: Page, s: Screen) {
  await page.route("**/api/sessions/me", (r) => (r.request().method() === "GET" ? (s.session ? json(r, s.session) : json(r, { error: { code: "UNAUTHENTICATED" } }, 401)) : json(r, {}, 204)));
  await page.route("**/api/quiz", (r) => json(r, quizItems));
  await page.route("**/api/sessions/me/quiz", (r) => json(r, view({ kind: "quiz_item" }, { state: "QUIZ" })));
  await page.route("**/api/sessions/me/answers", (r) => json(r, s.session ?? {}));
  await page.route("**/api/sessions/me/ratings", (r) => json(r, {}, 204));
  await s.routes?.(page);
}
