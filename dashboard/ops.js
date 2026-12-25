'use strict';
(()=>{
 let epoch=0, role=null;
 const wipe=()=>{epoch++;$('restoreTime').hidden=true;put('restoreTime','');put('snapshot','Reviewer or auditor access required');};
 $('clear').addEventListener('click',wipe);
 $('reviewer').addEventListener('input',wipe);
 $('inspect').onclick=async()=>{
   const current=++epoch;
   try{
     const d=await api('/operations','reviewer');
     if(current===epoch){
       $('restoreTime').hidden=!d.restored_at;
       put('restoreTime',d.restored_at?'Last managed restore · '+new Date(d.restored_at*1000).toLocaleString():'');
     }
     if(current===epoch)put('snapshot',[d.requests+' requests',d.mean_ms+' ms mean',d.client_errors+(d.client_errors===1?' client error':' client errors'),d.server_errors+(d.server_errors===1?' server error':' server errors'),d.tickets+(d.tickets===1?' ticket':' tickets'),d.history_intact?'Ledger verified':'Ledger warning'].join(' · '));
   }catch(e){if(current===epoch)put('snapshot',e.message);}
 };
 $('exchange').onclick=async()=>{
   $('exchange').disabled=true;
   const t=$('accessToken').value.trim();
   $('accessToken').value='';
   try{
     const r=await fetch('/sessions',{method:'POST',headers:{Authorization:'Bearer '+t},redirect:'error'});
     if(!r.ok)throw Error();
     const s=await r.json();
     role=s.role;
     $(role==='agent'?'agent':'reviewer').value=s.token;
     $('exchange').hidden=$('tokenBox').hidden=true;
     $('logout').hidden=false;
     $('sync').hidden=role!=='reviewer';
     $('ops').hidden=role==='agent';
     put('signedRole',role+' · expires '+new Date(s.expires_at*1000).toLocaleTimeString());
     setTimeout(()=>location.reload(),Math.max(0,s.expires_at*1000-Date.now()));
     if(role==='reviewer')await refresh();
     else if(role==='auditor')$('inspect').click();
     else put('message','Submit an agent goal. A separate reviewer can resolve pending requests.');
   }catch{put('signedRole','Access denied. Use a fresh token.');}
   finally{$('exchange').disabled=false;}
 };
 $('sync').onclick=refresh;
 $('logout').onclick=async()=>{
   const token=$(role==='agent'?'agent':'reviewer').value;
   try{
     const r=await fetch('/sessions/current',{method:'DELETE',headers:{Authorization:'Bearer '+token},redirect:'error'});
     if(!r.ok&&r.status!==401)throw Error();
     $('clear').click();location.reload();
   }catch{put('signedRole','Revocation unconfirmed. Retry sign-out.');}
 };
 api('/health').then(d=>{
   const signed=d.auth==='signed';
   document.querySelector('.access').hidden=signed;
   $('identity').hidden=!signed;
   $('ops').hidden=signed;
   put('backend',d.storage.toUpperCase()+' / '+d.tenant);
   if(signed){
     put('message','Sign in with a single-use access token.');
     document.querySelector('main small').textContent='GOVERNANCE / '+d.tenant.toUpperCase();
   }
 }).catch(()=>put('message','Cannot load identity configuration.'));
})();
