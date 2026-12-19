#!/usr/bin/env node
// Click-through checks in a real browser: the typed sentence, student question, distress flows, the full chat to a report, Run again, resume and demo-mode keys.
let chromium;try{({chromium}=require('playwright'))}catch(e){console.log('SKIPPED: playwright is not installed');process.exit(0)}
const path=require('path');const BASE='file://'+path.join(__dirname,'..','index.html'),FILE=BASE+'?demo=1';   // presenter view; the student view is tested below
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
  line(await p.getByRole('button',{name:'New student'}).count()===0||!await p.getByRole('button',{name:'New student'}).first().isVisible(),label+': the distress screen footer does not offer New student');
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
 // student view (the default), presenter view (?demo=1) and reviewer view (?reviewer=1)
 {const st=await b.newPage({viewport:{width:1280,height:900}});const errs2=[];st.on('pageerror',e=>errs2.push(e.message));st.on('dialog',d=>d.accept());await st.goto(BASE,{waitUntil:'domcontentloaded'});await st.waitForTimeout(400);
  const shown=sel=>st.evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});if(!e)return false;const r=e.getBoundingClientRect(),c=getComputedStyle(e);return r.width>0&&r.height>0&&c.display!=='none'&&c.visibility!=='hidden'})()`);
  const hasBtn=async n=>(await st.getByRole('button',{name:n,exact:true}).count())>0&&await st.evaluate(`[...document.querySelectorAll('button')].some(b=>b.textContent.trim()==${JSON.stringify(n)}&&b.getBoundingClientRect().width>0&&getComputedStyle(b).display!=='none')`);
  line(!await shown('#why')&&!await shown('#demobar')&&!await shown('#jump')&&!await shown('#mbtn'),'student view is the default: no panel, no presenter bar, no reviewer menu');
  line(await hasBtn('Start')&&await hasBtn('I have a code'),'home page header: Start and I have a code');
  await st.getByRole('button',{name:'Start',exact:true}).first().click();await st.waitForTimeout(500);
  line(!await hasBtn('Start'),'during the flow the header has no Start button');
  line(/Part 1 of 5/.test(await st.evaluate('document.querySelector("#nav").innerText')),'during the flow the header shows the progress ("'+await st.evaluate('document.querySelector("#nav").innerText')+'")');
  await st.getByRole('button',{name:'Studying 12th',exact:true}).click();await st.waitForTimeout(700);await st.getByRole('button',{name:'4',exact:true}).click();await st.waitForTimeout(700);
  let dlg=null;st.removeAllListeners('dialog');st.on('dialog',d=>{dlg=d.message();d.dismiss()});
  await st.click('#homelink');await st.waitForTimeout(300);
  line(!!dlg&&/cleared/i.test(dlg)&&/Question 2/.test(await st.evaluate('document.querySelector("#hdr").innerText')),'tapping the logo mid-flow asks first, and staying keeps the answers ("'+dlg+'")');
  st.removeAllListeners('dialog');st.on('dialog',d=>d.accept());await st.evaluate('distress(2)');await st.waitForTimeout(200);
  line(!await hasBtn('Start')&&!await hasBtn('I have a code')&&!/Part \d/.test(await st.evaluate('document.querySelector("#nav").innerText')),'distress screen: no Start, no progress, no presenter controls');
  await st.evaluate("personaFull('divya')");await st.waitForTimeout(300);
  line(!await hasBtn('Run again')&&!await hasBtn('Fill the rest')&&!await shown('#why'),'student report: no Run again, no presenter panel');
  await st.keyboard.press('Alt+Shift+R');line(!await shown('#jump'),'Alt+Shift+R does nothing in the student view');
  line(errs2.length===0,'student view: no script errors '+errs2.join(' | '));await st.close()}
 {const dm=await b.newPage({viewport:{width:1280,height:900}});await dm.goto(BASE+'?demo=1',{waitUntil:'domcontentloaded'});await dm.waitForTimeout(400);
  line(await dm.evaluate('document.body.classList.contains("demo")&&getComputedStyle(document.querySelector("#jump")).display==="none"&&getComputedStyle(document.querySelector("#demobar")).display!=="none"'),'?demo=1 shows the presenter bar and hides the reviewer menu');
  await dm.evaluate('distress(1)');await dm.waitForTimeout(200);
  line(await dm.evaluate('["#demobar","#why"].every(s=>getComputedStyle(document.querySelector(s)).display==="none")'),'?demo=1: presenter controls are hidden on the distress screen');
  await dm.keyboard.press('Alt+Shift+R');await dm.evaluate('home()');await dm.click('#mbtn');line(await dm.evaluate('getComputedStyle(document.querySelector("#jump")).display==="block"'),'?demo=1: Alt+Shift+R switches to the reviewer menu');
  await dm.keyboard.press('Alt+Shift+R');await dm.keyboard.press('Alt+Shift+H');line(await dm.evaluate('getComputedStyle(document.querySelector("#why")).display==="none"'),'?demo=1: Alt+Shift+H hides the panel');await dm.close()}
 {const rv=await b.newPage({viewport:{width:1280,height:900}});await rv.goto(BASE+'?reviewer=1',{waitUntil:'domcontentloaded'});await rv.waitForTimeout(400);
  line(await rv.evaluate('getComputedStyle(document.querySelector("#mbtn")).display!=="none"'),'?reviewer=1 shows the Menu button');await rv.close()}
 // chat details from the review (items 1, 4, 5, 6 of Part B and the matching rule)
 {const c=await b.newPage({viewport:{width:1280,height:900}});c.on('dialog',d=>d.accept());await c.goto(FILE,{waitUntil:'domcontentloaded'});await c.waitForTimeout(300);
  const type=async x=>{await c.fill('#dock input[type=text]',x);await c.keyboard.press('Enter');await c.waitForTimeout(500)};
  await c.getByRole('button',{name:'Start',exact:true}).first().click();await c.waitForTimeout(400);
  await type('12th, bio maths, I want to be a doctor');await c.waitForTimeout(600);await c.getByRole('button',{name:'Skip',exact:true}).click();await c.waitForTimeout(900);
  line(/Question 2 of up to 12/.test(await c.evaluate('document.querySelector("#hdr").innerText')),'the counter counts only questions actually asked: after a typed sentence fills 3 answers the next question is "'+(await c.evaluate('document.querySelector("#hdr").innerText')).match(/Question \d+ of up to 12/)+'"');
  await c.evaluate("startChat();S.stage=1;S.ans={C1:'Studying 12th',C2:'Maths–Biology',C3:'Not sure yet',M:'75–90'};S.asked=S.shown=4;nextQ()");await c.waitForTimeout(500);
  await c.locator('#dock .opt',{hasText:'Biology'}).first().click();await c.getByRole('button',{name:'Done',exact:true}).click();await c.waitForTimeout(700);
  const second=await c.evaluate('[...document.querySelectorAll("#dock .opt")].map(o=>o.textContent.trim())');
  line(!second.includes('Biology')&&second.includes('Physics')&&second.includes('None')&&second.includes('Not sure'),'the "hardest" list leaves out the subject picked as enjoyed (Biology), keeps None and Not sure ('+second.join(', ')+')');
  await c.evaluate("loadPersona('divya');confirmRound()");await c.waitForTimeout(300);
  const row=await c.evaluate('[...document.querySelectorAll("#body .row")].find(r=>/Career idea/.test(r.innerText)).innerText');
  line(/doctor/.test(row)&&!/want to be/i.test(row),'check your answers: "Career idea" shows only the idea ('+row.replace(/\s+/g,' ').trim()+')');
  await c.evaluate("startChat();S.stage=1;S.ans={C1:'Studying 12th',C2:'Maths–Biology'};S.asked=S.shown=2;nextQ()");await c.waitForTimeout(400);await type('engineer');await c.waitForTimeout(500);
  const opts=await c.evaluate('[...document.querySelectorAll("#dock .opt")].map(o=>o.textContent.trim())');
  line(/few careers/.test(await c.evaluate('document.querySelector("#body").innerText'))&&opts.length>=4&&opts.includes('None of these'),'a word that fits several careers offers a choice ('+opts.join(' | ')+')');
  await c.evaluate("startChat();S.stage=1;S.ans={C1:'Studying 12th',C2:'Maths–Biology'};S.asked=S.shown=2;nextQ()");await c.waitForTimeout(400);await type('I want to be a veterinary doctor');
  line(/Veterinarian/.test(await c.evaluate('document.querySelector("#body").innerText'))&&!/Doctor \(MBBS\)/.test(await c.evaluate('document.querySelector("#body").innerText')),'"veterinary doctor" finds Veterinarian, not Doctor (MBBS)');
  await c.close()}
 // fonts are embedded and the page makes no outside request at all, even when offline
 {const ctx=await b.newContext({offline:true,viewport:{width:1280,height:900}});const o=await ctx.newPage();const reqs=[];o.on('request',r=>reqs.push(r.url()));o.on('requestfailed',r=>reqs.push('FAILED '+r.url()));
  await o.goto(BASE,{waitUntil:'load'});await o.waitForTimeout(600);await o.evaluate("startChat()");await o.waitForTimeout(400);await o.evaluate("personaFull('divya')");await o.waitForTimeout(500);
  const outside=reqs.filter(u=>!/^(file:|data:|about:)/.test(u));
  line(outside.length===0,'offline: the page makes no outside request ('+reqs.length+' requests, all to the file itself or data: addresses'+(outside.length?'; outside: '+outside.join(', '):'')+')');
  const fonts=await o.evaluate(`(async()=>{await document.fonts.ready;const f=[...document.fonts].map(x=>x.family.replace(/"/g,'')+' '+x.status);return{faces:f,sans:document.fonts.check('16px "Hanken Grotesk"'),serif:document.fonts.check('16px "Instrument Serif"'),mono:document.fonts.check('13px "JetBrains Mono"'),used:getComputedStyle(document.querySelector('h1')).fontFamily}})()`);
  line(fonts.sans&&fonts.serif&&fonts.mono&&fonts.faces.every(x=>/loaded/.test(x)||/unloaded/.test(x))&&fonts.faces.some(x=>/Instrument Serif loaded/.test(x))&&fonts.faces.some(x=>/Hanken Grotesk loaded/.test(x)),'offline: Instrument Serif, Hanken Grotesk and JetBrains Mono are loaded from the file ('+fonts.faces.filter(x=>/loaded/.test(x)).join(', ')+')');
  await ctx.close()}
 // quiz order follows the CSV whatever it says, and the counters follow the kind
 {const q=await b.newPage({viewport:{width:1280,height:900}});await q.goto(FILE,{waitUntil:'domcontentloaded'});await q.waitForTimeout(300);
  await q.evaluate("QITEMS.reverse();loadPersona('divya');quiz(0,[])");const l1=await q.evaluate('document.querySelector("#body").innerText');
  const first=await q.evaluate('QITEMS[0].q');line(/Strength 1 of 10/.test(l1)&&l1.includes(first),'quiz order follows the CSV: with the order reversed, the first card is a strength ("'+(l1.match(/Strength \d+ of \d+/)||[''])[0]+'")');await q.close()}
 await b.close();console.log(bad?bad+' FAILURE(S)':'All flow checks pass');process.exit(bad?1:0)})();
