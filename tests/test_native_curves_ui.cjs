// Actual controller in Chromium: vector drawing, typed payloads and stale previews.
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('../extension/com.opencut.panel/node_modules/playwright');

(async () => {
    const browser = await chromium.launch({executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true});
    try {
        const page = await browser.newPage();
        await page.setContent('<html lang="ar" dir="rtl"><section id="editingToolkit"></section></html>');
        await page.addStyleTag({path: path.resolve(__dirname, '../extension/com.opencut.uxp/studio-workbench-v2.css')});
        await page.addScriptTag({path: path.resolve(__dirname, '../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(() => {
            window.calls = []; window.invalidCoordinates = 0;
            for (const method of ['moveTo', 'lineTo']) {
                const original = CanvasRenderingContext2D.prototype[method];
                CanvasRenderingContext2D.prototype[method] = function (x,y) {
                    if (!Number.isFinite(x) || !Number.isFinite(y)) window.invalidCoordinates++;
                    return original.call(this,x,y);
                };
            }
            OpenCutEditingTools.createEditingTools({document, getSource: () => '', run: async (route,payload) => {
                window.calls.push({route,payload});
                if (route.endsWith('curve-apply')) return {verification_status:'verified',output_path:'test-output.fcproj',keyframe_count:5};
                return {source_project:'fixture.fcproj',plan_id:'fixture-digest',clip:4,param:payload.param,
                    source_in:0,start:0,duration:762048000000,frame_ticks:10160640000,
                    static_value:payload.param === 'position' ? [160,120] : 100,
                    points:payload.param === 'position' ? [{time:0,value:[160,120]},{time:508032000000,value:[230,85]}] : []};
            }});
        });
        await page.locator('#editing-operation').selectOption('filmcraft-curve');
        await page.locator('#editing-project').fill('fixture.fcproj');
        await page.locator('#editing-nativeParam').selectOption('position');
        await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
        await page.getByRole('button',{name:'تطبيق المنحنى على نسخة',exact:true}).waitFor();
        assert.equal(await page.evaluate(() => window.invalidCoordinates),0);
        assert.equal(await page.locator('#editing-curveEndY').isVisible(),true);
        await page.getByRole('button',{name:'تطبيق المنحنى على نسخة',exact:true}).click();
        await page.waitForFunction(() => window.calls.some(c => c.route.endsWith('curve-apply')));
        let calls = await page.evaluate(() => window.calls);
        assert.deepEqual(calls.at(-1).payload.end_value,[160,120]);
        await page.waitForFunction(() => !document.getElementById('editing-nativeParam').disabled);
        await page.locator('#editing-nativeParam').selectOption('opacity');
        await page.getByRole('button',{name:'تطبيق المنحنى على نسخة',exact:true}).click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('أعد قراءة'));
        assert.equal((await page.evaluate(() => window.calls)).length,calls.length);
        assert.equal(await page.locator('#editing-curveEndY').isVisible(),false);
        await page.getByRole('button',{name:'إنشاء النتيجة',exact:true}).click();
        await page.getByRole('button',{name:'تطبيق المنحنى على نسخة',exact:true}).waitFor();
        await page.locator('#editing-curveEnd').fill('50');
        await page.getByRole('button',{name:'تطبيق المنحنى على نسخة',exact:true}).click();
        await page.waitForFunction(() => window.calls.some(c => c.route.endsWith('curve-apply') && c.payload.param === 'opacity'));
        calls = await page.evaluate(() => window.calls);
        assert.equal(calls.at(-1).payload.end_value,50);
        assert.equal(await page.evaluate(() => window.invalidCoordinates),0);
        console.log('PASS vector drawing, position payload, opacity payload, stale-preview protection');
    } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
