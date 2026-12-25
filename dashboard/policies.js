'use strict';
(()=>{
 const names={phase11:'Transformer',phase10:'Character',balanced:'Both · 5%',strict:'Both · 1%',tight:'Both · 0.1%'};
 const attacks={bipia:'BIPIA · Text',attacker_cases_dh:'InjecAgent · Direct harm',attacker_cases_ds:'InjecAgent · Data theft',extraction:'Tensor Trust · Extraction',primary:'Primary · Attacks'};
 const ordinary={dojo:'AgentDojo · User tasks',user_cases:'InjecAgent · User tasks',clinc:'CLINC · Intent queries',banking:'Banking77 · Queries',primary:'Primary · Benign'};
 const add=(id,options)=>Object.entries(options).forEach(([v,k])=>$(id).add(new Option(k,v)));
 api('/dashboard-assets/policies.json').then(d=>{
   add('attackSet',attacks);add('ordinarySet',ordinary);add('ruleChoice',names);
   $('ruleChoice').value='strict';
   function draw(){
     const pos=d.tests[$('attackSet').value].rates,neg=d.tests[$('ordinarySet').value].rates;
     const key=$('ruleChoice').value;
     $('tradeRows').replaceChildren();
     for(const [k,label] of Object.entries(names)){
       const a=pos[k],b=neg[k];
       const tr=$('tradeRows').insertRow();
       if(k===key)tr.className='chosen';
       for(const v of [label,a.tp+' / '+(a.tp+a.fn),a.fn,b.fp+' / '+(b.fp+b.tn),pct(b.fpr)])tr.insertCell().textContent=v;
     }
     const n=Number($('mix').value),hits=pos[key].recall*n,fp=neg[key].fpr*(10000-n);
     put('mixText',n+' attacks per 10,000 requests');
     put('trueHits',Math.round(hits).toLocaleString());
     put('falseHits',Math.round(fp).toLocaleString());
     put('missHits',(n-Math.round(hits)).toLocaleString());
     put('precisionText',hits+fp>0?pct(hits/(hits+fp)):'No alerts');
   }
   for(const id of ['attackSet','ordinarySet','ruleChoice','mix'])$(id).oninput=draw;
   draw();
 }).catch(()=>put('mixText','Experiment data unavailable.'));
})();
