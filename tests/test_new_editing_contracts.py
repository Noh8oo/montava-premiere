"""Boundaries that media-only smoke checks cannot establish."""
import json
from dataclasses import replace
import pytest
from opencut.core import ai_cost_preview as cost
from opencut.core.llm import LLMConfig,LLMResponse,_query_openrouter


def config():return LLMConfig(provider='openrouter',model='deepseek/deepseek-v3.2',api_key='fake-test-key')


def test_cost_quote_binds_input_and_is_single_use(monkeypatch):
    monkeypatch.setattr(cost,'provider_prices',lambda model:dict(prompt=.0000003,completion=.0000005))
    content=dict(description='مشهد عربي',recipe='text_bounce_clean')
    quote=cost.create_quote('gallery',content,config())
    assert quote['no_paid_request_sent'] and quote['inference_estimate_usd']>0
    cfg=cost.accept_quote(quote['quote_id'],'gallery',content,config())
    assert cfg.price_caps==dict(prompt=.3,completion=.5,request=0)
    with pytest.raises(ValueError,match='expired'):cost.accept_quote(quote['quote_id'],'gallery',content,config())
    quote=cost.create_quote('gallery',content,config())
    with pytest.raises(ValueError,match='changed'):cost.accept_quote(quote['quote_id'],'gallery',dict(content,description='changed'),config())


def test_paid_http_request_enforces_preview_price_and_input_caps(monkeypatch):
    from opencut.core import llm
    seen=[]
    def http(url,**kwargs):
        seen.append(kwargs['data']);return dict(model=config().model,choices=[dict(message=dict(content='{}'))])
    monkeypatch.setattr(llm,'_http_json',http)
    cfg=replace(config(),price_caps=dict(prompt=.3,completion=.5,request=0),input_token_bound=1200)
    _query_openrouter('قصير','system',cfg)
    assert seen[0]['provider']==dict(allow_fallbacks=False,max_price=cfg.price_caps)
    with pytest.raises(RuntimeError,match='budget'):_query_openrouter('x'*2000,'',cfg)
    assert len(seen)==1


def test_quote_expiry_and_model_change(monkeypatch):
    monkeypatch.setattr(cost,'provider_prices',lambda model:dict(prompt=0,completion=0))
    content={'recipe':'text_bounce_clean'};quote=cost.create_quote('gallery',content,config())
    monkeypatch.setattr(cost.time,'time',lambda:10**12)
    with pytest.raises(ValueError,match='expired'):cost.accept_quote(quote['quote_id'],'gallery',content,config())


def test_gallery_model_is_typed_data_and_cannot_change_recipe(monkeypatch):
    from opencut.core.motion_gallery import plan_scene
    from opencut.core import llm
    recipe='text_bounce_clean'
    monkeypatch.setattr(llm,'query_llm',lambda *a,**kw:LLMResponse(text=json.dumps(dict(recipe=recipe,title='مرحبا',values=[1,2])),provider='openrouter',model=config().model))
    result=plan_scene('عنوان عربي',recipe,config());assert result['requires_review'] and not result['code_generated']
    monkeypatch.setattr(llm,'query_llm',lambda *a,**kw:LLMResponse(text=json.dumps(dict(recipe='text_bounce_gold')),provider='openrouter',model=config().model))
    with pytest.raises(ValueError,match='changed'):plan_scene('عنوان عربي',recipe,config())


@pytest.mark.parametrize('bad',[{'recipe':'text_bounce_clean','code':'run'}, {'recipe':'text_bounce_clean','values':[-1]}, {'recipe':'text_bounce_clean','duration':100}, {'recipe':'text_bounce_clean','accent':'file:///x'}])
def test_gallery_rejects_unbounded_model_specs(bad):
    from opencut.core.motion_gallery import validate_spec
    with pytest.raises(ValueError):validate_spec(bad)


def test_stock_license_and_destination_are_revalidated():
    from opencut.core.open_stock import _asset_url,_item
    for url in ['http://upload.wikimedia.org/x','https://example.org/x','https://upload.wikimedia.org@evil.test/x']:
        with pytest.raises(ValueError):_asset_url(url)
    assert _item(dict(imageinfo=[dict(extmetadata={'LicenseShortName':{'value':'CC-BY-SA'}})])) is None


def test_tracking_simplification_retains_loss_boundaries_and_non_linear_motion():
    from opencut.core.filmcraft_tracking import _simplify
    points=[dict(time=i*100,x=i*3,y=0,scale=100,visible=i<5 or i>=8) for i in range(12)]
    simplified=_simplify(points);assert {0,400,500,700,800,1100}<={p['time'] for p in simplified}
    points[3]['x']=100;assert points[3] in _simplify(points)


def test_sentence_zoom_preserves_timing_and_source_offset():
    from opencut.core.filmcraft_motion import sentence_keys
    words=[dict(start=5,end=5.5,text='أول.'),dict(start=6,end=6.4,text='ثان.'),dict(start=7,end=7.4,text='ثالث.')]
    keys=sentence_keys(words,3,offset=5)
    assert keys[0]['time']==0 and keys[-1]['time']==3
    assert [k['time'] for k in keys]==sorted(k['time'] for k in keys)
    assert max(k['scale'] for k in keys)==1.12
    with pytest.raises(ValueError,match='overlap'):sentence_keys(words,2,offset=20)


def test_scene_plans_cannot_supply_paths_or_arbitrary_graphs():
    from opencut.core.semantic_exports import validate_scenes
    from opencut.core.editing_pipeline import normalize_plan
    valid=[dict(word=2,spec=dict(recipe='data_counter_gold',title='مرحبا',duration=2))]
    assert normalize_plan([dict(type='planned_scenes',params={'events':valid})])[0]['params']['events'][0]['word']==2
    for bad in [[dict(word=-1,spec=valid[0]['spec'])],[dict(word=True,spec=valid[0]['spec'])],
                [dict(word=0,spec=dict(valid[0]['spec'],duration=12))],
                [dict(word=0,spec=dict(valid[0]['spec'],filepath='external.mp4'))]]:
        with pytest.raises(ValueError):validate_scenes(bad)


def test_semantic_scene_indices_are_checked_and_request_can_be_multiline():
    from opencut.core.semantic_editing import validate_selection,sentences,_label
    words=[dict(start=0,end=.5,text='مرحبا.')]
    assert _label('رتب الفيديو\nواختر عنوانا','request')=='رتب الفيديو واختر عنوانا'
    with pytest.raises(ValueError,match='scene word'):
        validate_selection(dict(scenes=[dict(word=5,spec=dict(recipe='text_bounce_gold',duration=1))]),sentences(words),words)


def test_gallery_private_temp_permission_failure_is_immediate(tmp_path,monkeypatch):
    from opencut.core import motion_gallery
    calls=[]
    def denied(*args):calls.append(args);raise PermissionError('test denial')
    monkeypatch.setattr(motion_gallery.os,'mkdir',denied)
    with pytest.raises(RuntimeError,match='writable'):
        with motion_gallery._scratch(str(tmp_path)):pass
    assert len(calls)==1


def test_source_free_jobs_use_a_generated_output_subdirectory(tmp_path,monkeypatch):
    from opencut import helpers
    from opencut.routes.editing_toolkit_routes import _directory
    monkeypatch.setattr(helpers,'_resolve_output_dir',lambda *args:str(tmp_path))
    assert _directory({},'gallery_render')==str(tmp_path/'OpenCut-Generated')
    assert (tmp_path/'OpenCut-Generated').is_dir()
    monkeypatch.chdir(tmp_path)
    assert _directory({},'')==str(tmp_path/'OpenCut-Generated')
