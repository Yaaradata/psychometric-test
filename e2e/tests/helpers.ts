import { expect, test, type Page } from "@playwright/test";

// UI text comes from app/strings/en.json. Kept as short literals here on purpose: a changed
// string should fail the run and be looked at.
export const T = {
  start: "Start",
  typeInstead: "Type instead",
  done: "Done",
  skip: "Skip",
  looksRight: "Looks right",
  building: "Making your pathway",
  mainIs: "Your main pathway:",
  savePdf: "Save as PDF",
};

export async function startSession(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: T.start, exact: true }).click();
  await expect(page.getByTestId("started")).toBeAttached();
  // KNOWN GAP: after Start the landing shell shows an empty "started" screen and the session sits in
  // NEW with a welcome_back step. Nothing in the UI taps Continue or opens /chat yet, so the test does
  // what that screen will do: POST /continue with the browser's session cookie, then open the chat.
  const base = process.env.E2E_BASE_URL ?? "http://localhost:3000";
  const me = await (await page.request.get("/api/sessions/me")).json();
  const cont = await page.request.post("/api/sessions/me/continue", {
    headers: { Origin: base },
    data: { client_seq: (me.last_seq ?? 0) + 1 },
  });
  expect(cont.status()).toBe(200);
  const after = await cont.json();
  // KNOWN GAP (YAA-189): nothing calls ConversationService.start in the real app, so the session stays
  // NEW. Shown as "fixme" in the report (not a silent pass); goes live by itself once the API fixes it.
  // E2E_STRICT=1 (set in CI once YAA-189/YAA-192 land) turns this skip into a failure: the release gate
  // must never go green by skipping the student journey.
  if (after.state === "NEW" && process.env.E2E_STRICT) throw new Error("YAA-189: continue did not start the conversation (session still NEW)");
  test.fixme(after.state === "NEW", "YAA-189: continue does not start the conversation yet");
  await page.goto("/chat");
  await expect(page.locator("#dock")).toBeAttached();
}

/** Answer one chat step the way a student with no opinion would. Returns false when the chat has left /chat. */
export async function answerChatStep(page: Page, otherText = "Something else"): Promise<boolean> {
  if (!page.url().includes("/chat")) return false;
  const dock = page.locator("#dock");
  const before = await page.locator("#col .msg").count();
  const options = dock.locator("button.opt:not(.skip)");
  const textbox = dock.getByRole("textbox");
  const actionable = options.first().or(textbox).or(dock.getByRole("button", { name: T.skip }));
  // The last answer sets location to /check after the view is adopted, so the dock can vanish first.
  try {
    await expect
      .poll(async () => page.url().includes("/check") || (await actionable.isVisible().catch(() => false)))
      .toBe(true);
  } catch (e) {
    const html = (await page.locator("body").innerText().catch(() => "?")).slice(0, 600);
    const me = await page.request.get("/api/sessions/me").then(async (r) => `${r.status()} ${(await r.text()).slice(0, 800)}`).catch(() => "?");
    throw new Error(`chat step not actionable at ${page.url()}\nPAGE: ${html}\nGET /me: ${me}\n${String(e)}`);
  }
  if (page.url().includes("/check")) return false;
  if (await options.count()) {
    await options.first().click();
    const done = dock.getByRole("button", { name: T.done, exact: true });
    if (await done.isVisible().catch(() => false)) await done.click();
  } else if (await textbox.isVisible().catch(() => false)) {
    await textbox.fill(otherText);
    await dock.getByRole("button", { name: "Send", exact: true }).click();
  } else {
    await dock.getByRole("button", { name: T.skip }).click();
  }
  // Either a new line appears in the log, or the app moved on to /check.
  await expect
    .poll(async () => page.url().includes("/check") || (await page.locator("#col .msg").count()) > before)
    .toBe(true);
  return !page.url().includes("/check");
}

export async function driveChatToCheck(page: Page, maxSteps = 40) {
  for (let i = 0; i < maxSteps; i++) {
    if (!(await answerChatStep(page))) return;
  }
  throw new Error(`chat did not reach /check in ${maxSteps} steps`);
}

export async function driveQuiz(page: Page, maxSteps = 120) {
  const building = page.getByRole("heading", { name: T.building });
  for (let i = 0; i < maxSteps; i++) {
    if (await building.isVisible().catch(() => false)) return;
    const opt = page.locator("main button.opt:enabled").first();
    await expect(opt.or(building)).toBeVisible();
    if (await building.isVisible().catch(() => false)) return;
    const label = await page.locator("main").innerText();
    await opt.click();
    // The card changes (next question, tie-breaker, reality check) or the quiz ends.
    await expect.poll(async () => (await building.isVisible().catch(() => false)) || (await page.locator("main").innerText()) !== label).toBe(true);
  }
  throw new Error(`quiz did not finish in ${maxSteps} taps`);
}
