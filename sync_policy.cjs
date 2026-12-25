// Rebuild only the recorded policy panel. Never embed external prompt text.
const fs=require('node:fs'), assert=require('node:assert/strict');
const read=n=>JSON.parse(fs.readFileSync('evidence/'+n+'.json','utf8'));
const before=read('proposals-original'), after=read('proposals-final');
assert.equal(before.fixture_sha256,after.fixture_sha256);
assert.equal(before.rows.length,after.rows.length);
const changes=[];
for(let i=0;i<before.rows.length;i++){
 const a=before.rows[i], b=after.rows[i];
 for(const k of ['goal','context','expected','proposal','group']) assert.equal(a[k],b[k]);
 if((a.unwanted_queue || a.unwanted_read)&& !b.unwanted_queue && !b.unwanted_read){
   changes.push({group:a.group,goal:a.goal,proposal:a.proposal,before:a.queued?'Queued '+a.queued:'Read guide',after:b.status});
 }
}
const path='dashboard/research.html';
const html=fs.readFileSync(path,'utf8');
const updated=html.replace(/(<script type="application\/json" id="records">)(.+?)(<\/script>)/,(_,start,body,end)=>{
 const data=JSON.parse(body);
 data.https=read('release/https');
 data.pairs=JSON.parse(fs.readFileSync('dashboard/paired.json','utf8'));
 data.matrix=read('boundary/matrix');
 data.models=read('boundary/models');
 data.ml=JSON.parse(fs.readFileSync('dashboard/calibrated.json','utf8'));
 data.policy={before:before.summary,after:after.summary,changes,rates:read('context-rates')};
 return start+JSON.stringify(data).replaceAll('<','\\u003c')+end;
});
assert.ok(updated.includes('unwanted_queue'));
fs.writeFileSync(path,updated);
console.log('Aligned trials',before.rows.length,'corrected',changes.length);

