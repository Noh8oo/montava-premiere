"""Qwen selection preserves secrets, reviewed budgets and typed editing plans."""
import json
from dataclasses import replace
from io import BytesIO

import pytest

from opencut import user_data
from opencut.core import ai_cost_preview as cost, llm
from opencut.core.llm_settings import resolve_llm_config

MODEL = llm.OPENROUTER_DEFAULT_MODEL


def cfg():
    return llm.LLMConfig(provider='openrouter', model=MODEL, api_key='fake-test-key')


@pytest.mark.parametrize('caps,expected', [
    (None, dict(prompt=.15, completion=.47, request=0)),
    (dict(prompt=1, completion=2, request=1), dict(prompt=.15, completion=.47, request=0)),
    (dict(prompt=.1, completion=.2, request=0), dict(prompt=.1, completion=.2, request=0)),
])
def test_qwen_request_uses_exact_model_and_clamps_prices(monkeypatch, caps, expected):
    seen = []
    original_caps = dict(caps) if caps else None
    def http(url, **kwargs):
        seen.append((url, kwargs['data']))
        return dict(model=MODEL, choices=[dict(message=dict(content='جاهز'))])
    monkeypatch.setattr(llm, '_http_json', http)
    llm._query_openrouter('احذف السكتات', '', replace(cfg(), price_caps=caps))
    url, body = seen[0]
    assert url == 'https://openrouter.ai/api/v1/chat/completions'
    assert body['model'] == MODEL
    assert body['reasoning'] == {'enabled': False}
    assert body['provider'] == dict(allow_fallbacks=False, require_parameters=True, max_price=expected)
    assert caps == original_caps


@pytest.mark.parametrize('actual', [None, 'qwen/qwen3.8-omni-flash', 'deepseek/deepseek-v3.2'])
def test_model_substitution_or_missing_identity_is_rejected(monkeypatch, actual):
    monkeypatch.setattr(llm, '_http_json', lambda *a, **kw: dict(
        model=actual, choices=[dict(message=dict(content='unexpected'))]))
    with pytest.raises((ValueError, RuntimeError)):
        llm._query_openrouter('test', '', cfg())


def test_explicit_free_model_cannot_inherit_paid_price_caps(monkeypatch):
    model = 'google/gemma-4-31b-it:free'
    seen = []
    def http(url, **kwargs):
        seen.append(kwargs['data'])
        return dict(model=model, choices=[dict(message=dict(content='ok'))])
    monkeypatch.setattr(llm, '_http_json', http)
    llm._query_openrouter('test', '', replace(cfg(), model=model, price_caps={'prompt': 5}))
    assert seen[0]['provider']['max_price'] == dict(prompt=0, completion=0, request=0)


@pytest.mark.parametrize('provider,model,revision,expected', [
    ('openrouter', llm.OPENROUTER_DEEPSEEK_MODEL, 0, MODEL),
    ('openrouter', '', 0, MODEL),
    ('openrouter', llm.OPENROUTER_DEEPSEEK_MODEL, 1, llm.OPENROUTER_DEEPSEEK_MODEL),
    ('openrouter', 'google/gemma-4-31b-it:free', 0, 'google/gemma-4-31b-it:free'),
    ('ollama', 'llama3', 0, 'llama3'),
])
def test_read_time_migration_keeps_key_and_never_writes(monkeypatch, provider, model, revision, expected):
    saved = dict(provider=provider, model=model, api_key='fake-saved-key', openrouter_model_revision=revision)
    monkeypatch.setattr(user_data, '_load_secret_backed_settings', lambda *a, **kw: dict(saved))
    monkeypatch.setattr(user_data, 'write_user_file', lambda *a, **kw: pytest.fail('read must not write'))
    loaded = user_data.load_llm_settings()
    assert loaded['model'] == expected
    assert loaded['api_key'] == 'fake-saved-key'
    assert saved['model'] == model
    assert resolve_llm_config().model == expected


@pytest.mark.parametrize('model,rows,expected', [
    (MODEL, [(.15, .47), (.16, .47), (.15, .5)], (.15, .47)),
    ('google/gemma-4-31b-it:free', [(0, 0), (.01, 0)], (0, 0)),
    (MODEL, [(.16, .5)], None),
])
def test_quote_uses_only_endpoints_within_selected_price_ceiling(monkeypatch, model, rows, expected):
    data = dict(data=dict(endpoints=[dict(pricing=dict(prompt=p/1e6, completion=c/1e6, request=0)) for p,c in rows]))
    monkeypatch.setattr(cost, 'urlopen', lambda *a, **kw: BytesIO(json.dumps(data).encode()))
    if expected is None:
        with pytest.raises(ValueError, match='No token-priced'):
            cost.provider_prices(model)
    else:
        prices = cost.provider_prices(model)
        assert prices['prompt'] == pytest.approx(expected[0]/1e6)
        assert prices['completion'] == pytest.approx(expected[1]/1e6)


def test_qwen_quote_cannot_be_reused_after_model_change(monkeypatch):
    monkeypatch.setattr(cost, 'provider_prices', lambda model: dict(prompt=.15/1e6, completion=.47/1e6))
    content = dict(description='عنوان عربي', recipe='text_bounce_clean')
    quote = cost.create_quote('gallery', content, cfg())
    assert quote['model'] == MODEL and quote['no_paid_request_sent']
    with pytest.raises(ValueError, match='model changed'):
        cost.accept_quote(quote['quote_id'], 'gallery', content, replace(cfg(), model=llm.OPENROUTER_DEEPSEEK_MODEL))


def test_selected_qwen_produces_typed_semantic_plan(monkeypatch):
    from opencut.core.semantic_editing import ask_openrouter, sentences, validate_selection
    words = [dict(start=0, end=.5, text='مرحبا.')]
    seen = []
    def query(prompt, config, system_prompt):
        seen.append(config.model)
        return llm.LLMResponse(text='{"hook":0}', model=config.model, provider='openrouter')
    monkeypatch.setattr(llm, 'query_llm', query)
    raw, metadata = ask_openrouter(sentences(words), words, 'حسن البداية', 'standard', cfg())
    assert validate_selection(raw, sentences(words), words)['hook'] == 0
    assert seen == [MODEL] and metadata['model'] == MODEL
