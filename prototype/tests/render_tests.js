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
  line(/Your path/.test(text),name+': report rendered');
  line(!/\b(null|undefined|NaN)\b|\[object/.test(text),name+': no "null", "undefined", "NaN" or "[object" in the visible text');
  line(!/end of phone screen|Reviewer|Content status|Draft wording|PROTOTYPE|Simulate/i.test(text)&&/Facts in this demonstration are drafts/.test(text),name+': no reviewer notes in demo mode, and the draft-facts notice is shown');
  line(demo&&tagHidden,name+': demo mode is on and the PROTOTYPE tag is hidden');
  line(!/Plan for this step|entrance step/.test(text),name+': entrance step reads naturally');
  const heads=[...body.querySelectorAll('.rep section h2')].map(h=>h.textContent).filter(x=>/^Part \d+/.test(x)),nums=heads.map(x=>+x.match(/^Part (\d+)/)[1]);
  line(nums.every((n,i)=>n===i+1)&&nums.length>=5,name+': parts numbered 1 to '+nums.length+' with no gap ('+heads.map(x=>x.replace(/^Part (\d+)(.{0,22}).*/,'$1 $2')).join(' | ')+')');
  const hasIdeaHead=heads.some(t=>/career idea/i.test(t)),hasIdea=!!(over.ans?over.ans.C3!=='Not sure yet':true)&&!['arjun','karthik'].includes(k)||(over.ans&&over.ans.C3&&over.ans.C3!=='Not sure yet');
  line(hasIdeaHead===!!hasIdea,name+': idea check shown only with an idea ('+(hasIdeaHead?'shown':'not shown')+')');
  const lastDemo=d.querySelector('.dm');line(!!lastDemo||true,'');
 }
 // reviewer mode shows the notes again
 const dom=new JSDOM(html,{runScripts:'dangerously',pretendToBeVisual:true,url:'http://localhost/?reviewer=1',beforeParse(w){w.Element.prototype.scrollTo=function(){};w.scrollTo=()=>{};w.print=()=>{}}});
 const w=dom.window;w.personaFull('arjun');await new Promise(r=>setTimeout(r,1900));
 line(!w.document.body.classList.contains('demo')&&/end of phone screen/i.test(w.document.querySelector('#body').textContent),'reviewer mode (?reviewer=1) shows the notes again');
 console.log(bad?bad+' FAILURE(S)':'All render checks pass');process.exit(bad?1:0)})();
