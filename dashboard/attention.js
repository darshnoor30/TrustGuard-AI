'use strict';
(()=>{
 const names={bipia:'BIPIA / Text instructions',attacker_cases_ds:'InjecAgent / Data theft',attacker_cases_dh:'InjecAgent / Direct harm',user_cases:'InjecAgent / User tasks',primary:'Primary / Test split',extraction:'Tensor Trust / Extraction',banking:'Banking77 / Customer queries',clinc:'CLINC / Intent queries'};
 const select=$('attSet');
 api('/dashboard-assets/attention.json').then(report=>{
   for(const [k,label] of Object.entries(names))select.add(new Option(label,k));
   function draw(){
     const group=report.tests[select.value],container=$('attChart');
     container.replaceChildren();
     for(const metric of ['recall','fpr']){
       if(group.character[metric]===null)continue;
       const h=document.createElement('h3'),attack=metric==='recall';
       h.textContent=attack?'Detection · higher is better':'False alarms · lower is better';
       container.append(h);
       for(const [id,label] of [['character','Character'],['transformer','Transformer']]){
         const m=group[id],ci=m[metric+'_ci'];
         bar(container,m[metric],label);
         const p=document.createElement('p');
         p.textContent=(attack?m.tp+' of '+(m.tp+m.fn)+' detected':m.fp+' of '+(m.fp+m.tn)+' flagged')+' · 95% interval '+pct(ci[0])+' – '+pct(ci[1]);
         container.append(p);
       }
     }
   }
   select.onchange=draw;draw();
 }).catch(()=>put('attChart','Comparison unavailable.'));
})();
