#!/usr/bin/env node
// Real-browser checks for draft 4. Needs playwright and a Chromium: npm i playwright && npx playwright install chromium
//   node prototype/tests/browser_tests.js            (all checks)
// Env: PW_LAUNCH_ARGS="--no-sandbox" if your sandbox needs it.
let chromium;try{({chromium}=require('playwright'))}catch(e){console.log('SKIPPED: playwright is not installed');process.exit(0)}
const fs=require('fs'),path=require('path');
const BASE='file://'+path.join(__dirname,'..','index.html');
const MODES=[['student','',[320,360,390,768,1024,1280,1440]],['presenter (?demo=1)','?demo=1',[390,1280,1440]]];   // the student view is the default
const WIDTHS=[320,360,390,768,1024,1280,1440];
const SCREENS=[
 ['home',"home()"],['chat: first question',"startChat()"],
 ['chat: group question',"startChat();S.stage=1;S.ans={C1:'Studying 12th'};S.asked=S.shown=1;nextQ()"],
 ['chat: long exam list',"startChat();S.stage=1;S.ans={C1:'Studying 12th',C2:'Maths–Biology',C3:'Not sure yet',M:'75–90',SUBJ:[['Biology'],['Physics']]};S.asked=S.shown=5;nextQ()"],
 ['chat: conversation',"loadPersona('divya');delete S.ans.EX1;delete S.ans.C6;chatTop(S.shown);replayLog();nextQ()"],
 ['chat: buttons only',"tapDemo()"],
 ['check your answers',"loadPersona('divya');confirmRound()"],
 ['quiz: activity',"loadPersona('divya');quiz(0,[])"],['quiz: strength',"loadPersona('divya');S.quiz=PERSONA_QUIZ('divya');quiz(25,S.quiz)"],
 ['tie-breaker',"loadPersona('divya');S.quiz=PERSONA_QUIZ('divya');tbRun({wide:false,pairs:[['HLT','PPL']]})"],
 ['reality check',"loadPersona('divya');S.quiz=PERSONA_QUIZ('divya');rc()"],['building',"loadPersona('divya');S.quiz=PERSONA_QUIZ('divya');build()"],
 ...['divya','arjun','meena','karthik','sneha'].map(k=>['report: '+k,"personaFull('"+k+"')"]),
 ['report: no idea',"personaFull('meena',{ans:{C3:'Not sure yet'}})"],
 ['report: Release 2 Priya',"showFixed('priya')"],['report: Release 2 Karthi',"showFixed('karthi')"],
 ['resume: enter code',"resume()"],['resume: your code',"S.quiz=[];showCode()"],['welcome back',"welcomeBack(true)"],
 ['distress: stress',"distress(1)"],['distress: stress, chosen',"distress(1);document.querySelector('.opts .opt').click()"],['distress: self-harm',"distress(2)"],
 ['error: AI slow',"err('ai')"],['error: AI cap',"err('cap')"],['error: report',"err('report')"],['error: expired',"err('expired')"],['error: network',"err('net')"],
 ['team screen',"kb()"],['why drawer open',"loadPersona('divya');S.quiz=PERSONA_QUIZ('divya');S.tbRes=[];personaFull('divya');document.querySelector('#whybtn').click()"]];
