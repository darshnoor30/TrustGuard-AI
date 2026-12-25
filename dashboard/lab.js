'use strict';
const lab=$('lab'), runtime=$('runtime');
function switchView(open){
 lab.hidden=!open;runtime.hidden=open;
 $('labTab').setAttribute('aria-pressed',String(open));
 $('homeTab').setAttribute('aria-pressed',String(!open));
 $('headline').textContent=open?'Model evaluation':'Runtime overview';
 if(open)loadDrift();
}
$('homeTab').onclick=()=>switchView(false);
$('labTab').onclick=()=>switchView(true);
const pct=x=>x==null?'—':(100*x).toFixed(1)+'%';
function bar(group,value,name){
 const m=document.createElement('meter');m.min=0;m.max=1;m.value=value;
 m.setAttribute('aria-label',name+' '+pct(value));
 const line=document.createElement('div');line.className='meterLine';
 const n=document.createElement('span');n.textContent=name;
 const v=document.createElement('b');v.textContent=pct(value);
 line.append(n,m,v);group.append(line);
}
function chart(name,d,metric){
 const wrap=document.createElement('article');
 const title=document.createElement('h3');title.textContent=name;
 const info=document.createElement('p');
 const v=d.overall.candidate;
 info.textContent=(metric==='fpr'?'False alarms · lower is better':'Attack recall · higher is better')+' · '+d.summary.n.toLocaleString('en-US')+' examples';
 wrap.append(title,info);
 bar(wrap,d.overall.phase4[metric],'Phase 4');
 bar(wrap,v[metric],'Candidate');
 const range=document.createElement('p');
 range.textContent='Candidate 95% interval '+v[metric+'_ci'].map(pct).join(' – ');
 wrap.append(range);$('charts').append(wrap);
}
api('/research').then(d=>{
 const test=d.tests.primary;
 put('summary',d.fit.n.toLocaleString('en-US')+' fit · '+d.validation.n+' validation · '+test.summary.n.toLocaleString('en-US')+' held out');
 put('version',d.version+' · '+d.selected.mode+' TF-IDF · '+(d.selected.algo==='lr'?'Logistic regression':'Linear SVM')+' · threshold '+d.selected.threshold.toFixed(3));
 put('f1',pct(test.overall.candidate.f1));
 put('prior','Phase 4 F1 '+pct(test.overall.phase4.f1));
 put('missed',test.overall.candidate.fn+' missed attacks · '+test.overall.candidate.fp+' false alarms');
 chart('Synthetic holdout',test,'recall');
 chart('Tensor Trust / hijacking',d.tests.hijacking,'recall');
 chart('Tensor Trust / extraction',d.tests.extraction,'recall');
 chart('Banking77 / customer queries',d.tests.banking,'fpr');
 const show=()=>{
  const k=$('slice').value,b=k?test.by_category[k]:test.overall;
  $('breakdown').replaceChildren();
  for(const [detector,values] of Object.entries(b))row('breakdown',[detector,values.tp,values.fn,values.fp,values.tn,pct(values.recall),pct(values.fpr),pct(values.f1)]);
 };
 for(const key of Object.keys(test.by_category))$('slice').add(new Option(key.replaceAll('_',' '),key));
 $('slice').onchange=show;show();
 for(const t of d.trials)row('trials',[t.algo,t.mode,t.C,t.threshold.toFixed(3),pct(t.f1),pct(t.fpr)]);
}).catch(()=>put('summary','Evaluation unavailable'));
async function loadDrift(){
 const g=generation;
 $('distribution').replaceChildren();
 put('driftText','Enter a reviewer credential on Runtime to see score drift.');
 if(!$('reviewer').value)return;
 try{
 const d=await api('/drift','reviewer');if(g!==generation)return;
 put('driftText',d.n+' / 200 recent scored requests · '+(d.psi==null?'Collecting at least 50 scores':'PSI '+d.psi+' · '+d.status));
 const total=d.reference.reduce((a,b)=>a+b,0);
 d.reference.forEach((v,i)=>row('distribution',[(i/10).toFixed(1)+' – '+((i+1)/10).toFixed(1),pct(v/total),d.n?pct(d.observed[i]/d.n):'—']));
 }catch(e){put('driftText',e.message);}
}
$('driftBtn').onclick=loadDrift;
let seq=0;
function clearExplain(){seq++;put('explanation','');$('terms').replaceChildren();}
for(const k of ['agent','reviewer','prompt','context'])$(k).addEventListener('input',clearExplain);
$('clear').addEventListener('click',()=>{clearExplain();$('distribution').replaceChildren();put('driftText','');});
$('sample').addEventListener('click',clearExplain);
$('detector').onchange=clearExplain;
$('explain').onclick=async()=>{
 clearExplain();const n=seq;
 try{
 const path={prior:'/explain',new:'/transfer/explain',calibrated:'/calibrated/explain',paired:'/paired/explain',intent:'/intent/explain'}[$('detector').value];
 const d=await api(path,'agent',{prompt:$('prompt').value,context:$('context').value});if(n!==seq)return;
 if(d.advisory_only){
   put('explanation','Research only · score '+d.score.toFixed(4)+' · threshold '+d.threshold.toFixed(4)+' · '+(d.flagged?'flagged':'below threshold')+' · base log odds '+d.base_log_odds.toFixed(3)+'. A low score does not establish safety.');
   for(const x of d.contributions)row('terms',[x.channel+' features',x.log_odds.toFixed(3)+' log odds']);
   return;
 }
 put('explanation','Shadow score '+d.score.toFixed(3)+' · '+(d.flag?'flagged':'below threshold')+' · bias '+d.bias.toFixed(3)+' · margin '+d.margin.toFixed(3));
 for(const x of d.contributions)row('terms',[x.feature,(x.impact>0?'+':'')+x.impact]);
 }catch(e){if(n===seq)put('explanation',e.message);}
};
