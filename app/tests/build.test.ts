// @vitest-environment node
import { execFileSync } from "node:child_process";
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";
import { beforeAll, describe, expect, it } from "vitest";

const APP = join(__dirname, "..");
const NEXT = join(APP, ".next");

function walk(d: string): string[] {
  return readdirSync(d).flatMap((n) => {
    const p = join(d, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

beforeAll(() => {
  execFileSync("npx", ["next", "build"], { cwd: APP, stdio: "pipe", env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" } });
});

describe("production build", () => {
  it("has no Google font URL and no third-party script or stylesheet", () => {
    const files = walk(NEXT).filter((f) => /\.(js|css|html|rsc|json)$/.test(f) && !/[\\/](cache|trace|diagnostics)[\\/]/.test(f));
    const offenders: string[] = [];
    for (const f of files) {
      const text = readFileSync(f, "utf8");
      if (/https:\/\/fonts\./.test(text)) offenders.push(`${f}: https://fonts.`);
      for (const m of text.matchAll(/<(?:script|link)\b[^>]*\b(?:src|href)=["'](https?:)?\/\/(?!localhost)[^"']+/g)) offenders.push(`${f}: ${m[0]}`);
    }
    expect(offenders).toEqual([]);
  });

  it("source tree has no https://fonts. URL", () => {
    const src = [...walk(join(APP, "src")), ...walk(join(APP, "strings"))];
    for (const f of src) expect(readFileSync(f, "utf8")).not.toMatch(/https:\/\/fonts\./);
  });

  it("serves the three font families from /fonts", () => {
    for (const n of ["hanken-grotesk", "instrument-serif", "instrument-serif-italic", "jetbrains-mono"]) {
      expect(existsSync(join(APP, "public/fonts", `${n}.woff2`))).toBe(true);
    }
  });

  it("first-load JS + CSS of the shell is under 300 KB (gzip)", () => {
    const bm = JSON.parse(readFileSync(join(NEXT, "build-manifest.json"), "utf8"));
    const files = new Set<string>([...bm.rootMainFiles, ...bm.polyfillFiles]);
    const html = readFileSync(join(NEXT, "server/app/index.html"), "utf8");
    for (const m of html.matchAll(/\/_next\/(static\/[^"'\\ ]+\.(?:js|css))/g)) files.add(m[1]);
    let total = 0;
    for (const f of files) {
      const p = join(NEXT, f);
      if (existsSync(p)) total += gzipSync(readFileSync(p)).length;
    }
    expect(files.size).toBeGreaterThan(0);
    expect(total).toBeLessThan(300 * 1024);
  });
  it("student pages do not load admin code (YAA-87)", () => {
    const html = readFileSync(join(NEXT, "server/app/index.html"), "utf8");
    const chunks = [...html.matchAll(/\/_next\/(static\/[^"'\\ ]+\.js)/g)].map((m) => m[1]);
    expect(chunks.length).toBeGreaterThan(0);
    for (const c of chunks) {
      const text = readFileSync(join(NEXT, c), "utf8");
      expect(text, c).not.toContain("/api/admin/");
      expect(text, c).not.toContain("Team login");
    }
    // and the admin route does carry it, so this check cannot pass by accident
    const all = walk(join(NEXT, "static/chunks")).filter((f) => f.endsWith(".js")).map((f) => readFileSync(f, "utf8"));
    expect(all.some((t) => t.includes("Team login"))).toBe(true);
  });
  it("the production build carries no mock admin API or test password (YAA-87)", () => {
    const all = walk(NEXT).filter((f) => /\.(js|html|rsc)$/.test(f) && !/[\\/](cache|trace|diagnostics)[\\/]/.test(f));
    for (const f of all) {
      const text = readFileSync(f, "utf8");
      expect(text, f).not.toContain("correct-horse-battery");
      expect(text, f).not.toContain("admin-mock");
    }
  });
});
