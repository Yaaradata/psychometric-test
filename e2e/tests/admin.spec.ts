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
  expect(live, `a career row (the local seed loads wave1 as approved); got ${list.items.length} rows: ${JSON.stringify(list.items.slice(0, 3)).slice(0, 400)}`).toBeTruthy();
  const field = Object.keys(live.data).find((k) => k !== "id" && typeof live.data[k] === "string" && live.data[k].length > 3);
  expect(field, "a text field to edit").toBeTruthy();
  const stamp = ` (e2e ${Date.now()})`;
  const edit = await editor.request.put(`/api/admin/kb/careers/${encodeURIComponent(live.id)}`, {
    headers: { Origin: ORIGIN, "X-CSRF-Token": me.csrf_token },
    data: { source_name: live.source_name ?? "Dev sample", source_url: live.source_url ?? "https://example.org/dev", data: { ...live.data, [field!]: live.data[field!] + stamp }, base_version: live.version },
  });
  expect(edit.status(), await edit.text()).toBe(201);
  const draft = await edit.json();
  await editorCtx.close();

  // Fact checker: find it in the approve queue and approve.
  const checkerCtx = await browser.newContext();
  const checker = await checkerCtx.newPage();
  await login(checker, "e2e_checker");
  try {
    await checker.getByRole("button", { name: "Approve queue" }).click();
    await checker.getByRole("button", { name: `${draft.id} · v${draft.version}` }).click({ timeout: 15_000 });
    await expect(checker.getByLabel("Checked on")).toBeVisible(); // the review panel has rendered
    const source = checker.getByRole("link", { name: "Open the source" });
    if (await source.count()) {
      await source.evaluate((a) => a.addEventListener("click", (e) => e.preventDefault())); // stay on the page
      await source.click({ timeout: 10_000 });
    } else {
      await checker.getByRole("checkbox", { name: /no web source/ }).check({ timeout: 10_000 });
    }
    for (const box of await checker.getByRole("group").getByRole("checkbox").all()) await box.check({ timeout: 10_000 });
    await checker.getByRole("button", { name: "Approve", exact: true }).click({ timeout: 10_000 });
    await expect(checker.getByText(/Approved\. The row is live/)).toBeVisible();
  } catch (e) {
    throw new Error(`approve in the browser failed. PAGE: ${(await checker.locator("main").innerText()).replace(/\n+/g, " | ").replace(/^.*Draft \|/, "Draft |").replace(/CHANGED[^|]*\|/g, "").slice(0, 1500)}\nSTEP ERROR: ${String(e).slice(0, 600)}`);
  }

  // The server agrees: the new version is the live one.
  const after = await (await checker.request.get(`/api/admin/kb/careers/${encodeURIComponent(draft.id)}`)).json();
  expect(after.versions.find((v: { version: number; status: string }) => v.version === draft.version)?.status).toBe("approved");
  await checkerCtx.close();
});
