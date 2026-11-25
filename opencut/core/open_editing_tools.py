"""Local scene analysis and subtitle interchange using permissive OSS engines."""
import hashlib
import json
import math
from pathlib import Path

from opencut.core import editing_toolkit as kit
from opencut.helpers import get_video_info
from opencut.security import validate_filepath


def _digest(path):
    with open(path,'rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


def _number(value,minimum,maximum,name):
    if isinstance(value,bool):raise ValueError(name+' must be numeric, not boolean')
    return kit.number(value,minimum,maximum,name)


def detect_scene_changes(filepath,output_dir,method='adaptive',threshold=None,min_seconds=.5,on_progress=None):
    if method not in {'adaptive','content'}:raise ValueError('Choose adaptive or content scene detection')
    threshold=_number(threshold if threshold is not None else (3 if method=='adaptive' else 27),
                         .1,255,'scene threshold')
    min_seconds=_number(min_seconds,.05,60,'minimum scene seconds')
    source=validate_filepath(filepath);digest=_digest(source);info=get_video_info(source)
    fps=kit.number(info.get('fps'),.01,240,'video fps')
    kit.number(info.get('duration'),.01,10800,'video duration')
    try:
        import cv2
        import scenedetect
        from scenedetect import FrameTimecode
        from scenedetect.detectors import AdaptiveDetector,ContentDetector
    except ImportError:
        raise RuntimeError('Install the optional local tools with scripts/Install-Open-Editing-Tools.ps1') from None
    from opencut.core.verified_video_frames import FrameReader
    minimum=max(1,math.ceil(min_seconds*fps))
    detector=(AdaptiveDetector(adaptive_threshold=threshold,min_scene_len=minimum)
              if method=='adaptive' else ContentDetector(threshold=threshold,min_scene_len=minimum))
    reader=FrameReader(source,info);cuts=[];count=0
    try:
        while True:
            ok,frame=reader.read()
            if not ok:break
            if count>=500000:raise ValueError('Video exceeds the 500000-frame scene analysis limit')
            if frame.shape[1]>480:
                frame=cv2.resize(frame,(480,max(2,round(frame.shape[0]*480/frame.shape[1]))),interpolation=cv2.INTER_AREA)
            cuts.extend(c.get_frames() for c in detector.process_frame(FrameTimecode(count,fps=float(fps)),frame))
            count+=1
            if len(cuts)>499:raise ValueError('More than 500 scenes; raise the threshold or use a shorter source')
            if on_progress and count%60==0:on_progress(min(90,5+int(count/reader.frame_count*85)),'Detecting shot changes locally')
        if count:cuts.extend(c.get_frames() for c in detector.post_process(FrameTimecode(count-1,fps=float(fps))))
    finally:reader.release()
    if not count:raise RuntimeError('No video frames were decoded')
    if count<reader.frame_count-1:raise RuntimeError('Video decoding ended early; scene analysis was not published')
    cuts=sorted({f for f in cuts if 0<f<count})
    if len(cuts)>499:raise ValueError('More than 500 scenes; use a shorter source')
    if _digest(source)!=digest:raise ValueError('Source video changed during scene analysis')
    boundaries=[0,*cuts,count]
    scenes=[dict(index=i+1,start_frame=a,end_frame=b,start=a/fps,end=b/fps)
            for i,(a,b) in enumerate(zip(boundaries,boundaries[1:]))]
    result=dict(engine='PySceneDetect',engine_version=scenedetect.__version__,source_path=str(Path(source).resolve()),
                source_sha256=digest,fps=fps,frame_count=count,method=method,threshold=threshold,min_scene_seconds=min_seconds,
                scene_count=len(scenes),cut_count=len(cuts),scenes=scenes,
                cuts=[dict(frame_idx=f,time=f/fps,name='Scene '+str(i+2)) for i,f in enumerate(cuts)],
                requires_review=True,timestamp_origin='source')
    output=Path(kit.artifact(output_dir,'scene_changes','json'))
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    if on_progress:on_progress(100,'Scene analysis ready for review')
    return dict(result,output_path=str(output))


def apply_scene_markers(filepath,output_dir,analysis_path,clip_id=None):
    from opencut.core.filmcraft_project_tools import _load
    from opencut.core.filmcraft_graphics import active_sequence,_clips,source_markers
    analysis=Path(validate_filepath(analysis_path))
    if analysis.stat().st_size>2_000_000:raise ValueError('Scene analysis file is too large')
    data=json.loads(analysis.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or data.get('engine')!='PySceneDetect' or data.get('timestamp_origin')!='source':
        raise ValueError('Choose a scene analysis produced by this tool')
    cuts=data.get('cuts');fps=kit.number(data.get('fps'),.01,240,'scene fps')
    if not isinstance(cuts,list) or not 1<=len(cuts)<=499:raise ValueError('No scene changes to mark, or too many cuts')
    digest=data.get('source_sha256')
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Scene analysis must include its source identity')
    if clip_id is not None and (type(clip_id) is not int or clip_id<0):raise ValueError('Invalid source clip ID')
    markers=[];previous=-1
    for cut in cuts:
        if not isinstance(cut,dict):raise ValueError('Invalid scene cut')
        frame=cut.get('frame_idx');time=kit.number(cut.get('time'),0,10800,'scene time')
        if type(frame) is not int or frame<=previous or frame<=0 or abs(time-frame/fps)>1e-6:
            raise ValueError('Scene cut frames and times must agree and increase')
        previous=frame;markers.append(dict(time=time,name='Scene '+str(len(markers)+2)))
    _,project,_=_load(filepath)
    clips=_clips(active_sequence(project))
    if clip_id is None:
        source=Path(data.get('source_path','')).resolve()
        def matches(clip):
            movie=project['project']['items'].get(str(clip.get('item')),{}).get('kind',{}).get('Media',{}).get('media',{}).get('File',{}).get('path')
            return movie and Path(movie).resolve()==source
        clip_id=next((c['id'] for c in clips if matches(c)),None)
        if clip_id is None:raise ValueError('The analyzed source movie is not in the active sequence')
    return source_markers(filepath,output_dir,markers,clip_id,source_sha256=digest)


def normalize_subtitles(subtitle_path,output_dir,offset_seconds=0):
    source=Path(validate_filepath(subtitle_path))
    formats={'.srt':'srt','.vtt':'vtt','.ass':'ass','.ssa':'ssa'}
    if source.suffix.lower() not in formats:raise ValueError('Choose SRT, VTT, ASS or SSA subtitles')
    if source.stat().st_size>5_000_000:raise ValueError('Subtitle file exceeds 5 MB')
    offset=round(_number(offset_seconds,-3600,3600,'subtitle offset seconds')*1000)
    try:import pysubs2
    except ImportError:raise RuntimeError('Install the optional local tools with scripts/Install-Open-Editing-Tools.ps1') from None
    raw=source.read_bytes();encoding='utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig'
    from opencut.core.subtitle_reader import load_subtitle_text
    try:subs=load_subtitle_text(raw.decode(encoding),formats[source.suffix.lower()])
    except (UnicodeError,ValueError) as error:raise ValueError('Cannot read subtitles as UTF-8 or BOM-marked UTF-16: '+str(error)) from None
    if not 1<=len(subs)<=5000:raise ValueError('Provide 1–5000 subtitle events')
    clean=pysubs2.SSAFile();rows=[];dropped=clipped=0
    for event in sorted(subs,key=lambda e:(e.start,e.end)):
        if event.is_comment or event.is_drawing:dropped+=1;continue
        text=event.plaintext.replace('\r\n','\n').replace('\r','\n').strip()
        if not text:dropped+=1;continue
        if len(text)>2000 or any(ord(c)<32 and c not in '\n\t' for c in text):raise ValueError('Invalid or oversized subtitle text')
        start,end=event.start+offset,event.end+offset
        if end<=start:raise ValueError('Subtitle end must follow its start')
        if end<=0:dropped+=1;continue
        if start<0:start=0;clipped+=1
        if end>86400000:raise ValueError('Subtitles exceed 24 hours')
        clean.append(pysubs2.SSAEvent(start=start,end=end,text=text.replace('\n',r'\N')))
        rows.append(dict(start=start/1000,end=end/1000,text=text))
    if not rows:raise ValueError('No subtitle events remain after applying the offset')
    output=Path(kit.artifact(output_dir,'normalized_subtitles','srt'))
    output.write_text(clean.to_string('srt'),encoding='utf-8')
    return dict(engine='pysubs2',engine_version=pysubs2.__version__,source_path=str(source),source_sha256=hashlib.sha256(raw).hexdigest(),
                output_path=str(output),captions=rows,caption_count=len(rows),offset_seconds=offset/1000,
                dropped_events=dropped,clipped_events=clipped,styling_preserved=False,requires_review=True)


def import_subtitles(filepath,output_dir,subtitle_path,offset_seconds=0,font_pixels=28,language='ar',*,brand_style=None):
    from opencut.core.filmcraft_graphics import _edit_copy,_batch,active_sequence,_clips,TPS
    from opencut.core.filmcraft_project_tools import _load,_run
    from opencut.core.semantic_editing import LANGUAGES
    font_pixels=_number(font_pixels,10,150,'caption font pixels')
    if language not in LANGUAGES:raise ValueError('Unsupported caption language')
    normalized=normalize_subtitles(subtitle_path,output_dir,offset_seconds)
    def mutate(project,folder,before):
        sequence=active_sequence(before);settings=sequence['settings']
        end=max((c['start']+c['duration'] for c in _clips(sequence)),default=0)/TPS
        if max(c['end'] for c in normalized['captions'])>end+.05:raise ValueError('Subtitles exceed the sequence duration')
        track=_run(project,folder/'host-data','captions.import',dict(path=normalized['output_path'],name='Montava Subtitles'))['track']
        style=dict(track=track,font='Segoe UI',size=font_pixels*1080/settings['height'],
                   color='#ffffffff',background=True,backgroundColor='#000000bf',align='center',anchor='bottom',margin=.08)
        if brand_style is not None:
            style.update(brand_style)
        _batch(project,folder,[('captions.setStyle',style),
                              ('captions.setTrack',dict(track=track,language=language))])
        after=active_sequence(_load(project)[1]);native=next(t for t in after['caption_tracks'] if t['id']==track)['captions']
        if len(native)!=len(normalized['captions']):raise RuntimeError('Imported subtitle count changed')
        errors=[]
        for actual,expected in zip(native,normalized['captions']):
            if actual['text']!=expected['text']:raise RuntimeError('Imported subtitle text changed')
            errors.extend([abs(actual['start']/TPS-expected['start']),abs((actual['start']+actual['duration'])/TPS-expected['end'])])
        rate=settings['frame_rate'];tolerance=rate['den']/rate['num']+.002
        if max(errors,default=0)>tolerance:raise RuntimeError('Imported subtitle timing changed by more than one frame')
        if any(after.get(key)!=sequence.get(key) for key in ['video_tracks','audio_tracks','markers']):
            raise RuntimeError('Subtitle import changed existing timeline content')
        old=sequence.get('caption_tracks',[])
        if [t for t in after['caption_tracks'] if t['id']!=track]!=old:raise RuntimeError('Existing caption tracks changed')
        return dict(caption_count=len(native),caption_track=track,srt_path=normalized['output_path'],engine='pysubs2',
                    native_editable_captions=True,offset_seconds=normalized['offset_seconds'],
                    dropped_events=normalized['dropped_events'],clipped_events=normalized['clipped_events'],
                    max_timing_error_seconds=max(errors,default=0),styling_preserved=False)
    return _edit_copy(filepath,output_dir,'imported_subtitles',mutate)
