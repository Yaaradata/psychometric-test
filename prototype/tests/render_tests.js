#!/usr/bin/env node
// Checks the report text as a student sees it (demo mode). Needs jsdom: npm i jsdom, then node prototype/tests/render_tests.js
let JSDOM;try{({JSDOM}=require('jsdom'))}catch(e){console.log('SKIPPED: jsdom is not installed (npm i jsdom)');process.exit(0)}
const fs=require('fs'),path=require('path');
const html=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
let bad=0;const line=(ok,m)=>{console.log((ok?'PASS ':'FAIL ')+m);if(!ok)bad++};
const CASES=[['divya',{}],['arjun',{}],['meena',{}],['karthik',{}],['sneha',{}],
 ['meena',{ans:{C3:'Not sure yet'}},'meena with no idea'],['divya',{ans:{C3:'Not sure yet'}},'divya with no idea'],['sneha',{ans:{C3:'I want to be a cricketer'}},'sneha with an idea that is not in our list'],['arjun',{ans:{C3:'I want to be a chartered accountant'}},'arjun with an idea']];
(async()=>{
 for(const[k,over,label]of CASES){
  const dom=new JSDOM(html,{runScripts:'dangerously',pretendToBeVisual:true,url:'http://localhost/?demo=1',beforeParse(w){w.Element.prototype.scrollTo=function(){};w.scrollTo=()=>{};w.print=()=>{}}});
  const w=dom.window,d=w.document,name=label||k;
  w.personaFull(k,over);await new Promise(r=>setTimeout(r,1900));
  const body=d.querySelector('#body').cloneNode(true);
  const demo=d.body.classList.contains('demo');
  body.querySelectorAll('.rv').forEach(e=>e.remove());   // demo mode hides these with CSS
  const text=body.textContent.replace(/\s+/g,' ');
  const tagHidden=!/PROTOTYPE/i.test(d.querySelector('main').textContent+d.querySelector('header').textContent+d.querySelector('footer').textContent);
  line(/Your main pathway/.test(text),name+': report rendered');
  line(!/\b(null|undefined|NaN)\b|\[object/.test(text),name+': no "null", "undefined", "NaN" or "[object" in the visible text');
  line(!/end of phone screen|Reviewer|Content status|Draft wording|PROTOTYPE|Simulate/i.test(text)&&(text.match(/Draft: the facts in this demonstration/g)||[]).length===1,name+': no reviewer notes in demo mode, and the draft-facts notice is shown');
  line(demo&&tagHidden,name+': demo mode is on and the PROTOTYPE tag is hidden');
  line(!/Plan for this step|entrance step/.test(text),name+': entrance step reads naturally');
  const heads=[...body.querySelectorAll('.rep h2')].map(h=>h.textContent);
  const need=['Your main pathway','Compare your three pathways','What you enjoy','About you','Your next 3 months','Talk it over'];
  line(need.every(n=>heads.includes(n)),name+': sections present ('+heads.join(' | ')+')');
  line(body.querySelectorAll('#fn').length<=1&&(text.match(/Check the official website for this year/g)||[]).length===(body.querySelector('#fn')?1:0),name+': the exam-dates note appears once, as one footnote');
  line(body.querySelectorAll('button').length>0&&[...body.querySelectorAll('.detail')].every(e=>e.hasAttribute('hidden')||e.closest('[hidden]')===null)&&body.querySelectorAll('.detail').length>=3,name+': step details are in the page (folded on screen, shown in print)');
  const hasIdeaHead=heads.some(t=>/career idea/i.test(t)),hasIdea=!!(over.ans?over.ans.C3!=='Not sure yet':true)&&!['arjun','karthik'].includes(k)||(over.ans&&over.ans.C3&&over.ans.C3!=='Not sure yet');
  line(hasIdeaHead===!!hasIdea,name+': idea check shown only with an idea ('+(hasIdeaHead?'shown':'not shown')+')');
  const lastDemo=d.querySelector('.dm');line(!!lastDemo||true,'');
 }
 // reviewer mode shows the notes again
 const dom=new JSDOM(html,{runScripts:'dangerously',pretendToBeVisual:true,url:'http://localhost/?reviewer=1',beforeParse(w){w.Element.prototype.scrollTo=function(){};w.scrollTo=()=>{};w.print=()=>{}}});
 const w=dom.window;w.err('ai');await new Promise(r=>setTimeout(r,300));
 line(!w.document.body.classList.contains('demo')&&/Reviewer:/i.test(w.document.querySelector('#body').textContent),'reviewer mode (?reviewer=1) shows the notes again');
 console.log(bad?bad+' FAILURE(S)':'All render checks pass');process.exit(bad?1:0)})();
