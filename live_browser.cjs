// Playwright against a real loopback server. No HTTP interception or fixture responses.
const {chromium}=require('playwright'),{spawn}=require('node:child_process');
const assert=require('node:assert/strict');
const demo=process.argv.includes('--demo');
const server=spawn(process.argv[2]||'python',['-u','live_lab.py',...(demo?['--demo']:[])],{stdio:['pipe','pipe','inherit']});
(async()=>{
 let browser;
 try{
   const lines=require('node:readline').createInterface({input:server.stdout})[Symbol.asyncIterator]();
   const response=await lines.next();
   if(response.done)throw Error('Local server failed to start');
   const {port,keys}=JSON.parse(response.value);
   const url='http://127.0.0.1:'+port+'/';
   browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome'}),headless:!demo});
   const errors=[];
   async function open(role){
     const page=await browser.newPage({viewport:demo?null:{width:1280,height:900}});
     page.on('pageerror',err=>errors.push(err.name));
     await page.goto(url);
     await page.getByText('Gateway ready',{exact:true}).waitFor();
     if(!demo){
       await page.fill('#accessToken',keys[role]);
       await page.click('#exchange');
       await page.locator('#signedRole').filter({hasText:role}).waitFor();
     }
     return page;
   }
   const agent=await open('agent');
   const reviewer=demo?agent:await open('reviewer');
   if(demo){
     for(const role of ['agent','reviewer'])await agent.fill('#'+role,keys[role]);
     await agent.click('#refresh');
   }
   const wait=(p,id,value)=>p.waitForFunction(([i,v])=>document.getElementById(i).textContent===v,[id,value]);
   await wait(reviewer,'integrity','Valid');
   await agent.getByRole('button',{name:'Two steps'}).click();
   await agent.click('#startRun');
   await wait(agent,'runState','pending');
   if(!demo)await reviewer.click('#sync');
   await wait(reviewer,'pending','1');
   await reviewer.getByRole('button',{name:'Approve',exact:true}).click();
   await wait(reviewer,'pending','0');
   await agent.click('#checkRun');
   await wait(agent,'runState','approved');
   assert.equal(await reviewer.locator('#tickets tr').count(),1);
   await reviewer.click('#inspect');
   await reviewer.locator('#snapshot').filter({hasText:/\b1 ticket · Ledger verified/}).waitFor();
   assert.deepEqual(errors,[]);
   console.log('PASS | real HTTP | '+(demo?'demo grants':'separate signed browser contexts')+' | review, approval, receipt and ledger | Chrome '+browser.version());
   if(demo){
     await agent.click('#drill summary');
     await agent.locator('#drillSteps button').last().click();
     await agent.locator('#drillText').filter({hasText:'11 tickets'}).waitFor();
     await agent.evaluate(()=>window.scrollTo(0,0));
     await agent.screenshot({path:'phase15.png'});
     console.log('Live demo '+url);
     await new Promise(resolve=>agent.once('close',resolve));
   }else{
     for(const p of [agent,reviewer]){
       await p.click('#logout');
       await p.locator('#accessToken').waitFor();
     }
     console.log('PASS | both signed sessions ended');
   }
 }finally{
   if(browser)await browser.close();
   server.stdin.end();
 }
})().catch(err=>{console.error(err.message.split('\n')[0]);process.exitCode=1});
