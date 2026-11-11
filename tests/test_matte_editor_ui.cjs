const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1000,height:900}});await page.setContent('<section id="editingToolkit"></section>');
  await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
  await page.evaluate(()=>{
   let canvas=document.createElement('canvas');canvas.width=200;canvas.height=100;let c=canvas.getContext('2d');c.fillStyle='#336699';c.fillRect(0,0,200,100);let url=canvas.toDataURL();
   window.calls=[];OpenCutEditingTools.createEditingTools({document,getSource:()=> 'portrait.mp4',run:async(route,payload)=>{
    window.calls.push({route,payload});
    if(route==='/editing/person-matte')return {output_path:'person.mov',receipt_path:'receipt.json'};
    if(route==='/editing/person-matte/editor-preview')return {receipt_path:'receipt.json',receipt_sha256:'receipt-hash',asset_sha256:'asset-hash',width:200,height:100,duration:1,is_video:true,preview_time:Math.floor((payload.preview_time||0)*24)/24,preview_data_url:url,warning:'static strokes'};
    if(route==='/editing/person-matte/correct')return {output_path:'corrected.mov',receipt_path:'corrected/receipt.json',warning:'manual correction'};
    throw Error('Unexpected '+route);
   }});
  });
  await page.locator('#editing-operation').selectOption('person-matte');
  await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
  await page.getByRole('button',{name:'تصحيح القناع بالفرشاة',exact:true}).click();
  const canvas=page.getByLabel('ارسم تصحيح القناع'),apply=page.getByRole('button',{name:'معاينة التصحيح في نسخة جديدة',exact:true});
  await canvas.waitFor();assert.equal(await apply.isDisabled(),true);
  async function paint(){await canvas.scrollIntoViewIfNeeded();const b=await canvas.boundingBox();await page.mouse.move(b.x+b.width*.2,b.y+b.height*.4);await page.mouse.down();await page.mouse.move(b.x+b.width*.4,b.y+b.height*.6,{steps:4});await page.mouse.up();}
  await paint();assert.equal(await apply.isDisabled(),false);
  await page.getByRole('button',{name:'تراجع عن ضربة الفرشاة',exact:true}).click();assert.equal(await apply.isDisabled(),true);
  await paint();await page.locator('#editing-start').fill('1');await apply.click();
  assert.equal(await page.evaluate(()=>window.calls.filter(c=>c.route.endsWith('/correct')).length),0);
  await page.locator('#editing-start').fill('0');
  await page.locator('#editing-matteTemporal').selectOption('motion');await apply.click();
  assert.equal(await page.evaluate(()=>window.calls.filter(c=>c.route.endsWith('/correct')).length),0);
  await page.locator('#editing-matteTemporal').selectOption('off');
  await page.getByLabel('وقت إطار التصحيح داخل المعاينة').fill('0.5');
  await page.getByRole('button',{name:'تحميل إطار للتصحيح',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="بداية التصحيح داخل المعاينة"]').value==='0.5');
  await page.getByLabel('نوع فرشاة القناع').selectOption('show');await page.getByLabel('تتبّع حركة المنطقة من الإطار المعروض').check();await paint();await apply.click();
  await page.waitForFunction(()=>window.calls.some(c=>c.route.endsWith('/correct')));
  const request=await page.evaluate(()=>window.calls.find(c=>c.route.endsWith('/correct')).payload);
  assert.equal(request.strokes.length,2);assert.equal(request.strokes[1].mode,'show');assert.equal(request.strokes[1].track,true);
  assert.equal(request.strokes[1].start,.5);assert.ok(Math.abs(request.strokes[1].end-(.5+1/24))<1e-9);
  assert.equal(request.asset_sha256,'asset-hash');assert.equal(request.receipt_sha256,'receipt-hash');
  assert.ok(request.strokes.every(s=>s.points.every(p=>p.every(x=>x>=0&&x<=1))));
  console.log('PASS draw/undo, explicit frame interval, show/erase, stale-settings guard and fingerprint-bound new copy');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
