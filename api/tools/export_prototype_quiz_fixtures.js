#!/usr/bin/env node
// Exports the prototype's quiz results for the persona fixtures used by api/tests/test_quiz_engine.py.
// Run from the repo root: node api/tools/export_prototype_quiz_fixtures.js > api/tests/fixtures/prototype_quiz_personas.json
const P = require('../../prototype/tests/load.js');
const out = {};
for (const key of Object.keys(P.PERSONAS)) {
  const p = P.personaInput(key);
  const s = P.Engine.scoresOf(p.quiz);
  const order = P.Engine.areaOrder(s.sc, p.tb);
  const top = P.Engine.topAreas(s.sc, order);
  const r0 = P.Engine.run(Object.assign({}, p, { rc: null }));
  const set = P.Engine.rcSet(p);
  out[key] = {
    answers: Object.fromEntries(P.QITEMS.map((it, i) => [it.id, p.quiz[i]])),
    tie_results: p.tb,
    scores: s.sc, never: s.never, strengths: s.strengths,
    plan: P.Engine.tbPlan(s.sc),
    order, top, worth: P.Engine.worthOf(s.never, top),
    idea_career: (r0.trace.idea && r0.trace.idea.cid) || null,
    top_career: r0.main,
    rc_career: set ? set.career : null,
  };
}
process.stdout.write(JSON.stringify(out, null, 1) + '\n');
