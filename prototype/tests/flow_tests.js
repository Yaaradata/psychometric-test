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
 // demo mode keys (desktop)
 const p=await b.newPage({viewport:{width:1280,height:900}});await p.goto(FILE,{waitUntil:'domcontentloaded'});await p.waitForTimeout(400);
 line(await p.evaluate('document.body.classList.contains("demo")&&getComputedStyle(document.querySelector("#jump")).display==="none"'),'demo mode is on by default and the reviewer menu is hidden');
 await p.keyboard.press('Alt+Shift+R');line(await p.evaluate('!document.body.classList.contains("demo")&&getComputedStyle(document.querySelector("#jump")).display==="none"'),'Alt+Shift+R leaves demo mode');
 await p.click('#mbtn');line(await p.evaluate('getComputedStyle(document.querySelector("#jump")).display==="block"'),'reviewer mode: the Menu button opens the reviewer menu');
 await p.keyboard.press('Alt+Shift+R');await p.evaluate("home()");
 await p.keyboard.press('Alt+Shift+H');line(await p.evaluate('getComputedStyle(document.querySelector("#why")).display==="none"'),'Alt+Shift+H hides the panel');
 await b.close();console.log(bad?bad+' FAILURE(S)':'All flow checks pass');process.exit(bad?1:0)})();
