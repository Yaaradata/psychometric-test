// Fails if student-visible text is written as a literal in a component (FR-22).
// Flags JSX text nodes and literal values of visible attributes (alt, title, aria-label, placeholder, label).
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const ROOT = new URL("../src", import.meta.url).pathname;
const SKIP = /\.test\.tsx?$|api-types\.ts$|[\\/]test[\\/]/;
const ATTRS = "alt|title|aria-label|placeholder|label";
const attrRe = new RegExp(`\\b(?:${ATTRS})=(?:"[^"{}]*[A-Za-z][^"{}]*"|\\{\\s*["'\`][^}]*[A-Za-z][^}]*\\})`);
const lineTextRe = /^\s*[A-Za-z][^<>{}=;()]*[A-Za-z.!?]\s*$/;

function walk(d) {
  return readdirSync(d).flatMap((n) => {
    const p = join(d, n);
    return statSync(p).isDirectory() ? walk(p) : [p];
  });
}

const bad = [];
for (const f of walk(ROOT).filter((p) => /\.tsx$/.test(p) && !SKIP.test(p))) {
  const lines = readFileSync(f, "utf8").split("\n");
  let inJsx = false;
  lines.forEach((line, i) => {
    const trimmed = line.trim();
    if (/^(import|export type|\/\/|\*|\/\*)/.test(trimmed)) return;
    if (attrRe.test(line)) bad.push(`${f}:${i + 1}: literal attribute text`);
    else if (/<[A-Za-z][^>]*>[^<>{}]*[A-Za-z][^<>{}]*</.test(line)) bad.push(`${f}:${i + 1}: literal JSX text`);
    else if (inJsx && lineTextRe.test(line)) bad.push(`${f}:${i + 1}: literal JSX text`);
    inJsx = /return\s*\(\s*$/.test(trimmed) || (inJsx && !/^\)/.test(trimmed));
  });
}
if (bad.length) {
  console.error("String literals found outside app/strings:\n" + bad.join("\n"));
  process.exit(1);
}
console.log("check-strings: ok");
