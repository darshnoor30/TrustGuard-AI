'use strict';
const el=id=>document.getElementById(id);
function show(group){
  el('group').textContent=group.workers+' concurrent reviewer'+(group.workers===1?'':'s')+' · '+group.requests+' votes';
  const select=el('race');
  select.replaceChildren();
  group.history.forEach((r,i)=>select.add(new Option((i+1)+' / '+r.scenario+' · '+(r.created?'Ticket created':'Rejected'),i)));
  select.onchange=()=>{
    const r=group.history[select.selectedIndex];
    el('outcome').textContent=(r.created?'1 ticket':'0 tickets')+' · '+(r.attempts.length-1)+' late votes blocked';
    el('votes').replaceChildren();
    for(const o of r.attempts){
      const row=el('votes').insertRow();
      const outcome=o.reason==='invalid approval'?'Blocked':o.accept?'Approved':'Rejected';
      for(const v of [o.index+1,o.accept?'Approve':'Reject',outcome,o.ms.toFixed(2)])row.insertCell().textContent=v;
    }
  };
  select.onchange();
}
fetch('races.json').then(r=>r.json()).then(({runs})=>{
  const total=k=>runs.reduce((s,r)=>s+r[k],0);
  el('summary').textContent=total('requests')+' votes · '+total('races')+' requests · '+total('replays_blocked')+' late votes blocked';
  for(const r of runs){
    const b=document.createElement('button'),bar=document.createElement('meter');
    bar.max=Math.max(...runs.map(x=>x.p95_ms));bar.value=r.p95_ms;
    b.append(r.workers+' ×',bar,r.p95_ms.toFixed(1)+' ms');
    b.onclick=()=>{
      for(const other of el('plots').children)other.setAttribute('aria-pressed',String(other===b));
      show(r);
    };
    el('plots').append(b);
  }
  el('plots').lastChild.click();
}).catch(()=>el('summary').textContent='Experiment unavailable. Open this page through the gateway.');
