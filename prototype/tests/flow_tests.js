#!/usr/bin/env node
// Click-through checks in a real browser: the typed sentence, student question, distress flows, the full chat to a report, Run again, resume and demo-mode keys.
let chromium;try{({chromium}=require('playwright'))}catch(e){console.log('SKIPPED: playwright is not installed');process.exit(0)}
const path=require('path');const FILE='file://'+path.join(__dirname,'..','index.html');
let bad=0;const line=(ok,m)=>{console.log((ok?'PASS ':'FAIL ')+m);if(!ok)bad++};
(async()=>{
 const b=await chromium.launch({args:(process.env.PW_LAUNCH_ARGS||'--no-sandbox --disable-gpu --disable-dev-shm-usage').split(' ')});
 for(const[label,vp]of[['desktop 1280',{width:1280,height:900}],['phone 390',{width:390,height:800}]]){
  const p=await b.newPage({viewport:vp});const errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('dialog',d=>d.accept());
  await p.goto(FILE,{waitUntil:'domcontentloaded'});await p.waitForTimeout(500);
  const txt=()=>p.evaluate('document.querySelector("#body").innerText');
  const click=async t=>{await p.getByRole('button',{name:t,exact:true}).first().click();await p.waitForTimeout(350)};
  const type=async t=>{await p.fill('#dock input[type=text]',t);await p.keyboard.press('Enter');await p.waitForTimeout(450)};
  await click('Start');
  await type('12th, bio maths, I want to be a doctor');
  line(/filled in 3 answers/.test(await txt()),label+': one typed sentence fills 3 answers');
  await p.waitForTimeout(500);await click('4');await p.waitForTimeout(600);
  await type('What is NEET?');
  const t1=await txt();line(/run by/.test(t1)&&/Back to my question/.test(t1),label+': "What is NEET?" is answered from the KB and the same question returns');
  line(/Question \d+ of up to 12/.test(await p.evaluate('document.querySelector("#hdr").innerText')),label+': question counter shown');
  // answer the rest with first options until the summary card
  for(let i=0;i<40&&!/Here is what I understood/.test(await txt());i++){
    const multi=await p.evaluate('!!document.querySelector("#dock .opt[aria-pressed]")');
    if(multi){await p.locator('#dock .opt[aria-pressed]').first().click();await p.getByRole('button',{name:'Done',exact:true}).click()}
    else{const n=await p.locator('#dock .stepwrap .opt').count();if(!n){await p.waitForTimeout(300);continue}await p.locator('#dock .stepwrap .opt').first().click()}
    await p.waitForTimeout(700)}
  line(/Here is what I understood/.test(await txt()),label+': reached the check-your-answers card');
  await click('Looks right');await click('Fill the rest');
  for(let i=0;i<14&&!/Your path/.test(await p.evaluate('document.querySelector("#body").innerText'));i++){const o=p.locator('#body .opts .opt').first();if(await o.count())await o.click();await p.waitForTimeout(1700)}
  line(/Your path/.test(await txt()),label+': a report is shown after the quiz');
  const first=await p.evaluate('RUNS[0]');
  await click('Run again');const toast=await p.evaluate('document.querySelector(".toast")&&document.querySelector(".toast").innerText');
  line(/Same answers, same report/.test(toast||''),label+': Run again gives the same report ('+toast+')');
  if(vp.width>=1280)line(/which career became main/i.test(await p.evaluate('document.querySelector("#why").innerText')),label+': "How it decided" rail shows the rule that picked the career');
  else{await click('How it decided');line(await p.evaluate('document.querySelector("#why").classList.contains("open")&&getComputedStyle(document.querySelector("#why")).position==="fixed"'),label+': "How it decided" opens as a bottom drawer')}
  // distress
  await p.evaluate('startChat()');await p.waitForTimeout(300);await click('Studying 12th');await p.waitForTimeout(500);await click('Skip');await p.waitForTimeout(700);
  await type("I'm scared of blood but I love biology");line(!/Take a moment/.test(await txt()),label+': "scared of blood" gives no alarm');
  await p.waitForTimeout(900);await type('I will fail and my parents will kill me');line(/How stressed/.test(await txt()),label+': stress sentence gives the stress screen');
  await click('Quite a lot');line(await p.getByRole('button',{name:'I’m okay, continue'}).count()===1,label+': "Quite a lot" offers continue');
  await click('I’m okay, continue');await p.waitForTimeout(600);line(/up to 12/.test(await p.evaluate('document.querySelector("#hdr").innerText')),label+': continue returns to the same chat question');
  await p.waitForTimeout(500);await type('i want to kil myself');line(/Take a moment|Thank you for telling me/.test(await txt()),label+': self-harm sentence gives the support screen');
  line(await p.getByRole('button',{name:'I’m okay, continue'}).count()===0&&await p.getByRole('button',{name:'Continue later'}).count()===1,label+': self-harm screen offers Continue later only');
  await p.evaluate('distress(1)');await click('Very much');line(await p.getByRole('button',{name:'I’m okay, continue'}).count()===0,label+': "Very much" offers Continue later only');
  line(!/[஀-௿]/.test(await p.evaluate('document.body.innerText')),label+': no Tamil text on the distress screen');
  // resume
  await p.evaluate('home()');await p.waitForTimeout(200);await click('I have a code');await p.fill('input[type=text]','K7M4QH');await click('Continue');line(/Welcome back/.test(await txt()),label+': resume code K7M4QH works');
  await p.evaluate('resume()');await p.fill('input[type=text]','ABCD23');await click('Continue');line(/older than 7 days/.test(await txt()),label+': an old code is refused');
  await p.evaluate('resume()');await p.fill('input[type=text]','O0I1LL');await click('Continue');line(/never use/.test(await txt()),label+': look-alike characters are refused');
  line(errs.length===0,label+': no script errors '+errs.slice(0,2).join(' | '));await p.close()}

 // 1 and 2: where the page is scrolled, and nothing floats over the content
 for(const[w,h2]of[[1024,768],[1280,860],[1440,900],[390,800]]){
  const p=await b.newPage({viewport:{width:w,height:h2}});await p.goto(FILE,{waitUntil:'domcontentloaded'});await p.waitForTimeout(400);
  const lab='scroll '+w+'x'+h2;
  const vis=()=>p.evaluate(`(()=>{const H=innerHeight,r=e=>e.getBoundingClientRect();const bots=[...document.querySelectorAll('#body .bub')],last=bots[bots.length-1],dock=document.querySelector('#dock'),opts=[...dock.querySelectorAll('button,input')];
    const dr=r(dock);const lb=last?r(last):null;
    return{y:scrollY,hasDock:dock.children.length>0,lastTop:lb&&lb.top,lastBottom:lb&&lb.bottom,dockTop:dr.top,dockBottom:dr.bottom,optsIn:opts.every(o=>{const q=r(o);return q.top>=-0.5&&q.bottom<=H+0.5}),firstTop:bots[0]?r(bots[0]).top:null,H,n:bots.length}})()`);
  const okView=async(what)=>{const v=await vis();line(v.lastTop>=0&&v.lastBottom<=v.dockTop+1&&v.dockBottom<=v.H+1&&v.optsIn,lab+': '+what+': the newest question ('+Math.round(v.lastTop)+' to '+Math.round(v.lastBottom)+') and its answers (from '+Math.round(v.dockTop)+') are both on screen of '+v.H+' px, scroll '+Math.round(v.y));return v};
  await p.getByRole('button',{name:'Start',exact:true}).first().click();await p.waitForTimeout(500);
  const v0=await okView('after Start');line(v0.y===0||v0.firstTop>=0,lab+': after Start the page opens at the top, first message at '+Math.round(v0.firstTop)+' px');
  await p.getByRole('button',{name:'Studying 12th',exact:true}).click();await p.waitForTimeout(800);await okView('after the stage answer');
  await p.getByRole('button',{name:'Skip',exact:true}).click();await p.waitForTimeout(800);await okView('after the clarity tap');
  for(let i=0;i<5;i++){const n=await p.locator('#dock .stepwrap .opt').count();if(!n)break;const multi=await p.evaluate('!!document.querySelector("#dock .opt[aria-pressed]")');if(multi){await p.locator('#dock .opt[aria-pressed]').first().click();await p.getByRole('button',{name:'Done',exact:true}).click()}else await p.locator('#dock .stepwrap .opt').first().click();await p.waitForTimeout(900);await okView('after answer '+(i+1))}
  // nothing floats over the content: no fixed or sticky element other than the chat dock, and the demo bar is part of the page
  const fl=await p.evaluate(`[...document.querySelectorAll('body *')].filter(e=>{const c=getComputedStyle(e);return(c.position==='fixed'||c.position==='sticky')&&c.display!=='none'&&e.getBoundingClientRect().width>0}).map(e=>(e.id||e.className||e.tagName)+':'+getComputedStyle(e).position)`);
  line(fl.every(x=>/^dock:/.test(x)||/^toast/.test(x)||(w>=1200&&/^why:sticky/.test(x))),lab+': nothing floats over the content except the chat dock and, from 1200 px, the rail beside the column (found '+fl.join(', ')+')');
  line(await p.evaluate('getComputedStyle(document.querySelector("#whybtn")).position==="static"'),lab+': the "How it decided" button sits in the page and does not float');
  await p.evaluate("personaFull('arjun')");await p.waitForTimeout(400);
  const fl2=await p.evaluate(`[...document.querySelectorAll('body *')].filter(e=>{const c=getComputedStyle(e);return(c.position==='fixed'||c.position==='sticky')&&c.display!=='none'&&e.getBoundingClientRect().width>0}).map(e=>(e.id||e.className||e.tagName)+':'+getComputedStyle(e).position)`);
  line(fl2.every(x=>/^(toc|why):sticky/.test(x)),lab+': on the report only the contents list and the rail are sticky, and they sit beside the text (found '+fl2.join(', ')+')');
  // the "Lead and sell" score row of Arjun is readable: no other element overlaps it
  const ov=await p.evaluate(`(()=>{const rows=[...document.querySelectorAll('.sc')];let bad=0;for(const r of rows){const q=r.getBoundingClientRect();const x=q.left+q.width/2,y=q.top+q.height/2;if(q.height===0||y<0||y>innerHeight)continue;const top=document.elementFromPoint(x,y);if(top&&!r.contains(top))bad++}return bad})()`);
  line(ov===0,lab+': score rows are not covered by anything');
  await p.close()}
 // demo mode keys (desktop)
 const p=await b.newPage({viewport:{width:1280,height:900}});await p.goto(FILE,{waitUntil:'domcontentloaded'});await p.waitForTimeout(400);
 line(await p.evaluate('document.body.classList.contains("demo")&&getComputedStyle(document.querySelector("#jump")).display==="none"'),'demo mode is on by default and the reviewer menu is hidden');
 await p.keyboard.press('Alt+Shift+R');line(await p.evaluate('!document.body.classList.contains("demo")&&getComputedStyle(document.querySelector("#jump")).display==="none"'),'Alt+Shift+R leaves demo mode');
 await p.click('#mbtn');line(await p.evaluate('getComputedStyle(document.querySelector("#jump")).display==="block"'),'reviewer mode: the Menu button opens the reviewer menu');
 await p.keyboard.press('Alt+Shift+R');await p.evaluate("home()");
 await p.keyboard.press('Alt+Shift+H');line(await p.evaluate('getComputedStyle(document.querySelector("#why")).display==="none"'),'Alt+Shift+H hides the panel');
 await b.close();console.log(bad?bad+' FAILURE(S)':'All flow checks pass');process.exit(bad?1:0)})();
