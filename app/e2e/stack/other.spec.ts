import { expect, test } from "@playwright/test";
import { openChat, startAsStage, tap, typeText } from "./driver";

// The "Other" flow on the 12th group (tech spec 6.2 C2): written rule, nearest group(s), none. Always a tap (P1).
async function otherGroup(page: import("@playwright/test").Page) {
  let v = await openChat(page);
  v = await startAsStage(page, v, "studying_12th");
  expect(v.step.slot).toBe("education.group");
  return tap(page, "Other");
}
const log = (page: import("@playwright/test").Page) => page.locator("#col");

test("@stack Other: a written rule offers one group and Yes keeps it", async ({ page }) => {
  let v = await otherGroup(page);
  expect(v.step.allow_text).toBe(true);
  v = await typeText(page, "physics chemistry maths biology");
  await expect(log(page)).toContainText("That sounds like Maths–Biology. Is that right?");
  v = await tap(page, "Yes");
  expect(v.step.slot).not.toBe("education.group");
});

test("@stack Other: no rule, two groups tie - both offered, plus None of these", async ({ page }) => {
  await otherGroup(page);
  await typeText(page, "physics chemistry maths");
  await expect(log(page)).toContainText("The nearest groups are");
  await expect(page.locator("#dock").getByRole("button", { name: "None of these", exact: true })).toBeVisible();
  await tap(page, "None of these");
  await expect(log(page)).toContainText("I will keep it as Other");
});

test("@stack Other: no rule, one nearest group", async ({ page }) => {
  await otherGroup(page);
  await typeText(page, "economics computer applications");
  await expect(log(page)).toContainText("The nearest group is");
  await expect(log(page)).toContainText("Is that yours?");
});

test("@stack Other: nothing matches - the words are kept as Other", async ({ page }) => {
  await otherGroup(page);
  await typeText(page, "plumbing and welding workshop");
  await expect(log(page)).toContainText("Thanks. I will keep it as Other");
});
