#!/usr/bin/env node
// Dump the prototype's distress pattern sources as JSON (YAA-66).
// Run from the repo root:
//   node api/tools/extract_distress_patterns.js prototype/index.html > /tmp/rx.json
//   python3 api/tools/port_distress_patterns.py /tmp/rx.json api/app/safety/distress_patterns.py
// Reads the block from `const normD=` to `const distressLevel=` and prints each RegExp's `.source`.
const fs = require('fs');
const lines = fs.readFileSync(process.argv[2], 'utf8').split('\n');
const a = lines.findIndex(l => l.startsWith('const normD='));
const b = lines.findIndex(l => l.startsWith('const distressLevel='));
if (a < 0 || b < a) throw new Error('distress block not found');
const code = lines.slice(a, b + 1).join('\n') +
  ';module.exports={IAM,CANT,DONT,WANT,PREP,SELFHARM,ABUSE,STRESS,FAILRX,CUE,PARENTS,SUI,SUIRISK,SUIACAD,TERM_CONTEXT,WANT_DIE_X,PACK_RX,JOKE}';
const m = { exports: {} };
new Function('module', 'KB', code)(m, { distress: [] });
const src = r => (r instanceof RegExp ? { src: r.source, flags: r.flags } : r);
const out = {};
for (const [k, v] of Object.entries(m.exports)) {
  if (Array.isArray(v)) out[k] = v.map(src);
  else if (v instanceof RegExp || typeof v !== 'object') out[k] = src(v);
  else out[k] = Object.fromEntries(Object.entries(v).map(([x, y]) => [x, src(y)]));
}
console.log(JSON.stringify(out, null, 1));
