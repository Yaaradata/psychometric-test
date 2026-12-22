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
  // The quiz hands over to the report screen by itself (YAA-192).
  await expect(page).toHaveURL(/\/report/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(T.mainIs, { timeout: 45_000 });
  await expect(page.getByRole("button", { name: T.savePdf })).toBeVisible();
});

test("student run: choosing Not sure on every question still reaches the check page", async ({ page }) => {
  await startSession(page);
  await driveChatToCheck(page, 40, true);
  await expect(page).toHaveURL(/\/check/);
  await expect(page.getByRole("heading", { name: "Here is what I understood" })).toBeVisible();
});
