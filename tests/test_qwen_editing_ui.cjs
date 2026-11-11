// Real Chromium: selecting an AI tool must preserve the explicit cost review.
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('../extension/com.opencut.panel/node_modules/playwright');
(async () => {
    const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
    try {
        const page = await browser.newPage();
        await page.setContent('<section id="editingToolkit"></section>');
        await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(() => {
            window.calls=[];
            OpenCutEditingTools.createEditingTools({document,getSource:()=>'',run:async(route,payload)=>{
                window.calls.push({route,payload});
                if(route.endsWith('cost-preview')) return {quote_id:'reviewed-qwen-quote',model:'qwen/qwen3.8-flash',inference_estimate_usd:.0009,max_output_tokens:1500};
                return {provider:'openrouter',model:'qwen/qwen3.8-flash',spec:{recipe:'text_bounce_clean',title:'مرحبا'},requires_review:true};
            }});
        });
        await page.locator('#editing-operation').selectOption('gallery');
        await page.locator('#editing-galleryMode').selectOption('openrouter');
        await page.locator('#editing-galleryPrompt').fill('عنوان عربي بسيط');
        const run = page.getByRole('button',{name:'إنشاء النتيجة',exact:true});
        await run.click();
        const approve = page.getByRole('button',{name:'موافقة وإرسال الطلب إلى النموذج',exact:true});
        await approve.waitFor();
        assert.equal(await page.getByText(/qwen\/qwen3.8-flash/).count(),1);
        assert.deepEqual(await page.evaluate(()=>window.calls.map(c=>c.route)),['/editing/ai/cost-preview']);
        await page.getByRole('button',{name:'إلغاء الطلب',exact:true}).click();
        await page.waitForFunction(()=>document.querySelector('[role="status"]').textContent.includes('أُلغي'));
        assert.equal(await page.evaluate(()=>window.calls.length),1);
        await run.click();await approve.waitFor();await approve.click();
        await page.waitForFunction(()=>window.calls.length===3);
        const calls=await page.evaluate(()=>window.calls);
        assert.equal(calls[2].route,'/editing/gallery/plan');
        assert.equal(calls[2].payload.quote_id,'reviewed-qwen-quote');
        await page.getByRole('button',{name:'رسم المشهد بعد مراجعة المواصفات',exact:true}).waitFor();
        assert.equal(calls.some(c=>c.route.endsWith('/render')),false);
        console.log('PASS Qwen price review, cancellation without inference, bound approval and separate render review');
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
