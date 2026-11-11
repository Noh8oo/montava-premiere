"""Words and diacritics must survive cuts and caption layout unchanged."""
import math
import unicodedata

import pytest

from opencut.core.speech_activity import _review_ranges
from opencut.core.caption_line_breaks import split_caption_text_chunks,line_break_candidates,wrap_caption_text
from opencut.core.editing_toolkit import caption_groups


def test_guard_recovers_missed_word_and_prevents_partial_words():
    words=[dict(start=.9,end=1.2,text='مرحبا'),dict(start=2.5,end=2.8,text='الهادئة'),dict(start=4.5,end=4.8,text='النهاية')]
    ranges,actual,report=_review_ranges([[1,2],[4,4.6]],words,6,24,0)
    assert report==dict(enabled=True,word_count=3,fully_kept_before=0,fully_kept_after=3,restored_or_completed=3,
        scope='Supplied timestamp coverage only; transcript accuracy and alignment are not independently verified')
    assert actual==words and words[0]['start']==.9
    assert all(any(a<=w['start'] and b>=w['end'] for a,b in ranges) for w in words)
    assert all(abs(a*24-round(a*24))<1e-6 and abs(b*24-round(b*24))<1e-6 for a,b in ranges)


def test_short_pauses_stay_but_long_silence_is_removed():
    ranges,_,report=_review_ranges([[1,2],[2.25,3],[5,6]],None,8,24,.35)
    assert ranges==[[1,3],[5,6]] and not report['enabled']


@pytest.mark.parametrize('words',[
    [],[dict(start=True,end=1,text='خطأ')], [dict(start=0,end=math.nan,text='خطأ')],
    [dict(start=0,end=7,text='خارج الفيديو')],
    [dict(start=1,end=2,text='أول'),dict(start=1.5,end=3,text='تداخل')],
])
def test_guard_rejects_invalid_word_timing(words):
    with pytest.raises(ValueError):_review_ranges([[0,1]],words,6,24,.35)


@pytest.mark.parametrize('text', ['وَبِاسْتِطاعَتِنا','فَسَيَكْفِيكَهُمُ','للذكاءالاصطناعي','OpenCutوالعربية'])
def test_long_arabic_word_is_never_cut_or_loses_marks(text):
    chunks=split_caption_text_chunks(text,4)
    assert chunks==[text]


def test_arabic_caption_wrapping_preserves_words_and_punctuation():
    text='أَهْلًا بِكُمْ ، هَلْ نَبْدَأُ ؟ نعم بالتأكيد'
    chunks=split_caption_text_chunks(text,12)
    assert ' '.join(chunks).split()==text.split()
    assert all(line[0] not in '،؛؟' and not unicodedata.combining(line[0]) for line in chunks)
    for candidate in line_break_candidates(text):
        if candidate<len(text):assert text[candidate] not in '،؛؟'


def test_captions_respect_sentence_end_and_preserve_numbers_names_and_timing():
    words=[dict(start=0,end=.5,text='موعدنا'),dict(start=.5,end=1,text='12:30؟'),
           dict(start=1,end=1.4,text='نعم،'),dict(start=1.4,end=2,text='أحمد'),dict(start=2,end=2.4,text='2026.')]
    groups=caption_groups(words,10,10)
    assert len(groups)==2 and groups[0]['text']=='موعدنا 12:30؟'
    assert groups[1]==dict(start=1,end=2.4,text='نعم، أحمد 2026.')
    assert ' '.join(g['text'] for g in groups)==' '.join(w['text'] for w in words)


def test_ellipsis_does_not_shred_arabic_word_or_diacritics():
    result=wrap_caption_text('نَعَمْ بِالتَّأْكِيدِ ثُمَّ نَكْمِلُ',12,1)
    assert result=='نَعَمْ...'


def _transcript():
    from opencut.core.captions import TranscriptionResult,CaptionSegment,Word
    return TranscriptionResult(segments=[CaptionSegment(text='أحمد هنا',start=0,end=1,
        words=[Word(text='أحمد',start=0,end=.5,confidence=.9),Word(text='هنا',start=.5,end=1,confidence=.9)],language='ar')],
        language='ar',duration=1,language_confidence=.99)


def test_hint_changes_require_new_decode_and_cannot_reuse_unbiased_legacy_cache(tmp_path,monkeypatch):
    from opencut.core import captions,transcript_cache as cache
    from opencut.utils.config import CaptionConfig
    media=tmp_path/'speech.wav';media.write_bytes(b'fixture')
    wav=tmp_path/'extracted.wav';wav.write_bytes(b'RIFF')
    monkeypatch.setenv('OPENCUT_TRANSCRIPT_CACHE_DIR',str(tmp_path/'cache'))
    monkeypatch.setattr(captions,'check_whisper_available',lambda:(True,'faster-whisper'))
    monkeypatch.setattr(captions,'extract_audio_wav',lambda *a,**kw:str(wav))
    calls=[]
    def decode(path,config):calls.append(config.hotwords);return _transcript()
    monkeypatch.setattr(captions,'_transcribe_faster_whisper',decode)
    config=CaptionConfig(model='base',language='ar',hotwords='أحمد')
    legacy_key,metadata=cache.build_legacy_cache_key(str(media),backend='faster-whisper',config=config)
    cache.store_transcript(legacy_key,metadata,captions.transcription_result_to_dict(_transcript()))
    first=captions.transcribe(str(media),config=config)
    same=captions.transcribe(str(media),config=config)
    changed=captions.transcribe(str(media),config=CaptionConfig(model='base',language='ar',hotwords='محمد'))
    assert calls==['أحمد','محمد'] and not first.cache_hit and same.cache_hit and not changed.cache_hit
    assert changed.cache_key!=first.cache_key


def test_caption_route_passes_hints_into_decoder(tmp_path,monkeypatch,client):
    from opencut.core import captions
    from opencut.routes import caption_generation_routes as route
    source=tmp_path/'speech.wav';source.write_bytes(b'fixture');seen=[]
    monkeypatch.setattr(captions,'check_whisper_available',lambda:(True,'faster-whisper'))
    def decode(filepath,config=None,**kw):seen.append(config.hotwords);return _transcript()
    monkeypatch.setattr(captions,'transcribe',decode)
    result=route.generate_captions.__wrapped__.__wrapped__('test-hints',str(source),
        dict(model='small',language='ar',format='json',hotwords='أحمد، مونتافا'))
    assert seen==['أحمد، مونتافا'] and result['words']==2


@pytest.mark.parametrize('value',[['أحمد'],'a'*1001,'name\x00test','name\nnext'])
def test_invalid_hint_never_reaches_decoder(tmp_path,monkeypatch,value,client):
    from opencut.core import captions
    from opencut.routes import caption_generation_routes as route
    monkeypatch.setattr(captions,'transcribe',lambda *a,**kw:pytest.fail('Invalid hint reached ASR'))
    with pytest.raises(ValueError,match='Hotwords'):
        route.generate_captions.__wrapped__.__wrapped__('test-bad-hints',str(tmp_path/'source.wav'),dict(hotwords=value))
