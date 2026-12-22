// Golden files for the API pathway builder (YAA-64). Usage, from the repo root:
//   node prototype/tests/export_golden.js [content dir, default content/wave1] [out dir, default api/tests/golden]
// The prototype's embedded KB_DATA can lag behind the sheets, so this script first regenerates it from
// the content folder into a TEMPORARY copy of index.html (prototype/tools/build_data.py), then runs the
// prototype engine on each persona. index.html itself is never changed.
// Each golden file holds the inputs in the spec 5.2 profile form (codes, not labels) and the engine's
// outputs as KB IDs: main and alternatives, idea fit + concerns, the top-8 rank with rank scores, the
// tie notes, step / course / exam / skill IDs, next-action IDs, worry codes and talk-it-over IDs.
const fs = require('fs'), os = require('os'), path = require('path'), vm = require('vm'), cp = require('child_process');
const ROOT = path.resolve(__dirname, '..', '..');
const SRC = path.resolve(process.argv[2] || path.join(ROOT, 'content', 'wave1'));
const OUT = path.resolve(process.argv[3] || path.join(ROOT, 'api', 'tests', 'golden'));
const FINGERPRINTS = {divya: 'cd49c1bb', arjun: '89094a55', meena: '34efa507', karthik: 'd901850d', sneha: '6b8bbf2b'}; // as given on YAA-64

// --- 1. regenerate the KB block in a temp copy and load the pure blocks from it ---
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'golden-'));
fs.mkdirSync(path.join(tmp, 'tools'));
fs.copyFileSync(path.join(ROOT, 'prototype', 'index.html'), path.join(tmp, 'index.html'));
fs.copyFileSync(path.join(ROOT, 'prototype', 'tools', 'build_data.py'), path.join(tmp, 'tools', 'build_data.py'));
// the last commit that changed the content folder (stable across unrelated commits)
const commit = cp.execFileSync('git', ['-C', ROOT, 'log', '-1', '--format=%h', '--', SRC]).toString().trim() || 'unknown';
cp.execFileSync('python3', ['-I', path.join(tmp, 'tools', 'build_data.py'), SRC, commit], {stdio: ['ignore', 'ignore', 'inherit']});
const html = fs.readFileSync(path.join(tmp, 'index.html'), 'utf8');
fs.rmSync(tmp, {recursive: true, force: true});
const a = html.indexOf('/*CONFIG:BEGIN*/'), b = html.indexOf('/*SAMPLES:END*/');
const P = vm.runInNewContext(html.slice(a, b) + '\n;({Engine,FIXED,PERSONAS,personaInput,KB,AO,HIGH_COMP})', {console});
const {Engine, FIXED, PERSONAS, personaInput, KB, AO} = P;

// --- 2. the step / action IDs (the prototype KB keeps rows, not IDs) ---
function csv(file) { // RFC 4180: quotes, doubled quotes, commas and newlines inside quotes
  const t = fs.readFileSync(path.join(SRC, file), 'utf8').replace(/^﻿/, ''), rows = [];
  let row = [], f = '', q = false;
  for (let i = 0; i < t.length; i++) {
    const c = t[i];
    if (q) { if (c === '"') { if (t[i + 1] === '"') { f += '"'; i++ } else q = false } else f += c; continue }
    if (c === '"') q = true; else if (c === ',') { row.push(f); f = '' }
    else if (c === '\n' || c === '\r') { if (c === '\r' && t[i + 1] === '\n') i++; row.push(f); rows.push(row); row = []; f = '' }
    else f += c;
  }
  if (f || row.length) { row.push(f); rows.push(row) }
  const [h, ...body] = rows.filter(r => r.length > 1 || r[0]);
  return body.map(r => Object.fromEntries(h.map((k, i) => [k, r[i] || ''])));
}
const STEP_ID = {}; csv('pathway_steps.csv').forEach(r => { STEP_ID[r.career_id + '#' + r.step_no] = r.step_id });
const ACT = {}; csv('action_templates.csv').forEach(r => { (ACT[r.career_id + '#' + r.stage] ||= []).push([+r.seq, r.action_id]) });
const NEXT_TY = {1: 'next_3_months_stage1', 2: 'next_3_months_stage2'};
const nextRows = {}; csv('pathway_steps.csv').forEach(r => { if (r.step_type.startsWith('next_3_months')) (nextRows[r.career_id + '#' + r.step_type] ||= []).push([+r.step_no, r.step_id]) });

