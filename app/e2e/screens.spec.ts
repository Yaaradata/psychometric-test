import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { ALLOWED_SMALL, BANNED, EMOJI, WIDTHS, audit, focusProblems } from "./audit";
import { SCREENS, stubApi } from "./screens";
import { applyBreakage } from "./break";

// Every screen x 7 widths: layout, text size, tap size, banned words. Contrast and focus at 1280 (as in the prototype).
for (const s of SCREENS) {
  test.describe(s.name, () => {
    for (const w of WIDTHS) {
      test(`${w}px`, async ({ page }) => {
        test.fixme(!!s.fixme, s.fixme);
        await applyBreakage(page);
        await page.setViewportSize({ width: w, height: w < 640 ? 800 : 900 });
        await stubApi(page, s);
        await page.goto(s.path);
        await page.locator("main").first().waitFor();
        await s.act?.(page);
        const marker = s.marker ?? (typeof s.session?.step.text === "string" ? s.session.step.text : undefined);
        if (marker) await expect(page.getByText(marker).first(), `${s.name} @ ${w}px did not render "${marker}"`).toBeVisible();
        await page.waitForTimeout(150);
        const r = await audit(page, { contrast: w === 1280 });
        const at = `${s.name} @ ${w}px`;
        expect(r.hscroll, `${at}: sideways scrolling`).toBe(false);
        expect(r.small, `${at}: text under 16px (allowed only: ${ALLOWED_SMALL})`).toEqual([]);
        expect(r.controls, `${at}: controls under 48px`).toEqual([]);
        expect(BANNED.test(r.text), `${at}: banned word ${r.text.match(BANNED)?.[0]}`).toBe(false);
        expect(EMOJI.test(r.text), `${at}: emoji`).toBe(false);
        expect(r.text.includes("!"), `${at}: exclamation mark near "${r.text.match(/.{0,20}!.{0,10}/)?.[0]}"`).toBe(false);
        if (w === 1280) {
          expect(r.contrast, `${at}: contrast below WCAG AA`).toEqual([]);
          expect(await focusProblems(page), `${at}: focus ring`).toEqual([]);
        }
        if (w === 390 || w === 1280) {
          const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
          expect(axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(" | ")}`), `${at}: axe violations`).toEqual([]);
        }
      });
    }
  });
}
