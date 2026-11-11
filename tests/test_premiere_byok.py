"""Customer-owned keys: persistence, provider isolation and assistant wiring."""
import json

import pytest

from opencut import credential_store, user_data
from opencut.core import llm
from opencut.core.llm_settings import resolve_llm_config

KEY = "test-customer-secret-not-a-real-api-key"


@pytest.fixture
def vault(tmp_path, monkeypatch):
    backend = credential_store.MemoryCredentialBackend()
    monkeypatch.setattr(credential_store, "_backend_override", backend)
    monkeypatch.setattr(user_data, "OPENCUT_DIR", str(tmp_path))
    return tmp_path, backend


def save(client, csrf_token, **settings):
    return client.post('/settings/llm', json=settings,
                       headers={'X-OpenCut-Token': csrf_token})


def configure(client, csrf_token):
    response = save(client, csrf_token, provider='gemini', model='test-model', api_key=KEY)
    assert response.status_code == 200, response.get_json()


def test_key_survives_reload_without_json_or_api_disclosure(vault, client, csrf_token):
    configure(client, csrf_token)
    folder, backend = vault
    stored = json.loads((folder / 'llm_settings.json').read_text(encoding='utf-8'))
    assert 'api_key' not in stored
    assert stored['_credential_storage'] == 'os_vault'
    assert user_data.load_llm_settings()['api_key'] == KEY
    public = client.get('/settings/llm')
    assert KEY not in public.get_data(as_text=True)
    assert public.get_json()['api_key'] == '****'
    assert public.get_json()['api_key_configured'] is True
    assert KEY in backend.values.values()


def test_metadata_save_and_mask_preserve_key(vault, client, csrf_token):
    configure(client, csrf_token)
    assert save(client, csrf_token, model='test-model-2').status_code == 200
    assert save(client, csrf_token, api_key='****').status_code == 200
    assert resolve_llm_config().api_key == KEY
    assert resolve_llm_config().model == 'test-model-2'


def test_explicit_delete_removes_vault_secret(vault, client, csrf_token):
    configure(client, csrf_token)
    assert save(client, csrf_token, api_key='').get_json()['api_key_configured'] is False
    assert user_data.load_llm_settings()['api_key'] == ''
    assert KEY not in vault[1].values.values()


def test_switch_drops_previous_provider_key_and_model(vault, client, csrf_token):
    configure(client, csrf_token)
    assert save(client, csrf_token, provider='anthropic', api_key='****').status_code == 200
    stored = user_data.load_llm_settings()
    assert stored['provider'] == 'anthropic'
    assert stored['api_key'] == ''
    assert stored['model'] == ''


def test_unsaved_provider_override_never_reuses_saved_key(vault, client, csrf_token):
    configure(client, csrf_token)
    cfg = resolve_llm_config({'provider': 'openai', 'model': 'other-model'})
    assert cfg.api_key == ''
    assert cfg.model == 'other-model'


@pytest.mark.parametrize('field,value', [('provider', 'invalid'), ('provider', []),
                                        ('model', {}), ('base_url', []), ('api_key', 123)])
def test_settings_reject_invalid_input(vault, client, csrf_token, field, value):
    assert save(client, csrf_token, **{field: value}).status_code == 400


def test_settings_and_connection_test_require_csrf(vault, client):
    assert client.post('/settings/llm', json={'api_key': KEY}).status_code == 403
    assert client.post('/llm/test', json={}).status_code == 403


@pytest.mark.parametrize('error,text,code', [('', 'Connected', 200),
                                           ('provider rejected key', '', 502), ('', '', 502)])
def test_connection_test_uses_saved_key_and_reports_truth(vault, client, csrf_token, monkeypatch, error, text, code):
    configure(client, csrf_token)
    captured = []
    def query(prompt, config):
        captured.append(config)
        return llm.LLMResponse(text=text, error=error, provider=config.provider, model=config.model)
    monkeypatch.setattr(llm, 'query_llm', query)
    response = client.post('/llm/test', json={}, headers={'X-OpenCut-Token': csrf_token})
    assert response.status_code == code
    assert response.get_json()['success'] == (code == 200)
    assert captured[0].api_key == KEY
    assert captured[0].max_tokens == 50
    assert KEY not in response.get_data(as_text=True)


def test_chat_reuses_saved_key_and_arabic_request(vault, client, csrf_token, monkeypatch):
    configure(client, csrf_token)
    captured = []
    def query(**kwargs):
        captured.append(kwargs)
        return llm.LLMResponse(text='خطة جاهزة.\n```action\n{"action":"/silence","params":{}}\n```')
    monkeypatch.setattr(llm, 'query_llm', query)
    response = client.post('/chat', json={'message': 'احذف السكتات', 'session_id': 'byok-test'},
                           headers={'X-OpenCut-Token': csrf_token})
    assert response.status_code == 200, response.get_json()
    assert captured[0]['config'].api_key == KEY
    assert captured[0]['prompt'] == 'احذف السكتات'
    assert response.get_json()['actions'][0]['action'] == '/silence'
    assert KEY not in response.get_data(as_text=True)


def test_agent_plan_uses_saved_provider(vault, client, csrf_token, monkeypatch):
    from opencut.routes.agent_chat_routes import _build_llm_config
    configure(client, csrf_token)
    cfg = _build_llm_config({})
    assert cfg.provider == 'gemini'
    assert cfg.api_key == KEY


def test_cloud_model_must_be_selected(vault):
    with pytest.raises(ValueError, match='model'):
        resolve_llm_config({'provider': 'gemini'})


def test_vault_unavailable_does_not_silently_store_plaintext(vault, client, csrf_token, monkeypatch):
    class Unavailable:
        priority = 0
    monkeypatch.setattr(credential_store, '_backend_override', Unavailable())
    monkeypatch.delenv(credential_store.INSECURE_OPT_IN_ENV, raising=False)
    response = save(client, csrf_token, provider='gemini', model='test-model', api_key=KEY)
    assert response.status_code == 503
    assert not (vault[0] / 'llm_settings.json').exists()


@pytest.mark.parametrize('provider', ['openai', 'anthropic', 'gemini'])
def test_existing_feature_routes_get_saved_key_at_provider_boundary(vault, monkeypatch, provider):
    user_data.save_llm_settings({'provider': provider, 'model': 'test-model', 'api_key': KEY})
    captured = []
    def handler(prompt, system, config):
        captured.append(config)
        return llm.LLMResponse(text='ok', provider=config.provider, model=config.model)
    monkeypatch.setitem(llm._PROVIDERS, provider, handler)
    monkeypatch.setenv('OPENCUT_LOCAL_ONLY', '0')
    response = llm.query_llm('Summarize transcript', llm.LLMConfig(provider=provider, model='', api_key='****'))
    assert not response.error
    assert captured[0].api_key == KEY
    assert captured[0].model == 'test-model'


def test_provider_exception_cannot_echo_key_in_logs_or_chat(vault, monkeypatch, caplog):
    def handler(prompt, system, config):
        raise RuntimeError('Invalid Authorization: ' + KEY)
    monkeypatch.setitem(llm._PROVIDERS, 'gemini', handler)
    monkeypatch.setenv('OPENCUT_LOCAL_ONLY', '0')
    response = llm.query_llm('hello', llm.LLMConfig(provider='gemini', model='test-model', api_key=KEY))
    assert KEY not in response.error
    assert KEY not in response.text
    assert KEY not in caplog.text
    assert '[redacted]' in response.error