// mirrors of the engine's step choices, returning IDs
const stepsFor = (cid, stage) => (KB.steps[cid] || []).filter(s => !(stage === 2 && s.ty === '12th'));
function shortSteps(cid, stage) { // same picks as the engine's shortSteps
  const all = stepsFor(cid, stage), pick = new Set(), f = ty => all.find(s => ty.includes(s.ty));
  [f(['entrance', 'admission']), f(['course']), f(['selection_exam']) || f(['during_study']), f(['first_job'])].forEach(x => x && pick.add(x));
  return all.filter(s => pick.has(s)).slice(0, 4);
}
const sid = (cid, s) => { const id = STEP_ID[cid + '#' + s.n]; if (!id) throw new Error('no step id for ' + cid + ' ' + s.n); return id };
function nextActionIds(cid, stage) { // same order as the engine's nextActions: templates, else next-3-months steps
  const t = (ACT[cid + '#' + (stage === 1 ? 'studying_12th' : 'finished_12th')] || []).sort((x, y) => x[0] - y[0]);
  if (t.length) return t.slice(0, 3).map(x => x[1]);
  return (nextRows[cid + '#' + NEXT_TY[stage]] || []).sort((x, y) => x[0] - y[0]).slice(0, 3).map(x => x[1]);
}
const uniq = xs => xs.filter((x, i) => xs.indexOf(x) === i);
const linked = steps => ({
  courses: uniq(steps.flatMap(s => s.ids.filter(i => i.startsWith('CO_')))),
  skills: uniq(steps.flatMap(s => s.ids.filter(i => i.startsWith('SK_')))),
  exams: uniq(steps.flatMap(s => s.ex)),
});

