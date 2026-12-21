#!/usr/bin/env node
// Saves the current persona results as the new reference. Run only after the team has reviewed the list from regress.js.
const fs=require('fs'),path=require('path');
const {collect,kbSource}=require('./results_lib.js');
const args=process.argv.slice(2);
if(!args.includes('--i-have-reviewed-the-changes')){console.log('Refusing to save. Run regress.js, have the team review the list, then run:\n  node prototype/tests/accept_results.js --i-have-reviewed-the-changes --note "who reviewed and why"');process.exit(2)}
const i=args.indexOf('--note'),note=i>=0?args[i+1]:'';
if(!note){console.log('A --note is required (who reviewed, and why the change is right).');process.exit(2)}
fs.writeFileSync(path.join(__dirname,'saved_results.json'),JSON.stringify({note,kb:kbSource,savedOn:new Date().toISOString().slice(0,10),results:collect()},null,1)+'\n');
console.log('Saved new reference results ('+note+').');
