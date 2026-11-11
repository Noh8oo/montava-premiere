"""Known text errors, reviewed speech plans and local carousel input boundaries."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest

from opencut.core import transcript_quality as quality, speech_activity as speech, carousel


def test_known_errors_and_empty_reference():
    result=quality._metrics('one two three','one four')
    assert result['substitutions']==1 and result['deletions']==1
    assert result['wer']==pytest.approx(2/3)
    assert quality._metrics('','invented words')['insertions']==2
    assert quality._metrics('','')['wer']==0


def test_arabic_normalization_keeps_strict_result_and_originals(tmp_path):
    reference=tmp_path/'reference.txt';reference.write_text('أَهْلًا، رقم ١٢',encoding='utf-8')
    transcript=tmp_path/'transcript.json';transcript.write_text(json.dumps({'segments':[{'text':'اهلا رقم 12'}]}),encoding='utf-8')
    original=reference.read_bytes(),transcript.read_bytes()
    result=quality.compare_transcripts(str(reference),str(transcript),str(tmp_path),'arabic_basic')
    assert result['selected']['wer']==0 and result['strict']['wer']>0
    assert (reference.read_bytes(),transcript.read_bytes())==original
    assert quality.normalize('فتاة هدى',True)!='فتاه هدي'
    assert Path(result['output_path']).is_file()


def test_subtitle_text_only_and_input_limits(tmp_path):
    path=tmp_path/'words.srt';path.write_text('1\n00:00:01,000 --> 00:00:02,000\nمرحبا بالعالم\n',encoding='utf-8')
    assert quality._text(str(path))=='مرحبا بالعالم'
    path=tmp_path/'too-long.txt';path.write_text('word '*5001,encoding='utf-8')
    with pytest.raises(ValueError,match='5000'):quality._text(str(path))
    path=tmp_path/'bad.json';path.write_text('{"segments":[{"text":4}]}')
    with pytest.raises(ValueError,match='Invalid'):quality._text(str(path))


def mock_speech(tmp_path,monkeypatch,ranges):
    from opencut.utils import media
    source=tmp_path/'source.mp4';source.write_bytes(b'original video')
    monkeypatch.setattr(media,'probe',lambda p:SimpleNamespace(has_real_video=True,has_audio=True,duration=2,video=SimpleNamespace(fps=24)))
    monkeypatch.setattr(speech,'_model_identity',lambda:dict(provider='fixture'))
    monkeypatch.setattr(speech,'_activity',lambda *a:ranges)
    def decode(args):
        with wave.open(args[-1],'wb') as handle:
            handle.setnchannels(1);handle.setsampwidth(2);handle.setframerate(16000);handle.writeframes(b'\0\0'*32000)
    monkeypatch.setattr(speech.kit,'_ffmpeg',decode)
    return source


def test_reviewed_speech_plan_rejects_changed_source_and_plan(tmp_path,monkeypatch):
    source=mock_speech(tmp_path,monkeypatch,[dict(start=1600,end=16000)])
    result=speech.preview_speech_cut(str(source),str(tmp_path))
    assert result['ranges']==[[2/24,1]] and result['requires_review']
    source.write_bytes(b'changed source')
    with pytest.raises(ValueError,match='Source video changed'):
        speech.apply_speech_cut(result['plan_path'],result['plan_id'],str(tmp_path))
    Path(result['plan_path']).write_text('{}')
    with pytest.raises(ValueError,match='plan changed'):
        speech.apply_speech_cut(result['plan_path'],result['plan_id'],str(tmp_path))


@pytest.mark.parametrize('ranges',[[],[dict(start=100,end=300),dict(start=200,end=400)],
    [dict(start=True,end=100)], [dict(start=0,end=0)], [dict(start=0,end=20)]*201])
def test_bad_vad_ranges_never_publish_a_plan(tmp_path,monkeypatch,ranges):
    source=mock_speech(tmp_path,monkeypatch,ranges)
    with pytest.raises((ValueError,RuntimeError)):speech.preview_speech_cut(str(source),str(tmp_path))
    assert not list(tmp_path.glob('speech_cut_plan_*.json'))


@pytest.mark.parametrize('kwargs',[dict(look='unknown'),dict(images=[]),dict(width=True),dict(width=1920),dict(duration=float('nan'))])
def test_carousel_rejects_invalid_requests_before_rendering(tmp_path,monkeypatch,kwargs):
    monkeypatch.setattr(carousel,'_render',lambda *a:pytest.fail('Invalid request reached browser'))
    options=dict(images=['a.png']*3,output_dir=str(tmp_path));options.update(kwargs)
    with pytest.raises(ValueError):carousel.render_carousel(**options)


def test_bundled_renderer_and_vad_hashes():
    manifest=json.loads((carousel.ROOT/'third_party/polish-tools-sources.json').read_text(encoding='utf-8'))
    for row in manifest['three']['files']:
        assert hashlib.sha256((carousel.ROOT/'third_party/threejs'/row['filename']).read_bytes()).hexdigest()==row['sha256']
    assert speech._model_identity()['provider'].startswith('faster-whisper')


def test_new_routes_require_csrf(client):
    for route in ['/editing/transcript-quality','/editing/speech-cut/preview','/editing/speech-cut/apply','/editing/carousel']:
        assert client.post(route,json={}).status_code==403


@pytest.mark.parametrize('fps,ntsc',[(24,False),(30,False),(60,False),(120,False),
    (24000/1001,True),(23.98,True),(30000/1001,True),(59.94,True),(119.88,True)])
def test_interchange_does_not_slow_integer_frame_rates(fps,ntsc):
    from opencut.utils.media import VideoStream
    stream=VideoStream(fps=fps)
    assert stream.ntsc is ntsc and stream.effective_timebase==round(fps)
