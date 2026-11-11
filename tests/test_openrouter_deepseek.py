"""Selected OpenRouter defaults and explicit legacy-model compatibility."""
import pytest

from opencut.core import llm
from opencut.core.llm_settings import resolve_llm_config
from opencut import user_data

MODEL = 'deepseek/deepseek-v3.2'


def test_fixed_endpoint_and_deepseek_only_request(monkeypatch):
    seen = {}
    def http(url, **kwargs):
        seen.update(url=url, **kwargs)
        return {'model': MODEL, 'choices': [{'message': {'content': 'جاهز'}}], 'usage': {'total_tokens': 7}}
    monkeypatch.setattr(llm, '_http_json', http)
    result = llm._query_openrouter('احذف السكتات', 'editing assistant',
                                  llm.LLMConfig(provider='openrouter', model=MODEL, api_key='fake-key',
                                                base_url='https://untrusted.invalid'))
    assert seen['url'] == 'https://openrouter.ai/api/v1/chat/completions'
    assert seen['headers']['Authorization'] == 'Bearer fake-key'
    assert seen['data']['model'] == MODEL
    assert 'models' not in seen['data']
    assert seen['data']['provider']['allow_fallbacks'] is False
    assert seen['data']['messages'][-1]['content'] == 'احذف السكتات'
    assert result.provider == 'openrouter'
    assert result.text == 'جاهز'


@pytest.mark.parametrize('model', ['openai/gpt-4', 'anthropic/claude', 'openrouter/auto',
                                  '~deepseek/latest', 'deepseek/', 'deepseek/model,openai/model'])
def test_non_deepseek_blocked_before_network(monkeypatch, model):
    def forbidden(*args, **kwargs):
        pytest.fail('No HTTP request should be sent for this model')
    monkeypatch.setattr(llm, '_http_json', forbidden)
    with pytest.raises(ValueError, match='DeepSeek'):
        llm._query_openrouter('test', '', llm.LLMConfig(model=model, api_key='fake-key'))


@pytest.mark.parametrize('data', [
    {'error': {'message': 'rejected'}},
    {'choices': []},
    {'model': MODEL, 'choices': [{'message': {'content': ''}}]},
    {'model': 'openai/other', 'choices': [{'message': {'content': 'wrong model'}}]},
])
def test_error_empty_or_wrong_family_is_not_success(monkeypatch, data):
    monkeypatch.setattr(llm, '_http_json', lambda *args, **kwargs: data)
    with pytest.raises((ValueError, RuntimeError)):
        llm._query_openrouter('test', '', llm.LLMConfig(model=MODEL, api_key='fake-key'))


def test_settings_default_to_qwen_and_reject_other_paid_models(client, csrf_token):
    headers = {'X-OpenCut-Token': csrf_token}
    saved = client.post('/settings/llm', json={'provider': 'openrouter', 'model': ''}, headers=headers)
    assert saved.status_code == 200
    assert resolve_llm_config().model == llm.OPENROUTER_DEFAULT_MODEL
    bad = client.post('/settings/llm', json={'model': 'openai/other'}, headers=headers)
    assert bad.status_code == 400
    assert resolve_llm_config().model == llm.OPENROUTER_DEFAULT_MODEL


def test_stored_openrouter_key_reused_by_assistant(client, csrf_token, monkeypatch):
    user_data.save_llm_settings({'provider': 'openrouter', 'model': MODEL, 'api_key': 'fake-router-key',
                                 'openrouter_model_revision': 1})
    seen = []
    def query(**kwargs):
        seen.append(kwargs['config'])
        return llm.LLMResponse(text='جاهز', provider='openrouter', model=MODEL)
    monkeypatch.setattr(llm, 'query_llm', query)
    result = client.post('/chat', json={'message': 'اختبار', 'session_id': 'router-test'},
                         headers={'X-OpenCut-Token': csrf_token})
    assert result.status_code == 200
    assert seen[0].provider == 'openrouter'
    assert seen[0].model == MODEL
    assert seen[0].api_key == 'fake-router-key'
