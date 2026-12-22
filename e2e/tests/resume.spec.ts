import { expect, test } from "@playwright/test";

test("a student comes back with the resume code and must tap Continue", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await page.getByRole("button", { name: "Start", exact: true }).click();
  // After Start the full code is shown, and Copy puts exactly that code on the clipboard.
  const resume_code = (await page.getByTestId("resume-code").innerText()).trim();
  expect(resume_code).toMatch(/^[A-Z0-9]{6}$/);
  await page.getByRole("button", { name: "Copy code" }).click();
  await expect(page.getByRole("status")).toHaveText("Code copied");
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(resume_code);

  // A different device: no cookie.
  await context.clearCookies();
  await page.goto("/");
  await page.getByRole("button", { name: "I have a code" }).click();

  // A wrong code is refused with a plain message.
  const input = page.getByLabel(/Resume code/);
  await input.fill("ZZZZZZ");
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByText(/can.t find that code|letter or number we never use/)).toBeVisible();

  await input.fill(resume_code);
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  // Never auto-continue (FR-06): a Welcome back screen waits for a tap.
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeHidden();
});
