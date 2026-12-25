'use strict';
(()=>{
 const button=$('recheck');
 async function check(){
  button.disabled=true;
  put('readyHeading','Checking gateway…');
  $('liveDetails').replaceChildren();
  put('readyNote','');
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),12000);
  try{
   const [health,ready]=await Promise.all(['/health','/ready'].map(p=>fetch(p,{cache:'no-store',signal:controller.signal})));
   if(!health.ok)throw Error();
   const h=await health.json();
   for(const [title,value] of [
    ['Identity',h.auth==='signed'?'Signed sessions':'Demo grants'],
    ['Storage',h.storage==='sqlite'?'SQLite':'PostgreSQL'],
    ['Planner',h.planner==='local'?'Local classifier':'Ollama'],
    ['Workspace',h.tenant]]){
    const wrap=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=title;dd.textContent=value;wrap.append(dt,dd);$('liveDetails').append(wrap);
   }
   if(!ready.ok||(await ready.json()).ready!==true)throw Error();
   put('readyHeading','Gateway ready');
   put('readyNote','Checked '+new Date().toLocaleTimeString()+' · Signed journal head and model availability only. '+(h.planner==='ollama'?'Model inventory checked. Inference requires a separate test.':'Local mode uses no live LLM.'));
  }catch{
   put('readyHeading','Readiness unconfirmed');
   put('readyNote','Check storage, model configuration and gateway connectivity before running an agent.');
  }finally{clearTimeout(timer);button.disabled=false;}
 }
 button.onclick=check;check();
})();
