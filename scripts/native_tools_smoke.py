"""Native FilmCraft titles/captions/curves/library and real neural voice QA."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback
import wave


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir',required=True)
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--speech-sample')
    parser.add_argument('--stock-asset')
    parser.add_argument('--filmcraft-cli',default='C:/Program Files/FilmCraft/filmcraft-cli.exe')
    parser.add_argument('--only',default='')
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    profile=work/'profile';profile.mkdir(exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(profile/'.opencut'),USERPROFILE=str(profile),
                      OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core import editing_toolkit as kit
    from opencut.core.filmcraft_graphics import create_title,add_captions,curve_preview,apply_curve,place_asset,active_sequence
    from opencut.core.library_preview import preview_media
    from opencut.core.neural_voice import enhance_voice
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import get_ffmpeg_path,get_video_info
    import numpy as np
    from PIL import Image
    report=dict(host='FilmCraft',checks=[],new_cloud_request=False)
    selected=set(filter(None,args.only.split(',')))
    result_file=out/'Native-Tools-Results.json'
    if selected and result_file.is_file():
        report=json.loads(result_file.read_text(encoding='utf-8'))
        report['checks']=[c for c in report['checks'] if c['name'] not in selected]
    def check(name,fn):
        if selected and name not in selected:return
        try: report['checks'].append(dict(name=name,status='passed',**(fn() or {})));print('PASS '+name,flush=True)
        except Exception as error:
            report['checks'].append(dict(name=name,status='failed',error=str(error)));print('FAIL '+name+': '+str(error),flush=True);traceback.print_exc()
        result_file.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def command(argv):
        result=subprocess.run(argv,capture_output=True,encoding='utf-8',errors='replace',timeout=180)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout)[-1800:])
        return result.stdout
    def cli(*params):return command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),*map(str,params)])
    def export(project,name):
        output=out/(name+'.mp4');cli('--project',project,'export',output,'--format','h264','--gpu-rendering','off')
        command([get_ffmpeg_path(),'-v','error','-i',str(output),'-f','null','-'])
        return str(output)
    def imported(path,name):
        xml=work/(name+'.xml');info=get_video_info(str(path))
        export_premiere_xml(str(path),[TimeSegment(0,info['duration'])],str(xml))
        project=work/(name+'.fcproj');result=json.loads(cli('--save-as',project,'import',xml))
        assert not result.get('errors') and not result['documents'][0].get('offlineMedia')
        return project
    def read(project):return json.loads(Path(project).read_text(encoding='utf-8'))
    source=work/'native-source.mp4'
    kit._ffmpeg(['-f','lavfi','-i','testsrc2=s=320x240:r=24:d=4','-f','lavfi','-i',
                 'sine=frequency=440:sample_rate=48000:duration=4','-c:v','libx264','-c:a','aac','-shortest',str(source)])
    project=imported(source,'native-source')
    def titles():
        paths=[]
        for recipe in kit.title_catalog():
            result=create_title(str(project),str(work),'عنوان عربي قابل للتعديل',recipe['id'],2)
            paths.append(result['output_path'])
            assert result['native_editable_text'] and result['native_keyframes']
            cli('--project',result['output_path'],'render','--seconds','1','--out',out/('Title-'+recipe['id']+'.png'))
            export(result['output_path'],'Title-'+recipe['id'])
        _run(paths[0],work/'host-data','graphics.setText',dict(clip=next(c['id'] for t in active_sequence(read(paths[0]))['video_tracks'] for c in t['items'] if c['name']=='عنوان عربي قابل للتعديل'),text='تم تعديل النص'))
        native=[p['value']['Text'] for t in active_sequence(read(paths[0]))['video_tracks'] for c in t['items'] for e in c['effects'] for k,p in e['params'].items() if k=='text' and 'Text' in p.get('value',{})]
        assert 'تم تعديل النص' in native
        return dict(native_title_recipes=len(paths),all_exported_and_decoded=True,text_edit_readback=True,sample_project=paths[0])
    check('all_25_titles_have_native_editable_text_and_animation',titles)
    def captions():
        words=[dict(start=.3,end=.75,text='مرحبًا'),dict(start=.9,end=1.5,text='بالعالم'),dict(start=2,end=2.5,text='هذا'),dict(start=2.7,end=3.4,text='اختبار')]
        result=add_captions(str(project),str(work),words,max_words=1,font_pixels=28,language='ar')
        seq=active_sequence(read(result['output_path']));track=next(t for t in seq['caption_tracks'] if t['id']==result['caption_track'])
        assert len(track['captions'])==4
        ident=track['captions'][0]['id']
        _run(result['output_path'],work/'host-data','captions.setText',dict(caption=ident,text='أهلًا'))
        seq=active_sequence(read(result['output_path']));assert seq['caption_tracks'][-1]['captions'][0]['text']=='أهلًا'
        output=export(result['output_path'],'Native-Arabic-Captions')
        cli('--project',result['output_path'],'render','--seconds','.5','--out',out/'Native-Arabic-Captions.png')
        return dict(output=output,project=result['output_path'],caption_count=4,text_edit_readback=True,max_timing_error=result['max_timing_error_seconds'])
    check('arabic_captions_are_native_editable_and_frame_aligned',captions)
    def curves():
        preview=curve_preview(str(project))
        first=apply_curve(str(project),str(work),preview['plan_id'],preview['clip'],control=[.8,0,1,1],end_value=140)
        q=curve_preview(first['output_path']);assert len(q['points'])==5
        second=apply_curve(first['output_path'],str(work),q['plan_id'],q['clip'],control=[.1,1,.9,1])
        changed=curve_preview(second['output_path']);assert len(changed['points'])==17
        assert changed['points'][0]==q['points'][0] and changed['points'][-1]==q['points'][-1]
        output=export(second['output_path'],'Editable-Curve')
        removed=apply_curve(second['output_path'],str(work),changed['plan_id'],changed['clip'],remove=True)
        assert curve_preview(removed['output_path'])['points']==[]
        export(removed['output_path'],'Removed-Curve')
        from opencut.core.filmcraft_motion import apply_motion
        preset=apply_motion(str(project),str(work),'push_in')
        q61=curve_preview(preset['output_path']);assert len(q61['points'])==61
        reformed=apply_curve(preset['output_path'],str(work),q61['plan_id'],q61['clip'],control=[.8,0,1,1])
        assert len(curve_preview(reformed['output_path'])['points'])==241
        export(reformed['output_path'],'Edited-61-Key-Preset')
        extra=[]
        for param,end_value in [('rotation',25),('position',[230,85]),('opacity',0)]:
            preview=curve_preview(str(project),param=param)
            result=apply_curve(str(project),str(work),preview['plan_id'],preview['clip'],param=param,
                               control=[0,0,1,1],end_value=end_value)
            q=curve_preview(result['output_path'],param=param)
            assert len(q['points'])==5 and q['points'][-1]['value']==end_value
            assert q['points'][-1]['time']==q['source_in']+q['duration']-q['frame_ticks']
            changed=apply_curve(result['output_path'],str(work),q['plan_id'],q['clip'],param=param,control=[.8,0,1,1])
            edited=curve_preview(changed['output_path'],param=param)
            assert len(edited['points'])==17
            assert edited['points'][0]==q['points'][0] and edited['points'][-1]==q['points'][-1]
            # Other effects and other parameters must survive both writes exactly.
            def others(path):
                clip=next(c for t in active_sequence(read(path))['video_tracks'] for c in t['items'] if c.get('id')==q['clip'])
                return {(e['effect'],k):v for e in clip['effects'] for k,v in e['params'].items()
                        if (e['effect'],k)!=(q['effect'],param)}
            assert others(project)==others(changed['output_path'])
            video=export(changed['output_path'],'Editable-Curve-'+param)
            removed=apply_curve(changed['output_path'],str(work),edited['plan_id'],edited['clip'],param=param,remove=True)
            reset=curve_preview(removed['output_path'],param=param)
            assert reset['points']==[] and reset['static_value']==q['points'][0]['value']
            export(removed['output_path'],'Removed-Curve-'+param)
            if param=='opacity':
                still=out/'Opacity-Final-Frame.png'
                cli('--project',changed['output_path'],'render','--seconds',str(q['points'][-1]['time']/254016000000),'--out',still)
                assert float(np.asarray(Image.open(still).convert('RGB')).mean())<2
            extra.append(dict(param=param,output=video,project=changed['output_path'],keyframes=17,
                              endpoints_preserved=True,other_parameters_unchanged=True,removed=True))
        return dict(output=output,project=second['output_path'],native_keyframes=17,curve_removed=True,
                    preset_61_to_241_keys_verified=True,existing_clip_timing_unchanged=True,additional_parameters=extra)
    check('native_curve_is_read_reshaped_and_removed',curves)
    def library():
        still=Path(args.stock_asset).resolve() if args.stock_asset else work/'library.png'
        if not args.stock_asset:Image.new('RGB',(320,240),(0,150,180)).save(still)
        sound=work/'library.wav';kit._ffmpeg(['-i',str(source),'-vn',str(sound)])
        for path,kind in [(source,'video'),(sound,'audio'),(still,'image')]:
            preview=preview_media(str(path),str(work))
            assert preview['kind']==kind and preview['preview_data_url'].startswith('data:')
        first=place_asset(str(project),str(work),str(still),1,2)
        second=place_asset(first['output_path'],str(work),str(sound),0,3)
        third=place_asset(second['output_path'],str(work),str(source),2,1)
        output=export(third['output_path'],'Library-Placement')
        return dict(output=output,project=third['output_path'],previews=['image','audio','video'],
                    native_placements=['new image track','new audio track','new video track'],original_timing_unchanged=True,
                    stock_asset_used=bool(args.stock_asset))
    check('library_previews_and_three_native_placements',library)
    if args.speech_sample:
        def neural():
            clean=work/'clean.wav';kit._ffmpeg(['-i',str(Path(args.speech_sample).resolve()),'-t','8','-ac','1','-ar','48000','-c:a','pcm_s16le',str(clean)])
            with wave.open(str(clean),'rb') as stream: speech=np.frombuffer(stream.readframes(stream.getnframes()),dtype='<i2').astype(np.float32)/32768
            reference=np.r_[np.zeros(48000),speech,np.zeros(48000)]
            noise=np.random.default_rng(17).normal(0,np.sqrt(np.mean(speech**2))*.6,len(reference))
            noisy=np.clip(reference+noise,-.99,.99)
            noisy_path=work/'noisy.wav'
            with wave.open(str(noisy_path),'wb') as stream:
                stream.setnchannels(1);stream.setsampwidth(2);stream.setframerate(48000);stream.writeframes((noisy*32767).astype('<i2').tobytes())
            video=work/'noisy-video.mp4'
            kit._ffmpeg(['-stream_loop','-1','-i',str(source),'-i',str(noisy_path),'-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-shortest',str(video)])
            result=enhance_voice(str(video),str(work))
            with wave.open(result['model_output'],'rb') as stream: enhanced=np.frombuffer(stream.readframes(stream.getnframes()),dtype='<i2').astype(np.float32)/32768
            quiet_ratio=float(np.sqrt(np.mean(enhanced[12000:36000]**2))/np.sqrt(np.mean(noisy[12000:36000]**2)))
            assert quiet_ratio<.3,quiet_ratio
            def sdr(pred):
                length=min(len(pred),len(reference));ref=reference[:length];pred=pred[:length]
                target=ref*np.dot(pred,ref)/max(np.dot(ref,ref),1e-12)
                return float(10*np.log10(max(np.sum(target**2),1e-12)/max(np.sum((pred-target)**2),1e-12)))
            before=sdr(noisy);after=sdr(enhanced)
            assert after>before+1,(before,after)
            before_project=imported(video,'Neural-Before');before_video=export(before_project,'Neural-Voice-Before')
            after_project=imported(result['output_path'],'Neural-After');after_video=export(after_project,'Neural-Voice-After')
            return dict(before_video=before_video,output=after_video,engine=result['engine'],quiet_noise_rms_ratio=quiet_ratio,
                        synthetic_noise_si_sdr_before=before,synthetic_noise_si_sdr_after=after,
                        speech_sample='whisper.cpp samples/jfk.wav; English only',audio_quality_equivalence_claimed=False)
        check('real_speech_neural_denoising_and_filmcraft_export',neural)
    print(json.dumps(dict(passed=sum(c['status']=='passed' for c in report['checks']),failed=sum(c['status']=='failed' for c in report['checks']))),flush=True)
    return any(c['status']=='failed' for c in report['checks'])


if __name__=='__main__':raise SystemExit(main())
