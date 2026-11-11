"""Real media/FilmCraft acceptance, without Premiere or provider mocks.

Run from the source checkout with a verified FFmpeg and an installed FilmCraft
CLI. No personal media or API keys are used. Optional ASR uses a public sample.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir',required=True)
    parser.add_argument('--filmcraft-cli',required=True)
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--asr',action='store_true')
    parser.add_argument('--only',default='',help='Comma-separated checks; retain prior receipts for other checks')
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    profile=work/'profile';profile.mkdir(exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(profile/'.opencut'),HOME=str(profile),USERPROFILE=str(profile),
                      HF_HOME=str(work/'models'),OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core import editing_toolkit as kit
    # Match real server import order: OpenCut disables unverified embedded decoders.
    import cv2
    import numpy as np
    from opencut.core.verified_video_frames import FrameReader, FrameWriter
    from opencut.core.silence import TimeSegment,detect_speech
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import get_ffmpeg_path,get_ffprobe_path,get_video_info
    from opencut.utils.config import SilenceConfig
    ffmpeg=get_ffmpeg_path();probe=get_ffprobe_path()
    evidence={"premiere_tested":False,"filmcraft_cli":args.filmcraft_cli,"checks":[]}
    selected=set(filter(None,args.only.split(',')))
    if selected and (out/'FilmCraft-Toolkit-Results.json').is_file():
        evidence=json.loads((out/'FilmCraft-Toolkit-Results.json').read_text(encoding='utf-8'))
        evidence['checks']=[r for r in evidence['checks'] if r['name'] not in selected]

    def run(command):
        if command[0]==ffmpeg and '-c:a' in command and command[command.index('-c:a')+1]=='aac':
            command=[*command[:-1],'-aac_coder','fast',command[-1]]
        result=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
        if result.returncode: raise RuntimeError(result.stderr[-1800:] or result.stdout[-1800:])
        return result.stdout

    def media(path,expected=None):
        data=json.loads(run([probe,'-v','error','-show_entries','format=duration:stream=codec_type,width,height','-of','json',str(path)]))
        if expected is not None: assert abs(float(data['format']['duration'])-expected)<.12,data
        run([ffmpeg,'-v','error','-i',str(path),'-f','null','-'])
        return data

    def filmcraft(path,name,expected,xml=False):
        timeline=Path(path)
        if not xml:
            info=get_video_info(str(path))
            timeline=work/(name+'.xml')
            export_premiere_xml(str(path),[TimeSegment(0,info['duration'])],str(timeline))
        project=work/(name+'.fcproj')
        imported=json.loads(run([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),
            '--save-as',str(project),'import',str(timeline)]))
        assert not imported.get('errors'),imported
        assert imported.get('documents') and not imported['documents'][0].get('offlineMedia'),imported
        exported=out/(name+'.mp4')
        run([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),'--project',str(project),
             'export',str(exported),'--format','h264','--gpu-rendering','off'])
        media(exported,expected)
        return dict(output=str(exported),project=str(project),import_ok=True,export_decode_ok=True)

    def check(name,fn):
        if selected and name not in selected: return
        try:
            result=fn() or {}
            evidence['checks'].append(dict(name=name,status='passed',**result))
            print('PASS '+name,flush=True)
        except Exception as error:
            evidence['checks'].append(dict(name=name,status='failed',error=str(error)))
            print('FAIL '+name+': '+str(error),flush=True)
            traceback.print_exc()
        (out/'FilmCraft-Toolkit-Results.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')

    # Moving textured box supplies measurable ground truth for real CSRT tracking.
    silent=work/'moving-silent.mp4'
    writer=FrameWriter(str(silent),dict(width=320,height=240,fps=24))
    rng=np.random.default_rng(17)
    patch=rng.integers(40,255,(50,50,3),dtype=np.uint8)
    for i in range(96):
        frame=np.zeros((240,320,3),dtype=np.uint8);frame[:]=[30,25,20]
        x=30+i;frame[80:130,x:x+50]=patch
        cv2.line(frame,(0,210),(319,210),(80,140,160),2)
        cv2.putText(frame,'OpenCut test',(150,35),cv2.FONT_HERSHEY_SIMPLEX,.5,(200,200,200),1)
        writer.write(frame)
    writer.release()
    source=work/'moving.mp4'
    run([ffmpeg,'-y','-i',str(silent),'-f','lavfi','-i',
         'sine=frequency=440:sample_rate=48000:duration=4','-af',"volume=0:enable='between(t,1.4,2.4)'",
         '-c:v','libx264','-c:a','aac','-shortest',str(source)])
    evidence['fixture_sha256']=hashlib.sha256(source.read_bytes()).hexdigest()
    transcript=[dict(start=i*.5,end=i*.5+.4,text=t) for i,t in enumerate(['أهلاً','بالعالم.','سيارة','سريع.','نجاح','النهاية.'])]
    (work/'word-fixture.json').write_text(json.dumps({'words':transcript},ensure_ascii=False),encoding='utf-8')

    def cut():
        segments=detect_speech(str(source),SilenceConfig(threshold_db=-35,min_duration=.5,padding_before=0,padding_after=0,min_speech_duration=.1),method='energy',file_duration=4)
        assert len(segments)==2,segments
        xml=work/'smart-cut.xml';export_premiere_xml(str(source),segments,str(xml))
        return filmcraft(xml,'Smart-Cut',sum(s.duration for s in segments),True)
    check('smart_cut',cut)

    def motions():
        paths=[]
        for preset in kit.MOTION_NAMES:
            result=kit.render_motion(str(source),str(work),preset)
            media(result['output_path'],4);paths.append(result)
        result=paths[0]
        receipt=filmcraft(result['xml_path'],'Editable-Motion',4,True)
        saved=json.loads(Path(receipt['project']).read_text(encoding='utf-8'))
        animated=[]
        for item in saved['project']['items'].values():
            seq=item.get('kind',{}).get('Sequence',{})
            for track in seq.get('video_tracks',[]):
                for clip in track.get('items',[]):
                    for effect in clip.get('effects',[]):
                        if effect.get('effect')=='motion': animated.append(effect.get('params',{}).get('scale',{}))
        receipt['scale_parameters']=animated
        receipt['rendered_presets']=len(paths)
        receipt['keyframes_preserved']=any(p.get('keyframes') for p in animated)
        # Rendered fallback is checked too; import/export alone does not prove motion fidelity.
        receipt['rendered_preview']=filmcraft(result['output_path'],'Motion-Preview',4)
        return receipt
    check('motion_presets',motions)

    def titles():
        paths=[]
        for preset in kit.title_catalog():
            result=kit.render_title('مرحبًا بالعالم',preset['id'],str(work),.75,320,240)
            media(result['output_path'],.75);paths.append(result['output_path'])
        return dict(rendered_titles=len(paths),native_editable=False,**filmcraft(paths[0],'Arabic-Title',.75))
    check('animated_titles',titles)

    def tracking():
        from opencut.core.motion_tracking import track_object,annotate_tracked
        result=track_object(str(source),(55,105),output_dir=str(work),initial_bbox=(30,80,50,50))
        pts=result['track_data'];good=[p for p in pts if p['confidence']>.3]
        assert len(good)>len(pts)*.9
        error=sum(abs(p['x']-(30+p['frame_idx'])) for p in good)/len(good)
        assert error<8,error
        annotated=annotate_tracked(str(source),pts,{'type':'box'},output_dir=str(work))
        receipts={}
        for kind in ['label','stabilize']:
            rendered=annotate_tracked(str(source),pts,{'type':kind,'label':'اختبار التتبع'},
                                      output_path=str(work/f'track_{kind}.mp4'))
            receipts[kind]=filmcraft(rendered,'Tracking-'+kind,4)
            if kind=='stabilize':
                cap=FrameReader(rendered);ok,first=cap.read();assert ok
                for _ in range(95): ok,last=cap.read();assert ok
                cap.release()
                template=first[80:130,30:80]
                match=cv2.matchTemplate(last,template,cv2.TM_CCOEFF_NORMED)
                _,score,_,position=cv2.minMaxLoc(match)
                assert score>.8 and abs(position[0]-30)<5,(score,position)
        return dict(tracked_frames=len(pts),mean_x_error_pixels=error,attachments=receipts,
                    **filmcraft(annotated,'Object-Tracking',4))
    check('object_tracking',tracking)

    def voice():
        result=kit.studio_voice(str(source),str(work))
        assert Path(source).is_file()
        return dict(before=result['before'],after=result['after'],**filmcraft(result['output_path'],'Studio-Voice',4))
    check('studio_voice_local_dsp',voice)

    def captions():
        result=kit.write_word_captions(transcript,str(out),1)
        assert len(result['captions'])==6
        # Exercise FilmCraft's native caption import on a real media timeline.
        xml=work/'captions-base.xml';export_premiere_xml(str(source),[TimeSegment(0,4)],str(xml))
        project=work/'captions.fcproj'
        data=json.loads(run([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),'--save-as',str(project),
                             'import',str(xml),result['output_path']]))
        assert not data.get('errors'),data
        saved=json.loads(project.read_text(encoding='utf-8'))
        tracks=[s.get('kind',{}).get('Sequence',{}).get('caption_tracks',[]) for s in saved['project']['items'].values()]
        assert any(tracks),'FilmCraft did not preserve native caption tracks'
        exported=out/'Word-Captions.mp4'
        run([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),'--project',str(project),'export',str(exported),'--format','h264','--gpu-rendering','off'])
        media(exported,4)
        burned=kit.render_word_captions(str(source),transcript,str(work),1)
        burned_receipt=filmcraft(burned['output_path'],'Arabic-Word-Captions',4)
        return dict(srt_path=result['output_path'],output=str(exported),caption_tracks=tracks,
                    arabic_burned_preview=burned_receipt,native_arabic_glyphs_verified=False,
                    input_timing='manually specified fixture, not ASR')
    check('word_captions',captions)
    check('transcript_search',lambda: kit.transcript_search(transcript,'سيارة سريع'))
    check('curve_editor',lambda: dict(midpoint=kit.bezier_progress(.5,[.8,0,1,1])))
    check('local_library_and_cleanup_plan',lambda: kit.library_scan(str(work)))

    def sfx():
        result=kit.render_sfx('whoosh',str(work),.5);media(result['output_path'],.5)
        return dict(output=result['output_path'],generative_audio=False)
    check('sound_effect_synthesis',sfx)

    def auto_sfx():
        result=kit.render_sfx_track(transcript,str(work),4);media(result['output_path'],4)
        assert len(result['events'])==3
        mixed=work/'sfx-composite.mp4'
        run([ffmpeg,'-y','-i',str(source),'-i',result['output_path'],'-filter_complex','[0:a][1:a]amix=inputs=2:duration=first[a]',
             '-map','0:v','-map','[a]','-c:v','copy','-c:a','aac',str(mixed)])
        return dict(events=result['events'],**filmcraft(mixed,'Automatic-SFX',4))
    check('automatic_sfx_offline_vocabulary',auto_sfx)

    def zoom():
        result=kit.speech_zoom(str(source),transcript,str(work))
        assert len(result['sentence_boundaries'])==3
        return dict(boundaries=result['sentence_boundaries'],**filmcraft(result['output_path'],'Speech-Auto-Zoom',4))
    check('sentence_auto_zoom',zoom)

    def multicam():
        sources=[]
        for i in range(2):
            path=work/f'camera{i}.mp4'
            af="volume=0:enable='gte(t,2)'" if i==0 else "volume=0:enable='lt(t,2)'"
            run([ffmpeg,'-y','-i',str(silent),'-f','lavfi','-i','sine=frequency=500:sample_rate=48000:duration=4',
                 '-af',af,'-vf','hue=h='+str(i*90),'-c:v','libx264','-c:a','aac','-shortest',str(path)])
            sources.append(str(path))
        result=kit.multicam_audio(sources,str(work))
        assert [c['speaker'] for c in result['cuts']]==['0','1'],result['cuts']
        return dict(cuts=result['cuts'],**filmcraft(result['xml_path'],'Multicam-Audio',4,True))
    check('multicam_isolated_audio',multicam)

    def guides():
        from opencut.core.safe_zones import get_safe_zones
        en=get_safe_zones('shorts',1080,1920)
        ar=get_safe_zones('shorts',1080,1920,'ar')
        assert en[1].x>ar[1].x
        return dict(preview_only=True,original_sha256=hashlib.sha256(source.read_bytes()).hexdigest())
    check('safe_zones_preview_only',guides)

    def grade():
        from opencut.core.auto_color import auto_grade,list_mood_presets
        rendered=[]
        for mood in list_mood_presets():
            result=auto_grade(str(source),mood=mood,output_path=kit.artifact(str(work),'grade','mp4'))
            media(result['output_path'],4);rendered.append(result['output_path'])
        return dict(rendered_looks=len(rendered),**filmcraft(rendered[0],'Color-Grade',4))
    check('color_grading',grade)

    def reel():
        from opencut.core.long_to_shorts import _trim_video,_reframe_vertical
        trimmed=work/'reel-trim.mp4';vertical=work/'reel-vertical.mp4'
        _trim_video(str(source),.5,3.5,str(trimmed))
        _reframe_vertical(str(trimmed),str(vertical),180,320)
        result=media(vertical,3)
        assert result['streams'][0]['width']==180 and result['streams'][0]['height']==320
        return dict(selection='explicit range, not AI highlight selection',**filmcraft(vertical,'Vertical-Reel',3))
    check('vertical_reel_render',reel)

    def beats():
        import wave
        import xml.etree.ElementTree as ET
        from opencut.core.audio_suite import detect_beats
        samples=np.zeros(4*48000,dtype=np.int16)
        tone=(np.sin(np.arange(1200)*2*np.pi*1000/48000)*20000).astype(np.int16)
        for tick in np.arange(.25,4,.5):
            at=int(tick*48000);samples[at:at+len(tone)]=tone
        audio=work/'beat-clicks.wav'
        with wave.open(str(audio),'wb') as handle:
            handle.setnchannels(1);handle.setsampwidth(2);handle.setframerate(48000);handle.writeframes(samples.tobytes())
        info=detect_beats(str(audio))
        assert len(info.beat_times)>=6 and abs(info.bpm-120)<8,info
        xml=work/'beat-markers.xml';export_premiere_xml(str(source),[TimeSegment(0,4)],str(xml))
        root=ET.parse(xml);sequence=root.find('.//sequence')
        for i,time in enumerate(info.beat_times):
            marker=ET.SubElement(sequence,'marker')
            ET.SubElement(marker,'name').text=f'Beat {i+1}'
            ET.SubElement(marker,'in').text=str(round(time*24))
            ET.SubElement(marker,'out').text='-1'
        root.write(xml,encoding='utf-8',xml_declaration=True)
        receipt=filmcraft(xml,'Beat-Markers',4,True)
        project=json.loads(Path(receipt['project']).read_text(encoding='utf-8'))
        imported=[m for item in project['project']['items'].values()
                  for m in item.get('kind',{}).get('Sequence',{}).get('markers',[])]
        assert len(imported)==len(info.beat_times)
        return dict(bpm=info.bpm,imported_markers=len(imported),**receipt)
    check('beat_markers',beats)

    if args.asr:
        def asr():
            import urllib.request
            sample=work/'jfk.wav'
            if not sample.is_file(): sample.write_bytes(urllib.request.urlopen('https://raw.githubusercontent.com/ggml-org/whisper.cpp/master/samples/jfk.wav',timeout=45).read())
            from opencut.core.captions import transcribe,transcription_result_to_dict
            from opencut.utils.config import CaptionConfig
            profile_cfg=profile/'.opencut';profile_cfg.mkdir(exist_ok=True)
            (profile_cfg/'whisper_settings.json').write_text('{"cpu_mode":true}',encoding='utf-8')
            result=transcribe(str(sample),CaptionConfig(model='tiny',language='en',engine='faster-whisper'),use_cache=False)
            data=transcription_result_to_dict(result)
            words=[w for segment in data['segments'] for w in segment['words'] if w['end']>w['start']]
            assert len(words)>15 and 'country' in ' '.join(w['text'].lower() for w in words)
            saved=out/'Actual-ASR-Transcript.json';saved.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            return dict(transcript=str(saved),word_count=len(words),language='en',arabic_tested=False,sample='whisper.cpp samples/jfk.wav')
        check('local_asr_real_speech',asr)
    failed=[item for item in evidence['checks'] if item['status']=='failed']
    print(json.dumps(dict(passed=len(evidence['checks'])-len(failed),failed=len(failed)),ensure_ascii=False),flush=True)
    return bool(failed)


if __name__=='__main__': raise SystemExit(main())
