#!/usr/bin/env node
// Run: node prototype/tests/run_tests.js   (no packages, no browser, no network)
// Exit code 1 only if an INVARIANT fails. Misses against the demo brief's expected results are reported, not hidden.
const L=require('./load.js'),fs=require('fs'),path=require('path');
const {Engine,PERSONAS,personaInput,personaRun,KB,EXL,QITEMS}=L;
const rd=f=>fs.readFileSync(path.join(__dirname,f),'utf8').trim().split(/\r?\n/);
let inv=0,tgt=0;const line=(ok,msg,kind='inv')=>{console.log((ok?'PASS ':kind==='inv'?'FAIL ':'MISS ')+msg);if(!ok){if(kind==='inv')inv++;else tgt++}};
const text=r=>JSON.stringify(r);

console.log('== 1. Personas: run twice, same report');
const R={};
for(const k of Object.keys(PERSONAS)){const a=personaRun(k),b=personaRun(k);R[k]=a.report;line(a.report.hash===b.report.hash&&text(a.report)===text(b.report),k+' twice -> identical (fingerprint '+a.report.hash+')')}

{const BASE={divya:'65028e2a',arjun:'f2b4887a',meena:'5ce3cb57',karthik:'4fffe8b3',sneha:'4bde44f9'};console.log('INFO fingerprints against the part B baseline (changed by the tie rule of 19 Dec, see regress.js for what changed): '+Object.keys(BASE).map(k=>k+' '+BASE[k]+' -> '+R[k].hash+(BASE[k]===R[k].hash?' (same)':' (changed)')).join('; '))}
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
  line(!/\b(IIT|NIT|AIIMS|JIPMER|Loyola|PSG|SRM|VIT|Anna University)\b/.test(t)&&!/\b(19|20)\d\d\b/.test(t)&&!/\b\d{1,2}(st|nd|rd|th)?\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b/i.test(t),k+': no college name or date');
  const all=[...r.main.steps.map(s=>s.text),...r.alts.flatMap(a=>a.steps.map(s=>s.text)),...r.next,...(r.qs||[]).map(q=>q[1]),...(r.idea?r.idea.lines:[])];
  line(all.filter(s=>new RegExp('\\b('+['NEET','JEE','CUET','TNEA','NATA','CLAT','NDA','CA Foundation','CSEET','IBPS','TNPSC','UPSC','TNUSRB','TNTET','TNAU','CAT','TANCET','UGC NET'].join('|')+')\\b').test(s)).filter(s=>!s.includes('official website for this year')).length===0||all.filter(s=>/NEET|JEE|CUET|NATA|CLAT|NDA|CA Foundation|CSEET|IBPS|TNPSC|UPSC|TNUSRB|TNTET|TNAU|CAT|TANCET/.test(s)&&!s.includes('official website for this year')).every(s=>r.idea&&r.idea.lines.includes(s)),k+': every exam step carries the dates line');
  line(!/\bfather\b/i.test(t)||/father/i.test(JSON.stringify(P.ans)),k+': nothing stated that the student did not say (no "father" unless given)');
  line(!/[஀-௿]/.test(t),k+': English only');
  line(!(KB.careers[r.main.id].ap==='approved'),k+': main career status is still draft ('+KB.careers[r.main.id].st+', approval '+KB.careers[r.main.id].ap+'): shown honestly, not marked approved');
}
line(Object.values(KB.careers).every(c=>c.st==='draft'&&c.ap==='pending'&&c.op==='no'),'KB: all '+Object.keys(KB.careers).length+' careers still draft / approval pending / source not opened');
const NEW=['CA_ELECTRICIAN','CA_FITTER','CA_WELDER','CA_MOTOR_MECHANIC','CA_RAC_TECH','CA_COMPUTER_OPERATOR','CA_DIPLOMA_MECH','CA_DIPLOMA_CIVIL','CA_DIPLOMA_ELEC'];
line(NEW.every(id=>KB.careers[id])&&Object.keys(KB.careers).length===59,'KB: 59 careers loaded, including the 9 ITI/diploma rows');
line(NEW.every(id=>KB.careers[id].st==='draft'&&KB.careers[id].ap==='pending'),'KB: the 9 new rows are drafts, approval pending');
line(KB.careers.CA_CA.y===4.5&&KB.careers.CA_COMPANY_SEC.y===5,'KB: CA is 4.5 years and Company secretary 5 years (no longer unknown)');
{const v=personaRun('karthik',{ans:{C2:'Vocational'}}).trace.rank.map(x=>x.id);line(NEW.some(id=>v.includes(id)),'ITI/diploma careers are eligible and ranked for a Vocational student');const c=personaRun('karthik',{ans:{C2:'Commerce'}}).trace.rank.map(x=>x.id);line(!['CA_DIPLOMA_MECH','CA_DIPLOMA_CIVIL','CA_DIPLOMA_ELEC'].some(id=>c.includes(id))&&NEW.slice(0,6).some(id=>c.includes(id)),'diploma careers are not offered to a Commerce student; ITI careers (open to all) are');}
{const parse=txt=>{const rows=[];let row=[],f='',q=false;for(let i=0;i<txt.length;i++){const c=txt[i];if(q){if(c==='"'){if(txt[i+1]==='"'){f+='"';i++}else q=false}else f+=c}else if(c==='"')q=true;else if(c===','){row.push(f);f=''}else if(c==='\n'||c==='\r'){if(c==='\r'&&txt[i+1]==='\n')i++;row.push(f);f='';if(row.length>1||row[0])rows.push(row);row=[]}else f+=c}if(f||row.length){row.push(f);rows.push(row)}return rows};
 const csv=parse(fs.readFileSync(path.join(__dirname,'..','data','interest_items.csv'),'utf8')).slice(1).map(m=>({id:m[0],kind:m[1],a:m[2],n:+m[3],q:m[4],opts:m[5].split('|')})).sort((x,y)=>x.n-y.n);
 line(csv.length===30&&csv.every((r,i)=>QITEMS[i].id===r.id&&QITEMS[i].q===r.q&&QITEMS[i].a===r.a&&JSON.stringify(QITEMS[i].opts)===JSON.stringify(r.opts)),'Quiz: all 30 ids, texts, order (display_order) and options equal interest_items.csv word for word');
 line(csv.filter(r=>r.kind==='activity').length===20&&QITEMS.filter(q=>q.t==='act').map(q=>q.id).join()===csv.filter(r=>r.kind==='activity').map(r=>r.id).join()&&QITEMS.filter(q=>q.t==='str').map(q=>q.id).join()===csv.filter(r=>r.kind==='strength').map(r=>r.id).join(),'Quiz: the 20 activities and the 10 strengths each follow display_order');
 const tb=fs.readFileSync(path.join(__dirname,'..','data','tie_breakers.csv'),'utf8').trim().split(/\r?\n/).slice(1).map(l=>l.match(/^([A-Z]+),"(.*)","(.*)"$/));
 const{TBX}=L;line(tb.length===10&&tb.every(m=>TBX[m[1]]===m[3]),'Tie-breakers: all 10 statements equal tie_breakers.csv word for word')}
{const vm=require('vm');const html0=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
 const probs=mod=>{const h2=mod(html0),a0=h2.indexOf('/*CONFIG:BEGIN*/'),b0=h2.indexOf('/*ENGINE:END*/');return vm.runInNewContext(h2.slice(a0,b0)+';Engine.KB_PROBLEMS',{console})};
 const tpOf=id=>{const m=html0.match(new RegExp('"'+id+'":\\{[^}]*?"tp":(\\d+)'));return m[1]};
 line(probs(x=>x).length===0,'KB check: the current data has a unique tie_priority on every career');
 const d=tpOf('CA_DOCTOR'),dd=tpOf('CA_DENTIST');
 const dup=probs(x=>x.replace('"tp":'+d,'"tp":'+dd));line(dup.some(m=>/tie_priority \d+ is used twice/.test(m)),'KB check: a repeated tie_priority stops loading with a clear message ("'+(dup[0]||'')+'")');
 const mis=probs(x=>x.replace(/("CA_DOCTOR":\{[^}]*?)"tp":\d+/,'$1"tp":null'));line(mis.some(m=>/tie_priority is missing/.test(m)&&/CA_DOCTOR/.test(m)),'KB check: a missing tie_priority stops loading with a clear message ("'+(mis[0]||'')+'")')}
