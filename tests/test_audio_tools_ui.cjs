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
                if(route.endsWith('sync-subtitles'))return {output_path:'synced.srt',caption_count:2,offset_seconds:-1.8,framerate_scale_factor:1,preview:[{text:'مرحبا',before_start:3,after_start:1.2}]};
                if(route.endsWith('import-subtitles'))return {verification_status:'verified',output_path:'synced.fcproj'};
                if(route.endsWith('separate-audio'))return {engine:'Audio Separator',model:'UVR-MDX-NET-Inst_HQ_3.onnx',warning:'راجع التسرب',stems:[{stem:'vocals',output_path:'vocals.wav'},{stem:'instrumental',output_path:'instrumental.wav'}]};
                if(route.endsWith('place-asset'))return {verification_status:'verified',output_path:'placed.fcproj',placed_clip:99};
                throw Error('Unexpected request');
            }});
        });
        const operation=page.locator('#editing-operation'),run=page.getByRole('button',{name:'إنشاء النتيجة',exact:true});
        await operation.selectOption('sync-subtitles');
        await page.locator('#editing-source').fill('source.wav');await page.locator('#editing-subtitleFile').fill('delayed.ass');
        await page.locator('#editing-project').fill('source.fcproj');await page.locator('#editing-syncMaxOffset').fill('12');
        await run.click();
        const apply=page.getByRole('button',{name:'استيراد الترجمة المتزامنة بعد المراجعة إلى نسخة FilmCraft',exact:true});await apply.waitFor();
        let calls=await page.evaluate(()=>window.calls);
        assert.equal(calls.length,1);assert.equal(calls[0].payload.max_offset,12);assert.equal(calls[0].payload.fix_framerate,false);
        assert.equal(calls[0].payload.subtitle_path,'delayed.ass');
        await page.locator('#editing-project').fill('other.fcproj');await apply.click();
        await page.waitForFunction(()=>document.querySelector('[role="status"]').textContent.includes('تغيّر المشروع'));
        assert.equal(await page.evaluate(()=>window.calls.length),1);
        await page.locator('#editing-project').fill('source.fcproj');await apply.click();
        await page.waitForFunction(()=>window.calls.length===2);
        calls=await page.evaluate(()=>window.calls);assert.equal(calls[1].payload.subtitle_path,'synced.srt');assert.equal(calls[1].payload.offset_seconds,0);
        await operation.selectOption('separate-audio');await run.click();
        await page.getByRole('button',{name:'استيراد مسار الكلام/الغناء',exact:true}).waitFor();
        await page.getByRole('button',{name:'استيراد مسار الموسيقى',exact:true}).waitFor();
        calls=await page.evaluate(()=>window.calls);assert.equal(calls.at(-1).payload.stems,'both');
        assert.equal(calls.some(c=>c.route.endsWith('place-asset')),false);
        const place=page.getByRole('button',{name:'إدراج في نسخة مشروع FilmCraft على مسار جديد',exact:true});assert.equal(await place.count(),2);
        await place.first().click();await page.waitForFunction(()=>window.calls.some(c=>c.route.endsWith('place-asset')));
        assert.equal((await page.evaluate(()=>window.calls)).at(-1).payload.asset_path,'vocals.wav');
        console.log('PASS sync payload, reviewed subtitle import, stale-project guard and two reviewed stem placements');
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
