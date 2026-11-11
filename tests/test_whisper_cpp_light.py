import pytest
from opencut.core.whisper_cpp_light import parse, status, transcribe


def row(text='مرحبا', start=0, end=500):
    return dict(text=text, offsets={'from': start, 'to': end})


def test_complete_arabic_words_and_final_number_preserved():
    result = parse(dict(transcription=[row('',0,0), row(), row('1991',500,1000)]),1)
    assert result['text']=='مرحبا 1991'
    assert result['words'][-1]['end']==1
    assert result['segments'][-1]['words'][0]['text']=='1991'


@pytest.mark.parametrize('rows', [
    [row('مرحبا بكم')], [row(end=0)], [row(start=-1)], [row(end=float('nan'))],
    [row(end=True)], [row(),row(start=400,end=600)], [row(end=2000)], [row('\ufffd')],
])
def test_invalid_boundaries_or_partial_word_not_invented(rows):
    with pytest.raises(ValueError):parse(dict(transcription=rows),1)


def test_silence_is_empty():
    assert parse(dict(transcription=[row('',0,0)]),1)['words']==[]


def test_control_timestamp_does_not_extend_last_word_into_padding():
    word=row('البارودي؟',0,5000)
    word['tokens']=[dict(text='البارودي',offsets={'from':0,'to':700}),
                    dict(text='؟',offsets={'from':700,'to':900}),
                    dict(text='[_TT_250]',offsets={'from':5000,'to':5000})]
    assert parse(dict(transcription=[word]),1)['words'][0]['end']==.9
    word['tokens'][0]['text']='مفقود'
    with pytest.raises(ValueError,match='cover'):parse(dict(transcription=[word]),1)


def test_hints_rejected_before_any_runtime_or_network():
    with pytest.raises(ValueError,match='hints'):
        transcribe('unused.wav','unused',hotwords='عبدالله')


def test_point_token_keeps_native_word_interval_and_requires_review():
    word=row('هو',390,430)
    word['tokens']=[dict(text=' هو',offsets={'from':390,'to':390})]
    result=parse(dict(transcription=[word]),1)['words'][0]
    assert (result['start'],result['end'])==(.39,.43)
    assert result['timing_method']=='native_word_row_point_token_review'
    assert result['human_review_required'] is True
    word['offsets']['to']=390
    with pytest.raises(ValueError):parse(dict(transcription=[word]),1)


@pytest.mark.parametrize('reason',['cancel','timeout'])
def test_real_child_is_stopped_on_cancel_or_timeout(monkeypatch,tmp_path,reason):
    import subprocess,sys
    from opencut.core import whisper_cpp_light as light
    children=[];real_popen=subprocess.Popen
    def spawn(*args,**kwargs):
        process=real_popen(*args,**kwargs);children.append(process);return process
    monkeypatch.setattr(light.subprocess,'Popen',spawn)
    if reason=='cancel':
        def cancelled():raise RuntimeError('cancelled')
        monkeypatch.setattr(light,'_check_cancelled',cancelled)
    with pytest.raises((RuntimeError,TimeoutError)):
        light._run([sys.executable,'-c','import time; time.sleep(30)'],tmp_path,.01)
    assert len(children)==1 and children[0].poll() is not None


def test_missing_optional_assets_reported(monkeypatch,tmp_path):
    monkeypatch.setenv('OPENCUT_WHISPER_CPP_DIR',str(tmp_path))
    assert status()['available'] is False
    assert status()['offline'] is True
