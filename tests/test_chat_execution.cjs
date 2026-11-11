const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

(async () => {
  const load = async name => import('data:text/javascript;base64,' + Buffer.from(fs.readFileSync(
    path.join(__dirname, '../extension/com.opencut.uxp', name), 'utf8')).toString('base64'));
  const {executeChatPlan} = await load('uxp-chat-executor.js');
  const {buildChatActionRequest} = await load('uxp-utils.js');
  const requests = [{endpoint: '/silence', payload: {filepath: 'selected.mp4'}}];
  let count = 0;
  async function test(name, fn) {await fn(); count++; console.log('PASS ' + name);}
  await test('shared CEP and UXP recipes keep captions last and honour the ASR model', async () => {
    const panelPath = '../extension/com.opencut.panel/client/editing-tools-controller.js';
    const {buildRecipe} = require(panelPath);
    assert.equal(fs.readFileSync(path.join(__dirname,panelPath),'utf8'),
      fs.readFileSync(path.join(__dirname,'../extension/com.opencut.uxp/editing-tools-controller.js'),'utf8'));
    for (const recipe of ['social','interview']) {
      const steps=buildRecipe(recipe,{language:'ar',model:'small',maxWords:3,width:1080,motion:'push_in',strength:'gentle'});
      assert.equal(steps.at(-1).action,'/captions');
      assert.equal(steps.at(-1).params.model,'small');
      assert.equal(steps[0].action,'/silence');
    }
    assert.throws(()=>buildRecipe('unknown',{}),/Unknown/);
  });
  await test('model cannot substitute another source clip', async () => {
    const request = buildChatActionRequest({action: '/silence', params: {filepath: 'other.mp4'}}, 'selected.mp4');
    assert.equal(request.payload.filepath, 'selected.mp4');
    assert.equal(buildChatActionRequest({action: '/settings/delete-all'}, 'selected.mp4'), null);
  });
  await test('successful job is imported and read-back is counted', async () => {
    const order = [];
    const result = await executeChatPlan(requests, {
      runJob: async () => {order.push('job'); return {xml_path: 'edited.xml'};},
      importTimeline: async file => {order.push(file); return {ok: true, verification_status: 'verified'};},
    });
    assert.deepEqual(order, ['job', 'edited.xml']);
    assert.equal(result.verifiedImports, 1);
  });
  await test('unverified host write never counts as verified', async () => {
    const result = await executeChatPlan(requests, {
      runJob: async () => ({xml_path: 'edited.xml'}),
      importTimeline: async () => ({ok: true, verification_status: 'unverified'}),
    });
    assert.equal(result.xmlArtifacts, 1); assert.equal(result.verifiedImports, 0);
  });
  await test('failed import stops subsequent actions', async () => {
    let jobs = 0;
    await assert.rejects(executeChatPlan([...requests, ...requests], {
      runJob: async () => {jobs++; return {xml_path: 'edited.xml', status:'complete', decode_ok:true};},
      importTimeline: async () => ({ok: false, reason: 'host refused'}),
    }), /host refused/);
    assert.equal(jobs, 1);
  });
  await test('backend failure never attempts an import', async () => {
    await assert.rejects(executeChatPlan(requests, {
      runJob: async () => {throw new Error('processing failed');},
      importTimeline: async () => assert.fail('must not import'),
    }), /processing failed/);
  });
  await test('non-XML results stay backend-only', async () => {
    const result = await executeChatPlan(requests, {
      runJob: async () => ({srt_path: 'captions.srt'}),
      importTimeline: async () => assert.fail('must not treat SRT as timeline XML'),
    });
    assert.equal(result.verifiedImports, 0); assert.equal(result.xmlArtifacts, 0);
  });
  await test('a multi-step plan sends one sealed pipeline request and imports only the final result', async () => {
    const seen=[];
    const plan=[requests[0],{endpoint:'/editing/grade',payload:{filepath:'selected.mp4',mood:'noir'}}];
    const result=await executeChatPlan(plan,{
      runJob:async request=>{seen.push(request);return {status:'complete',decode_ok:true,xml_path:'final.xml'};},
      importTimeline:async path=>{seen.push(path);return {ok:true,verification_status:'verified'};},
    });
    assert.equal(seen[0].endpoint,'/editing/pipeline');
    assert.equal(seen[0].payload.filepath,'selected.mp4');
    assert.equal(seen[0].payload.steps.length,2);
    assert.equal(seen[0].payload.steps[0].params.filepath,undefined);
    assert.equal(seen[1],'final.xml');
    assert.equal(result.verifiedImports,1);
  });
  await test('an unsupported step cannot silently disappear from a chained plan',async()=>{
    await assert.rejects(executeChatPlan([...requests,{endpoint:'/settings/llm',payload:{filepath:'selected.mp4'}}],{
      runJob:async()=>assert.fail('no partial plan may run'),importTimeline:async()=>assert.fail('no import'),
    }),/cannot be chained/);
  });
  await test('partial pipeline responses never import anything',async()=>{
    await assert.rejects(executeChatPlan([...requests,...requests],{
      runJob:async()=>({status:'failed',xml_path:'partial.xml'}),importTimeline:async()=>assert.fail('no import'),
    }),/did not finish/);
  });
  console.log(`${count} assistant execution checks passed`);
})().catch(error => {console.error(error); process.exitCode = 1;});
