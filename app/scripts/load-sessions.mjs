// AC-69: 200 simulated sessions; the non-AI calls keep p95 under 300 ms.
//   node scripts/load-sessions.mjs [baseUrl] [sessions=200] [concurrency=20]
// Each session: create, read, fetch the quiz, then GET /me three times. AI-backed calls (answers, report) are not timed here.
const base = process.argv[2] ?? process.env.E2E_BASE_URL ?? "http://localhost:3000";
const sessions = Number(process.argv[3] ?? 200);
const conc = Number(process.argv[4] ?? 20);
const origin = new URL(base).origin;
const lat = [];
let failed = 0;

async function timed(name, url, init, jar) {
  const t = performance.now();
  const res = await fetch(base + url, { ...init, headers: { origin, "content-type": "application/json", ...(jar.cookie ? { cookie: jar.cookie } : {}) } });
  const ms = performance.now() - t;
  const set = res.headers.getSetCookie?.() ?? [];
  if (set.length) jar.cookie = set.map((c) => c.split(";")[0]).join("; ");
  await res.arrayBuffer();
  lat.push({ name, ms, ok: res.ok });
  if (!res.ok) failed++;
  return res;
}

async function one() {
  const jar = {};
  await timed("create", "/api/sessions", { method: "POST", body: "{}" }, jar);
  await timed("me", "/api/sessions/me", { method: "GET" }, jar);
  await timed("quiz", "/api/quiz", { method: "GET" }, jar);
  for (let i = 0; i < 3; i++) await timed("me", "/api/sessions/me", { method: "GET" }, jar);
}

const queue = Array.from({ length: sessions }, (_, i) => i);
await Promise.all(Array.from({ length: conc }, async () => { while (queue.length) { queue.pop(); await one(); } }));

const p = (xs, q) => xs.slice().sort((a, b) => a - b)[Math.min(xs.length - 1, Math.ceil(q * xs.length) - 1)];
const all = lat.map((x) => x.ms);
console.log(`sessions=${sessions} concurrency=${conc} calls=${lat.length} failed=${failed}`);
for (const n of ["create", "me", "quiz"]) { const xs = lat.filter((x) => x.name === n).map((x) => x.ms); console.log(`${n.padEnd(7)} n=${xs.length} p50=${p(xs, 0.5).toFixed(1)}ms p95=${p(xs, 0.95).toFixed(1)}ms max=${Math.max(...xs).toFixed(1)}ms`);}
const p95 = p(all, 0.95);
console.log(`all     p95=${p95.toFixed(1)}ms (limit 300ms)`);
process.exit(p95 < 300 && failed === 0 ? 0 : 1);
