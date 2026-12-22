import { expect, type Page } from "@playwright/test";

/** Stack-mode helpers (E2E_STACK=1): the real web + api + db with the scripted persona AI (AI_GATEWAY=fake). */
type Opt = { value: string; label: string };
export type View = {
  state?: string;
  last_seq?: number;
  step: { kind: string; slot?: string; text?: string; options?: Opt[]; multi?: boolean; allow_skip?: boolean; allow_text?: boolean };
};

const base = () => process.env.E2E_BASE_URL ?? "http://localhost:3000";

export async function openChat(page: Page): Promise<View> {
  await page.goto("/");
  await page.getByRole("button", { name: "Start", exact: true }).click({ timeout: 8_000 });
  await expect(page.getByTestId("started")).toBeAttached();
  // The landing shell does not call Continue by itself yet (same gap as e2e/tests/helpers.ts): do what that screen will do.
  const me = await (await page.request.get("/api/sessions/me")).json();
  const cont = await page.request.post("/api/sessions/me/continue", { headers: { Origin: base() }, data: { client_seq: (me.last_seq ?? 0) + 1 } });
  expect(cont.status()).toBe(200);
  const view = (await cont.json()) as View;
  await page.goto("/chat");
  await expect(page.locator("#dock")).toBeAttached();
  return view;
}

/** Click one chat step and return the server's next view. `how` does the clicking. */
export async function act(page: Page, how: () => Promise<void>): Promise<View> {
  const resp = page.waitForResponse((r) => r.url().includes("/api/sessions/me/answers") && r.request().method() === "POST", { timeout: 20_000 });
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
  expect(res.status(), await res.text().catch(() => "")).toBe(200);
  return (await res.json()) as View;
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
    if (!(await box.isVisible().catch(() => false))) await dock(page).getByRole("button", { name: "Type instead" }).click({ timeout: 8_000 });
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