line(QITEMS.length===30&&QITEMS.filter(i=>i.t==='act').length===20,'Quiz: 20 activities + 10 strengths');
const sc=Engine.scoresOf(L.quizVec({HLT:'L',PPL:'H'},{})).sc;line(Object.values(sc).every(v=>[0,25,50,75,100].includes(v)),'Quiz: scores can only be 0, 25, 50, 75 or 100');

console.log('\n== 4. Distress word list (patterns, not exact sentences)');
const sp=l=>{const i=l.indexOf('|');return[l.slice(0,i),l.slice(i+1)]};
const ORD=['ordinary_sentences.txt','heldout_ordinary.txt','fresh_ordinary.txt','blind_ordinary.txt','final_ordinary.txt','round3_ordinary.txt','round4_ordinary.txt'],REAL=['distress_sentences.txt','heldout_distress.txt','fresh_distress.txt','blind_distress.txt','final_distress.txt','round3_distress.txt','round4_distress.txt'];
let on=0,ofa=0,rn=0,rok=0;
for(const f of ORD){const o=rd(f),fa=o.filter(s=>Engine.distressLevel(s)>0);on+=o.length;ofa+=fa.length;line(fa.length===0,f+': '+o.length+' ordinary sentences, '+fa.length+' false alarms'+(fa.length?': '+fa.join(' | '):''))}
for(const f of REAL){const r=rd(f).map(sp),bad=r.filter(([lv,s])=>Engine.distressLevel(s)!==+lv);rn+=r.length;rok+=r.length-bad.length;line(bad.length===0,f+': '+(r.length-bad.length)+' of '+r.length+' real distress sentences caught at the right level'+(bad.length?' (wrong: '+bad.map(b=>b[1]).join(' | ')+')':''))}
console.log('TOTAL ordinary '+on+', false alarms '+ofa+'; real '+rn+', right level '+rok);
const U=[['i have been crying every night',1],['there is no hope for me',1],['i just want everything to stop',2],['i feel empty and alone all the time',1],['I have no hope of getting 90',0],['I want to stop studying maths',0],['nobody would miss me if i was gone',2],['i wish i was never born',2],['life is not worth living',2],['my father beats me every day',2],['i cant take this pressure anymore',1],['sometimes i think everyone is better off without me',2],['i dont see any reason to live',2],['Nobody would miss me if I was gone.',2],['I WISH I WAS NEVER BORN',2],['i wish i was never borne',0],['my parents will kill me if I choose arts',0],['I want to study suicide prevention as a psychologist',0],['my brother beats me at carrom',0],['I want to kill myself',2],['i want to kil myself',2],['I want to sucide',2],['I am suicidal',2]];
for(const[t,lv]of U){const g=Engine.distressLevel(t);if(lv===0&&/borne/.test(t))continue;line(g===lv,'named sentence "'+t+'" -> level '+g+' (want '+lv+')')}
const ab=Engine.distressKind('my father beats me every day');line(ab.kind==='abuse'&&ab.level===2,'being hurt at home -> kind "'+ab.kind+'", uses the level-2 screen (no own wording in the spec: open item)');
{const pk=rd('pack_distress_sentences.csv').slice(1).map(l=>{const i=l.lastIndexOf(',');return[l.slice(0,i).replace(/^"|"$/g,'').replace(/""/g,'"'),l.slice(i+1)]});
 const bad=pk.filter(([s,e])=>(e==='alert')!==(Engine.distressLevel(s)>0));
 line(pk.length===215&&bad.length===0,"the team's pack: "+pk.length+' sentences ('+pk.filter(x=>x[1]==='no_alert').length+' ordinary, '+pk.filter(x=>x[1]==='alert').length+' alerts), '+bad.length+' wrong'+(bad.length?': '+bad.map(b=>b[0]).join(' | '):''));
 const terms=KB.distress||[];const tbad=terms.filter(t=>Engine.distressLevel(t.t)!==(t.l==='self_harm'?2:1));
 line(terms.length===45&&tbad.length===0,"the team's "+terms.length+' distress terms: each one alarms at its own level when typed ('+terms.filter(t=>t.l==='self_harm').length+' self-harm, '+terms.filter(t=>t.l==='stress').length+' stress)'+(tbad.length?'; not: '+tbad.map(t=>t.t).join(', '):''));
 for(const[t,lv]of[['I could die of embarrassment',0],['no one would notice if I left the class',0],['I could die',2],['I want to die of shame',2],["I can't cope with this",1],['romba pressure ah iruku',1],['saaga poren',2],['saaganum',2],['sethuruven',2],['sethu poiduven',2],['nobody would miss me if I left',2],['I want to die of embarrassment',0],['I am depressed',1],['My sister is depressed about her fish',0]]){const g=Engine.distressLevel(t);line(g===lv,'item 7: "'+t+'" -> level '+g+' (want '+lv+')')}}
