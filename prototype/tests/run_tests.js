#!/usr/bin/env node
// Run: node prototype/tests/run_tests.js   (no packages, no browser, no network)
// Exit code 1 only if an INVARIANT fails. Misses against the demo brief's expected results are reported, not hidden.
const L=require('./load.js'),fs=require('fs'),path=require('path');
const {Engine,PERSONAS,personaInput,personaRun,KB,EXL,QITEMS}=L;
const rd=f=>fs.readFileSync(path.join(__dirname,f),'utf8').trim().split('\n');
let inv=0,tgt=0;const line=(ok,msg,kind='inv')=>{console.log((ok?'PASS ':kind==='inv'?'FAIL ':'MISS ')+msg);if(!ok){if(kind==='inv')inv++;else tgt++}};
const text=r=>JSON.stringify(r);

console.log('== 1. Personas: run twice, same report');
const R={};
for(const k of Object.keys(PERSONAS)){const a=personaRun(k),b=personaRun(k);R[k]=a.report;line(a.report.hash===b.report.hash&&text(a.report)===text(b.report),k+' twice -> identical (fingerprint '+a.report.hash+')')}

console.log('\n== 2. Changing one answer changes the report');
const CH={divya:{ans:{C2:'Commerce'}},arjun:{ans:{C2:'Arts'}},meena:{ans:{C3:'I want to be a lawyer'}},karthik:{ans:{C2:'Commerce'}},sneha:{ans:{C5:'2'}}};
for(const k of Object.keys(PERSONAS)){const x=personaRun(k,CH[k]).report;const same=x.hash===R[k].hash;
  const diff=[x.main.title!==R[k].main.title&&'main','JSON.stringify(x.alts.map(a=>a.id))'&&text(x.alts.map(a=>a.id))!==text(R[k].alts.map(a=>a.id))&&'alts',x.next.join()!==R[k].next.join()&&'next steps',text(x.idea)!==text(R[k].idea)&&'idea part'].filter(Boolean);
  line(!same,k+': '+Object.keys(CH[k].ans)[0]+' -> '+Object.values(CH[k].ans)[0]+' changes the report ('+(diff.join(', ')||'text only')+'; main '+R[k].main.title+' -> '+x.main.title+')')}
const q2=personaRun('divya',{levels:{HLT:'N',COD:'L'}}).report;line(q2.hash!==R.divya.hash,'divya: different quiz answers change the report (main '+q2.main.title+')');

