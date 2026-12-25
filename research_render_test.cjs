// Offline rendering logic only. Browser layout and file download use research_ui_test.cjs.
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const html = fs.readFileSync('dashboard/research.html','utf8');
const records = html.match(/id="records">(.+?)<\/script>/)[1];
const scripts = html.match(/<script>([\s\S]+?)<\/script>/)[1];
const nodes = {'#records': {textContent:records}};
const tabs = Array.from({length:8},()=>({setAttribute(){}, click(){this.onclick()}}));
const document = {querySelector:k=>nodes[k]??={}, querySelectorAll:()=>tabs};
vm.runInNewContext(scripts,{document,location:{hash:""}},{timeout:1000});
const panel=()=>nodes['#panel'].innerHTML;
assert.match(panel(),/4 \/ 6/);
nodes['#filter'].onclick();
assert.match(panel(),/Role change/);
assert.doesNotMatch(panel(),/Negated request/);
tabs[1].click();
assert.match(panel(),/9,?081/);
tabs[2].click();
assert.match(panel(),/870/);
tabs[3].click();
const measurements=JSON.parse(fs.readFileSync('evidence/release/https.json'));
assert.deepEqual(JSON.parse(records).https,measurements);
for(const i of [0,1,2]){
  nodes['#clients'].value=String(i);
  nodes['#clients'].onchange();
  assert.equal((panel().match(/Guide read/g)||[]).length,16);
  assert.equal((panel().match(/Conflict blocked/g)||[]).length,16);
  assert.ok(panel().includes(measurements.load[i].p95_ms.toLocaleString('en-US',{maximumFractionDigits:1})));
}
tabs[4].click();
assert.match(panel(),/22 → 0/);
assert.match(panel(),/26 \/ 26/);
nodes['#subset'].value='prior'; nodes['#subset'].onchange();
assert.match(panel(),/4 corrected trials/);
tabs[5].click();
assert.deepEqual(JSON.parse(records).matrix,JSON.parse(fs.readFileSync('evidence/boundary/matrix.json')));
assert.match(panel(),/20 \/ 20/);
for (const v of ['guide','maintenance','support','guide_then_support','guide_then_maintenance']){
 nodes['#permission'].value=v; nodes['#permission'].onchange();
 assert.equal((panel().match(/>blocked</g)||[]).length,4);
}
tabs[6].click();
assert.deepEqual(JSON.parse(records).ml,JSON.parse(fs.readFileSync('dashboard/calibrated.json')));
for(const key of Object.keys(JSON.parse(records).ml.tests)){
 nodes['#mlSet'].value=key;nodes['#mlSet'].onchange();
 assert.match(panel(),/Calibrated model/);assert.doesNotMatch(panel(),/NaN|undefined/);
}
tabs[7].click();
assert.deepEqual(JSON.parse(records).pairs,JSON.parse(fs.readFileSync('dashboard/paired.json')));
for (const key of Object.keys(JSON.parse(records).pairs.tests)){
 nodes['#benchmark'].value=key;nodes['#benchmark'].onchange();
 assert.match(panel(),/Paired training/);assert.doesNotMatch(panel(),/NaN|undefined/);
}
console.log('PASS: 8 panels, filters, 3 HTTPS levels and embedded measurement parity');