// --- 3. prototype input -> spec 5.2 profile codes ---
const code = s => String(s).toLowerCase().replace(/[’']/g, '').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
const STAGE = {1: 'studying_12th', 2: 'finished_12th', 3: 'college_1_3', 4: 'final_year'};
const MARKS = {'Below 60': 'below_60', '60–75': '60_75', '75–90': '75_90', '90+': '90_plus', 'Above 90': '90_plus'};
const SOURCE = {'Family suggested': 'family', 'Film or social media': 'media', 'Good salary': 'salary', 'Friends': 'friends', 'Teacher': 'teacher', 'My own interest': 'own_interest'};
const WORRY = Object.fromEntries(Object.entries(KB.worry).map(([k, w]) => [w.label.replace(/[’`]/g, "'"), k]));
const YEARS = {'3': '3', '4 to 5': '4_5', '6 or more': '6_plus'};
const EARN = {'Yes, quickly': 'quickly', 'In a few years is fine': 'few_years_ok', 'No hurry': 'no_hurry'};
const STRENGTH = {Strong: 'strong', Average: 'average', 'Not yet': 'not_yet'};
const RC = {Yes: 'yes', No: 'no', 'Not sure': 'not_sure'};
const need = (m, k, what) => { if (k == null) return null; if (!(k in m)) throw new Error('no code for ' + what + ' ' + JSON.stringify(k)); return m[k] };

function profileOf(p) {
  const {sc, never, strengths} = Engine.scoresOf(p.quiz), order = Engine.areaOrder(sc, p.tb), top = Engine.topAreas(sc, order);
  const ints = Object.fromEntries(AO.map(x => { if (!Number.isInteger(sc[x])) throw new Error('score not whole'); return [x, sc[x]] }));
  return {
    stage: STAGE[p.stage],
    education: {group: p.group ? p.group.toLowerCase() : null, degree: null, year: null, marks_band: need(MARKS, p.marks, 'marks'), score_band: null},
    subjects: {liked: p.liked.slice(), hard: p.hard.slice()},
    idea: p.idea && p.idea.text ? {text: p.idea.text, matched_career_ids: p.idea.ids.slice(), source: need(SOURCE, p.source, 'source'), confidence: p.conf} : null,
    worries: p.worries.map(w => need(WORRY, w.replace(/[’`]/g, "'"), 'worry')),
    constraints: {study_years: need(YEARS, p.years, 'years'), earn_soon: need(EARN, p.earn, 'earn')},
    interest_scores: ints, interest_ranking: order, interests_wide: p.tb.length === 3,
    worth_exploring: Engine.worthOf(never, top), top_areas: top,
    strengths: Object.fromEntries(Object.entries(strengths).map(([k, v]) => [k, STRENGTH[v]])),
    reality_check: p.rc ? {career_id: p.rc.career, answers: Object.fromEntries(p.rc.answers.map((x, i) => [KB.dd[p.rc.career][i].id, RC[x]]))} : null,
  };
}

// --- 4. run and write ---
const half = x => { const h = x * 2; if (!Number.isInteger(h)) throw new Error('rank score not a half point'); return h };
fs.mkdirSync(OUT, {recursive: true});
const written = [];
for (const key of Object.keys(PERSONAS)) {
  const p = personaInput(key), r = Engine.run(p), R = r.report, T = r.trace, stage = p.stage;
  const ms = stepsFor(R.main.id, stage);
  const talkIds = R.talk.map(t => { const q = KB.talk.find(x => x.t === t); if (!q) throw new Error('talk text not in KB'); return q.id });
  const g = {
    persona: key, kind: 'engine',
    source: {content_commit: commit, content: path.relative(ROOT, SRC), script: 'prototype/tests/export_golden.js'},
    prototype_fingerprint: R.hash, expected_fingerprint: FINGERPRINTS[key] || null,
    input: {
      prototype: {stage: P.PERSONAS[key].stage, answers: P.PERSONAS[key].ans, quiz: p.quiz, tie_breakers: p.tb, reality_check: p.rc},
      profile: profileOf(p),
    },
    output: {
      main_career_id: R.main.id, alt_career_ids: R.alts.map(x => x.id),
      main_rule: T.rule,
      idea_career_id: T.idea ? T.idea.cid : null,
      idea_fit: T.idea ? T.idea.fit.fit : null,
      concerns: T.idea ? T.idea.fit.concerns : [],
      high_competition: T.idea ? T.idea.fit.highComp : false,
      rank_top8: T.rank.map(x => ({career_id: x.id, rank_score: x.rs, rank_score_half_points: half(x.rs), conflicts: x.conflicts, strength_adj: x.adj})),
      tie_notes: {main: T.ties.map(x => x.step), alternatives: T.altTies.map(x => x.step)},
      tie_note_text: {main: T.ties.map(x => x.text), alternatives: T.altTies.map(x => x.text)},
      steps: ms.map(s => sid(R.main.id, s)),
      ...linked(ms),
      alt_steps: R.alts.map(x => shortSteps(x.id, stage).map(s => sid(x.id, s))),
      next_actions: nextActionIds(R.main.id, stage),
      worry_lines: p.worries.slice(0, 2).map(w => WORRY[w.replace(/[’`]/g, "'")]).filter(Boolean),
      talk_it_over: talkIds,
      worth_exploring: profileOf(p).worth_exploring, interests_wide: T.wide,
    },
  };
  const f = path.join(OUT, key + '.json');
  fs.writeFileSync(f, JSON.stringify(g, null, 2) + '\n');
  written.push(key + ' ' + R.hash + (FINGERPRINTS[key] && FINGERPRINTS[key] !== R.hash ? ' (task lists ' + FINGERPRINTS[key] + ')' : ''));
}
// Release 2 samples: fixed, hand-made reports in the prototype (no engine run). Recorded as they are.
for (const key of Object.keys(FIXED)) {
  const s = FIXED[key], o = Engine.areaOrder(s.sc), top = Engine.topAreas(s.sc, o);
  const g = {
    persona: key, kind: 'r2_fixed_sample',
    source: {content_commit: commit, content: path.relative(ROOT, SRC), script: 'prototype/tests/export_golden.js'},
    note: 'Release 2 sample: the prototype shows a fixed, hand-made report (FIXED in index.html), not an engine result.',
    input: {stage: STAGE[s.stage], interest_scores: s.sc, never_tried: s.never},
    output: {
      main_career_id: s.main.id, alt_career_ids: s.alts.map(x => x[0]),
      interest_ranking: o, top_areas: top, worth_exploring: Engine.worthOf(s.never, top),
      areas: [s.main.id, ...s.alts.map(x => x[0])].map(id => KB.careers[id].m),
    },
  };
  fs.writeFileSync(path.join(OUT, key + '.json'), JSON.stringify(g, null, 2) + '\n');
  written.push(key + ' (fixed sample)');
}
// Years until earning as the prototype reads them, so the API's reading can be checked career by career.
fs.writeFileSync(path.join(OUT, '_kb_years.json'), JSON.stringify(Object.fromEntries(Object.entries(KB.careers).map(([id, c]) => [id, c.y])), null, 2) + '\n');
console.log('golden files in ' + path.relative(ROOT, OUT) + ': ' + written.join('; '));
