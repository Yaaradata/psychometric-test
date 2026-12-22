import type { Page } from "@playwright/test";

export const WIDTHS = [320, 360, 390, 768, 1024, 1280, 1440] as const;
/** Small text is allowed only on labels and captions (design system). */
export const ALLOWED_SMALL = ".label,.caption,.kicker,.tag,.dates,.pill,th,.toast";
export const BANNED = /\b(unlock|empower\w*|transform\w*|leverage\w*|journey\w*|seamless\w*|cutting-edge|game-changing)\b/i;
export const EMOJI = /\p{Extended_Pictographic}/u;

export type Audit = { hscroll: boolean; small: string[]; controls: string[]; contrast: string[]; text: string };

/** One pass over the visible DOM; ported from prototype/tests/browser_tests.js (`__chk`). */
export async function audit(page: Page, opts: { contrast: boolean }): Promise<Audit> {
  return page.evaluate(
    ({ allowed, doContrast }) => {
      const vis = (e: Element) => {
        const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
        return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "none";
      };
      const parse = (s: string) => {
        const m = s.match(/rgba?\(([^)]+)\)/);
        if (!m) return null;
        const p = m[1].split(/[,/ ]+/).filter(Boolean).map(parseFloat);
        return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
      };
      const bgOf = (e: Element | null) => {
        for (let n = e; n; n = n.parentElement) {
          const c = parse(getComputedStyle(n).backgroundColor);
          if (c && c[3] > 0.99) return c;
        }
        return [251, 249, 253, 1];
      };
      const lum = (c: number[]) => {
        const f = (v: number) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
        return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
      };
      const out = {
        hscroll: document.documentElement.scrollWidth > window.innerWidth || document.body.scrollWidth > window.innerWidth,
        small: [] as string[], controls: [] as string[], contrast: [] as string[], text: document.body.innerText,
      };
      const label = (e: Element) => `${(e as HTMLElement).className || e.tagName}`;
      for (const e of [...document.querySelectorAll("body *")].filter((x) => vis(x) && !x.closest("svg"))) {
        const own = [...e.childNodes].filter((n) => n.nodeType === 3 && (n.textContent ?? "").trim());
        if (own.length) {
          const cs = getComputedStyle(e), fs = parseFloat(cs.fontSize), snippet = (own[0].textContent ?? "").trim().slice(0, 30);
          if (fs < 15.99 && !e.closest(allowed)) out.small.push(`${label(e)} ${fs}px "${snippet}"`);
          if (doContrast && !(e as HTMLButtonElement).disabled) {
            const fg = parse(cs.color), bg = bgOf(e);
            if (fg) {
              const a = fg[3];
              const f = [0, 1, 2].map((i) => fg[i] * a + bg[i] * (1 - a));
              const L1 = lum(f), L2 = lum(bg), r = (Math.max(L1, L2) + 0.05) / (Math.min(L1, L2) + 0.05);
              const large = fs >= 24 || (fs >= 18.66 && parseInt(cs.fontWeight) >= 700);
              if (r < (large ? 3 : 4.5)) out.contrast.push(`${r.toFixed(2)} ${label(e)} "${snippet}"`);
            }
          }
        }
        if (e.matches("button,a.btn,[role=button],input[type=text],input[type=search],textarea")) {
          const h = e.getBoundingClientRect().height;
          if (h < 47.5) out.controls.push(`${label(e)} ${h.toFixed(1)}px "${((e.textContent || (e as HTMLInputElement).placeholder) ?? "").trim().slice(0, 20)}"`);
        }
      }
      return out;
    },
    { allowed: ALLOWED_SMALL, doContrast: opts.contrast },
  );
}

/** Tab through the page; every focused control must show a 2 px outline. */
export async function focusProblems(page: Page, tabs = 10): Promise<string[]> {
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  const bad: string[] = [];
  for (let i = 0; i < tabs; i++) {
    await page.keyboard.press("Tab");
    const f = await page.evaluate(() => {
      const e = document.activeElement;
      if (!e || e === document.body) return null;
      const cs = getComputedStyle(e);
      return { t: `${(e as HTMLElement).className || e.tagName} ${(e.textContent ?? "").trim().slice(0, 16)}`, w: parseFloat(cs.outlineWidth), s: cs.outlineStyle, c: cs.outlineColor };
    });
    if (f && !(f.w >= 2 && f.s !== "none" && f.c !== "rgba(0, 0, 0, 0)")) bad.push(`${f.t} ${f.w}px ${f.s} ${f.c}`);
  }
  return bad;
}
