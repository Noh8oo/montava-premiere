// Actual Chromium controller: the displayed and submitted start frames must agree.
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('../extension/com.opencut.panel/node_modules/playwright');

(async () => {
    const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
    try {
        const page = await browser.newPage();
        await page.setContent('<html lang="ar" dir="rtl"><section id="editingToolkit"></section></html>');
        await page.addStyleTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/studio-workbench-v2.css')});
        await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(() => {
            window.calls=[];
            const image=document.createElement('canvas');image.width=320;image.height=240;
            image.getContext('2d').fillRect(0,0,320,240);
            OpenCutEditingTools.createEditingTools({document,getSource:()=>'',run:async (route,payload) => {
                window.calls.push({route,payload});
                if (route.endsWith('tracking-targets')) return {source_clip:4,plan_id:'selection-digest',targets:[10,11,12].map((id,index)=>({id,name:['الشعار الأول','الشعار الثاني','العنوان'][index],track:index+2,start:0,duration:4,available:true,reason:''}))};
                if (route.endsWith('tracking-poster')) return {start_frame:payload.start_frame,timestamp:payload.start_frame/24,
                    source_width:320,source_height:240,preview_data_url:image.toDataURL()};
                if (route.endsWith('track-object')) return {start_frame:payload.start_frame,start_time:payload.start_frame/24,
                    output_path:'measured-track.json',frame_count:12,track_data:[{frame_idx:payload.start_frame,timestamp:payload.start_frame/24}],warning:''};
                if (route.endsWith('filmcraft/tracking')) return {output_path:'group-result.fcproj',target_count:payload.target_clips ? payload.target_clips.length : 1};
                return {output_path:'fixture-result.mp4'};
            }});
        });
        await page.locator('#editing-operation').selectOption('tracking');
        await page.locator('#editing-source').fill('fixture.mp4');
        await page.locator('#editing-trackingFrame').fill('24');
        const poster=page.getByRole('button',{name:'تحميل إطار الفيديو ثم ارسم صندوق الجسم بالماوس',exact:true});
        const run=page.getByRole('button',{name:'إنشاء النتيجة',exact:true});
        await poster.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('إطار 24 عند 1.000'));
        await page.locator('#editing-trackingFrame').fill('25');
        await run.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('أعد تحميل إطار التتبّع'));
        assert.equal(await page.evaluate(() => window.calls.some(c=>c.route.endsWith('track-object'))),false);
        await poster.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('إطار 25 عند'));
        await run.click();
        await page.waitForFunction(() => window.calls.some(c=>c.route.endsWith('annotate-tracked')));
        let calls=await page.evaluate(() => window.calls);
        assert.equal(calls.find(c=>c.route.endsWith('track-object')).payload.start_frame,25);
        assert.equal(calls.filter(c=>c.route.endsWith('tracking-poster')).at(-1).payload.start_frame,25);
        await page.waitForFunction(() => !document.getElementById('editing-trackingFrame').disabled);
        await page.locator('#editing-trackingFrame').fill('1.5');
        const count=calls.length;
        await poster.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('عددًا صحيحًا'));
        calls=await page.evaluate(() => window.calls);assert.equal(calls.length,count);
        await page.locator('#editing-trackingFrame').fill('25');
        await poster.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('إطار 25 عند'));
        const recovery=page.getByRole('button',{name:'تحميل إطار إعادة التحديد',exact:true});
        const saveRecovery=page.getByRole('button',{name:'حفظ إعادة التحديد',exact:true});
        const recoveryFrame=page.locator('#editing-trackingRecoveryFrame');
        const initialBox=await page.locator('#editing-x').inputValue();
        await recoveryFrame.fill('24');
        const beforeInvalidRecovery=await page.evaluate(() => window.calls.length);
        await recovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('بعد إطار البداية'));
        assert.equal(await page.evaluate(() => window.calls.length),beforeInvalidRecovery);
        await recoveryFrame.fill('72');await recovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('إعادة تحديد عند إطار 72'));
        const recoveryCanvas=page.getByLabel('ارسم صندوق الجسم في إطار إعادة التحديد',{exact:true});
        async function drawRecovery() {
            await recoveryCanvas.scrollIntoViewIfNeeded();const bounds=await recoveryCanvas.boundingBox();
            await page.mouse.move(bounds.x+bounds.width*.4,bounds.y+bounds.height*.3);await page.mouse.down();
            await page.mouse.move(bounds.x+bounds.width*.6,bounds.y+bounds.height*.55,{steps:5});await page.mouse.up();
        }
        await drawRecovery();
        // Changing a recovery frame invalidates its preview and unsaved box.
        await recoveryFrame.fill('73');await saveRecovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('ارسم صندوقًا جديدًا'));
        assert.equal(await page.getByRole('button',{name:/حذف إعادة التحديد/}).count(),0);
        await recoveryFrame.fill('72');await recovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('إعادة تحديد عند إطار 72'));
        await drawRecovery();await saveRecovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('حُفظت إعادة التحديد'));
        assert.equal(await page.locator('#editing-x').inputValue(),initialBox);
        await saveRecovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('هذا الإطار محفوظ'));
        assert.equal(await page.getByRole('button',{name:/حذف إعادة التحديد/}).count(),1);
        await page.getByRole('button',{name:'حذف إعادة التحديد عند إطار 72',exact:true}).click();
        assert.equal(await page.getByRole('button',{name:/حذف إعادة التحديد/}).count(),0);
        const hideFrame=page.locator('#editing-trackingHideFrame');
        await hideFrame.fill('72');await saveRecovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('قبل إعادة التحديد المرتبطة'));
        assert.equal(await page.getByRole('button',{name:/حذف إعادة التحديد/}).count(),0);
        await hideFrame.fill('44.5');await saveRecovery.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('إطار الإخفاء يجب أن يكون عددًا صحيحًا'));
        await hideFrame.fill('44');
        await saveRecovery.click();
        assert.equal(await page.getByText('— إخفاء من إطار 44 إلى 71',{exact:false}).count(),1);
        await page.locator('#editing-trackingOutput').selectOption('native');
        await page.locator('#editing-project').fill('fixture.fcproj');
        const beforeBad=await page.evaluate(() => window.calls.length);
        await run.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('اقرأ عناصر المشروع'));
        assert.equal(await page.evaluate(() => window.calls.length),beforeBad);
        const readTargets=page.getByRole('button',{name:'قراءة عناصر المشروع لاختيار ما يتبع الجسم',exact:true});
        await readTargets.click();
        await page.getByRole('checkbox',{name:/الشعار الأول/}).check();
        await page.getByRole('checkbox',{name:/الشعار الثاني/}).check();
        await page.getByRole('checkbox',{name:/العنوان/}).check();
        // Replacing the project invalidates the selected list before any tracking call.
        await page.locator('#editing-project').fill('another.fcproj');
        const beforeStale=await page.evaluate(() => window.calls.length);
        await run.click();
        await page.waitForFunction(() => document.querySelector('[role="status"]').textContent.includes('اقرأ عناصر المشروع'));
        assert.equal(await page.evaluate(() => window.calls.length),beforeStale);
        await page.locator('#editing-project').fill('fixture.fcproj');
        await readTargets.click();
        await page.getByRole('checkbox',{name:/الشعار الأول/}).check();
        await page.getByRole('checkbox',{name:/الشعار الثاني/}).check();
        await page.getByRole('checkbox',{name:/العنوان/}).check();
        await run.click();
        await page.waitForFunction(() => window.calls.some(c=>c.route.endsWith('filmcraft/tracking')));
        calls=await page.evaluate(() => window.calls);
        let native=calls.find(c=>c.route.endsWith('filmcraft/tracking')).payload;
        assert.deepEqual(native.target_clips,[10,11,12]);
        assert.equal(native.attachment_mode,'relative');assert.equal(native.track_path,'measured-track.json');
        assert.equal(native.plan_id,'selection-digest');assert.equal(native.source_clip,4);
        const recovered=calls.filter(c=>c.route.endsWith('track-object')).at(-1).payload;
        assert.equal(recovered.start_frame,25);assert.equal(recovered.bbox[0],Number(initialBox));
        assert.equal(recovered.recovery_points.length,1);assert.equal(recovered.recovery_points[0].frame_idx,72);
        assert.equal(recovered.recovery_points[0].hide_from_frame,44);
        // CSS layout can quantize a drag endpoint by one source pixel.
        recovered.recovery_points[0].bbox.forEach((value,index)=>assert.ok(Math.abs(value-[128,72,64,60][index])<=1));
        await page.waitForFunction(() => !document.getElementById('editing-trackingNativeMode').disabled);
        await page.locator('#editing-trackingNativeMode').selectOption('stabilize');
        assert.equal(await readTargets.isVisible(),false);
        assert.equal(await page.locator('#editing-trackingPlacement').isVisible(),false);
        const previousNative=calls.filter(c=>c.route.endsWith('filmcraft/tracking')).length;
        await run.click();
        await page.waitForFunction(n=>window.calls.filter(c=>c.route.endsWith('filmcraft/tracking')).length>n,previousNative);
        calls=await page.evaluate(() => window.calls);native=calls.filter(c=>c.route.endsWith('filmcraft/tracking')).at(-1).payload;
        assert.equal(native.target_clips,null);assert.equal(native.mode,'stabilize');
        await page.waitForFunction(() => !document.getElementById('editing-source').disabled);
        await page.locator('#editing-source').fill('replacement.mp4');
        assert.equal(await page.getByRole('button',{name:/حذف إعادة التحديد/}).count(),0);
        assert.equal(await recoveryCanvas.isVisible(),false);
        console.log('PASS start frame, recovery drawing/removal, manual hide validation/payload, stale preview/source, named targets and stabilization');
    } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
