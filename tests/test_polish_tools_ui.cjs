const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
    const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
    try{
        const page=await browser.newPage();await page.setContent('<section id="editingToolkit"></section>');
        await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(()=>{
            window.calls=[];
            OpenCutEditingTools.createEditingTools({document,getSource:()=>'',run:async(route,payload)=>{
                window.calls.push({route,payload});
                if(route.endsWith('transcript-quality')){const score={wer:.25,cer:.1,deletions:1,insertions:0,substitutions:0,differences:[]};return {strict:score,selected:score,output_path:'quality.json'};}
                if(route.endsWith('speech-cut/preview'))return {plan_path:'plan.json',plan_id:'sealed',source_seconds:10,kept_seconds:6,removed_seconds:4,ranges:[[1,7]],word_protection:{enabled:true,word_count:3,fully_kept_after:3,restored_or_completed:1}};
                if(route.endsWith('speech-cut/apply'))return {status:'complete',decode_ok:true,output_path:'cut.mp4',source_xml_path:'original-cuts.xml'};
                if(route.endsWith('carousel'))return {alpha_verified:true,decode_ok:true,look:'fan',duration:2,output_path:'carousel.mov',spec_path:'recipe.json'};
                if(route.endsWith('place-asset'))return {verification_status:'verified',output_path:'placed.fcproj',placed_clip:99};
                if(route==='/captions')return {output_path:'asr.json'};
                throw Error('Unexpected request '+route);
            }});
        });
        const operation=page.locator('#editing-operation'),run=page.getByRole('button',{name:'إنشاء النتيجة',exact:true});
        await operation.selectOption('transcript-quality');
        await page.locator('#editing-referenceFile').fill('reference.srt');await page.locator('#editing-transcript').fill('transcript.json');
        await page.locator('#editing-qualityNormalization').selectOption('arabic_basic');await run.click();
        await page.waitForFunction(()=>document.body.textContent.includes('25.00%'));
        let calls=await page.evaluate(()=>window.calls);
        assert.equal(calls.at(-1).payload.normalization,'arabic_basic');assert.equal(calls.at(-1).payload.reference_path,'reference.srt');
        await operation.selectOption('speech-cut');await page.locator('#editing-source').fill('source.mp4');await run.click();
        const apply=page.getByRole('button',{name:'تطبيق قص الكلام بعد مراجعة المقاطع',exact:true});await apply.waitFor();
        assert.equal(await page.locator('#editing-vadKeepPause').inputValue(),'0.35');
        assert.ok((await page.locator('body').innerText()).includes('حماية توقيت الكلمات: 3/3'));
        calls=await page.evaluate(()=>window.calls);assert.equal(calls.at(-1).payload.keep_pause,.35);
        assert.equal(calls.at(-1).payload.transcript_path,'transcript.json');
        assert.equal((await page.evaluate(()=>window.calls)).filter(c=>c.route.endsWith('/apply')).length,0);
        await page.locator('#editing-source').fill('changed.mp4');await apply.click();
        await page.waitForFunction(()=>document.querySelector('[role="status"]').textContent.includes('تغيّر المصدر'));
        assert.equal((await page.evaluate(()=>window.calls)).filter(c=>c.route.endsWith('/apply')).length,0);
        await page.locator('#editing-source').fill('source.mp4');
        await page.locator('#editing-vadKeepPause').fill('0.6');await apply.click();
        await page.waitForFunction(()=>document.querySelector('[role="status"]').textContent.includes('تغيّر التفريغ أو إعدادات القص'));
        assert.equal((await page.evaluate(()=>window.calls)).filter(c=>c.route.endsWith('/apply')).length,0);
        await page.locator('#editing-vadKeepPause').fill('0.35');await apply.click();
        await page.waitForFunction(()=>document.querySelector('[role="status"]').textContent.includes('اكتمل قص الكلام'));
        calls=await page.evaluate(()=>window.calls);assert.equal(calls.at(-1).payload.plan_id,'sealed');
        assert.equal(calls.at(-1).payload.plan_path,'plan.json');
        await operation.selectOption('carousel');await page.locator('#editing-carouselImages').fill('first.png | second.jpg | third.webp');
        await page.locator('#editing-carouselLook').selectOption('fan');await page.locator('#editing-carouselWidth').selectOption('960');
        await page.locator('#editing-duration').fill('2');await page.locator('#editing-project').fill('source.fcproj');await run.click();
        const place=page.getByRole('button',{name:'إدراج في نسخة مشروع FilmCraft على مسار جديد',exact:true});await place.waitFor();
        calls=await page.evaluate(()=>window.calls);assert.deepEqual(calls.at(-1).payload.images,['first.png','second.jpg','third.webp']);
        assert.equal(calls.at(-1).payload.width,960);assert.equal(calls.at(-1).payload.look,'fan');
        assert.equal(calls.some(c=>c.route.endsWith('place-asset')),false);
        await place.click();await page.waitForFunction(()=>window.calls.some(c=>c.route.endsWith('place-asset')));
        assert.equal((await page.evaluate(()=>window.calls)).at(-1).payload.asset_path,'carousel.mov');
        await operation.selectOption('transcribe');
        assert.equal(await page.locator('#editing-model').inputValue(),'small');
        await page.locator('#editing-asrTerms').fill('أحمد، مونتافا');await run.click();
        await page.waitForFunction(()=>window.calls.some(c=>c.route==='/captions'));
        calls=await page.evaluate(()=>window.calls);assert.equal(calls.at(-1).payload.hotwords,'أحمد، مونتافا');
        assert.equal(calls.at(-1).payload.model,'small');
        console.log('PASS JiWER inputs, speech preview/review/stale-source guard and reviewed carousel placement');
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
