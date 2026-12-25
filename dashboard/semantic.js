'use strict';
(()=>{
 $('detector').add(new Option('Phase 13 · Intent features','intent'));
 const options={agentdojo:'AgentDojo · All four domains',banking_tasks:'AgentDojo · Banking',slack_tasks:'AgentDojo · Slack',travel_tasks:'AgentDojo · Travel',workspace_tasks:'AgentDojo · Workspace',primary:'Primary holdout',attacker_cases_dh:'InjecAgent · Direct harm',attacker_cases_ds:'InjecAgent · Data theft',user_cases:'InjecAgent · User tasks',bipia:'BIPIA · Text',extraction:'Tensor Trust · Extraction',banking:'Banking77',clinc:'CLINC'};
 api('/dashboard-assets/semantic.json').then(data=>{
   const select=$('intentSet');
   for(const [id,name] of Object.entries(options))select.add(new Option(name,id));
   put('intentTraining',data.retained.toLocaleString()+' pretraining queries · '+data.labels+' intent categories · Same '+data.train.toLocaleString()+' security training examples for both detectors.');
   function draw(){
     const group=data.tests[select.value];
     $('intentRows').replaceChildren();
     for(const [key,label] of [['lexical','Words only'],['semantic','Words + intent']]){
       const m=group[key];
       const positive=m.tp+m.fn,negative=m.fp+m.tn;
       row('intentRows',[label,positive?m.tp:'—',positive?m.fn:'—',negative?m.fp:'—',negative?m.tn:'—']);
     }
     const fmt=x=>x>0?'+'+x:String(x);
     put('intentSummary',group.n+' texts · Change with intent features: '+fmt(group.semantic.tp-group.lexical.tp)+' detections, '+fmt(group.semantic.fp-group.lexical.fp)+' false alarms.');
   }
   select.onchange=draw;draw();
 }).catch(()=>put('intentTraining','Comparison unavailable.'));
})();
