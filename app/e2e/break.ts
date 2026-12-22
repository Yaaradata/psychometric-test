import type { Page } from "@playwright/test";

/**
 * Proof that the checks bite (YAA-86 acceptance). E2E_BREAK=button40 forces every button to 40 px, and
 * E2E_BREAK=font14 forces body text to 14 px. CI runs the suite with each and expects it to FAIL.
 */
export async function applyBreakage(page: Page) {
  const mode = process.env.E2E_BREAK;
  if (!mode) return;
  const css = mode === "button40" ? "button,a.btn{height:40px!important;min-height:0!important}" : mode === "font14" ? "main h1,main h2,main p,main .cap{font-size:14px!important}" : "";
  await page.addInitScript((c) => {
    document.addEventListener("DOMContentLoaded", () => { const s = document.createElement("style"); s.textContent = c; document.head.appendChild(s); });
  }, css);
}
