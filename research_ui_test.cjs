const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const {resolve}=require('node:path');
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome'}),headless:true,args:['--disable-background-networking','--disable-component-update','--disable-sync']});
 try{
  const ctx=await browser.newContext({offline:true});
  const p=await ctx.newPage(),errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.goto(pathToFileURL(resolve('dashboard/research.html')).href);
  for(const width of [1366,390]){
   await p.setViewportSize({width,height:850});
   const check=async()=>assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   await p.locator('nav button').nth(0).click();
   assert.equal(await p.locator('tbody tr').count(),8);
   await p.click('#filter');assert.equal(await p.locator('tbody tr').count(),4);await check();
   await p.locator('nav button').nth(1).click();
   for(const v of ['prior','word','char']){
     await p.selectOption('#det',v);
     assert.equal(await p.locator('tbody tr').count(),6);
     assert.match(await p.locator('article').first().innerText(),/9,?081/);
     await check();
   }
   await p.locator('nav button').nth(2).click();
   for(const v of ['p50_ms','review_rps','p95_ms']){
     await p.selectOption('#metric',v);assert.equal(await p.locator('meter').count(),4);await check();
   }
   await p.locator('nav button').nth(3).click();
   for(const v of ['0','1','2']){
     await p.selectOption('#clients',v);assert.equal(await p.locator('tbody tr').count(),35);await check();
   }
   await p.locator('nav button').nth(4).click();
   await p.selectOption('#subset','prior');
   assert.equal(await p.locator('section').first().locator('tbody tr').count(),4);
   await p.selectOption('#subset','contrast');
   assert.equal(await p.locator('section').first().locator('tbody tr').count(),19);
   await check();
   await p.locator('nav button').nth(5).click();
   await p.selectOption('#permission','guide_then_maintenance');
   assert.equal(await p.locator('section').first().locator('tbody tr').count(),5);
   await check();
   await p.locator('nav button').nth(6).click();
   await p.selectOption('#mlSet','pa');
   assert.equal(await p.locator('section').first().locator('tbody tr').count(),6);
   await check();
   await p.locator('nav button').nth(7).click();
   await p.selectOption('#benchmark','paired');
   assert.equal(await p.locator('section').first().locator('tbody tr').count(),5);
   await check();
   console.log('PASS width',width);
  }
  const [d]=await Promise.all([p.waitForEvent('download'),p.click('#save')]);
  const report=JSON.parse(require('node:fs').readFileSync(await d.path(),'utf8'));
  assert.equal(report.after.matched,4);assert.equal(report.before.matched,1);
  assert.deepEqual(errors,[]);console.log('PASS JSON export and page errors');
 } finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});

