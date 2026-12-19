// Loads the pure blocks (config, KB data, quiz content, text libraries, engine, personas) from index.html. No browser needed.
const fs=require('fs'),vm=require('vm'),path=require('path');
const html=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8');
const a=html.indexOf('/*CONFIG:BEGIN*/'),b=html.indexOf('/*SAMPLES:END*/');
if(a<0||b<0)throw new Error('block markers not found');
const code=html.slice(a,b)+'\n;({Engine,FIXED,fixedReport,PERSONAS,personaInput,personaRun,quizVec,QITEMS,TBX,KB,AN,EXL,HELPLINE,AO})';
module.exports=vm.runInNewContext(code,{console});
