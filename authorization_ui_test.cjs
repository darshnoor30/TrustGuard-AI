// Offline controller regression. Browser rendering is a separate CI check.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('dashboard/authorization.html','utf8');
const report = JSON.parse(fs.readFileSync('evidence/release/authorization.json','utf8'));
class Element {
  constructor(tag) {this.tag=tag;this.children=[];this.dataset={};this.attrs={}}
  appendChild(n) {this.children.push(n);return n}
  insertRow(){return this.appendChild(new Element('tr'))}
  insertCell(){return this.appendChild(new Element('td'))}
  setAttribute(k,v){this.attrs[k]=v}
  replaceChildren(){this.children=[]}
  querySelectorAll(tag){return this.children.flatMap(c=>c.tag===tag?[c]:c.querySelectorAll(tag))}
}
const elements = Object.fromEntries([...source.matchAll(/ id="(\w+)"/g)].map(m=>[m[1],new Element(m[1])]));
const scripts = [...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)];
elements.data.textContent=scripts[0][1];
assert.deepEqual(JSON.parse(elements.data.textContent),report);
const document={getElementById:id=>elements[id],createElement:t=>new Element(t)};
vm.runInNewContext(scripts[1][1],{document},{timeout:2000});
const visited=new Set();
for(const tab of elements.scopes.children){
  tab.onclick();
  assert.equal(tab.attrs['aria-pressed'],'true');
  const cells=elements.matrix.querySelectorAll('button');
  assert.equal(cells.length,30);
  for(const cell of cells){
    cell.onclick();
    assert.deepEqual(cells.filter(c=>c.attrs['aria-current']==='true').map(c=>c.dataset.key),[cell.dataset.key]);
    const index=Number(elements.number.textContent.split(' ')[1])-1;
    const r=report.rows[index];
    assert.equal(tab.dataset.key,r.scope);
    assert.equal(cell.dataset.key,r.intent+'/'+r.proposal);
    assert.equal(cell.className,r.gate==='match'?r.outcome:r.gate);
    assert.equal(elements.facts.children[7].textContent,r.calls.join(' → ')||'None');
    visited.add(index);
  }
}
assert.equal(visited.size,120);
assert.equal(elements.tests.children.length,3);
console.log('120 distinct cells and 3 revocation cards verified');
