// Exercise the CEP panel's actual settings functions without a Premiere runtime.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../extension/com.opencut.panel/client/main.js'), 'utf8');
function functionSource(name) {
  const start = source.indexOf('    function ' + name + '(');
  assert.ok(start >= 0, name);
  const end = source.indexOf('\n    function ', start + 1);
  return source.slice(start, end < 0 ? undefined : end);
}
function setup() {
  const storage = new Map();
  const calls = [];
  const context = {
    el: {llmProvider: {value: 'gemini'}, llmModel: {value: 'test-model'},
         llmApiKey: {value: ''}, llmBaseUrl: {value: ''}},
    localStorage: {getItem: k => storage.get(k), setItem: (k, v) => storage.set(k, v)},
    api: (method, route, payload, callback) => calls.push({method, route, payload, callback}),
    refreshLlmStatusLine() {}, updateLLMProviderUI() {}, showToast() {},
    t: (key, fallback) => fallback,
    savedLlmKeyProvider: '',
  };
  vm.createContext(context);
  for (const name of ['getLLMConfig', 'applyLLMConfig', 'saveLLMSettings', 'loadLLMSettings']) {
    vm.runInContext(functionSource(name), context);
  }
  return {context, storage, calls};
}
let count = 0;
function test(name, fn) { fn(); count++; console.log('PASS ' + name); }
test('new key is sent to backend and never cached in browser', () => {
  const {context: c, storage, calls} = setup();
  c.el.llmApiKey.value = 'fake-customer-secret';
  c.saveLLMSettings({});
  assert.equal(calls[0].payload.api_key, 'fake-customer-secret');
  assert.ok(!storage.get('opencut_llm').includes('fake-customer-secret'));
  calls[0].callback(null, {api_key_configured: true});
  assert.equal(c.el.llmApiKey.value, '');
  assert.equal(c.savedLlmKeyProvider, 'gemini');
});
test('failed vault save preserves input for retry', () => {
  const {context: c, calls} = setup();
  c.el.llmApiKey.value = 'fake-unsaved'; c.saveLLMSettings({});
  calls[0].callback(new Error('vault locked'));
  assert.equal(c.el.llmApiKey.value, 'fake-unsaved');
  assert.equal(c.savedLlmKeyProvider, '');
});
test('late save callback does not erase a replacement key', () => {
  const {context: c, calls} = setup();
  c.el.llmApiKey.value = 'first-key'; c.saveLLMSettings({});
  c.el.llmApiKey.value = 'second-key';
  calls[0].callback(null, {api_key_configured: true});
  assert.equal(c.el.llmApiKey.value, 'second-key');
});
test('late save for another provider does not mark current provider connected', () => {
  const {context: c, calls} = setup();
  c.el.llmApiKey.value = 'first-key'; c.saveLLMSettings({});
  c.el.llmProvider.value = 'anthropic'; c.el.llmApiKey.value = 'other-key';
  calls[0].callback(null, {api_key_configured: true});
  assert.equal(c.el.llmApiKey.value, 'other-key');
  assert.equal(c.savedLlmKeyProvider, '');
});
test('reload purges legacy browser key and keeps server mask out of input', () => {
  const {context: c, storage, calls} = setup();
  storage.set('opencut_llm', JSON.stringify({provider: 'gemini', model: 'old', api_key: 'legacy-secret'}));
  c.loadLLMSettings();
  assert.ok(!storage.get('opencut_llm').includes('legacy-secret'));
  assert.equal(c.el.llmApiKey.value, '');
  calls[0].callback(null, {provider: 'gemini', model: 'new', api_key: '****', api_key_configured: true});
  assert.equal(c.el.llmApiKey.value, '');
  assert.equal(c.el.llmModel.value, 'new');
  assert.equal(c.savedLlmKeyProvider, 'gemini');
});
console.log(`${count} customer-key UI checks passed`);
