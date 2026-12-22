import { expect, type Page } from "@playwright/test";

/** Stack-mode helpers (E2E_STACK=1): the real web + api + db with the scripted persona AI (AI_GATEWAY=fake). */
type Opt = { value: string; label: string };
export type View = {
  state?: string;
  last_seq?: number;
  step: { kind: string; slot?: string; text?: string; options?: Opt[]; multi?: boolean; allow_skip?: boolean; allow_text?: boolean };
};


/** Start, copy nothing, Continue to the questions: the chat opens on the stage question. Returns that first view. */
export async function openChat(page: Page): Promise<View> {
  await takeAnswerBodies(page);
  await page.goto("/");
  await page.waitForLoadState("networkidle"); // a tap before hydration does nothing
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByTestId("resume-code")).toBeVisible();
  const first = page.waitForResponse((r) => /\/api\/sessions\/me\/continue$/.test(r.url()) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Continue to the questions" }).click();
  await page.waitForURL(/\/chat/);
  const view = (await (await first).json()) as View;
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
