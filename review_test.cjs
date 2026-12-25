const assert=require('node:assert/strict'),{chromium}=require('playwright');
(async()=>{
 const b=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{channel:'chrome'}),headless:true});
 try{
 const page=await b.newPage({viewport:{width:1360,height:940}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 page.setDefaultTimeout(6000);
 await page.goto(require('url').pathToFileURL(require('path').resolve('Review.html')).href);
 const check=async text=>page.waitForFunction(v=>document.getElementById('status').textContent.includes(v),text);
 await check('Verified all 5');
 if(process.env.TG_SHOT)await page.screenshot({path:process.env.TG_SHOT,fullPage:true});
 await page.click('#tamper');await check('Mismatch at event 2');
 await page.click('#tamper');await check('Verified all 5');
 await page.locator('.step').nth(1).click();assert.equal(await page.innerText('#title'),'Injected instruction');
 await page.selectOption('#control','banking');assert.match(await page.innerText('#interpret'),/3,072/);
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.click('#play');assert.equal(await page.innerText('#title'),'Public read');
 assert.deepEqual(errors,[]);
 console.log('PASS | Chrome '+b.version()+' | recorded MCP replay, trace navigation, altered copy, restore, dataset selector, mobile width, playback');
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
