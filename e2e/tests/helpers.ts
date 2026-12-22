import { expect, type Page } from "@playwright/test";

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

/** Taps Start and returns the resume code the page shows, then moves on to the chat. */
export async function startSession(page: Page): Promise<string> {
  await page.goto("/");
  await page.getByRole("button", { name: T.start, exact: true }).click();
  const code = (await page.getByTestId("resume-code").innerText()).trim();
  await page.getByRole("button", { name: "Continue to the questions" }).click();
  // The chat page continues the session without asking again (same visit).
  await page.waitForURL(/\/chat/);
  await expect(page.locator("#dock")).toBeAttached();
  return code;
}

/** Answer one chat step the way a student with no opinion would. Returns false when the chat has left /chat. */
export async function answerChatStep(page: Page, otherText = "Something else", preferNotSure = false): Promise<boolean> {
  if (!page.url().includes("/chat")) return false;
  const dock = page.locator("#dock");
  const before = await page.locator("#col .msg").count();
  const options = dock.locator("button.opt:not(.skip)");
  const textbox = dock.getByRole("textbox");
  const actionable = options.first().or(textbox).or(dock.getByRole("button", { name: T.skip })).first();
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
    // "Not sure" (offered on tap-only steps) when asked for, otherwise the first option, which on the
    // subjects question is a real subject from the KB.
    const notSure = dock.locator("button.opt:not(.skip)", { hasText: /^Not sure/ });
    if (preferNotSure && (await notSure.count())) await notSure.first().click();
    else await options.first().click();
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

export async function driveChatToCheck(page: Page, maxSteps = 40, preferNotSure = false) {
  for (let i = 0; i < maxSteps; i++) {
    if (!(await answerChatStep(page, "Something else", preferNotSure))) return;
  }
  throw new Error(`chat did not reach /check in ${maxSteps} steps`);
}

export async function driveQuiz(page: Page, maxSteps = 120) {
  // The quiz is over when "Making your pathway" shows, or the report page is already open (a fast build).
  const building = page.getByRole("heading", { name: T.building });
  const over = async () => page.url().includes("/report") || (await building.isVisible().catch(() => false));
  for (let i = 0; i < maxSteps; i++) {
    if (await over()) return;
    const opt = page.locator("main button.opt:enabled").first();
    await expect.poll(async () => (await over()) || (await opt.isVisible().catch(() => false))).toBe(true);
    if (await over()) return;
    const label = await page.locator("main").innerText();
    await opt.click();
    // The card changes (next question, tie-breaker, reality check) or the quiz ends.
    await expect.poll(async () => (await over()) || (await page.locator("main").innerText().catch(() => label)) !== label).toBe(true);
  }
  throw new Error(`quiz did not finish in ${maxSteps} taps`);
}
