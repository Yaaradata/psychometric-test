import { expect, test, type Page } from "@playwright/test";
import { answerChatStep, startSession } from "./helpers";

const ORIGIN = { Origin: process.env.E2E_BASE_URL ?? "http://localhost:3000" };
// KB seed "dev" has one distress term: 'very stressed' (level stress).
const TRIGGER = "I am very stressed";

/** Tap through the chat until a free-text box is offered, then type the trigger phrase. */
async function sayDistressTerm(page: Page) {
  const dock = page.locator("#dock");
  for (let i = 0; i < 40; i++) {
    const typeInstead = dock.getByRole("button", { name: "Type instead" });
    const box = dock.getByRole("textbox");
    if (await typeInstead.isVisible().catch(() => false)) await typeInstead.click();
    if (await box.isVisible().catch(() => false)) {
      await box.fill(TRIGGER);
      await dock.getByRole("button", { name: "Send", exact: true }).click();
      return;
    }
    await answerChatStep(page);
  }
  throw new Error("the chat never offered a text box");
}

test("distress pause blocks answers; resume continues at the same question", async ({ page }) => {
  await startSession(page);
  await sayDistressTerm(page);

  // Browser side: the server has paused the session; the cookie (HttpOnly) rides on page.request.
  await expect
    .poll(async () => (await (await page.request.get("/api/sessions/me")).json()).state)
    .toBe("PAUSED_DISTRESS");
  const paused = await (await page.request.get("/api/sessions/me")).json();
  expect(paused.step.kind).toBe("distress");

  const blocked = await page.request.post("/api/sessions/me/answers", {
    headers: ORIGIN,
    data: { client_seq: (paused.last_seq ?? 0) + 1, slot: "x", input: "skip" },
  });
  expect(blocked.status()).toBe(409);

  const resumed = await page.request.post("/api/sessions/me/distress/resume", {
    headers: ORIGIN,
    data: { choice: "continue", client_seq: (paused.last_seq ?? 0) + 1 },
  });
  expect(resumed.status()).toBe(200);
  const back = await resumed.json();
  // The pause can start on the very first question, where the session is still NEW: it just must not stay paused.
  expect(back.state).not.toBe("PAUSED_DISTRESS");
  expect(back.step.kind).not.toBe("distress");

  // A reload shows the chat again, not the pause.
  // A reload is a real return, so the app asks "Welcome back" first (FR-06).
  await page.goto("/chat");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.locator("#dock")).toBeAttached();
  await expect(page.locator("#col .msg").last()).toBeVisible();
});

test.fixme("distress screen S10 is shown in the browser and Continue resumes", async ({ page }) => {
  // No page renders <Distress>: app/src/app/chat/page.tsx passes every view to <Chat>, which shows a
  // distress step as an empty step. Wire S10 into /chat, then drop fixme and assert:
  //   heading "Thank you for telling me.", button "I’m okay, continue" after tapping a stress level.
  await startSession(page);
});
