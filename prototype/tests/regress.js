#!/usr/bin/env node
// Persona regression check. Runs every persona (and the two Release 2 samples) on the current rules and KB data and
// compares with tests/saved_results.json. It lists every change as: persona, field, before, after.
// It never changes the saved file. Accepting new results is a separate, deliberate step: tests/accept_results.js.
const fs=require('fs'),path=require('path');
const {collect,kbSource}=require('./results_lib.js');
const file=path.join(__dirname,'saved_results.json');
if(!fs.existsSync(file)){console.log('No saved results yet. A reviewer creates them once with: node prototype/tests/accept_results.js --i-have-reviewed-the-changes');process.exit(2)}
const saved=JSON.parse(fs.readFileSync(file,'utf8')),now=collect();
const rows=[];
for(const p of new Set([...Object.keys(saved.results),...Object.keys(now)])){
  if(!saved.results[p]){rows.push([p,'(whole persona)','not in saved results','new persona']);continue}
  if(!now[p]){rows.push([p,'(whole persona)','in saved results','missing now']);continue}
  for(const f of new Set([...Object.keys(saved.results[p]),...Object.keys(now[p])])){const a=saved.results[p][f],b=now[p][f];if(a!==b)rows.push([p,f,a===undefined?'(none)':a,b===undefined?'(none)':b])}}
console.log('Saved results: '+saved.note+' | KB then: '+saved.kb+' | KB now: '+kbSource);
if(!rows.length){console.log('No result changed. '+Object.keys(now).length+' personas checked.');process.exit(0)}
const clip=s=>String(s).length>160?String(s).slice(0,157)+'...':s;
console.log('\n'+rows.length+' change(s) for team review:\n');
for(const[p,f,a,b]of rows)console.log('- '+p+' | '+f+'\n    before: '+clip(a)+'\n    after:  '+clip(b));
console.log('\nNothing was accepted. After the team has reviewed the list, a deliberate step saves the new results:\n  node prototype/tests/accept_results.js --i-have-reviewed-the-changes --note "who reviewed and why"');
process.exit(1);
