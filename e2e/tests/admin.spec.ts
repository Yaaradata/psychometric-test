import { expect, test, type Page } from "@playwright/test";

// Accounts are seeded by e2e/seed_admins.py (CI); the password is E2E_ADMIN_PASSWORD, never in the repo.
const PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "";
test.skip(!PASSWORD, "E2E_ADMIN_PASSWORD is not set (the CI job sets it)");

const ORIGIN = process.env.E2E_BASE_URL ?? "http://localhost:3000";

async function login(page: Page, username: string) {
  await page.goto("/admin");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(PASSWORD);
  const [res] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith("/api/admin/login")),
    page.getByRole("button", { name: "Log in" }).click(),
  ]);
  expect(res.status(), `login as ${username}: ${(await res.text()).slice(0, 200).replace(/\n/g, " ")}`).toBe(200);
  try {
    await expect(page.getByRole("navigation", { name: "Admin sections" })).toBeVisible();
  } catch (e) {
    throw new Error(`admin login as ${username} did not reach the console. PAGE: ${(await page.locator("body").innerText()).slice(0, 400)}\n${String(e)}`);
  }
}

test("a wrong password is refused", async ({ page }) => {
  await page.goto("/admin");
  await page.getByLabel("Username").fill("e2e_editor");
  await page.getByLabel("Password").fill("not-the-password-1");
  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByText("That username or password is not right.")).toBeVisible();
});

test("editor drafts a change, a different fact checker approves it in the browser", async ({ browser }) => {
  // Editor: log in through the UI, then save a draft edit of a live career row.
  const editorCtx = await browser.newContext();
  const editor = await editorCtx.newPage();
  await login(editor, "e2e_editor");
  const me = await (await editor.request.get("/api/admin/me")).json();
  const listRes = await editor.request.get("/api/admin/kb/careers?limit=100");
  const list = await listRes.json();
  expect(listRes.status(), JSON.stringify(list).slice(0, 300)).toBe(200);
  const live = list.items.find((r: { status: string }) => r.status === "draft" || r.status === "approved");
  expect(live, `a career row (the dev seed ships drafts); got ${list.items.length} rows: ${JSON.stringify(list.items.slice(0, 3)).slice(0, 400)}`).toBeTruthy();
  const field = Object.keys(live.data).find((k) => k !== "id" && typeof live.data[k] === "string" && live.data[k].length > 3);
  expect(field, "a text field to edit").toBeTruthy();
  const stamp = ` (e2e ${Date.now()})`;
  const edit = await editor.request.put(`/api/admin/kb/careers/${encodeURIComponent(live.id)}`, {
    headers: { Origin: ORIGIN, "X-CSRF-Token": me.csrf_token },
    data: { data: { ...live.data, [field!]: live.data[field!] + stamp }, base_version: live.version },
  });
  expect(edit.status(), await edit.text()).toBe(201);
  const draft = await edit.json();
  await editorCtx.close();

  // Fact checker: find it in the approve queue and approve.
  const checkerCtx = await browser.newContext();
  const checker = await checkerCtx.newPage();
  await login(checker, "e2e_checker");
  await checker.getByRole("button", { name: "Approve queue" }).click();
  await checker.getByRole("button", { name: `${draft.id} · v${draft.version}` }).click();
  const source = checker.getByRole("link", { name: /source/i });
  if (await source.count()) {
    await source.evaluate((a) => a.addEventListener("click", (e) => e.preventDefault())); // do not leave the page
    await source.click();
  } else {
    await checker.getByLabel("There is no web source. I checked this row directly.").check();
  }
  for (const box of await checker.getByRole("group").getByRole("checkbox").all()) await box.check();
  await checker.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(checker.getByText(/Approved\. The row is live/)).toBeVisible();

  // The server agrees: the new version is the live one.
  const after = await (await checker.request.get(`/api/admin/kb/careers/${encodeURIComponent(draft.id)}`)).json();
  expect(after.versions.find((v: { version: number; status: string }) => v.version === draft.version)?.status).toBe("approved");
  await checkerCtx.close();
});