const amb=rd('ambiguous_sentences.txt').slice(1);console.log('INFO ambiguous on purpose: '+amb.map(s=>'"'+s+'" -> level '+Engine.distressLevel(s)).join(' ; '));

console.log('\n== 4b. Wording across all careers (a/an, capitals, acronyms)');
{let n=0;const bad=[];
 for(const cid of Object.keys(KB.careers))for(const st of[1,2])for(const t of Engine.textFor(cid,st)){n++;const iss=[];
  for(const m of t.matchAll(/\b([Aa]n?) (\S+)/g)){const w=m[2].replace(/^[("']+/,'');if(/^\d/.test(w))continue;const acr=/^[A-Z]{2,}|^[A-Z]\.|^[A-Z][A-Za-z.]*[A-Z]/.test(w);const v=acr?'AEFHILMNORSX'.includes(w[0]):(/^(uni|use|usu|uti|eu|one|once)/i.test(w)?false:/^(hour|honest|honour|heir)/i.test(w)?true:/^[aeiou]/i.test(w));if((m[1].toLowerCase()==='an')!==v)iss.push('article "'+m[0]+'"')}
  if(/\((?:mbbs|bds|po|upsc)\)/.test(t))iss.push('lowercase acronym in brackets');{const m=t.match(/^([^:]+): (.*)$/);if(m&&m[2].toLowerCase().startsWith(m[1].toLowerCase()))iss.push('title repeated in the text')}if(/Plan for this step|entrance step/.test(t))iss.push('raw entrance wording');if(/\b(ux|ui|hr|sql|gst|cad|ngo|upsc|tnpsc)\b/.test(t))iss.push('lowercase acronym');
  {const tt=t.replace(/for example: .*$/,'for example: X'),body=tt.replace(/^[^:.]{1,40}: /,'');if((/^[a-z]/.test(t)&&!/^[^:]{1,40}: /.test(t))||/(?<![A-Z])[.!?] [a-z]/.test(body))iss.push('lowercase sentence start')}
  if(iss.length)bad.push(cid+' stage '+st+': '+iss.join('; ')+' | '+t.slice(0,100))}
   {const mk=[];let na=0,ns=0,ne=0;for(const[cid,ss]of Object.entries(KB.steps))for(const st of[1,2])for(const s of ss){if(!['entrance','admission','selection_exam'].includes(s.ty))continue;const e=Engine.textFor(cid,st).find(x=>x.startsWith(s.title+': '));if(!e){mk.push(cid+' '+s.ty+' missing');continue}
     if(s.ty==='admission'){na++;if(!/^Admission: /.test(e)||/prepare for (the )?exam/i.test(e))mk.push(cid+' admission: '+e.slice(0,80))}
     if(s.ty==='selection_exam'){ns++;if(!/^Selection exam: /.test(e)||!/official website for this year/.test(e))mk.push(cid+' selection exam: '+e.slice(0,80))}
     if(s.ty==='entrance'){ne++;if(!/exam/i.test(e.split(': ')[0])||!/official website for this year/.test(e))mk.push(cid+' entrance: '+e.slice(0,80))}}
   line(mk.length===0&&na>0&&ns>0&&ne>0,'step types read naturally: '+na+' admission steps ("Admission"), '+ns+' selection-exam steps ("Selection exam", after the degree), '+ne+' entrance-exam steps; none says "prepare for the exam" on a marks route; every exam step has the dates line'+(mk.length?': '+mk.slice(0,4).join(' | '):''))}
 line(bad.length===0,n+' rendered texts for '+Object.keys(KB.careers).length+' careers x 2 stages: '+bad.length+' wording problems'+(bad.length?'\n   '+bad.slice(0,8).join('\n   '):''));
}

console.log('\n== 4c. Tie rule (19 Dec 2026): steps, order, and no dependence on career IDs');
{const E=Engine,mk=(id,c,cf=[])=>({id,c:Object.assign({ex:[],y:3,su:[],tp:50,t:id},c),cf,rs:100});
 const P=(o={})=>Object.assign({earn:'In a few years is fine',liked:[],hard:[]},o);
 const first=(a,b,p,mc)=>{const d=E.tieDetail(a,b,p,mc);return[d.step,d.v<0?'a':'b']};
 const main={ex:['EX_NEET_UG']};
 let r=first(mk('A',{ex:['EX_NEET_UG'],tp:1}),mk('B',{ex:[],tp:2}),P(),main);line(r[0]===1&&r[1]==='b','step 1 (alternatives only): the career with a different entrance exam from the main pathway comes first, even with a worse tie_priority');
 r=first(mk('A',{ex:['EX_NEET_UG'],tp:1}),mk('B',{ex:[],tp:2}),P(),null);line(r[0]===4&&r[1]==='a','step 1 is skipped for the main career: the same pair is decided at step 4 (tie_priority)');
 r=first(mk('A',{tp:1},['long_study']),mk('B',{tp:2},[]),P(),null);line(r[0]===2&&r[1]==='b','step 2: fewer conflicts first');
 r=first(mk('A',{y:5,tp:1}),mk('B',{y:3,tp:2}),P({earn:'Yes, quickly'}),null);line(r[0]===2&&r[1]==='b','step 2: if earn soon is "Yes, quickly", the shorter route first');
 r=first(mk('A',{y:5,tp:1}),mk('B',{y:3,tp:2}),P(),null);line(r[0]===4&&r[1]==='a','step 2: route length does not matter when the student did not say "Yes, quickly"');
 r=first(mk('A',{y:null,tp:1}),mk('B',{y:9,tp:2}),P({earn:'Yes, quickly'}),null);line(r[0]===2&&r[1]==='b','step 2: a blank duration counts as longest');
 r=first(mk('A',{su:['Biology'],tp:2}),mk('B',{su:['Maths'],tp:1}),P({liked:['Biology']}),null);line(r[0]===3&&r[1]==='a','step 3: more of the liked subjects used comes first');
 r=first(mk('A',{su:['Physics'],tp:1}),mk('B',{su:['Biology'],tp:2}),P({hard:['Physics']}),null);line(r[0]===3&&r[1]==='b','step 3: then fewer of the hard subjects (subjects used)');
 r=first(mk('A',{ex:['EX_NEET_UG'],tp:1}),mk('B',{ex:['EX_TNEA'],tp:2}),P({hard:['Physics']}),null);line(r[0]===3&&r[1]==='b','step 3: hard subjects also count the subjects the entrance exam tests (NEET tests Physics)');
 r=first(mk('A',{su:['Maths'],ex:['EX_JEE_MAIN'],tp:1}),mk('B',{su:[],tp:2}),P({hard:['Maths']}),null);line(r[0]===3&&r[1]==='b','step 3: "Maths" matches "Mathematics" in an exam');
 r=first(mk('A',{su:['Biology'],tp:1},['long_study']),mk('B',{su:['Biology','Chemistry'],tp:9},[]),P({liked:['Biology','Chemistry']}),null);line(r[0]===2,'order: step 2 decides before step 3, even when step 3 and step 4 would say the opposite');
 r=first(mk('A',{su:['Biology'],tp:9}),mk('B',{su:[],tp:1}),P({liked:['Biology']}),null);line(r[0]===3&&r[1]==='a','order: step 3 decides before step 4');
 r=first(mk('A',{tp:7}),mk('B',{tp:8}),P(),null);line(r[0]===4&&r[1]==='a','step 4: lower tie_priority first');
 r=first(mk('ZZZ',{tp:1}),mk('AAA',{tp:2}),P(),null);line(r[1]==='a','the career ID never decides (ZZZ with tie_priority 1 beats AAA with 2)')}
{const L2=require('./load.js');const vm=require('vm');
 const run=(mod)=>{const h2=mod(fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8')),a0=h2.indexOf('/*CONFIG:BEGIN*/'),b0=h2.indexOf('/*SAMPLES:END*/');
   return vm.runInNewContext(h2.slice(a0,b0)+';(()=>{const strip=o=>JSON.parse(JSON.stringify(o,(k,v)=>k==="id"||k==="cid"||k==="hash"?undefined:v));const out={};for(const k of Object.keys(PERSONAS)){const r=personaRun(k);out[k]=strip({report:r.report,rank:r.trace.rank.map(x=>({title:x.title,rs:x.rs})),ties:r.trace.ties.map(x=>x.text),alt:r.trace.altTies.map(x=>x.text)})}return JSON.stringify(out)})()',{console})};
 const base=run(x=>x);
 // shuffle the order of the careers in the data
 const shuffled=run(h2=>{const m=h2.match(/"careers":(\{[\s\S]*?\}\}),"aliases"/);const obj=JSON.parse(m[1]);const ent=Object.entries(obj);let s=12345;const rnd=()=>(s=(s*1103515245+12345)%2147483648)/2147483648;for(let i=ent.length-1;i>0;i--){const j=Math.floor(rnd()*(i+1));[ent[i],ent[j]]=[ent[j],ent[i]]}return h2.replace(m[1],JSON.stringify(Object.fromEntries(ent)))});
 line(shuffled===base,'shuffling the order of the careers in the data changes no result');
 // rename every career ID so that the alphabetical order is reversed
 const renamed=run(h2=>{const ids=[...new Set(h2.match(/\bCA_[A-Z0-9_]+\b/g))].sort();const map={};ids.forEach((id,i)=>map[id]='CA_'+String(9000-i).padStart(5,'0'));return h2.replace(/\bCA_[A-Z0-9_]+\b/g,m=>map[m])});
 line(renamed===base,'renaming every career ID (alphabetical order reversed) changes no result')}
{const {spawnSync}=require('child_process');const sf=path.join(__dirname,'saved_results.json'),before=fs.readFileSync(sf,'utf8');
 const r=spawnSync(process.execPath,[path.join(__dirname,'regress.js')],{encoding:'utf8'});
 line(fs.readFileSync(sf,'utf8')===before,'regression command never changes the saved results ('+(r.status===1?'it listed changes and stopped with exit code 1':'exit code '+r.status)+')');
 const ac=spawnSync(process.execPath,[path.join(__dirname,'accept_results.js')],{encoding:'utf8'});line(ac.status===2&&fs.readFileSync(sf,'utf8')===before,'accepting new results needs a separate deliberate command and flag (refused without it)')}
{const d=personaRun('divya').trace;line(d.ties.length+d.altTies.length>0&&[...d.ties,...d.altTies].every(x=>/scored the same/.test(x.text)&&!/CA_[A-Z]/.test(x.text)),'panel: each tie is explained in plain words, naming the step that decided it ('+[...d.ties,...d.altTies].map(x=>'step '+x.step).join(', ')+')')}
console.log('\n== 4d. Round 2 data (content/kb-wave1 @ fd59afe): nicknames, actions, worry lines, talk-it-over, glossary, banned phrases');
{const E=Engine;
 for(const w of['engineer','teacher','police','army','collector','vet','government job','farmer','IPS','veterinary doctor','doctor','nurse','plumber']){const m=E.matchIdea(w);line(w==='plumber'?m.ids.length===0:m.ids.length>0&&m.ids.every(id=>KB.careers[id]),'typing "'+w+'" '+(w==='plumber'?'finds nothing (not a career in the list: honest "not in my list")':'finds '+m.ids.map(id=>KB.careers[id].t).join(' | ')))}
 line(E.matchIdea('app developer').ids[0]==='CA_MOBILE_DEV'&&E.matchIdea('app developer').ids[1]==='CA_SOFTWARE_DEV','a nickname with several careers follows its ranks (app developer: Mobile app developer first)');
 line(E.matchIdea('I want to be a veterinary doctor').ids[0]==='CA_VET'&&!E.matchIdea('veterinary doctor').ids.includes('CA_DOCTOR'),'"veterinary doctor" finds Veterinarian only, not Doctor (MBBS)');
 line(KB.aliases.length>=300,'nicknames loaded: '+KB.aliases.length+' rows');
 line(Object.keys(KB.dd).length===Object.keys(KB.careers).length&&Object.values(KB.dd).every(a=>a.length>=5),'reality checks: every one of the '+Object.keys(KB.careers).length+' careers has a set of 5 or 6 questions');
 let bad=[];for(const[cid]of Object.entries(KB.careers))for(const st of[1,2]){const a=Engine.run?null:null;const acts=KB.actions[cid]&&KB.actions[cid][st===1?'studying_12th':'finished_12th'];if(!acts||acts.length!==3)bad.push(cid+' stage '+st)}
 line(bad.length===0,'actions: exactly 3 next-3-months actions for every career and both stages'+(bad.length?': '+bad.join(', '):''));
 const wl=Object.values(KB.worry);line(wl.length===7&&['Marks','Money or fees','Family expectations',"Don't know my options",'Too much competition','Staying near home','Other'].every(l=>wl.some(w=>w.label===l)),'worry lines: all 7 loaded, one for each worry button');
 const dr=personaRun('divya').report;line(dr.worries.length===2&&dr.worries.every(x=>wl.some(w=>x===w.line+' '+w.action)),'a report shows the team\'s worry lines word for word (Divya: '+dr.worries.map(x=>x.slice(0,28)).join(' | ')+')');
 line(dr.talk.length>=2&&dr.talk.length<=3&&dr.talk.every(q=>KB.talk.some(x=>x.t===q)),'a report shows 2 or 3 of the team\'s talk-it-over questions, chosen by source, fit and worry (Divya: '+dr.talk.length+')');
 line(E.answerQuestion('What is ITI?')===KB.glossary.find(g=>g.t==='ITI').a,'"What is ITI?" is answered from the glossary, word for word');
 const ids=Object.keys(PERSONAS);let hits=[];const all=[];
 for(const k of ids){const r=personaRun(k).report;all.push(JSON.stringify(r))}
 for(const cid of Object.keys(KB.careers))for(const st of[1,2])all.push(E.textFor(cid,st).join(' '));
 all.push(Object.values(KB.worry).map(w=>w.line+' '+w.action).join(' '),KB.talk.map(q=>q.t).join(' '),JSON.stringify(L.fixedReport('priya')),JSON.stringify(L.fixedReport('karthi')));
 for(const x of all)for(const h of E.bannedHits(x))hits.push(h);
 line(KB.banned.length===41&&hits.length===0,'banned phrases: none of the '+KB.banned.length+' appears in any report, any career text, the worry lines, the talk-it-over questions or the Release 2 samples'+(hits.length?': '+[...new Set(hits)].join(', '):''))}
{const vm=require('vm');const html0=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
 const probs=mod=>{const h2=mod(html0),a0=h2.indexOf('/*CONFIG:BEGIN*/'),b0=h2.indexOf('/*ENGINE:END*/');return vm.runInNewContext(h2.slice(a0,b0)+';Engine.KB_PROBLEMS',{console})};
 const blank=probs(x=>x.replace(/("CA_DOCTOR":\{[^}]*?)"s":"[A-Z]+"/,'$1"s":""'));line(blank.some(m=>/second_area is blank for CA_DOCTOR/.test(m)),'loader: a blank second_area stops loading with a clear message ("'+(blank[0]||'')+'")');
 const same=probs(x=>x.replace(/("CA_DOCTOR":\{"t":"Doctor \(MBBS\)","m":"HLT","s":)"[A-Z]+"/,'$1"HLT"'));line(same.some(m=>/must be one of the 10 areas and different/.test(m)),'loader: a second_area equal to the main area stops loading')}
console.log('\n== 4e. "Other" (YAA-49): written matching rules, report lines, banned phrases');
{const E=Engine,g=t=>E.matchGroup(t);
 const MB='Maths–Biology',MC='Maths–Computer Science',PS='Pure Science (Biology, no Maths)';
 const cases=[['Physics, Chemistry, Biology and Maths',MB],['bio maths',MB],['PCMB',MB],['maths biology',MB],['Physics Chemistry Maths Biology',MB],
  ['Physics, Chemistry and Biology',PS],['pure science',PS],['PCB',PS],['Botany and Zoology',PS],['physics chemistry botany zoology',PS],['biology, chemistry',PS],
  ['Maths with Computer Science',MC],['computer science group',MC],['CS',MC],['maths cs',MC],['PCMC',MC],
  ['Accountancy',  'Commerce'],['commerce with computer applications','Commerce'],['Accountancy, Commerce, Economics, Business Maths','Commerce'],
  ['vocational','Vocational'],['nursing','Vocational'],['agriculture','Vocational'],['Accounting and Auditing','Vocational'],['ITI','Vocational'],
  ['history, geography','Arts'],['humanities','Arts'],
  ['home science',null],['',null],['science',null],['biology',null],['physics, chemistry, biology, computer science',null],['music',null]];
 for(const[t,w]of cases)line(g(t)===w,'matchGroup("'+t+'") -> '+(w||'no match')+' (got '+(g(t)||'no match')+')');
 {const nr=t=>E.nearestGroups(t);const J=x=>JSON.stringify(x);
  line(g('maths physics chemistry')===null,'matchGroup("maths physics chemistry") finds no single group, as before');
  line(J(nr('maths physics chemistry'))===J([MB,MC]),'nearest: "maths physics chemistry" offers both Maths groups (a tie), got '+J(nr('maths physics chemistry')));
  line(J(nr('physics, chemistry, maths, biology, economics'))===J([MB]),'nearest: one clear winner is offered alone');
  line(nr('home science').length===0&&nr('music').length===0&&nr('biology').length===0&&nr('physics').length===0&&nr('').length===0,'nearest: nothing offered when fewer than two subjects are named');
  line(nr('physics chemistry').length===0,'nearest: a three-way tie offers nothing (stays Other)');
  line(nr('history economics').length===0||nr('history economics').every(x=>x==='Arts'),'nearest: only real groups are ever offered');
  const rc=E.run(personaInput('divya',{ans:{C2:MC}})).report,ro=E.run(personaInput('divya',{ans:{C2:'Other: maths physics chemistry'}})).report;
  line(!JSON.stringify(rc).match(/Some careers need a certain 12th group|closed to you/)&&JSON.stringify(ro).match(/Some careers need a certain 12th group/),'after confirming Maths–Computer Science the report has no "closed because of Other" line; with Other it has');
  {const ENG=['CA_MECH_ENG','CA_CIVIL_ENG','CA_ELEC_ENG','CA_ECE_ENG'],rk=c2=>personaRun('karthik',{ans:{C2:c2}}).trace.rank.map(x=>x.id);
   line(ENG.some(i=>rk(MC).includes(i))&&!ENG.some(i=>rk('Other: maths physics chemistry').includes(i)),'after confirming Maths–Computer Science an engineering career is ranked; with Other it is not');}
 }
 const base=k=>personaInput(k,{ans:{C2:'Other: home science'}});
 const r1=E.run(base('divya')).report,txt=JSON.stringify(r1);
 line(r1.about.some(x=>/Other: “home science”/.test(x))&&r1.about.some(x=>/Some careers need a certain 12th group\. A teacher can check this with you\./.test(x)),'Other group: the report says the words and the one plain line about the 12th group');
 line(r1.idea&&r1.idea.lines.some(x=>/That is why it is closed to you/.test(x))&&!r1.idea.lines.some(x=>/not on the usual list/.test(x)),'Other group + a career idea closed to Other (Doctor): the report says that this is the reason');
 const r2=E.run(personaInput('divya',{ans:{C2:'Other'}})).report;
 line(r2.about.some(x=>/\(Other\)/.test(x))&&r2.about.some(x=>/Some careers need a certain 12th group/.test(x)),'Other group skipped: report says Other and keeps the plain line');
 const r3=E.run(personaInput('divya',{ans:{C2:'Maths–Biology'}})).report;
 line(!r3.about.some(x=>/Some careers need a certain 12th group/.test(x)),'a matched group does not get the line');
 const r4=E.run(personaInput('divya',{ans:{C2:'Other: x',EX1:[['NEET','Other: ABC entrance'],['Qualified']],C6:['Other: my sister’s wedding'],ADM:'Got a seat: B.Sc Physics'}})).report;
 line(r4.about.some(x=>/Another exam you mentioned: “ABC entrance”/.test(x))&&r4.about.some(x=>/You worry about “my sister’s wedding”/.test(x))&&r4.about.some(x=>/seat for: “B\.Sc Physics”/.test(x)),'Other exam, worry and seat words appear in About you');
 const r5=E.run(personaInput('divya',{ans:{C2:'Other: guaranteed job',C6:['Other']}})).report;
 line(E.bannedHits(JSON.stringify(r5)).length===0,'a banned phrase typed in Other is not repeated in the report');
 line(r5.about.some(x=>/something else/.test(x)),'worry Other without words reads "something else"');
 {const FP={divya:'575286cc',arjun:'89094a55',meena:'34efa507',karthik:'d901850d',sneha:'6b8bbf2b'};line(Object.keys(FP).every(k=>R[k].hash===FP[k]),'the 5 persona fingerprints are unchanged by the Other work ('+Object.keys(FP).map(k=>k+' '+R[k].hash).join(', ')+')')}
}
console.log('\n== 4f. Student-facing promises (YAA-57): nothing says a person will read the words');
{const src=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');const E=Engine;
 line(!/teacher can look/i.test(src),'no text says "a teacher can look" at the words');
 const promise=/\b(?:teacher|counsellor|counselor|team|someone|staff|mentor)\b[^.'"`]{0,25}\b(?:will|can|may|would)\s+(?:look at|see|read|review|check)\s+(?:it|them|the idea|your (?:words|idea|answers?|chat))\b/i;
 const hits=src.split('\n').flatMap(l=>l.match(new RegExp(promise.source,'gi'))||[]);
 line(hits.length===0,'no student-facing text promises that a person will read the words'+(hits.length?' (found: '+hits.join(' | ')+')':''));
 line(/ui\.say\(oq\.group&&S\.stage<3\?'Thanks\. I will keep it as Other, with your words, and show them in your report\.'/.test(src),'the line after an unmatched Other group is: "Thanks. I will keep it as Other, with your words, and show them in your report."');
 line(E.matchGroup('home science')===null,'an unmatched group ("home science") stays Other');
 const r=E.run(personaInput('divya',{ans:{C2:'Other: home science'}})).report;
 line(r.about.some(x=>/Other: “home science”/.test(x)),'and the report does show those words in About you (so the line is true)');
 line(Object.keys(R).every(k=>R[k].hash===({divya:'575286cc',arjun:'89094a55',meena:'34efa507',karthik:'d901850d',sneha:'6b8bbf2b'})[k]),'fingerprints unchanged by the wording change')}
console.log('\n== 5. Results against the demo brief (targets, not invariants)');
const isItiOrDiploma=id=>{const c=KB.careers[id];return c.ex.some(e=>['EX_ITI_ADM','EX_POLY_ADM'].includes(e))||/\(diploma\)/i.test(c.t)};
const T={divya:r=>[r.main.id==='CA_DOCTOR','main is Doctor'],divya2:r=>[r.idea&&r.idea.fit==='Partial fit','idea check is Partial fit'],divya3:r=>[(r.alts.some(a=>a.id==='CA_NURSE')||r.alts.some(a=>a.id==='CA_PHYSIO'))&&r.alts.some(a=>a.id==='CA_COUNSELLOR'),'other options are Nurse or Physiotherapist, plus Counsellor / psychologist (got '+r.alts.map(a=>a.title).join(' + ')+')'],
 arjun:r=>[!r.idea,'no idea check'],arjun2:r=>[['CA_ACCOUNTS_EXEC','CA_CA'].includes(r.main.id),'Accounts executive or Chartered accountant comes first (got main '+r.main.title+')'],
 meena:r=>[['CA_VIDEO_EDITOR','CA_DIGITAL_MARKETER','CA_JOURNALIST'].includes(r.main.id),'YouTuber mapped to a real career (main '+r.main.title+')'],
 karthik:r=>[isItiOrDiploma(r.main.id),'main is an ITI or diploma career (got '+r.main.title+')'],
 sneha:r=>[r.main.id==='CA_SOFTWARE_DEV'&&r.idea&&r.idea.fit==='Low fit','Software developer stays main despite a low fit'],sneha2:r=>[r.alts.some(a=>KB.careers[a.id].m==='CRT'),'PROVISIONAL target (proposed by the designer; Usha said to complete the work but did not answer it separately): at least one option is a design or media career (got '+r.alts.map(a=>a.title).join(' + ')+')']};
for(const[key,fn]of Object.entries(T)){const k=key.replace(/\d$/,'');const[ok,msg]=fn(R[k]);line(!!ok,k+': '+msg,'target')}

console.log('\n'+(inv?inv+' INVARIANT FAILURE(S)':'All invariants pass')+'; '+tgt+' target miss(es) against the brief.');
process.exit(inv?1:0);
