"""Regressions from the Arabic quality audit, not model accuracy claims."""
import pytest

from opencut.core.captions import CaptionSegment,TranscriptionResult,Word
from opencut.export.srt import export_srt,export_vtt
from opencut.core.caption_line_breaks import split_caption_text_chunks
from opencut.core.workflow_review import subtitle_review


@pytest.mark.parametrize('writer,extension',[(export_srt,'srt'),(export_vtt,'vtt')])
@pytest.mark.parametrize('timed',[False,True])
def test_export_never_drops_arabic_name_when_character_budget_fits_but_lines_do_not(tmp_path,writer,extension,timed):
    text='عبدالله إبراهيم الرحمن'
    words=[Word(text=t,start=i*2,end=(i+1)*2,confidence=.9) for i,t in enumerate(text.split())] if timed else []
    segment=CaptionSegment(text=text,start=0,end=6,words=words,language='ar')
    path=tmp_path/('captions.'+extension)
    writer(TranscriptionResult(segments=[segment],language='ar',duration=6),str(path),max_line_length=12,max_lines=2)
    import pysubs2
    captions=pysubs2.load(str(path),encoding='utf-8')
    assert ' '.join(e.plaintext.replace('\n',' ') for e in captions).split()==text.split()
    assert all(len(e.plaintext.splitlines())<=2 for e in captions)
    assert captions[0].start==0 and captions[-1].end==6000
    assert all(a.end<=b.start for a,b in zip(captions,captions[1:]))
    if timed:
        assert [(e.start,e.end) for e in captions]==[(0,4000),(4000,6000)]


@pytest.mark.parametrize('glue',['\u00a0','\u202f','\u2060','\ufeff'])
def test_number_with_explicit_nonbreaking_separator_stays_intact(glue):
    number='123'+glue+'456'
    chunks=split_caption_text_chunks('المبلغ '+number+' ريال',4)
    assert number in chunks
    assert ''.join(chunks)=='المبلغ'+number+'ريال'


@pytest.mark.parametrize('text',['\u2060','\ufeff','12\u2060','\u206012'])
def test_glue_only_or_at_boundary_does_not_crash_line_breaking(text):
    assert split_caption_text_chunks(text,1)==[text]


def test_nested_caption_overlap_is_reported_for_every_conflicting_later_cue(tmp_path):
    source=tmp_path/'nested.srt'
    source.write_text('1\n00:00:00,000 --> 00:00:10,000\nكلام طويل\n\n'
                      '2\n00:00:01,000 --> 00:00:02,000\nأحمد\n\n'
                      '3\n00:00:03,000 --> 00:00:04,000\n12:30\n',encoding='utf-8')
    original=source.read_bytes()
    result=subtitle_review(str(source),str(tmp_path/'review'))
    conflicts=[i for i in result['issues'] if i['rule']=='overlap']
    assert len(conflicts)==2
    assert any(i['index']==3 or 'cue 3' in i['detail'] for i in conflicts)
    assert source.read_bytes()==original


@pytest.mark.parametrize('extension',['srt','vtt'])
@pytest.mark.parametrize('number',['1991','١٩٩١'])
def test_subtitle_import_and_scoring_preserve_final_numeric_line(tmp_path,extension,number):
    from opencut.core.open_editing_tools import normalize_subtitles
    from opencut.core.transcript_quality import _text
    source=tmp_path/('year.'+extension)
    timestamp='00:00:00,000 --> 00:00:03,000' if extension=='srt' else '00:00:00.000 --> 00:00:03.000'
    source.write_text(('WEBVTT\n\n' if extension=='vtt' else '')+'1\n'+timestamp+'\nمؤتمر مدريد\n'+number+'\n',encoding='utf-8')
    original=source.read_bytes()
    result=normalize_subtitles(str(source),str(tmp_path/'normalized'))
    assert result['captions'][0]['text']=='مؤتمر مدريد\n'+number
    assert number in _text(str(source))
    assert source.read_bytes()==original


@pytest.mark.parametrize('ending',['N','N\r\n\r\n','1991\r\n\r\n'])
def test_reader_removes_only_its_extra_newline_not_text(ending):
    from opencut.core.subtitle_reader import load_subtitle_text
    text='1\r\n00:00:00,000 --> 00:00:01,000\r\n'+ending
    subs=load_subtitle_text(text,'srt')
    assert subs[0].plaintext==ending.rstrip('\r\n')
