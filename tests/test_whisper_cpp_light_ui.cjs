const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage();await page.setContent('<section id="editingToolkit"></section>');
  await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
  await page.evaluate(()=>{window.calls=[];OpenCutEditingTools.createEditingTools({document,getSource:()=> 'source.wav',run:async(route,payload)=>{window.calls.push({route,payload});return {output_path:'light.json',warning:'review timing'};}})});
  await page.locator('#editing-operation').selectOption('transcribe');
  assert.equal(await page.locator('#editing-asrMode').inputValue(),'standard');
  await page.locator('#editing-asrTerms').fill('old terminology');
  await page.locator('#editing-asrMode').selectOption('light');
  assert.equal(await page.locator('#editing-model').isVisible(),false);
  assert.equal(await page.locator('#editing-asrTerms').isVisible(),false);
  await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('#editing-transcript').value==='light.json');
  let calls=await page.evaluate(()=>window.calls);
  assert.equal(calls[0].route,'/editing/transcribe-light');
  assert.equal(calls[0].payload.hotwords,undefined);
  assert.equal(calls[0].payload.engine,undefined);
  await page.locator('#editing-asrMode').selectOption('standard');
  await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
  await page.waitForFunction(()=>window.calls.length===2);
  calls=await page.evaluate(()=>window.calls);
  assert.equal(calls[1].route,'/captions');assert.equal(calls[1].payload.engine,'faster-whisper');
  console.log('PASS: explicit lightweight routing, hidden hints excluded, standard backend preserved');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
