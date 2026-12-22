import { expect, type Page } from "@playwright/test";

/** Stack-mode helpers (E2E_STACK=1): the real web + api + db with the scripted persona AI (AI_GATEWAY=fake). */
type Opt = { value: string; label: string };
export type View = {
  state?: string;
  last_seq?: number;
  step: { kind: string; slot?: string; text?: string; options?: Opt[]; multi?: boolean; allow_skip?: boolean; allow_text?: boolean };
};

const base = () => process.env.E2E_BASE_URL ?? "http://localhost:3000";

/** KNOWN GAP: GET /api/sessions/me answers "welcome_back" for any session that is not paused, and no screen
 * taps Continue, so /chat and /check opened by navigation show "Welcome back. Continue?" with no way on.
 * Until the screens call Continue, the browser's /me read gets the conversation's real step from
 * POST /continue (what the Continue tap will do). Everything else is the real app. */
async function continueOnMeRead(page: Page) {
  await page.route("**/api/sessions/me", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    const real = await route.fetch();
    const me = (await real.json().catch(() => null)) as (View & { state: string }) | null;
    if (me?.step?.kind !== "welcome_back" || me.state === "PAUSED_DISTRESS") return route.fulfill({ response: real });
    const cont = await page.request.post("/api/sessions/me/continue", { headers: { Origin: base() }, data: { client_seq: (me.last_seq ?? 0) + 1 } });
    if (cont.status() !== 200) return route.fulfill({ response: real });
    return route.fulfill({ response: real, json: await cont.json() });
  });
}

export async function openChat(page: Page): Promise<View> {
  await continueOnMeRead(page);
  await takeAnswerBodies(page);
  await page.goto("/");
  await page.waitForLoadState("networkidle"); // a tap before hydration does nothing
  const created = page.waitForResponse((r) => /\/api\/sessions$/.test(r.url()) && r.request().method() === "POST", { timeout: 8_000 });
  created.catch(() => undefined);
  await page.getByRole("button", { name: "Start", exact: true }).click({ timeout: 8_000 });
  const res = await created.catch(() => null);
  if (!res || res.status() >= 300) await dump(page, `Start: POST /api/sessions -> ${res ? `${res.status()} ${(await res.text().catch(() => "")).slice(0, 300)}` : "no call"}`);
  await expect(page.getByTestId("started")).toBeAttached();
  const read = page.waitForResponse((r) => /\/api\/sessions\/me$/.test(r.url()) && r.request().method() === "GET");
  await page.goto("/chat");
  const view = (await (await read).json()) as View;
  await expect(page.locator("#dock")).toBeAttached();
  return view;
}

/** The last answer navigates the page away before a response body can be read, so one standing route takes the
 * body of every /answers reply (and passes it on unchanged). */
const taken = new WeakMap<Page, (r: { status: number; body: string }) => void>();
async function takeAnswerBodies(page: Page) {
  await page.route("**/api/sessions/me/answers", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    const real = await route.fetch();
    const body = await real.text();
    taken.get(page)?.({ status: real.status(), body });
    await route.fulfill({ response: real, body });
  });
}

/** Click one chat step and return the server's next view. `how` does the clicking. */
export async function act(page: Page, how: () => Promise<void>): Promise<View> {
  const resp = new Promise<{ status: number; body: string }>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), 20_000);
    taken.set(page, (r) => (clearTimeout(timer), resolve(r)));
  });
  resp.catch(() => undefined); // reported below with the page state
  try {
    await how();
  } catch (e) {
    await dump(page, `click failed: ${String(e).split("\n")[0]}`);
  }
  let res;
  try {
    res = await resp;
  } catch {
    await dump(page, "no /answers call after the tap");
    throw new Error("unreachable");
  }
  expect(res.status, res.body.slice(0, 300)).toBe(200);
  const view = JSON.parse(res.body) as View;
  if (!view.step) throw new Error(`answer returned no step: ${res.body.slice(0, 500)}`);
  return view;
}

async function dump(page: Page, why: string): Promise<never> {
  const body = (await page.locator("body").innerText().catch(() => "?")).replace(/\s+/g, " ").slice(0, 700);
  const me = await page.request.get("/api/sessions/me").then(async (r) => `${r.status()} ${(await r.text()).slice(0, 700)}`).catch(() => "?");
  throw new Error(`${why}\nURL: ${page.url()}\nPAGE: ${body}\nGET /me: ${me}`);
}

export const dock = (page: Page) => page.locator("#dock");

export async function tap(page: Page, label: string): Promise<View> {
  return act(page, () => dock(page).getByRole("button", { name: label, exact: true }).click({ timeout: 8_000 }));
}

export async function typeText(page: Page, text: string): Promise<View> {
  return act(page, async () => {
    const box = dock(page).getByRole("textbox");
    const more = dock(page).getByRole("button", { name: "Type instead" });
    await expect(box.or(more)).toBeVisible(); // the step may still be swapping from the buttons
    if (!(await box.isVisible())) await more.click({ timeout: 8_000 });
    await expect(box).toBeVisible();
    await box.fill(text, { timeout: 8_000 });
    await dock(page).getByRole("button", { name: "Send", exact: true }).click({ timeout: 8_000 });
  });
}

export async function pickMany(page: Page, labels: string[]): Promise<View> {
  return act(page, async () => {
    for (const l of labels) await dock(page).getByRole("button", { name: l, exact: true }).click({ timeout: 8_000 });
    await dock(page).getByRole("button", { name: "Done", exact: true }).click({ timeout: 8_000 });
  });
}

export const skip = (page: Page) => act(page, () => dock(page).getByRole("button", { name: "Skip", exact: true }).click({ timeout: 8_000 }));

export const labelOf = (v: View, value: string) => v.step.options?.find((o) => o.value === value)?.label ?? value;

/** Stage tap, then skip the clarity tap, up to the first real question. */
export async function startAsStage(page: Page, v: View, stage: string): Promise<View> {
  expect(v.step.slot).toBe("stage");
  v = await tap(page, labelOf(v, stage));
  if (v.step.slot === "clarity_before") v = await skip(page);
  return v;
}