const ALLOWED_SMALL='.label,.caption,.kicker,.tag,.dates,.pill,th,.toast';
const BANNED=/\b(unlock|empower\w*|transform\w*|leverage\w*|journey\w*|seamless\w*|cutting-edge|game-changing)\b/i;
const EMOJI=/\p{Extended_Pictographic}/u;
const errs=[];let fails=0,checks=0;const bad=[];
const ok=(cond,msg)=>{checks++;if(!cond){fails++;bad.push(msg)}};
const lum=c=>{const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(c[0])+.7152*f(c[1])+.0722*f(c[2])};
(async()=>{
 const args=(process.env.PW_LAUNCH_ARGS||'--no-sandbox --disable-gpu --disable-dev-shm-usage').split(' ');
 const browser=await chromium.launch({args});
 async function runMode(mname,query,widths){
 const page=await browser.newPage({viewport:{width:1280,height:900}});
 page.on('pageerror',e=>errs.push(e.message));
 await page.goto(BASE+query,{waitUntil:'domcontentloaded'});await page.waitForTimeout(500);
 await page.evaluate(()=>{window.__chk=function(allowed,banned,emoji,doContrast){
   const out={hscroll:document.documentElement.scrollWidth>window.innerWidth||document.body.scrollWidth>window.innerWidth,small:[],btn:[],text:'',contrast:[],frame:!!document.querySelector('#phone')};
   const vis=e=>{const r=e.getBoundingClientRect(),cs=getComputedStyle(e);return r.width>0&&r.height>0&&cs.visibility!=='hidden'&&cs.display!=='none'};
   const parse=s=>{const m=s.match(/rgba?\(([^)]+)\)/);if(!m)return null;const p=m[1].split(',').map(x=>parseFloat(x));return[p[0],p[1],p[2],p.length>3?p[3]:1]};
   const bgOf=e=>{let n=e;while(n){const c=parse(getComputedStyle(n).backgroundColor);if(c&&c[3]>0.99)return c;n=n.parentElement}return[251,249,253,1]};
   const lum=c=>{const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(c[0])+.7152*f(c[1])+.0722*f(c[2])};
   const all=[...document.querySelectorAll('body *')].filter(e=>vis(e)&&!e.closest('svg'));
   out.text=document.body.innerText;
   for(const e of all){
     const own=[...e.childNodes].filter(n=>n.nodeType===3&&n.textContent.trim());
     if(own.length){const cs=getComputedStyle(e),fs=parseFloat(cs.fontSize);
       if(fs<15.99&&!e.closest(allowed))out.small.push((e.className||e.tagName)+' '+fs+'px "'+own[0].textContent.trim().slice(0,30)+'"');
       if(doContrast&&!e.disabled){const fg=parse(cs.color),bg=bgOf(e);const a=fg[3];const f=[fg[0]*a+bg[0]*(1-a),fg[1]*a+bg[1]*(1-a),fg[2]*a+bg[2]*(1-a)];const L1=lum(f),L2=lum(bg),r=(Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05);const large=fs>=24||(fs>=18.66&&parseInt(cs.fontWeight)>=700);if(r<(large?3:4.5))out.contrast.push(r.toFixed(2)+' '+(e.className||e.tagName)+' "'+own[0].textContent.trim().slice(0,24)+'" '+cs.color+' on rgb('+bg.slice(0,3)+')')}}
     if(e.matches('button,a.btn,[role=button],input[type=text]')){const r=e.getBoundingClientRect();if(r.height<47.5)out.btn.push((e.className||e.tagName)+' '+r.height.toFixed(1)+'px "'+(e.textContent||e.placeholder||'').trim().slice(0,20)+'"')}
   }
   return out}});
 const results={};
 for(const w of widths){
  await page.setViewportSize({width:w,height:w<640?800:900});
  for(const[name,js]of SCREENS){
   await page.evaluate("document.body.className='"+(mname==='student'?'':'demo')+"';document.querySelectorAll('.toast').forEach(t=>t.remove());try{"+js+"}catch(e){window.__err=String(e)}");
   await page.waitForTimeout(name==='building'?150:90);
   const e=await page.evaluate('window.__err');if(e){ok(false,mname+' '+w+'px '+name+': script error '+e);await page.evaluate('window.__err=null')}
   const r=await page.evaluate(`window.__chk(${JSON.stringify(ALLOWED_SMALL)},0,0,${w===1280})`);
   ok(!r.hscroll,mname+' '+w+'px '+name+': sideways scrolling');
   ok(r.small.length===0,mname+' '+w+'px '+name+': text under 16px: '+r.small.slice(0,3).join(' | '));
   ok(r.btn.length===0,mname+' '+w+'px '+name+': controls under 48px: '+r.btn.slice(0,3).join(' | '));
   ok(!r.frame,mname+' '+w+'px '+name+': phone frame present');
   ok(!BANNED.test(r.text),mname+' '+w+'px '+name+': banned word '+(r.text.match(BANNED)||[''])[0]);
   ok(!EMOJI.test(r.text),mname+' '+w+'px '+name+': emoji');
   ok(!/!/.test(r.text),mname+' '+w+'px '+name+': exclamation mark: '+(r.text.match(/.{0,20}!.{0,10}/)||[''])[0]);
   if(w===1280)ok(r.contrast.length===0,mname+' '+name+': contrast below AA: '+r.contrast.slice(0,4).join(' | '));
  }
  console.log(mname,'width',w,'done');
 }
 // keyboard focus: tab through each screen at 1280 and check the focused element has a visible 2px purple outline
 await page.setViewportSize({width:1280,height:900});
 for(const[name,js]of SCREENS.filter(s=>!/build/.test(s[0]))){
  await page.evaluate("document.body.className='"+(mname==='student'?'':'demo')+"';try{"+js+"}catch(e){}");await page.waitForTimeout(90);
  await page.evaluate('document.activeElement&&document.activeElement.blur()');
  let n=0,badf=[];for(let i=0;i<10;i++){await page.keyboard.press('Tab');const f=await page.evaluate(`(()=>{const e=document.activeElement;if(!e||e===document.body)return null;const cs=getComputedStyle(e);return{t:(e.className||e.tagName)+' '+(e.textContent||'').trim().slice(0,16),w:parseFloat(cs.outlineWidth),s:cs.outlineStyle,c:cs.outlineColor}})()`);if(!f)continue;n++;if(!(f.w>=2&&f.s!=='none'&&/147, ?51, ?234/.test(f.c)))badf.push(f.t+' '+f.w+'px '+f.s+' '+f.c)}
  ok(badf.length===0,mname+' '+name+': focus ring not a 2px purple outline on '+badf.slice(0,2).join(' | '));
 }
  await page.close();
 }
 for(const[mname,query,widths]of MODES)await runMode(mname,query,widths);
 // A4 print of one report
 const page=await browser.newPage({viewport:{width:1280,height:900}});await page.goto(BASE,{waitUntil:'domcontentloaded'});await page.waitForTimeout(400);
 await page.emulateMedia({media:'print'});await page.setViewportSize({width:674,height:1123}); // A4 is 794 px wide; the page margins of 16 mm leave 674 px
 await page.evaluate("document.body.className='';personaFull('divya')");await page.waitForTimeout(300);
 const pr=await page.evaluate(`(()=>{const vis=e=>{const r=e.getBoundingClientRect(),cs=getComputedStyle(e);return r.width>0&&r.height>0&&cs.display!=='none'};
   const hidden=['.site','.foot','.toc','#why','#whybtn','#dock','#hdr','.noprint','button:not(.stbtn)'].filter(s=>[...document.querySelectorAll(s)].some(vis));
   const wide=[...document.querySelectorAll('body *')].filter(e=>vis(e)&&e.getBoundingClientRect().right>674+1&&!e.closest('svg')).length;
   return{hidden,wide,sw:document.documentElement.scrollWidth,sections:document.querySelectorAll('.rep section').length}})()`);
 ok(pr.hidden.length===0,'A4 print: still visible in print: '+pr.hidden.join(', '));ok(pr.wide===0&&pr.sw<=674,'A4 print: content wider than the A4 text area ('+pr.sw+'px, limit 674px)');
 const pdf=await page.pdf({format:'A4',printBackground:true,preferCSSPageSize:true});fs.writeFileSync('/tmp/report-a4.pdf',pdf);
 const pages=(pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length;console.log('A4 pdf pages for Divya:',pages,'bytes',pdf.length);ok(pages>=1&&pages<=4,'A4 print: '+pages+' pages (expected 2 to 4)');
 await page.screenshot({path:'/tmp/print-preview.png',fullPage:true});
 await page.emulateMedia({media:'screen'});
 ok(errs.length===0,'script errors: '+errs.slice(0,2).join(' | '));
 await browser.close();
 console.log('\n'+checks+' checks, '+fails+' failed');bad.slice(0,60).forEach(b=>console.log('FAIL '+b));
 process.exit(fails?1:0)})();
