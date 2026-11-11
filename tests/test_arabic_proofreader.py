import json
from pathlib import Path

import pytest
import numpy as np

from opencut.core import arabic_proofreader as proof


def transcript(tmp_path,text='ذهبت الي الجامعه صباحا'):
    words=[dict(text=t,start=i*.5,end=(i+1)*.5) for i,t in enumerate(text.split())]
    path=tmp_path/'transcript.json';path.write_text(json.dumps(dict(words=words),ensure_ascii=False),encoding='utf-8')
    return path,words


def correction(text,before,after,confidence=.98):
    start=text.index(before)
    return dict(start=start,end=start+len(before),original=before,replacement=after,confidence=confidence,category='spelling')


def fake(monkeypatch,rows):
    monkeypatch.setattr(proof,'_worker',lambda text,scratch:dict(engine='AraSpellX',corrections=rows,source_revision='fixture',model_revision='fixture'))


def test_only_reviewed_words_change_and_timing_and_source_are_preserved(tmp_path,monkeypatch):
    path,words=transcript(tmp_path);original=path.read_bytes();text=' '.join(w['text'] for w in words)
    fake(monkeypatch,[correction(text,'الي','إلى'),correction(text,'الجامعه','الجامعة')])
    preview=proof.preview_proofreading(str(path),str(tmp_path/'out'))
    assert len(preview['suggestions'])==2 and path.read_bytes()==original
    result=proof.apply_proofreading(preview['plan_path'],preview['plan_id'],[1],str(tmp_path/'out'))
    actual=json.loads(Path(result['output_path']).read_text(encoding='utf-8'))['words']
    assert actual[1]['text']=='الي' and actual[2]['text']=='الجامعة'
    assert [(w['start'],w['end']) for w in actual]==[(w['start'],w['end']) for w in words]
    assert path.read_bytes()==original and result['timing_preserved']


def test_names_numbers_diacritics_and_punctuation_are_protected():
    words=[dict(text=t,start=i,end=i+1) for i,t in enumerate(['علي','2026','أَهْلًا','جامعه،'])]
    text=' '.join(w['text'] for w in words)
    raw=[correction(text,'علي','على'),correction(text,'2026','٢٠٢٦'),
        correction(text,'أَهْلًا','أهلا'),correction(text,'جامعه،','جامعة.')]
    accepted,suppressed=proof._filter(words,raw,['علي'],.9)
    assert not accepted
    assert {r['reason'] for r in suppressed}=={'protected_term','number','diacritized_word','punctuation_number_or_latin_change'}


def test_multiword_protected_names_and_split_merge_suggestions():
    words=[dict(text=t,start=i,end=i+1) for i,t in enumerate(['احمد','علي','الي','الجامعه'])]
    text=' '.join(w['text'] for w in words)
    raw=[correction(text,'احمد','أحمد'),correction(text,'الي الجامعه','إلىالجامعة'),correction(text,'الجامعه','ال جامعة')]
    accepted,suppressed=proof._filter(words,raw,['أحمد علي'],.9)
    assert not accepted and len(suppressed)==3


@pytest.mark.parametrize('confidence',[float('nan'),True,1.1,-1,'0.99'])
def test_invalid_confidence_never_publishes_a_plan(tmp_path,monkeypatch,confidence):
    path,words=transcript(tmp_path);fake(monkeypatch,[correction(' '.join(w['text'] for w in words),'الي','إلى',confidence)])
    with pytest.raises(RuntimeError,match='confidence'):proof.preview_proofreading(str(path),str(tmp_path/'out'))
    assert not list((tmp_path/'out').glob('arabic_spelling_plan_*.json'))


def test_changed_plan_or_source_cannot_be_applied(tmp_path,monkeypatch):
    path,words=transcript(tmp_path);fake(monkeypatch,[correction(' '.join(w['text'] for w in words),'الي','إلى')])
    preview=proof.preview_proofreading(str(path),str(tmp_path))
    path.write_text('{}')
    with pytest.raises(ValueError,match='Transcript changed'):proof.apply_proofreading(preview['plan_path'],preview['plan_id'],[0],str(tmp_path))
    Path(preview['plan_path']).write_text('{}')
    with pytest.raises(ValueError,match='plan changed'):proof.apply_proofreading(preview['plan_path'],preview['plan_id'],[0],str(tmp_path))


@pytest.mark.parametrize('selected',[[],[0,0],[True],['0'],[77]])
def test_apply_needs_valid_explicit_review_selection(tmp_path,monkeypatch,selected):
    path,words=transcript(tmp_path);fake(monkeypatch,[correction(' '.join(w['text'] for w in words),'الي','إلى')])
    preview=proof.preview_proofreading(str(path),str(tmp_path))
    with pytest.raises(ValueError):proof.apply_proofreading(preview['plan_path'],preview['plan_id'],selected,str(tmp_path/'out'))
    assert not list((tmp_path/'out').glob('reviewed_arabic_transcript_*.json'))


def test_low_confidence_is_shown_as_suppressed():
    words=[dict(text='الي',start=0,end=1)]
    accepted,suppressed=proof._filter(words,[correction('الي','الي','إلى',.89)],[],.9)
    assert not accepted and suppressed[0]['reason']=='low_confidence'


def test_proofreading_routes_require_csrf(client):
    for route in ['/editing/arabic-spelling/preview','/editing/arabic-spelling/apply']:
        assert client.post(route,json={}).status_code==403


@pytest.mark.parametrize('length',[1,3,13])
def test_relative_attention_diagonals_match_direct_distance_lookup(length):
    from opencut.tools.araspell_numpy import _diagonals
    scores=np.random.default_rng(4).normal(size=(2,length,2*length-1)).astype(np.float32)
    expected=np.stack([np.stack([scores[h,i,length-1-i+j] for j in range(length)]) for h in range(2) for i in range(length)]).reshape(2,length,length)
    np.testing.assert_array_equal(_diagonals(scores),expected)
