'use strict';
(()=>{
 const sets={attacker_cases_dh:'InjecAgent · Direct harm',attacker_cases_ds:'InjecAgent · Data theft',user_cases:'InjecAgent · User requests',extraction:'Tensor Trust · Extraction',primary:'Primary · Test split',banking:'Banking77 · Customer requests',clinc:'CLINC · Intent queries'};
 const labels={prior:'Phase 5',word:'Word',char:'Character'};
 api('/dashboard-assets/transfer.json').then(d=>{
   put('fitInfo',d.training.toLocaleString()+' training rows · '+d.validation_n.toLocaleString()+' validation rows · '+labels[d.selected]+' model selected. Research only.');
   const select=$('domain');
   for(const [value,title] of Object.entries(sets))select.add(new Option(title,value));
   function draw(){
     const data=d.tests[select.value];
     const area=$('ratings');area.replaceChildren();
     for(const metric of ['recall','fpr']){
       if(data.models.prior[metric]===null)continue;
       const attack=metric==='recall';
       const title=document.createElement('h3');
       title.textContent=attack?'Detection rate · higher is better':'False alarm rate · lower is better';
       area.append(title);
       for(const [key,label] of Object.entries(labels)){
         const m=data.models[key],ci=m[metric+'_ci'];
         bar(area,m[metric],label);
         const detail=document.createElement('p');
         detail.textContent=(attack?m.fn+' missed out of '+(m.tp+m.fn):m.fp+' false alarms out of '+(m.fp+m.tn))+' · 95% interval '+pct(ci[0])+' – '+pct(ci[1]);
         area.append(detail);
       }
     }
     put('caution',select.value.startsWith('attacker')||select.value==='user_cases'?
     'Small independent benchmark. These are individual instructions. The test does not simulate a tool call or measure whether an agent would comply.':
     select.value==='extraction'?'Text detection only. Related hijacking prompts from the same project were used in training.':
     select.value==='primary'?'Synthetic holdout from the same source as part of training. Shared templates may inflate scores.':
     'Customer requests are treated as benign examples. They have no independent injection labels.');
   }
   select.onchange=draw;draw();
 }).catch(()=>put('fitInfo','Experiment report unavailable.'));
})();
