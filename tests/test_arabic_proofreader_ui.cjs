const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
    const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
    try{
        const page=await browser.newPage();await page.setContent('<section id="editingToolkit"></section>');
        await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(()=>{
            window.calls=[];OpenCutEditingTools.createEditingTools({document,getSource:()=>'',run:async(route,payload)=>{
                window.calls.push({route,payload});
                if(route.endsWith('/preview'))return {plan_path:'review.json',plan_id:'sealed',suppressed:[],suggestions:[
                    {id:0,original:'الي',replacement:'إلى',confidence:.98,start:1},
                    {id:1,original:'الجامعه',replacement:'الجامعة',confidence:.99,start:2}]};
                if(route.endsWith('/apply'))return {output_path:'corrected.json',correction_count:1,timing_preserved:true,original_unchanged:true};
                throw Error('Unexpected request '+route);
            }});
        });
        await page.locator('#editing-operation').selectOption('arabic-spelling');
        await page.locator('#editing-transcript').fill('original.json');
        await page.locator('#editing-protectedTerms').fill('أحمد علي، مونتافا');
        await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
        const apply=page.getByRole('button',{name:'إنشاء تفريغ جديد بالتعديلات المحددة',exact:true});await apply.waitFor();
        assert.equal(await apply.isDisabled(),true);
        const choices=page.locator('input[type="checkbox"]');assert.equal(await choices.count(),2);
        assert.equal(await choices.first().isChecked(),false);assert.equal(await choices.last().isChecked(),false);
        let calls=await page.evaluate(()=>window.calls);
        assert.deepEqual(calls[0].payload.protected_terms,['أحمد علي','مونتافا']);assert.equal(calls.length,1);
        await choices.last().check();await page.locator('#editing-protectedTerms').fill('تغير');await apply.click();
        await page.waitForFunction(()=>document.querySelector('[role="status"]').textContent.includes('أعد المراجعة'));
        assert.equal(await page.evaluate(()=>window.calls.length),1);
        await page.locator('#editing-protectedTerms').fill('أحمد علي، مونتافا');await apply.click();
        await page.waitForFunction(()=>document.querySelector('#editing-transcript').value==='corrected.json');
        calls=await page.evaluate(()=>window.calls);assert.deepEqual(calls[1].payload.selected,[1]);assert.equal(calls[1].payload.plan_id,'sealed');
        assert.equal(await apply.isDisabled(),true);
        console.log('PASS explicit unchecked review, protected terms, changed-settings guard and selected-only application');
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
