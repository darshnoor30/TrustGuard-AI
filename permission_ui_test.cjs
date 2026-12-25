// Test the dashboard controller in memory without a browser or network.
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
const nodes=new Map(),calls=[],buttons=Array.from({length:5},()=>({}));
function element(){
 const listeners={};
 return {value:'',addEventListener(k,fn){(listeners[k]??=[]).push(fn)},
  emit(k){for(const f of listeners[k]||[]) f()},append(){},replaceChildren(){}};
}
function $(k){if(!nodes.has(k))nodes.set(k,element());return nodes.get(k)}
const env={$,put:(k,v)=>$(k).textContent=v,clearTimeout,crypto:require('node:crypto').webcrypto,
 document:{querySelectorAll:()=>buttons,createElement:element},
 fetch:async()=>({json:async()=>({planner:'local',engine:'native'})}),
 api:async(path,role,body)=>{
   calls.push({...body});
   if(calls.length===1)throw Error('Connection interrupted');
   return {status:'blocked',reason:'Mismatch',run_id:body.request_id,trace:[],steps:[]};
 }};
vm.runInNewContext(fs.readFileSync('dashboard/agent.js','utf8'),env);
(async()=>{
 $('agent').value='synthetic';
 buttons[0].onclick();
 assert.equal($('authorizedIntent').value,'guide_then_support');
 await $('startRun').onclick();
 await $('startRun').onclick();
 assert.deepEqual(calls[0],calls[1]);
 $('goal').value='Read the public guide';
 $('goal').emit('input');
 assert.equal($('authorizedIntent').value,'guide');
 await $('startRun').onclick();
 assert.notEqual(calls[1].request_id,calls[2].request_id);
 assert.equal(calls[2].authorized_intent,'guide');
 buttons[1].onclick();
 $('agent').emit('input');
 assert.equal($('authorizedIntent').value,'guide');
 console.log('PASS controller permissions, retry identity and reset');
})().catch(e=>{console.error(e);process.exitCode=1});
