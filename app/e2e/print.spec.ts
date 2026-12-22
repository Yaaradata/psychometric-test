import { expect, test } from "@playwright/test";
import { SCREENS, stubApi } from "./screens";

// A4 print of the report: screen-only parts are hidden, nothing is wider than the text area, 1 to 4 pages.
test("report prints on A4", async ({ page }) => {
  const s = SCREENS.find((x) => x.name === "report: divya")!;
  await stubApi(page, s);
  await page.setViewportSize({ width: 674, height: 1123 }); // A4 is 794 px wide; 16 mm margins leave 674 px
  await page.goto("/report");
  await page.getByRole("heading", { level: 1 }).first().waitFor();
  await page.emulateMedia({ media: "print" });
  const pr = await page.evaluate(() => {
    const vis = (e: Element) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).display !== "none"; };
    const screenOnly = [".site", ".foot", ".noprint", "button:not(.stbtn)"]  /* timeline steps stay (shown open) */.filter((q) => [...document.querySelectorAll(q)].some(vis));
    const wide = [...document.querySelectorAll("body *")].filter((e) => vis(e) && e.getBoundingClientRect().right > 675 && !e.closest("svg")).length;
    return { screenOnly, wide, sw: document.documentElement.scrollWidth };
  });
  expect(pr.screenOnly, "still visible in print").toEqual([]);
  expect(pr.wide, `content wider than the A4 text area (scrollWidth ${pr.sw})`).toBe(0);
  const pdf = await page.pdf({ format: "A4", printBackground: true, preferCSSPageSize: true });
  const pages = (pdf.toString("latin1").match(/\/Type\s*\/Page[^s]/g) ?? []).length;
  expect(pages, `A4 pages: ${pages}`).toBeGreaterThanOrEqual(1);
  expect(pages).toBeLessThanOrEqual(4);
});
