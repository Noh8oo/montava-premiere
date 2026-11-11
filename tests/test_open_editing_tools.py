"""Subtitle semantics, source-bound scene markers and input limits."""
import inspect
import json
from pathlib import Path

import pytest

from opencut.core import open_editing_tools as tools


def subtitles(tmp_path,text,suffix='.srt'):
    path=tmp_path/('captions'+suffix);path.write_text(text,encoding='utf-8');return str(path)


@pytest.mark.parametrize('suffix,text',[
    ('.srt','1\n00:00:00,500 --> 00:00:01,500\nمرحبا <i>بالعالم</i>\n'),
    ('.vtt','WEBVTT\n\n00:00:00.500 --> 00:00:01.500\nمرحبا <i>بالعالم</i>\n'),
    ('.ass','[Script Info]\nScriptType: v4.00+\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nDialogue: 0,0:00:00.50,0:00:01.50,Default,,0,0,0,,مرحبا {\\i1}بالعالم{\\i0}\n'),
])
def test_formats_keep_arabic_text_and_shift_timing(tmp_path,suffix,text):
    result=tools.normalize_subtitles(subtitles(tmp_path,text,suffix),str(tmp_path),-.25)
    assert result['captions']==[dict(start=.25,end=1.25,text='مرحبا بالعالم')]
    assert result['caption_count']==1 and not result['styling_preserved']
    assert 'مرحبا بالعالم' in Path(result['output_path']).read_text(encoding='utf-8')


def test_negative_offset_drops_and_clips_without_negative_times(tmp_path):
    source=subtitles(tmp_path,'1\n00:00:00,000 --> 00:00:00,500\nقبل\n\n2\n00:00:00,750 --> 00:00:02,000\nلاحق\n')
    result=tools.normalize_subtitles(source,str(tmp_path),-1)
    assert result['dropped_events']==1 and result['clipped_events']==1
    assert result['captions']==[dict(start=0,end=1,text='لاحق')]


def test_utf16_bom_and_multiline(tmp_path):
    source=tmp_path/'utf16.srt';source.write_text('1\n00:00:00,500 --> 00:00:01,500\nسطر أول\nثان\n',encoding='utf-16')
    result=tools.normalize_subtitles(str(source),str(tmp_path))
    assert result['captions'][0]['text']=='سطر أول\nثان'


def test_legacy_ssa_format(tmp_path):
    import pysubs2
    subs=pysubs2.SSAFile();subs.append(pysubs2.SSAEvent(start=500,end=1500,text='ملف قديم'))
    source=subtitles(tmp_path,subs.to_string('ssa'),'.ssa')
    assert tools.normalize_subtitles(source,str(tmp_path))['captions']==[dict(start=.5,end=1.5,text='ملف قديم')]


@pytest.mark.parametrize('offset',[True,float('nan'),float('inf'),3601,-3601])
def test_invalid_offset_never_publishes_output(tmp_path,offset):
    source=subtitles(tmp_path,'1\n00:00:00,500 --> 00:00:01,500\nhello\n')
    with pytest.raises(ValueError):tools.normalize_subtitles(source,str(tmp_path),offset)
    assert not list(tmp_path.glob('normalized_subtitles*'))


@pytest.mark.parametrize('text',[
    '', '1\n00:00:02,000 --> 00:00:01,000\nbackward\n',
    '1\n00:00:00,000 --> 00:00:01,000\n'+('a'*2001)+'\n',
])
def test_invalid_caption_content_rejected(tmp_path,text):
    with pytest.raises(ValueError):tools.normalize_subtitles(subtitles(tmp_path,text),str(tmp_path))


def test_subtitle_extension_and_size_checked(tmp_path):
    source=tmp_path/'bad.html';source.write_text('not a subtitle')
    with pytest.raises(ValueError,match='Choose SRT'):tools.normalize_subtitles(str(source),str(tmp_path))
    source=tmp_path/'big.srt';source.write_bytes(b'x'*5_000_001)
    with pytest.raises(ValueError,match='5 MB'):tools.normalize_subtitles(str(source),str(tmp_path))


@pytest.mark.parametrize('method,threshold,minimum',[('unknown',3,.5),('adaptive',True,.5),('content',float('nan'),.5),('adaptive',3,0)])
def test_scene_options_rejected_before_decode(method,threshold,minimum,tmp_path,monkeypatch):
    monkeypatch.setattr(tools,'get_video_info',lambda *a:pytest.fail('Invalid options must fail first'))
    with pytest.raises(ValueError):tools.detect_scene_changes('missing.mp4',str(tmp_path),method,threshold,minimum)


@pytest.mark.parametrize('decoded,expected',[(0,24),(3,24)])
def test_incomplete_decoder_never_publishes_a_scene_analysis(tmp_path,monkeypatch,decoded,expected):
    import numpy as np
    from opencut.core import verified_video_frames
    source=tmp_path/'source.mp4';source.write_bytes(b'fixture');closed=[]
    class Reader:
        frame_count=expected
        def __init__(self,*args):self.index=0
        def read(self):
            self.index+=1;return self.index<=decoded,np.zeros((48,64,3),dtype=np.uint8)
        def release(self):closed.append(True)
    monkeypatch.setattr(tools,'get_video_info',lambda *a:dict(fps=24,duration=1,width=64,height=48))
    monkeypatch.setattr(verified_video_frames,'FrameReader',Reader)
    with pytest.raises(RuntimeError):tools.detect_scene_changes(str(source),str(tmp_path))
    assert closed==[True] and not list(tmp_path.glob('scene_changes*.json'))


@pytest.mark.parametrize('frame,time',[(0,0),(24,.8),(True,1),(1.5,1)])
def test_scene_marker_frame_time_contract_before_host_load(tmp_path,monkeypatch,frame,time):
    path=tmp_path/'analysis.json';path.write_text(json.dumps(dict(engine='PySceneDetect',timestamp_origin='source',fps=24,
        source_sha256='a'*64,cuts=[dict(frame_idx=frame,time=time)])))
    from opencut.core import filmcraft_project_tools
    monkeypatch.setattr(filmcraft_project_tools,'_load',lambda *a:pytest.fail('Invalid analysis must not load a host project'))
    with pytest.raises(ValueError):tools.apply_scene_markers('missing.fcproj',str(tmp_path),str(path))


def test_routes_forward_all_options(monkeypatch,tmp_path):
    from opencut.routes import editing_toolkit_routes as routes
    monkeypatch.setattr(routes,'_directory',lambda *a:str(tmp_path));captured=[]
    monkeypatch.setattr(tools,'detect_scene_changes',lambda *a:captured.append(a) or {})
    monkeypatch.setattr(tools,'import_subtitles',lambda *a:captured.append(a) or {})
    inspect.unwrap(routes.scene_changes)('job','movie.mp4',dict(method='content',threshold=22,min_seconds=.8))
    assert captured[-1][2:5]==('content',22,.8)
    inspect.unwrap(routes.filmcraft_import_subtitles)('job','project.fcproj',dict(subtitle_path='a.vtt',offset_seconds=-1,font_pixels=30,language='ar'))
    assert captured[-1][2:]==('a.vtt',-1,30,'ar')


@pytest.mark.parametrize('route',['scene-changes','filmcraft/scene-markers','filmcraft/import-subtitles'])
def test_new_routes_require_csrf(client,route):
    assert client.post('/editing/'+route,json={}).status_code==403