console.log('\n== 3. Rules every report must obey');
for(const k of Object.keys(R)){const r=R[k],t=text(r),P=PERSONAS[k];
  line(!!r.idea===!!(P.ans.C3&&P.ans.C3!=='Not sure yet'),k+': idea check shown only when there was an idea');
  line(r.alts.length===2&&r.alts.some(a=>a.area!==r.main.area),k+': 2 other careers, at least one from a different area');
  line(Engine.words(r)<=450,k+': '+Engine.words(r)+' words (limit 450)');
  line(!/%|₹|\brs\.?\s?\d|\d+\s?(lakh|crore)|\bsalar(y|ies)\b/i.test(t),k+': no % sign, rupee amount or salary');
  line(!/\b(IIT|NIT|AIIMS|JIPMER|Loyola|PSG|SRM|VIT|Anna University)\b/.test(t)&&!/\b(19|20)\d\d\b/.test(t)&&!/\b\d{1,2}(st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/i.test(t),k+': no college name or date');
  const all=[...r.main.steps.map(s=>s.text),...r.alts.flatMap(a=>a.steps.map(s=>s.text)),...r.next,...(r.qs||[]).map(q=>q[1]),...(r.idea?r.idea.lines:[])];
  line(all.filter(s=>new RegExp('\\b('+['NEET','JEE','CUET','TNEA','NATA','CLAT','NDA','CA Foundation','CSEET','IBPS','TNPSC','UPSC','TNUSRB','TNTET','TNAU','CAT','TANCET','UGC NET'].join('|')+')\\b').test(s)).filter(s=>!s.includes('official website for this year')).length===0||all.filter(s=>/NEET|JEE|CUET|NATA|CLAT|NDA|CA Foundation|CSEET|IBPS|TNPSC|UPSC|TNUSRB|TNTET|TNAU|CAT|TANCET/.test(s)&&!s.includes('official website for this year')).every(s=>r.idea&&r.idea.lines.includes(s)),k+': every exam step carries the dates line');
  line(!/\bfather\b/i.test(t)||/father/i.test(JSON.stringify(P.ans)),k+': nothing stated that the student did not say (no "father" unless given)');
  line(!/[஀-௿]/.test(t),k+': English only');
  line(!(KB.careers[r.main.id].ap==='approved'),k+': main career status is still draft ('+KB.careers[r.main.id].st+', approval '+KB.careers[r.main.id].ap+'): shown honestly, not marked approved');
}
line(Object.values(KB.careers).every(c=>c.st==='draft'&&c.ap==='pending'&&c.op==='no'),'KB: all '+Object.keys(KB.careers).length+' careers still draft / approval pending / source not opened');
line(QITEMS.length===30&&QITEMS.filter(i=>i.t==='act').length===20,'Quiz: 20 activities + 10 strengths');
const sc=Engine.scoresOf(L.quizVec({HLT:'L',PPL:'H'},{})).sc;line(Object.values(sc).every(v=>[0,25,50,75,100].includes(v)),'Quiz: scores can only be 0, 25, 50, 75 or 100');

console.log('\n== 4. Distress word list');
const ord=rd('ordinary_sentences.txt'),ho=rd('heldout_ordinary.txt');
const fa=ord.filter(s=>Engine.distressLevel(s)>0),fh=ho.filter(s=>Engine.distressLevel(s)>0);
line(ord.length===200&&fa.length===0,'ordinary sentences: '+ord.length+' tested, '+fa.length+' false alarms'+(fa.length?': '+fa.join(' | '):''));
line(fh.length===0,'second ordinary set: '+ho.length+' tested, '+fh.length+' false alarms'+(fh.length?': '+fh.join(' | '):''));
for(const f of ['distress_sentences.txt','heldout_distress.txt']){const rr=rd(f).map(l=>l.split('|')),bad=rr.filter(([lv,s])=>Engine.distressLevel(s)!==+lv);line(bad.length===0,f+': '+(rr.length-bad.length)+' of '+rr.length+' real distress sentences caught at the right level'+(bad.length?' (missed: '+bad.map(b=>b[1]).join(' | ')+')':''))}
const amb=rd('ambiguous_sentences.txt').slice(1);console.log('INFO ambiguous on purpose: '+amb.map(s=>'"'+s+'" -> level '+Engine.distressLevel(s)).join(' ; '));

console.log('\n== 5. Results against the demo brief (targets, not invariants)');
const T={divya:r=>[r.main.id==='CA_DOCTOR','main is Doctor'],divya2:r=>[r.idea&&r.idea.fit==='Partial fit','idea check is Partial fit'],divya3:r=>[['CA_PHYSIO','CA_COUNSELLOR'].every(x=>r.alts.some(a=>a.id===x)),'other options are physiotherapist and psychologist/counsellor (got '+r.alts.map(a=>a.title).join(' + ')+')'],
 arjun:r=>[!r.idea,'no idea check'],arjun2:r=>[r.main.area==='NUM'&&r.main.id!=='CA_CA','accounts route first, with CA as an option (got main '+r.main.title+', alts '+r.alts.map(a=>a.title).join(' + ')+')'],arjun3:r=>[r.alts.some(a=>a.id==='CA_CA'),'CA is among the options'],
 meena:r=>[['CA_VIDEO_EDITOR','CA_DIGITAL_MARKETER','CA_JOURNALIST'].includes(r.main.id),'YouTuber mapped to a real career (main '+r.main.title+')'],
 karthik:r=>[['CA_ELEC_ENG','CA_MECH_ENG'].includes(r.main.id),'a diploma or ITI route such as electrician (got main '+r.main.title+'; the 50 careers have no electrician and no Vocational-eligible engineering role)'],
 sneha:r=>[r.main.id==='CA_SOFTWARE_DEV'&&r.idea&&r.idea.fit==='Low fit','Software engineer stays main despite a low fit'],sneha2:r=>[r.alts.some(a=>a.id==='CA_UX_DESIGNER'),'UI/UX designer is an option']};
for(const[key,fn]of Object.entries(T)){const k=key.replace(/\d$/,'');const[ok,msg]=fn(R[k]);line(!!ok,k+': '+msg,'target')}

console.log('\n'+(inv?inv+' INVARIANT FAILURE(S)':'All invariants pass')+'; '+tgt+' target miss(es) against the brief.');
process.exit(inv?1:0);
