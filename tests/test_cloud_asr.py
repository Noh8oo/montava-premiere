"""Cloud transcription boundaries; no real key, network or model used."""
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from opencut.core import cloud_asr as cloud


def response():
    return dict(text='مرحبا أحمد 1991',words=[dict(word=t,start=i*.5,end=(i+1)*.5)
        for i,t in enumerate(['مرحبا','أحمد','1991'])],usage=dict(cost=.00001))


@pytest.fixture
def source(tmp_path,monkeypatch):
    path=tmp_path/'source.wav'
    with wave.open(str(path),'wb') as f:f.setparams((1,2,16000,0,'NONE','not compressed'));f.writeframes(bytes(64000))
    from opencut.utils import media
    monkeypatch.setattr(media,'probe',lambda p:SimpleNamespace(has_audio=True,duration=2))
    monkeypatch.setattr(cloud,'prices',lambda model:dict(model=model,maximum_usd_per_second=.00001,provider_count=1))
    return path


def test_estimate_is_keyless_and_sends_no_audio(source,monkeypatch):
    monkeypatch.setattr(cloud,'_json',lambda *a:pytest.fail('Audio request during estimate'))
    quote=cloud.quote(str(source))
    assert quote['no_audio_sent'] and quote['estimate_usd']==pytest.approx(.00012)
    assert not any('key' in key for key in quote)


@pytest.mark.parametrize('change',[dict(words=[]),dict(words=None),dict(text='مرحبا أحمد 2026'),
    dict(words=[dict(word='مرحبا',start=0,end=0)]),dict(words=[dict(word='مرحبا',start=True,end=1)]),
    dict(words=[dict(word='مرحبا',start=0,end=float('nan'))]),dict(words=[dict(word='مرحبا',start=0,end=20)])])
def test_no_missing_or_fabricated_word_timing(change):
    data=response();data.update(change)
    with pytest.raises(ValueError):cloud.parse_response(data,2)


def test_nested_word_overlap_rejected():
    data=response();data['words'][1]['start']=.2
    with pytest.raises(ValueError,match='Overlapping'):cloud.parse_response(data,2)


def test_real_words_and_number_retained_without_fabricated_confidence():
    result=cloud.parse_response(response(),2)
    assert result['words'][-1]['text']=='1991'
    assert result['segments'][0]['text']=='مرحبا أحمد 1991'
    assert 'confidence' not in result['words'][0]
    assert cloud.parse_response(dict(text='',words=[]),2)['silent']


def test_confirmed_result_publishes_text_timing_srt_without_key(source,tmp_path,monkeypatch):
    quote=cloud.quote(str(source));calls=[]
    def http(url,body,key):calls.append((url,body));return response()
    monkeypatch.setattr(cloud,'_json',http)
    def ffmpeg(args):Path(args[-1]).write_bytes(source.read_bytes())
    monkeypatch.setattr(cloud,'_ffmpeg',ffmpeg)
    result=cloud.transcribe(str(source),str(tmp_path/'out'),quote['quote_id'],api_key='test-secret',upload_confirmed=True)
    assert calls[0][0]=='https://openrouter.ai/api/v1/audio/transcriptions'
    assert calls[0][1]['timestamp_granularities']==['word','segment']
    assert calls[0][1]['model']==cloud.MODELS['turbo']
    assert Path(result['srt_path']).is_file() and result['reported_cost_usd']==.00001
    assert 'test-secret' not in Path(result['output_path']).read_text(encoding='utf-8')
    assert not list((tmp_path/'out').glob('cloud_asr_*/'))
    with pytest.raises(ValueError,match='used'):
        cloud.transcribe(str(source),str(tmp_path/'out'),quote['quote_id'],api_key='test-secret',upload_confirmed=True)


@pytest.mark.parametrize('kind',['unconfirmed','missing_key','source_changed','expired','price_increased','wrong_model'])
def test_invalid_approval_never_uploads(source,tmp_path,monkeypatch,kind):
    quote=cloud.quote(str(source));kwargs=dict(api_key='test-secret',upload_confirmed=True)
    if kind=='unconfirmed':kwargs['upload_confirmed']=False
    if kind=='missing_key':kwargs['api_key']=''
    if kind=='source_changed':source.write_bytes(source.read_bytes()+b'x')
    if kind=='expired':cloud._quotes[quote['quote_id']]['expires']=0
    if kind=='price_increased':monkeypatch.setattr(cloud,'prices',lambda m:dict(maximum_usd_per_second=.00002))
    if kind=='wrong_model':kwargs['model']=cloud.MODELS['large']
    monkeypatch.setattr(cloud,'_json',lambda *a:pytest.fail('Unreviewed upload'))
    with pytest.raises(ValueError):cloud.transcribe(str(source),str(tmp_path/'out'),quote['quote_id'],**kwargs)


def test_failed_provider_never_publishes_partial_transcript(source,tmp_path,monkeypatch):
    quote=cloud.quote(str(source))
    monkeypatch.setattr(cloud,'_ffmpeg',lambda args:Path(args[-1]).write_bytes(source.read_bytes()))
    monkeypatch.setattr(cloud,'_json',lambda *a:dict(text='مرحبا',words=[]))
    with pytest.raises(ValueError):cloud.transcribe(str(source),str(tmp_path/'out'),quote['quote_id'],api_key='test-secret',upload_confirmed=True)
    assert not list((tmp_path/'out').iterdir())


@pytest.mark.parametrize('rate',[float('nan'),-1,.01])
def test_unsupported_or_expensive_prices_are_rejected(monkeypatch,rate):
    monkeypatch.setattr(cloud,'_json',lambda *a:dict(data=dict(id=cloud.MODELS['turbo'],endpoints=[dict(pricing=dict(prompt=rate,completion=0))])))
    with pytest.raises(ValueError):cloud.prices(cloud.MODELS['turbo'])


def test_provider_error_never_echoes_credential(monkeypatch):
    from urllib.error import HTTPError
    def open_error(*a,**k):raise HTTPError('https://openrouter.ai',401,'test-secret',{},BytesIO(b'test-secret'))
    monkeypatch.setattr(cloud,'build_opener',lambda *a:SimpleNamespace(open=open_error))
    with pytest.raises(RuntimeError) as error:cloud._json('https://openrouter.ai/api/v1/audio/transcriptions',{},'test-secret')
    assert 'test-secret' not in str(error.value) and '401' in str(error.value)
