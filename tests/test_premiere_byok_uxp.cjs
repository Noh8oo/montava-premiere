const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');

(async () => {
  const source = fs.readFileSync(path.join(__dirname, '../extension/com.opencut.uxp/uxp-byok-controller.js'), 'utf8');
  const {createByokController} = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'));
  function setup() {
    const elements = {};
    for (const id of ['byokProvider', 'byokModel', 'byokKey', 'byokStatus', 'byokSave', 'byokTest', 'byokDelete']) {
      elements[id] = {value: '', textContent: '', disabled: false, listeners: {}, addEventListener(type, fn) {this.listeners[type] = fn;}};
    }
    elements.byokProvider.value = 'gemini'; elements.byokModel.value = 'test-model';
    const calls = [];
    const client = {
      get: async () => ({ok: true, data: {provider: 'gemini', model: 'saved-model', api_key: '****', api_key_configured: true}}),
      post: async (route, payload) => {calls.push({route, payload}); return {ok: true, data: {success: true}};},
    };
    const controller = createByokController({document: {getElementById: id => elements[id]}, client});
    controller.bind();
    return {controller, elements, calls, client};
  }
  let count = 0;
  async function test(name, fn) { await fn(); count++; console.log('PASS ' + name); }
  await test('saved key mask is never loaded into password field', async () => {
    const {controller, elements} = setup(); await controller.load();
    assert.equal(elements.byokKey.value, ''); assert.equal(elements.byokModel.value, 'saved-model');
  });
  await test('saving sends key to backend then clears input', async () => {
    const {controller, elements, calls} = setup(); elements.byokKey.value = 'test-secret';
    await controller.action('save');
    assert.equal(calls[0].route, '/settings/llm'); assert.equal(calls[0].payload.api_key, 'test-secret');
    assert.equal(elements.byokKey.value, '');
  });
  await test('blank password preserves saved backend key', async () => {
    const {controller, calls} = setup(); await controller.action('save');
    assert.ok(!('api_key' in calls[0].payload));
  });
  await test('delete sends explicit empty key', async () => {
    const {controller, calls} = setup(); await controller.action('delete');
    assert.equal(calls[0].payload.api_key, '');
  });
  await test('failed test does not display connection success or discard key', async () => {
    const {controller, elements, client} = setup(); elements.byokKey.value = 'retry-key';
    client.post = async () => ({ok: false, data: {success: false, error: 'rejected'}});
    await controller.action('test');
    assert.equal(elements.byokStatus.textContent, 'rejected'); assert.equal(elements.byokKey.value, 'retry-key');
    assert.equal(elements.byokTest.disabled, false);
  });
  await test('provider switch clears model and unsaved key', async () => {
    const {elements} = setup(); elements.byokKey.value = 'old-key';
    elements.byokProvider.listeners.change();
    assert.equal(elements.byokKey.value, ''); assert.equal(elements.byokModel.value, '');
  });
  await test('OpenRouter switch selects Qwen and blank save preserves backend key', async () => {
    const {controller, elements, calls} = setup();
    elements.byokProvider.value = 'openrouter';
    elements.byokProvider.listeners.change();
    assert.equal(elements.byokModel.value, 'qwen/qwen3.8-flash');
    await controller.action('save');
    assert.equal(calls[0].payload.model, 'qwen/qwen3.8-flash');
    assert.ok(!('api_key' in calls[0].payload));
  });
  console.log(`${count} UXP customer-key checks passed`);
})().catch(error => { console.error(error); process.exitCode = 1; });
