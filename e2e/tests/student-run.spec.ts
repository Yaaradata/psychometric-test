import { expect, test } from "@playwright/test";
import { driveChatToCheck, driveQuiz, startSession, T } from "./helpers";

test("student run: start, chat, check, quiz, report", async ({ page }) => {
  await startSession(page);

  await driveChatToCheck(page);
  await expect(page).toHaveURL(/\/check/);
  await expect(page.getByRole("heading", { name: "Here is what I understood" })).toBeVisible();
  await page.getByRole("button", { name: T.looksRight }).click();

  await expect(page).toHaveURL(/\/quiz/);
  await driveQuiz(page);
  await expect(page.getByRole("heading", { name: T.building })).toBeVisible();

  // KNOWN GAP (see the fixme below): the quiz page does not navigate to /report by itself yet.
  await page.goto("/report");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(T.mainIs, { timeout: 45_000 });
  await expect(page.getByRole("button", { name: T.savePdf })).toBeVisible();
});

test.fixme("quiz hands over to the report screen by itself", async ({ page }) => {
  // app/src/app/quiz/page.tsx renders <QuizFlow api=...> with no onDone, so the student is left on
  // "Making your pathway". Remove fixme and the page.goto("/report") above once that is wired.
  await startSession(page);
});
