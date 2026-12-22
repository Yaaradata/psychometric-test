import { expect, test } from "@playwright/test";

test("a student comes back with the resume code and must tap Continue", async ({ page, context }) => {
  await page.goto("/");
  // The Start button now leaves the page at once (it opens the chat), so the response body is gone by
  // the time a test could read it: open the session the way the button does, from the same browser.
  const created = await page.request.post("/api/sessions", { headers: { Origin: process.env.E2E_BASE_URL ?? "http://localhost:3000" } });
  expect(created.status()).toBe(201);
  const { resume_code } = await created.json();
  expect(resume_code).toMatch(/^[A-Z0-9]{6}$/);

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
