import json
from pathlib import Path
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from opencut.core import workflow_review as review, workflow_media as media


@pytest.fixture
def transcript(tmp_path, monkeypatch):
    source = tmp_path / 'source.mp4'; source.write_bytes(b'original video fixture')
    words = [dict(text=t, start=i + .2, end=i + .7) for i,t in enumerate(['واحد','اثنان.','ثلاثة','أربعة.'])]
    path = tmp_path / 'words.json'; path.write_text(json.dumps(dict(words=words)), encoding='utf-8')
    from opencut.utils import media as probe_module
    monkeypatch.setattr(probe_module, 'probe', lambda p: SimpleNamespace(has_real_video=True, duration=5))
    return str(source), str(path), str(tmp_path / 'out')


def plan(result):
    return json.loads(Path(result['plan_path']).read_text(encoding='utf-8'))


def test_word_timing_updates_both_word_tables_and_preserves_text(transcript, monkeypatch):
    from opencut.utils import media as probe_module
    monkeypatch.setattr(probe_module, 'probe', lambda _: SimpleNamespace(has_audio=True, duration=5))
    source, path, output = transcript
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    data['segments'] = [dict(text='نص أصلي', words=data['words'][:2]),
                        dict(text='مقطع آخر', start=2, end=4, words=data['words'][2:])]
    Path(path).write_text(json.dumps(data), encoding='utf-8')
    initial = review.word_timing_review(*transcript)
    with pytest.raises(ValueError, match='non-overlapping'):
        review.word_timing_review(*transcript, revision=initial['revision'],
                                  corrections=[dict(index=0, start=.2, end=1.5)])
    result = review.word_timing_review(*transcript, revision=initial['revision'],
                                       corrections=[dict(index=0, start=.25, end=.7)])
    corrected = json.loads(Path(result['output_path']).read_text(encoding='utf-8'))
    assert corrected['words'] == [word for segment in corrected['segments'] for word in segment['words']]
    assert corrected['segments'][0]['start'] == .25
    assert corrected['segments'][0]['text'] == 'نص أصلي'
    assert corrected['words'][1:] == data['words'][1:]
    assert corrected['segments'][1] == data['segments'][1]
    assert review.digest(path) == initial['revision']


def test_text_noop_keeps_all_source_pauses_and_tail(transcript):
    result = review.text_preview(*transcript)
    assert result['ranges'] == [[0,5]]
    assert result['duration'] == 5
    assert [w['text'] for w in plan(result)['words']] == ['واحد','اثنان.','ثلاثة','أربعة.']


def test_delete_and_reorder_never_restore_deleted_speech(transcript):
    result = review.text_preview(*transcript, deleted_indices=[1], block_order=[1,0])
    p = plan(result)
    assert [w['text'] for w in p['words']] == ['ثلاثة','أربعة.','واحد']
    assert p['ranges'] == [[1.9500000000000002,5],[0,.95]]
    assert all(not (a < 1.2 < b) for a,b in p['ranges'])
    assert p['words'][0]['start'] == pytest.approx(.25)
    assert p['duration'] == pytest.approx(4.)


@pytest.mark.parametrize('kwargs', [dict(deleted_indices=[True]),dict(deleted_indices=[100]),dict(deleted_indices=[1,1]),
    dict(deleted_indices=[0,1,2,3]),dict(block_order=[0]),dict(block_order=[0,0]),dict(block_order=[1,False])])
def test_bad_text_edits_rejected(transcript, kwargs):
    with pytest.raises(ValueError): review.text_preview(*transcript, **kwargs)


def test_transcript_change_invalidates_review(transcript):
    result = review.text_preview(*transcript)
    Path(transcript[1]).write_text('{"words":[]}', encoding='utf-8')
    with pytest.raises(ValueError, match='changed'):
        review.apply_text_edit(result['plan_path'], result['plan_id'], transcript[2])


def test_forged_ranges_rejected_even_with_recomputed_plan_hash(transcript):
    result = review.text_preview(*transcript)
    path = Path(result['plan_path']); data = plan(result)
    data['ranges'] = [[0,1]]; path.write_text(json.dumps(data), encoding='utf-8')
    with pytest.raises(ValueError, match='no longer matches'):
        review.apply_text_edit(str(path), review.digest(path), transcript[2])


def test_arabic_subtitle_qa_reports_overlap_and_speed_without_editing(tmp_path):
    path = tmp_path / 'bad.srt'
    path.write_text('1\n00:00:00,000 --> 00:00:00,500\nهذا نص طويل جدا لا يمكن قراءته بسرعة\n\n2\n00:00:00,400 --> 00:00:01,500\nمَرْحَبًا\n', encoding='utf-8')
    original = path.read_bytes()
    report = review.subtitle_review(str(path), str(tmp_path / 'out'))
    assert {'overlap','cps'} <= {x['rule'] for x in report['issues']}
    assert report['captions'][1]['visible_characters'] == 5
    assert path.read_bytes() == original and not report['text_changed'] and not report['timing_changed']


def write_audio(path, samples):
    with wave.open(str(path), 'wb') as f:
        f.setparams((1,2,48000,0,'NONE','not compressed'))
        f.writeframes((samples * 32767).astype('<i2').tobytes())


def test_ducking_reduces_music_only_during_voice_and_preserves_length(tmp_path):
    t = np.arange(48000 * 6) / 48000
    voice = .45 * np.sin(2 * np.pi * 330 * t) * ((t >= 2) & (t < 4))
    music = .2 * np.sin(2 * np.pi * 880 * t)
    source, bed = tmp_path / 'voice.wav', tmp_path / 'music.wav'
    write_audio(source, voice); write_audio(bed, music)
    originals = source.read_bytes(), bed.read_bytes()
    result = media.duck_music(str(source), str(bed), str(tmp_path / 'out'), music_db=0)
    with wave.open(result['ducked_music_path'], 'rb') as f:
        ducked = np.frombuffer(f.readframes(f.getnframes()), '<i2').reshape(-1,2).mean(axis=1) / 32768
    def rms(a,b): return np.sqrt(np.mean(ducked[int(a*48000):int(b*48000)] ** 2))
    assert rms(2.8,3.5) < .5 * rms(.5,1.5)
    assert rms(5,5.8) > .85 * rms(.5,1.5)
    assert len(ducked) == len(t) and result['audio_samples'] == len(t)
    assert (source.read_bytes(),bed.read_bytes()) == originals


@pytest.mark.parametrize('kwargs', [dict(music_db=True),dict(ratio=50),dict(attack=0),dict(release=float('nan'))])
def test_invalid_duck_controls_are_rejected(tmp_path, kwargs, monkeypatch):
    monkeypatch.setattr(media,'_source',lambda *a,**k:('dummy',SimpleNamespace(has_audio=True)))
    with pytest.raises(ValueError): media.duck_music('a','b',str(tmp_path),**kwargs)


def test_dense_crop_expression_has_balanced_decision_depth():
    points=[dict(time=i/8,x=(i%10)/10,y=.5) for i in range(2000)]
    expression=media._trajectory_expression(points,'x',1920,608)
    assert expression.count('if(') == len(points)-1
    depth=peak=0
    for c in expression:
        depth += (c=='(') - (c==')'); peak=max(peak,depth)
    assert depth == 0 and peak < 40
