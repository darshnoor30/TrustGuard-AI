'use strict';
(()=>{
 const buttons=Array.from(document.querySelectorAll('#drillSteps button'));
 let selected=0, evidence;
 function draw(i){
   selected=i;
   buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(j===i)));
   if(!evidence)return;
   const d=evidence;
   put('drillText',[
     'A test worker stopped between inserting the ticket and committing the transaction. The surviving worker found '+d.partial_tickets+' partial tickets.',
     'Retrying the interrupted approval committed '+d.retry_commits+' ticket. The next retry was '+(d.duplicate_retry_blocked?'blocked':'allowed')+'. Two workers also submitted '+d.concurrent_votes+' votes across '+d.races+' approval races.',
     'The restored database contained '+d.restored_tickets+' tickets. Recovery closed '+d.invalidated_pending+' pending approval. Ledger verification '+(d.ledger_valid?'passed':'failed')+'. Old credentials '+(d.old_grant_rejected&&d.pre_restore_token_rejected?'were rejected.':'require investigation.')
   ][i]);
 }
 buttons.forEach((b,i)=>b.onclick=()=>draw(i));
 api('/dashboard-assets/recovery.json').then(data=>{evidence=data;draw(selected);}).catch(()=>put('drillText','Evidence unavailable.'));
})();
