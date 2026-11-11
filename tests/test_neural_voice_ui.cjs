const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('../extension/com.opencut.panel/node_modules/playwright');
(async () => {
    const browser = await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe', headless:true});
    try {
        const page = await browser.newPage();
        await page.setContent('<section id="editingToolkit"></section>');
        await page.addScriptTag({path:path.resolve(__dirname, '../extension/com.opencut.uxp/editing-tools-controller.js')});
        await page.evaluate(() => {
            window.calls = [];
            OpenCutEditingTools.createEditingTools({document, getSource:()=>'speech.wav', run:async (route, payload) => {
                window.calls.push({route, payload});
                if (route === '/editing/neural-voice') return {
                    output_path:'clean.wav', before:{integrated_lufs:-28}, after:{integrated_lufs:-14},
                    audio_samples:240000, sample_rate:48000, mix_percent:65,
                    comparison:{paths:{before:'before.wav', after:'after.wav'}, start_seconds:2, duration_seconds:5,
                        note_ar:'استمع للمقارنة', measured_lufs:{before:-16.1, after:-16}, loudness_matched:true}
                };
                if (route === '/editing/library-preview') return {kind:'audio', preview_data_url:'data:audio/wav;base64,UklGRg=='};
                throw Error(route);
            }});
        });
        await page.locator('#editing-operation').selectOption('neural-voice');
        await page.locator('#editing-voiceMix').fill('65');
        await page.locator('#editing-voicePreviewStart').fill('2');
        await page.getByRole('button', {name:'إنشاء النتيجة', exact:true}).click();
        await page.getByRole('button', {name:'تحميل مقارنة الصوت قبل وبعد', exact:true}).click();
        await page.getByLabel('بعد التنظيف', {exact:true}).waitFor();
        const calls = await page.evaluate(() => window.calls);
        assert.equal(calls[0].payload.mix_percent, 65);
        assert.equal(calls[0].payload.preview_start, 2);
        assert.deepEqual(calls.slice(1).map(c => c.payload.filepath), ['before.wav','after.wav']);
        assert.equal(await page.locator('audio').count(), 2);
        assert.equal(await page.locator('audio[autoplay]').count(), 0);
        const pauseCounts = await page.evaluate(() => {
            const players = [...document.querySelectorAll('audio')];
            const counts = [0,0];
            players.forEach((p,i) => {p.pause = () => counts[i]++;});
            players[0].dispatchEvent(new Event('play'));
            players[1].dispatchEvent(new Event('play'));
            return counts;
        });
        assert.deepEqual(pauseCounts, [1,1]);
        await page.getByRole('button', {name:'إنشاء النتيجة', exact:true}).click();
        assert.equal(await page.locator('audio').count(), 0);
        console.log('PASS voice controls, paired previews, no autoplay, mutual pause and stale player cleanup');
    } finally {await browser.close();}
})().catch(e => {console.error(e);process.exitCode=1;});
