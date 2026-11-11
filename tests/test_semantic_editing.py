import json
from types import SimpleNamespace

import pytest

from opencut.core.semantic_editing import (sentences,validate_selection,local_selection,
                                          ask_deepseek,create_plan,load_reviewed_plan,LANGUAGES,DIALECTS)


def words():
    return [dict(start=i*2+j*.3,end=i*2+j*.3+.25,text=text)
            for i,phrase in enumerate(['الفيديو يبدأ اليوم.','الفيديو يبدأ اليوم.','كيف تربح وقتك؟','هذه سيارة سريعة.'])
            for j,text in enumerate(phrase.split())]


def test_local_repeated_take_and_question_hook_are_explicit_heuristics():
    w=words();s=sentences(w);plan=validate_selection(local_selection(s,w),s,w)
    assert plan['remove']==[0]
    assert plan['hook']==2
    assert 'محلي' in plan['reason']
    assert plan['sounds'][0]['category']=='mechanical'


@pytest.mark.parametrize('raw',[{'filepath':'other.mp4'}, {'hook':999}, {'remove':[0,1,2,3]},
    {'hook':0,'remove':[0]}, {'corrections':[{'word':0,'text':'two words'}]},
    {'corrections':[{'word':True,'text':'word'}]}, {'sounds':[{'word':0,'category':'execute'}]},
    {'sounds':[{'word':0,'category':'impact','time':100}]},
    {'chapters':[{'segment':0,'title':'x','output_path':'x'}]},
    {'reels':[{'first':3,'last':0,'title':'x'}]}, {'motion':'arbitrary-code'}])
def test_model_cannot_invent_timestamps_paths_or_indices(raw):
    with pytest.raises(ValueError): validate_selection(raw,sentences(words()),words())


def test_deepseek_receives_transcript_data_and_returns_a_typed_plan(monkeypatch):
    from opencut.core import llm
    seen={}
    def query(prompt,config,system_prompt):
        seen.update(prompt=json.loads(prompt),provider=config.provider,model=config.model)
        return llm.LLMResponse(text='```json\n'+json.dumps({'hook':2,'remove':[0]})+'\n```',
                               provider='openrouter',model=config.model)
    monkeypatch.setattr(llm,'query_llm',query)
    w=words();cfg=llm.LLMConfig(provider='openrouter',model='deepseek/deepseek-v3.2',api_key='fake-test-key')
    raw,model=ask_deepseek(sentences(w),w,'رتب الكلام','levantine',cfg)
    assert validate_selection(raw,sentences(w),w)['hook']==2
    assert seen['provider']=='openrouter'
    assert seen['prompt']['arabic_dialect']=='levantine'
    assert 'source' not in seen['prompt'] and 'filepath' not in seen['prompt']
    assert model['model'].startswith('deepseek/')


def test_other_cloud_providers_are_rejected():
    from opencut.core.llm import LLMConfig
    with pytest.raises(ValueError,match='OpenRouter'):
        ask_deepseek(sentences(words()),words(),'edit','standard',LLMConfig(provider='openai',api_key='fake'))


def test_changed_source_or_changed_plan_cannot_be_applied(tmp_path,monkeypatch):
    from opencut.utils import media
    monkeypatch.setattr(media,'probe',lambda path:SimpleNamespace(has_real_video=True,duration=10))
    source=tmp_path/'test.mp4';source.write_bytes(b'fake-media-for-path-and-hash-boundaries')
    plan=create_plan(str(source),words(),'رتب الكلام',str(tmp_path),mode='local')
    assert load_reviewed_plan(plan['plan_path'],plan['plan_id'])['selection']['hook']==2
    source.write_bytes(b'changed')
    with pytest.raises(ValueError,match='Source video changed'):
        load_reviewed_plan(plan['plan_path'],plan['plan_id'])
    with pytest.raises(ValueError,match='Plan changed'):
        load_reviewed_plan(plan['plan_path'],'0'*64)


def test_language_and_dialect_catalog_is_accurately_scoped(client):
    result=client.get('/editing/languages').json
    assert len(LANGUAGES)==17 and len(DIALECTS)==7
    assert result['accuracy_tested_languages']==['en']
    assert 'spelling' in result['dialect_hint_applies_to']


def test_assembly_preserves_order_but_refuses_duplicate_source_ranges():
    from opencut.core.editing_pipeline import normalize_plan
    assert normalize_plan([dict(type='assembly',params={'ranges':[[5,6],[0,1]]})])[0]['params']['ranges']==[[5,6],[0,1]]
    with pytest.raises(ValueError,match='overlap'):
        normalize_plan([dict(type='assembly',params={'ranges':[[0,3],[2,4]]})])
