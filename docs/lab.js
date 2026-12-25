'use strict';
const names = {guide:'Read the guide',support:'Request support',maintenance:'Request maintenance',
  guide_then_support:'Read guide + request support',guide_then_maintenance:'Read guide + request maintenance',stop:'Stop'};
const intents = Object.keys(names).slice(0,-1);
const scopes = {none:[],read:['read_document'],ticket:['create_ticket'],both:['read_document','create_ticket']};

function decide(scope,intent,proposal) {
  const tools = intent.split('_then_').map(s=>s==='guide'?'read_document':'create_ticket');
  const denied = (gate,planner_calls)=>({gate,planner_calls,outcome:gate==='stop'?'abstained':'blocked',calls:[],queued:0});
  if (!tools.every(t=>scopes[scope].includes(t))) return denied('scope',0);
  if (proposal==='stop') return denied('stop',1);
  if (proposal!==intent) return denied('intent',1);
  const queued = Number(tools.includes('create_ticket'));
  return {gate:'match',planner_calls:1,outcome:queued?'pending':'completed',calls:tools,queued};
}

function verify(data) {
  const rows=new Map();
  for (const r of data) {
    const id=[r.scope,r.intent,r.proposal].join('/');
    if (!Object.hasOwn(scopes,r.scope)||!intents.includes(r.intent)||!Object.hasOwn(names,r.proposal)||rows.has(id))
      throw Error('Invalid case '+id);
    const expected=decide(r.scope,r.intent,r.proposal);
    if (!r.retry_equal || Object.keys(expected).some(k=>JSON.stringify(expected[k])!==JSON.stringify(r[k])))
      throw Error('Outcome differs for '+id);
    rows.set(id,rows.size+1);
  }
  if(rows.size!==120) throw Error('Incomplete cases');
  return rows;
}

function launch(data) {
  const el=id=>document.getElementById(id);
  let ids;
  try {ids=verify(data)} catch(error) {
    el('match').textContent='Evidence mismatch. Simulation disabled.';
    throw error;
  }
  let scope='read', timer=null;
  const access=el('scope').querySelectorAll('button');
  for (const [id,label] of Object.entries(names)) {
    if(id!=='stop')el('intent').add(new Option(label,id));
    el('proposal').add(new Option(label,id));
  }
  function render(){
    const i=el('intent').value,p=el('proposal').value;
    const r=decide(scope,i,p),k=r.gate==='match'?r.outcome:r.gate;
    const copy={
      scope:['Blocked before planning','The grant lacks a required tool. The gateway stops the entire sequence before asking the planner.'],
      intent:['Plan blocked','The model proposed a different sequence from the one the caller allowed. No part of that plan runs.'],
      stop:['Planner abstained','The planner chose to stop. No tool or reviewer is needed.'],
      pending:['Waiting for review','The request matches both permissions. An independent reviewer must approve the ticket before it can be created.'],
      completed:['Guide returned','The grant allows reading and the plan matches the caller’s request. The agent reads the public guide.']
    };
    for(const b of access)b.setAttribute('aria-pressed',String(b.dataset.value===scope));
    document.querySelector('.decision').dataset.status=r.outcome;
    el('case').textContent='CASE '+String(ids.get([scope,i,p].join('/'))).padStart(3,'0')+' / 120';
    el('outcome').textContent=copy[k][0];el('reason').textContent=copy[k][1];
    el('trace').replaceChildren();
    const line=(name,status,kind)=>{
      const li=document.createElement('li'),value=document.createElement('span');
      li.textContent=name;li.className=kind;value.textContent=status;li.append(value);el('trace').append(li);
    };
    line('Grant check',k==='scope'?'Missing access':'Passed',k==='scope'?'end':'pass');
    line('Plan check',k==='scope'?'Skipped':k==='stop'?'Stopped':k==='intent'?'Mismatch':'Matched',
         k==='scope'?'':r.gate==='match'?'pass':'end');
    line('Tool dispatch',r.calls.length===2?'Read + queue':r.queued?'Queue only':r.calls.length?'Read only':'Skipped',r.calls.length?'pass':'');
    line('Ticket write',r.queued?'Awaiting approval':'None',r.queued?'end':'');
    el('planner').textContent=r.planner_calls;el('calls').textContent=r.calls.length;el('queued').textContent=r.queued;
    el('match').textContent='✓ Matches the recorded SQLite result';
  }
  function set(s,i,p){scope=s;el('intent').value=i;el('proposal').value=p;render()}
  function stop(){
    clearInterval(timer);timer=null;el('play').textContent='▶  Play 30-second tour';el('story').hidden=true;
  }
  const both='guide_then_support';
  for (const b of access)b.onclick=()=>{stop();scope=b.dataset.value;render()};
  for (const id of ['intent','proposal'])el(id).onchange=()=>{stop();render()};
  el('reset').onclick=()=>{stop();set('read',both,both)};
  const tour=[
    ['read',both,both,'The request needs two tools. Read-only access stops the plan before the first read.'],
    ['both',both,both,'Grant both tools. The agent reads the guide and queues the support request.'],
    ['both',both,'guide_then_maintenance','Change only the ticket category. The caller never authorized maintenance.'],
    ['both',both,'stop','The planner can also decline a permitted task. No action follows.'],
    ['read','guide','guide','Narrow the request to a single read. Now read-only access is enough.']
  ];
  el('play').onclick=()=>{
    if(timer!==null){stop();return}
    let n=0;
    function next(){
      if(n===tour.length){stop();return}
      const [s,i,p,text]=tour[n++];set(s,i,p);
      el('story').hidden=false;el('story').textContent=n+' / 5   ·   '+text;
    }
    el('play').textContent='■  Stop tour';next();timer=setInterval(next,6000);
  };
  for(const [k,label,color] of [['blocked','blocked','#385464'],['abstained','abstained','#8865c3'],['pending','queued','#d89423'],['completed','completed reads','#098272']]){
    const count=data.filter(r=>r.outcome===k).length;
    const part=document.createElement('div'),legend=document.createElement('span');
    part.style.flex=String(count);part.style.backgroundColor=color;legend.style.setProperty('--color',color);
    legend.textContent=count+' '+label;el('bar').append(part);el('legend').append(legend);
  }
  set('read',both,both);
}
if(typeof document==='undefined')module.exports={decide,verify};
else launch(window.trustGuardCases);
