const assert=require('node:assert/strict'),path=require('node:path');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
    const browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
    try{
        const page=await browser.newPage();await page.setContent('<section id="editingToolkit"></section>');
        await page.addScriptTag({path:path.resolve(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(()=>{
            window.calls=[]; window.sfxInstalled=false;
            OpenCutEditingTools.createEditingTools({document,getSource:()=> 'source.mp4',run:async(route,payload)=>{
                calls.push({route,payload});
                if(route==='/editing/word-timing')return payload.revision ? {output_path:'timed.json',corrected_words:1} : {revision:'hash',duration:5,words:[{text:'كلمة',start:.2,end:.7}]};
                if(route==='/editing/text-edit/preview')return {
                    plan_path:'plan.json',plan_id:'id-'+calls.length,duration:5-(payload.deleted_indices||[]).length,block_order:payload.block_order||[0,1],
                    blocks:[{id:0,first:0,last:1,text:'أول فقرة.'},{id:1,first:2,last:3,text:'آخر فقرة.'}],
                    words:['أول','فقرة.','آخر','فقرة.'].map((text,id)=>({id,text,start:id+.2,end:id+.7,deleted:(payload.deleted_indices||[]).includes(id)}))
                };
                if(route==='/editing/text-edit/apply')return {decode_ok:true,output_path:'edited.mp4',xml_path:'edited.xml',transcript_path:'edited.json'};
                if(route==='/editing/subtitle-review')return {caption_count:2,issues:[{start:.4,message_ar:'تداخل في التوقيت',text:'مرحبا'}],warning:'فحص توقيت فقط',output_path:'qa.json'};
                if(route==='/editing/face-reframe/preview')return {plan_path:'crop.json',plan_id:'crop-id',detected_samples:12,missing_samples:2,multiple_face_samples:1,warning:'راجع الفقد'};
                if(route==='/editing/face-reframe/apply')return {output_path:'vertical.mp4',decode_ok:true};
                if(route==='/editing/duck-music')return {output_path:'mixed.wav',mixed_audio_path:'mixed.wav'};
                if(route==='/editing/attached-proxy')return {output_path:'proxy.fcproj',proxy_width:320,proxy_height:180};
                if(route==='/editing/pipeline/resume-preview')return {receipt_path:'pipeline-receipt.json',resume_id:'resume-id',completed_steps:1,total_steps:2,remaining:['grade']};
                if(route==='/editing/pipeline/resume')return {decode_ok:true,output_path:'resumed.mp4',xml_path:'resumed.xml'};
                if(route==='/editing/carousel')return {output_path:'cards.mov',spec_path:'cards.json',alpha_verified:true,decode_ok:true,look:payload.look,width:640,height:1138,duration:1.5,video_cards:1};
                if(route==='/editing/neural-sfx/setup-plan')return {installed:window.sfxInstalled,setup_available:true,download_bytes:1201502597};
                if(route==='/editing/neural-sfx/install'){window.sfxInstalled=true;return {installed:true};}
                if(route==='/editing/neural-sfx')return {output_path:'sound.wav',metadata_path:'sound.json',neural_generation:true,decode_ok:true,seed:payload.seed};
                throw Error(route);
            }});
        });
        const op=page.locator('#editing-operation'),run=page.getByRole('button',{name:'إنشاء النتيجة',exact:true});
        const callList=()=>page.evaluate(()=>window.calls);
        await op.selectOption('text-edit');await page.locator('#editing-transcript').fill('words.json');await run.click();
        const apply=page.getByRole('button',{name:'تطبيق القص الذي راجعته',exact:true});
        await page.getByRole('checkbox',{name:'حذف: آخر عند 2.2',exact:true}).check();assert(await apply.isDisabled());
        await page.getByRole('button',{name:'تقديم الفقرة',exact:true}).nth(1).click();
        await page.getByRole('button',{name:'تراجع عن آخر اختيار',exact:true}).click();
        await page.getByRole('button',{name:'تحديث معاينة القص',exact:true}).click();
        let c=(await callList()).at(-1);assert.deepEqual(c.payload.deleted_indices,[2]);assert.deepEqual(c.payload.block_order,[0,1]);
        assert(!(await apply.isDisabled()));await apply.click();assert.equal((await callList()).at(-1).route,'/editing/text-edit/apply');
        let count=(await callList()).length;await page.locator('#editing-transcript').fill('changed.json');await apply.click();assert.equal((await callList()).length,count);
        await op.selectOption('subtitle-review');await page.locator('#editing-subtitleFile').fill('bad.srt');await run.click();
        assert.equal((await callList()).at(-1).payload.subtitle_path,'bad.srt');await page.getByText('0.400 ثانية — تداخل في التوقيت — مرحبا',{exact:true}).waitFor();
        await op.selectOption('face-reframe');await page.locator('#editing-cropCorrections').fill('0,0.3,0.5;3,0.7,0.5');await run.click();
        c=(await callList()).at(-1);assert.deepEqual(c.payload.corrections,[{time:0,x:.3,y:.5},{time:3,x:.7,y:.5}]);
        const crop=page.getByRole('button',{name:'تطبيق مسار القص بعد مراجعته',exact:true});
        await page.locator('#editing-cropCorrections').fill('0,0.4,0.5');count=(await callList()).length;await crop.click();assert.equal((await callList()).length,count);
        await run.click();await page.getByRole('button',{name:'تطبيق مسار القص بعد مراجعته',exact:true}).click();assert.equal((await callList()).at(-1).route,'/editing/face-reframe/apply');
        await op.selectOption('duck-music');await page.locator('#editing-musicFile').fill('bed.wav');await run.click();
        c=(await callList()).at(-1);assert.equal(c.payload.music_db,-15);assert.equal(c.payload.music_path,'bed.wav');assert.equal(c.payload.release,400);
        await op.selectOption('attached-proxy');await page.locator('#editing-project').fill('source.fcproj');await run.click();
        c=(await callList()).at(-1);assert.equal(c.payload.project_path,'source.fcproj');assert.equal(c.payload.preset,'half');
        await op.selectOption('pipeline-resume');await page.locator('#editing-resumeReceipt').fill('pipeline-receipt.json');await run.click();
        const resume=page.getByRole('button',{name:'استكمال المراحل المتبقية بعد التحقق',exact:true});
        await page.locator('#editing-resumeReceipt').fill('other.json');count=(await callList()).length;await resume.click();assert.equal((await callList()).length,count);
        await page.locator('#editing-resumeReceipt').fill('pipeline-receipt.json');await resume.click();assert.equal((await callList()).at(-1).payload.resume_id,'resume-id');
        await op.selectOption('carousel');await page.locator('#editing-carouselImages').fill('a.png|clip.mp4|b.png');
        await page.locator('#editing-carouselLook').selectOption('helix');await page.locator('#editing-carouselAspect').selectOption('portrait');
        await page.locator('#editing-carouselCamera').selectOption('push_in');await page.locator('#editing-duration').fill('1.5');await run.click();
        c=(await callList()).at(-1);assert.deepEqual(c.payload.images,['a.png','clip.mp4','b.png']);assert.equal(c.payload.camera,'push_in');assert.equal(c.payload.aspect,'portrait');assert.equal(c.payload.duration,1.5);
        await op.selectOption('neural-sfx');await page.locator('#editing-sfxPrompt').fill('A metal bell ringing');await page.locator('#editing-sfxSeed').fill('123');await run.click();
        const install=page.getByRole('button',{name:'تنزيل Small-SFX',exact:true});
        await install.waitFor();
        assert(await page.getByText(/1\.20 جيجابايت/).isVisible());
        assert(await install.isDisabled());
        await page.getByRole('button',{name:'إلغاء',exact:true}).click();
        assert.equal((await callList()).at(-1).route,'/editing/neural-sfx/setup-plan');
        await run.click();
        await page.getByLabel('تأكيد ترخيص Small-SFX').selectOption('registered');
        await install.click();
        await page.waitForFunction(()=>window.calls.at(-1).route==='/editing/neural-sfx');
        assert.equal((await callList()).at(-2).payload.declaration,'registered');
        c=(await callList()).at(-1);assert.equal(c.route,'/editing/neural-sfx');assert.equal(c.payload.seed,123);assert.equal(c.payload.gain_db,-9);assert.equal(c.payload.prompt,'A metal bell ringing');
        await op.selectOption('word-timing');await page.locator('#editing-transcript').fill('words.json');await run.click();
        await page.getByLabel('بداية الكلمة 1',{exact:true}).fill('0.3');
        await page.getByRole('button',{name:'حفظ توقيت الكلمات في نسخة',exact:true}).click();
        c=(await callList()).at(-1);
        assert.equal(c.payload.revision,'hash');assert.deepEqual(c.payload.corrections,[{index:0,start:.3,end:.7}]);
        await page.waitForFunction(()=>document.querySelector('#editing-transcript').value==='timed.json');
        console.log('PASS six workflows, text undo, stale-input guards, expanded carousel and optional neural-SFX payloads');
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
