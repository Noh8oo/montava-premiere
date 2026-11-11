// A local, deterministic renderer for our fixed scene; no user-authored JS or remote assets.
const fs=require('node:fs/promises'),path=require('node:path'),http=require('node:http');
const {chromium}=require('../extension/com.opencut.panel/node_modules/playwright');
(async()=>{
    const folder=path.resolve(process.argv[2]),config=JSON.parse(await fs.readFile(path.join(folder,'config.json'),'utf8'));
    const allowed=new Set(['index.html','scene.js','three.module.js','three.core.js','config.json',...config.images,
        ...(config.video_cards||[]).flatMap(card=>card.frames)]);
    const server=http.createServer(async(req,res)=>{
        try{
            const name=new URL(req.url,'http://localhost').pathname.slice(1)||'index.html';
            if(req.method!=='GET'||!allowed.has(name)){res.writeHead(404);res.end();return;}
            const data=await fs.readFile(path.join(folder,name));
            res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':name.endsWith('.png')?'image/png':name.endsWith('.jpg')?'image/jpeg':name.endsWith('.json')?'application/json':'text/html; charset=utf-8');
            res.end(data);
        }catch{res.writeHead(500);res.end();}
    });
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
    let browser;
    try{
        browser=await chromium.launch({executablePath:'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true,
            args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
        const page=await browser.newPage({viewport:{width:config.width,height:config.height},deviceScaleFactor:1});
        const origin='http://127.0.0.1:'+server.address().port;
        await page.route('**/*',route=>route.request().url().startsWith(origin+'/')?route.continue():route.abort());
        const errors=[];page.on('pageerror',error=>errors.push(error.message));
        await page.goto(origin,{waitUntil:'networkidle'});
        await page.waitForFunction(()=>window.carouselReady,{},{timeout:30000});
        await fs.mkdir(path.join(folder,'frames'),{recursive:true});
        for(let frame=0;frame<config.frames;frame++){
            try{await fs.access(path.join(folder,'CANCEL'));throw Error('Carousel rendering cancelled');}catch(error){if(error.code!=='ENOENT')throw error;}
            if(frame>0&&config.camera==='static'&&!(config.video_cards||[]).length){
                await fs.copyFile(path.join(folder,'frames','00000.png'),path.join(folder,'frames',String(frame).padStart(5,'0')+'.png'));
                await fs.writeFile(path.join(folder,'progress'),String(frame+1));continue;
            }
            await page.evaluate(fraction=>window.drawFrame(fraction),frame/config.frames);
            if(errors.length)throw Error(errors.join('\n'));
            await page.locator('canvas').screenshot({path:path.join(folder,'frames',String(frame).padStart(5,'0')+'.png'),omitBackground:true});
            await fs.writeFile(path.join(folder,'progress'),String(frame+1));
        }
        await fs.writeFile(path.join(folder,'render-result.json'),JSON.stringify({frames:config.frames,webgl:true,network:'loopback only'}));
    }finally{
        if(browser)await browser.close();server.closeAllConnections();await new Promise(resolve=>server.close(resolve));
    }
})().catch(error=>{console.error(error.message);process.exitCode=1;});
