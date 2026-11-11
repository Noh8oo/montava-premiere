// Real Chromium: local scene review and editable subtitle import controls.
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('../extension/com.opencut.panel/node_modules/playwright');

(async () => {
    const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
    try {
        const page=await browser.newPage();
        await page.setContent('<html lang="ar" dir="rtl"><section id="editingToolkit"></section></html>');
        await page.addStyleTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/studio-workbench-v2.css')});
        await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(() => {
            window.calls=[];
            OpenCutEditingTools.createEditingTools({document,getSource:()=>'',run:async (route,payload) => {
                window.calls.push({route,payload});
                if (route.endsWith('scene-changes')) return {output_path:'scene-analysis.json',scene_count:3,cut_count:2,
                    scenes:[{index:1,start:0,end:2},{index:2,start:2,end:4},{index:3,start:4,end:5}]};
                if (route.endsWith('scene-markers')) return {verification_status:'verified',output_path:'marked.fcproj',marker_count:2};
                return {output_path:'captions.fcproj',caption_count:2,offset_seconds:payload.offset_seconds,dropped_events:0,clipped_events:0};
            }});
        });
        const operation=page.locator('#editing-operation'),run=page.getByRole('button',{name:'إنشاء النتيجة',exact:true});
        await operation.selectOption('scene-changes');
        assert.equal(await page.locator('#editing-sceneThreshold').inputValue(),'3');
        await page.locator('#editing-sceneMethod').selectOption('content');
        assert.equal(await page.locator('#editing-sceneThreshold').inputValue(),'27');
        await page.locator('#editing-source').fill('source.mp4');
        await page.locator('#editing-project').fill('source.fcproj');
        await run.click();
        const addMarkers=page.getByRole('button',{name:'إضافة تغيّرات اللقطات بعد المراجعة إلى نسخة FilmCraft',exact:true});
        await addMarkers.waitFor();
        assert.equal(await page.evaluate(() => window.calls.some(c=>c.route.endsWith('scene-markers'))),false);
        await page.locator('#editing-project').fill('replacement.fcproj');await addMarkers.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('أعد التحليل'));
        assert.equal(await page.evaluate(() => window.calls.some(c=>c.route.endsWith('scene-markers'))),false);
        await page.locator('#editing-project').fill('source.fcproj');await addMarkers.click();
        await page.waitForFunction(() => window.calls.some(c=>c.route.endsWith('scene-markers')));
        let calls=await page.evaluate(() => window.calls);
        assert.equal(calls[0].payload.method,'content');assert.equal(calls[0].payload.threshold,27);
        assert.deepEqual(calls[1].payload,{filepath:'source.fcproj',output_dir:'',analysis_path:'scene-analysis.json',clip:null});
        await operation.selectOption('import-subtitles');
        assert.equal(await page.locator('#editing-source').isVisible(),false);
        assert.equal(await page.locator('#editing-subtitleFile').isVisible(),true);
        await page.locator('#editing-subtitleFile').fill('arabic.vtt');
        await page.locator('#editing-subtitleOffset').fill('-0.25');await run.click();
        await page.waitForFunction(() => window.calls.some(c=>c.route.endsWith('import-subtitles')));
        calls=await page.evaluate(() => window.calls);
        const payload=calls.at(-1).payload;
        assert.equal(payload.subtitle_path,'arabic.vtt');assert.equal(payload.offset_seconds,-.25);
        assert.equal(payload.filepath,'source.fcproj');assert.equal(payload.language,'ar');
        assert.equal(await page.getByText(/استُورد 2 مقطع كابشن/).count(),1);
        console.log('PASS scene engine defaults, reviewed markers, stale-project guard and Arabic subtitle import payload');
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
