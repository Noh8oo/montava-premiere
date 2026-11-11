"""Export a reviewed story's markers and bounded, streamed PCM sound cues."""
from pathlib import Path
import wave
import xml.etree.ElementTree as ET

from opencut.core import editing_toolkit as kit


def validate_scenes(events):
    from opencut.core.motion_gallery import validate_spec
    if not isinstance(events,list) or len(events)>6:raise ValueError('At most six reviewed scene inserts are supported')
    result=[]
    for row in events:
        if not isinstance(row,dict) or set(row)!={'word','spec'}:raise ValueError('Invalid scene fields')
        ident=row['word']
        if isinstance(ident,bool) or not isinstance(ident,int) or ident<0:raise ValueError('Scene must reference a spoken word')
        spec=validate_spec(row['spec'])
        if spec['duration']>4:raise ValueError('A story scene must be at most four seconds')
        result.append(dict(word=ident,spec=spec))
    return result


def insert_scenes(filepath,words,events,output_dir):
    from opencut.core.motion_gallery import render_scene
    from opencut.utils.media import probe
    info=probe(filepath);current=filepath;inserted=[]
    for row in validate_scenes(events):
        if row['word']>=len(words):raise ValueError('Scene refers to a missing spoken word')
        start=words[row['word']]['start'];duration=min(row['spec']['duration'],info.duration-start)
        if duration<.5:continue
        spec=dict(row['spec'],duration=duration)
        factor=min(1,1920/info.video.width,1920/info.video.height)
        scene=render_scene(spec,output_dir,round(info.video.width*factor/2)*2,round(info.video.height*factor/2)*2,min(60,info.video.fps))
        output=kit.artifact(output_dir,'story_scene','mp4')
        kit._ffmpeg(['-i',current,'-itsoffset',str(start),'-i',scene['output_path'],'-filter_complex',
                     f'[1:v]scale={info.video.width}:{info.video.height}[scene];[0:v][scene]overlay=0:0:eof_action=pass:repeatlast=0[v]',
                     '-map','[v]','-map','0:a?','-c:v','libx264','-pix_fmt','yuv420p','-c:a','copy',output])
        current=output;inserted.append(dict(start=start,duration=duration,scene=scene))
    return dict(output_path=current,inserted_scenes=inserted,original_audio_preserved=True)


def validate_events(events):
    from opencut.core.sound_design_ai import SFX_CATEGORIES
    if not isinstance(events,list) or not 1<=len(events)<=100: raise ValueError('Provide 1–100 sound cues')
    result=[]
    for row in events:
        if not isinstance(row,dict) or set(row)-{'word','category','duration','volume'}: raise ValueError('Invalid cue fields')
        index=row.get('word')
        if isinstance(index,bool) or not isinstance(index,int) or index<0: raise ValueError('Invalid cue word index')
        if row.get('category') not in SFX_CATEGORIES: raise ValueError('Unknown sound category')
        result.append(dict(word=index,category=row['category'],duration=kit.number(row.get('duration',.4),.05,3,'cue duration'),
                           volume=kit.number(row.get('volume',.25),.01,.6,'cue volume')))
    return result


def mix_cues(filepath,words,events,output_dir):
    import numpy as np
    from opencut.core.sound_design_ai import synthesize_sfx,SAMPLE_RATE
    from opencut.utils.media import probe
    info=probe(filepath);events=validate_events(events)
    clips=[];temporary=[]
    track=kit.artifact(output_dir,'semantic_sfx_track','wav')
    try:
        for event in events:
            if event['word']>=len(words): raise ValueError('Sound cue refers to a missing word after editing')
            start=words[event['word']]['start']
            path=synthesize_sfx(event['category'],duration=event['duration'],volume=event['volume'],output_dir=output_dir,seed=42)
            temporary.append(path)
            with wave.open(path,'rb') as sound: samples=np.frombuffer(sound.readframes(sound.getnframes()),dtype='<i2').astype(np.float32)
            clips.append((round(start*SAMPLE_RATE),samples))
        total=round(info.duration*SAMPLE_RATE)
        with wave.open(track,'wb') as target:
            target.setnchannels(1);target.setsampwidth(2);target.setframerate(SAMPLE_RATE)
            for offset in range(0,total,SAMPLE_RATE):
                block=np.zeros(min(SAMPLE_RATE,total-offset),dtype=np.float32)
                for first,samples in clips:
                    lo=max(offset,first);hi=min(offset+len(block),first+len(samples))
                    if hi>lo: block[lo-offset:hi-offset]+=samples[lo-first:hi-first]
                target.writeframes(np.clip(block,-32767,32767).astype('<i2').tobytes())
        output=kit.artifact(output_dir,'semantic_sfx_mix','mp4')
        args=['-i',filepath,'-i',track]
        if info.has_audio:
            args+=['-filter_complex','[0:a][1:a]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=false[a]',
                   '-map','0:v','-map','[a]']
        else: args+=['-map','0:v','-map','1:a']
        kit._ffmpeg([*args,'-c:v','copy','-c:a','aac','-shortest',output])
        return dict(output_path=output,sfx_track=track,cue_count=len(events),sfx_engine='local PCM synthesis')
    finally:
        for path in temporary: Path(path).unlink(missing_ok=True)


def export_chapters(filepath,chapters,output_dir):
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import get_video_info
    info=get_video_info(filepath)
    chapters=sorted(chapters,key=lambda c:c['time'])
    if not chapters or chapters[0]['time']>.1: chapters.insert(0,dict(time=0,name='البداية'))
    else: chapters[0]=dict(chapters[0],time=0)
    markers=[];seen=set()
    for row in chapters:
        frame=round(kit.number(row['time'],0,info['duration'],'chapter time')*info['fps'])
        if frame in seen: continue
        seen.add(frame);markers.append(dict(time=frame/info['fps'],name=str(row['name'])[:120]))
    xml=kit.artifact(output_dir,'story_chapters','xml')
    export_premiere_xml(filepath,[TimeSegment(0,info['duration'])],xml)
    root=ET.parse(xml);sequence=root.find('.//sequence')
    for row in markers:
        node=ET.SubElement(sequence,'marker')
        ET.SubElement(node,'name').text=row['name']
        ET.SubElement(node,'in').text=str(round(row['time']*info['fps']))
        ET.SubElement(node,'out').text='-1'
    root.write(xml,encoding='utf-8',xml_declaration=True)
    from opencut.core.chapter_gen import _seconds_to_time_str
    text=kit.artifact(output_dir,'youtube_chapters','txt')
    Path(text).write_text('\n'.join(f"{_seconds_to_time_str(m['time'])} {m['name']}" for m in markers)+'\n',encoding='utf-8')
    eligible=(len(markers)>=3 and all(b['time']-a['time']>=10 for a,b in zip(markers,markers[1:]))
              and info['duration']-markers[-1]['time']>=10)
    return dict(xml_path=xml,chapters=markers,chapters_path=text,youtube_chapter_duration_rules_met=eligible)
