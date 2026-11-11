const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage();await page.setContent('<section id="editingToolkit"></section>');
  await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
  await page.evaluate(()=>{window.calls=[];OpenCutEditingTools.createEditingTools({document,getSource:()=> 'portrait.mp4',run:async(route,payload)=>{
   window.calls.push({route,payload});if(route==='/editing/person-matte')return {output_path:'person.mov',mask_path:'mask.png',poster_path:'preview.png',raw_mask_path:'raw.png',raw_poster_path:'raw-preview.png',cleanup:'largest',warning:'review alpha'};
   if(route==='/editing/rife-preview')return {output_path:'smooth.mp4',backend:'rife_cli',neural_interpolation:true};
   return {verification_status:'verified',output_path:'placed.fcproj',placed_clip:42};}})});
  await page.locator('#editing-operation').selectOption('person-matte');
  assert.equal(await page.locator('#editing-matteCleanup').inputValue(),'off');
  await page.locator('#editing-matteCleanup').selectOption('largest');
  assert.equal(await page.locator('#editing-matteTemporal').inputValue(),'off');
  await page.locator('#editing-matteTemporal').selectOption('motion');
  await page.locator('#editing-duration').fill('1');await page.locator('#editing-start').fill('2');
  await page.locator('#editing-project').fill('original.fcproj');
  await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
  const place=page.getByRole('button',{name:'إدراج في نسخة مشروع FilmCraft على مسار جديد',exact:true});await place.waitFor();
  let calls=await page.evaluate(()=>window.calls);
  assert.equal(calls.length,1);assert.equal(calls[0].route,'/editing/person-matte');
  assert.equal(calls[0].payload.start,2);assert.equal(calls[0].payload.duration,1);assert.equal(calls[0].payload.cleanup,'largest');assert.equal(calls[0].payload.temporal,'motion');
  await place.click();await page.waitForFunction(()=>document.querySelector('#editing-project').value==='placed.fcproj');
  calls=await page.evaluate(()=>window.calls);assert.equal(calls[1].payload.asset_path,'person.mov');
  await page.locator('#editing-operation').selectOption('rife-preview');
  await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
  await page.waitForFunction(()=>window.calls.length===3);
  calls=await page.evaluate(()=>window.calls);assert.equal(calls[2].route,'/editing/rife-preview');
  assert.equal(calls[2].payload.backend,undefined);
  console.log('PASS RIFE explicit route and portrait matte generation, explicit insertion on project copy and source-range payload');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
