"""Editing invariants: real timestamps, deterministic transforms, no source moves."""
import math
from pathlib import Path

import pytest

from opencut.core.editing_toolkit import (
    MOTION_NAMES, bezier_progress, caption_groups, library_scan, motion_keyframes,
    semantic_sfx_plan, title_catalog, transcript_search, validate_words,
    write_word_captions,
)


def words():
    return [dict(start=i*.5,end=i*.5+.4,text=t) for i,t in enumerate(['أَهلاً','بالعالم','سيارة','سريع','نجاح'])]


def test_every_motion_has_distinct_finite_editable_transforms():
    signatures=set()
    for preset in MOTION_NAMES:
        keys=motion_keyframes(preset,3)
        assert keys[0]['time']==0 and keys[-1]['time']==3
        assert all(math.isfinite(v) for k in keys for v in k.values())
        assert all(k['scale']>0 for k in keys)
        signatures.add(tuple(tuple(k.values()) for k in keys))
    assert len(signatures)==28


def test_strength_and_curve_actually_change_motion():
    assert motion_keyframes('push_in',2,'strong')[-1]['scale']>motion_keyframes('push_in',2,'gentle')[-1]['scale']
    assert motion_keyframes('push_in',2,curve=[0,0,1,1])!=motion_keyframes('push_in',2,curve=[.8,0,1,1])


def test_curve_inverts_time_instead_of_using_parameter_as_time():
    assert bezier_progress(.5,[0,0,1,1])==pytest.approx(.5)
    assert bezier_progress(.5,[.8,0,1,1])<.3
    assert bezier_progress(0)==pytest.approx(0,abs=1e-8)
    assert bezier_progress(1)==pytest.approx(1,abs=1e-8)


@pytest.mark.parametrize('control',[[2,0,0,1],[0,0,float('nan'),1],[],['bad',0,0,1]])
def test_invalid_curve_is_rejected(control):
    with pytest.raises(ValueError): bezier_progress(.5,control)


@pytest.mark.parametrize('bad',[[dict(start=1,end=.5,text='bad')],
    [dict(start=0,end=1,text='one'),dict(start=.5,end=2,text='two')],
    [dict(start=float('nan'),end=1,text='bad')],[]])
def test_invalid_word_timing_is_rejected(bad):
    with pytest.raises(ValueError): validate_words(bad)


def test_word_captions_preserve_exact_times_and_arabic(tmp_path):
    result=write_word_captions(words(),str(tmp_path),1)
    assert len(result['captions'])==5
    assert result['captions'][1]['start']==.5
    assert 'أَهلاً' in Path(result['output_path']).read_text(encoding='utf-8')
    assert '00:00:00,500 --> 00:00:00,900' in Path(result['output_path']).read_text(encoding='utf-8')


def test_caption_duration_and_gaps_split_groups():
    assert len(caption_groups(words(),3,.9))==3
    spaced=[dict(start=0,end=.2,text='one'),dict(start=2,end=2.4,text='two')]
    assert len(caption_groups(spaced))==2


def test_arabic_search_normalizes_diacritics_and_alef():
    result=transcript_search(words(),'اهلا بالعالم')
    assert len(result['matches'])==1
    assert result['markers'][0]['time']==0
    assert result['matches'][0]['end']==.9


def test_library_returns_plan_without_moving_or_deleting(tmp_path):
    media=tmp_path/'clip.mp4'; media.write_bytes(b'test')
    (tmp_path/'key.secret').write_text('not media')
    result=library_scan(str(tmp_path))
    assert len(result['items'])==1 and result['files_moved'] is False
    assert result['bins']['video']==[str(media)]
    assert media.read_bytes()==b'test'


def test_sound_cues_follow_words_and_honestly_report_engine():
    result=semantic_sfx_plan(words())
    assert [e['category'] for e in result['events']]==['mechanical','whoosh','musical_hit']
    assert result['events'][0]['time']==1
    assert result['generative_audio'] is False


def test_title_recipes_are_unique_and_renderable_catalog_ids():
    titles=title_catalog()
    assert len({t['id'] for t in titles})==25


def test_toolkit_catalog_and_csrf(client,csrf_token):
    assert len(client.get('/editing/catalog').json['motion_presets'])==28
    assert client.post('/editing/curve',json={}).status_code==403
    response=client.post('/editing/curve',json={'control':[0,0,1,1]},headers={'X-OpenCut-Token':csrf_token})
    assert response.status_code==200
    assert response.json['samples'][30]['value']==pytest.approx(.5)
    bad=client.post('/editing/curve',json={'control':[0,0,2,1]},headers={'X-OpenCut-Token':csrf_token})
    assert bad.status_code==400


def test_faster_whisper_loads_verified_local_path_without_revision_kwarg(monkeypatch,tmp_path):
    import sys
    from types import SimpleNamespace
    from opencut.core import captions,model_safety
    from opencut.utils.config import CaptionConfig
    captured={}
    def snapshot(repo,**kwargs):
        captured.update(repo=repo,**kwargs)
        return str(tmp_path)
    monkeypatch.setattr(model_safety,'safe_snapshot_download',snapshot)
    monkeypatch.setitem(sys.modules,'torch',SimpleNamespace(cuda=SimpleNamespace(is_available=lambda:False)))
    class StrictModel:
        def __init__(self,path,*,device,compute_type):
            captured['loaded_path']=path
        def transcribe(self,*args,**kwargs):
            segment=SimpleNamespace(text='hello',start=0.,end=1.,words=[SimpleNamespace(word='hello',start=0.,end=1.,probability=.99)],avg_logprob=-.01,no_speech_prob=0.)
            return iter([segment]),SimpleNamespace(language='en',language_probability=.99,duration=1.)
    monkeypatch.setitem(sys.modules,'faster_whisper',SimpleNamespace(WhisperModel=StrictModel))
    result=captions._transcribe_faster_whisper(str(tmp_path/'audio.wav'),CaptionConfig(model='tiny',language='en'))
    assert captured['loaded_path']==str(tmp_path)
    assert captured['repo']=='Systran/faster-whisper-tiny'
    assert captured['revision']=='d90ca5fe260221311c53c58e660288d3deb8d356'
    assert result.segments[0].text=='hello'
