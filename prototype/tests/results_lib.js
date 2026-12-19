// Collects every persona result in one flat structure, so a change can be listed as (persona, field, before, after).
const L=require('./load.js');
const {Engine,PERSONAS,personaRun,FIXED,fixedReport,KB}=L;
const steps=a=>a.map(s=>(s.title?s.title+': ':'')+s.text).join(' | ');
function collect(){
  const out={};
  for(const k of Object.keys(PERSONAS)){const r=personaRun(k),R=r.report,T=r.trace;
    out[k]={kind:'rules (stage '+R.stage+')',
      main:R.main.id+' '+R.main.title,alt1:R.alts[0].id+' '+R.alts[0].title,alt2:R.alts[1].id+' '+R.alts[1].title,
      idea_check:R.idea?R.idea.fit:'none',top_areas:R.top.map(x=>x.a+':'+x.score).join(', '),worth_exploring:R.worth.join(', ')||'none',interests_wide:String(R.wide),
      rank_top8:T.rank.map(x=>x.id+'='+x.rs).join(', '),
      main_steps:steps(R.main.steps),alt1_steps:steps(R.alts[0].steps),alt2_steps:steps(R.alts[1].steps),
      next_3_months:R.next.join(' | '),worry_lines:R.worries.join(' | '),talk_it_over:R.talk.join(' | '),words:String(Engine.words(R)),fingerprint:R.hash}}
  for(const k of Object.keys(FIXED)){const R=fixedReport(k);
    out[k+' (Release 2 sample)']={kind:'fixed sample',main:R.main.id+' '+R.main.title,alt1:R.alts[0].id+' '+R.alts[0].title,alt2:R.alts[1].id+' '+R.alts[1].title,
      top_areas:R.top.map(x=>x.a+':'+x.score).join(', '),worth_exploring:R.worth.join(', ')||'none',next_3_months:R.next.join(' | '),fingerprint:Engine.hash(JSON.stringify(R))}}
  return out}
module.exports={collect,kbSource:KB.meta.source};
