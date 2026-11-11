"""Real FilmCraft acceptance for project organization, tracking and cut joins."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir',required=True)
    parser.add_argument('--filmcraft-cli',default='C:/Program Files/FilmCraft/filmcraft-cli.exe')
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--only',default='',help='Comma-separated check names; preserve earlier receipts for other checks')
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    profile=work/'profile';profile.mkdir(exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(profile/'.opencut'),USERPROFILE=str(profile),
                      OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core import editing_toolkit as kit
    from opencut.core.verified_video_frames import FrameReader,FrameWriter
    from opencut.core.editing_pipeline import render_ranges
    from opencut.core.motion_tracking import track_object,annotate_tracked
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import get_ffmpeg_path
    from opencut.server import create_app
    import cv2
    import numpy as np
    from PIL import Image
    assert cv2.CAP_FFMPEG not in cv2.videoio_registry.getBackends()
    app=create_app();client=app.test_client()
    headers={'X-OpenCut-Token':client.get('/health').json['csrf_token']}
    report={'host':'FilmCraft','checks':[],'new_llm_request':False}
    selected=set(filter(None,args.only.split(',')))
    if selected and (out/'Expansion-Results.json').is_file():
        report=json.loads((out/'Expansion-Results.json').read_text(encoding='utf-8'))
        report['checks']=[r for r in report['checks'] if r['name'] not in selected]
    def check(name,fn):
        if selected and name not in selected: return
        try: report['checks'].append(dict(name=name,status='passed',**(fn() or {})));print('PASS '+name,flush=True)
        except Exception as error:
            report['checks'].append(dict(name=name,status='failed',error=str(error)))
            print('FAIL '+name+': '+str(error),flush=True);traceback.print_exc()
        (out/'Expansion-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def command(args):
        result=subprocess.run(args,capture_output=True,encoding='utf-8',errors='replace',timeout=180)
        if result.returncode: raise RuntimeError((result.stderr or result.stdout)[-1800:])
        return result.stdout
    def cli(*items):
        output=command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),*map(str,items)])
        return json.loads(output) if output.strip() else {}
    def job(route,payload):
        response=client.post(route,json=payload,headers=headers)
        assert response.status_code==200,response.json
        ident=response.json['job_id'];deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            state=client.get('/status/'+ident).json
            if state['status'] in {'complete','error','cancelled'}:
                assert state['status']=='complete',state
                return state['result']
            time.sleep(.1)
        raise TimeoutError('Job did not complete')
    def import_video(path,name,duration=4):
        xml=work/(name+'.xml');export_premiere_xml(str(path),[TimeSegment(0,duration)],str(xml))
        project=work/(name+'.fcproj')
        imported=cli('--save-as',project,'import',xml)
        assert not imported.get('errors')
        assert not imported['documents'][0].get('offlineMedia')
        output=out/(name+'.mp4')
        cli('--project',project,'export',output,'--format','h264','--gpu-rendering','off')
        command([get_ffmpeg_path(),'-v','error','-i',str(output),'-f','null','-'])
        return project,output

    patch=np.random.default_rng(17).integers(40,255,(50,50,3),dtype=np.uint8)
    def fixture(name,occluded=False):
        silent=work/(name+'-silent.mp4');writer=FrameWriter(str(silent),dict(width=320,height=240,fps=24))
        for index in range(96):
            frame=np.full((240,320,3),25,dtype=np.uint8)
            if not occluded or index<48: frame[80:130,30+index:80+index]=patch
            writer.write(frame)
        writer.release()
        source=work/(name+'.mp4')
        kit._ffmpeg(['-i',str(silent),'-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4',
                     '-c:v','copy','-c:a','aac','-shortest',str(source)])
        return source
    source=fixture('moving');logo=work/'logo.png';Image.new('RGBA',(50,50),(255,0,255,255)).save(logo)
    wave=work/'voice.wav';kit._ffmpeg(['-i',str(source),'-vn',str(wave)])
    tracks=track_object(str(source),(55,105),initial_bbox=(30,80,50,50),output_dir=str(work))

    def logo_tracking():
        path=annotate_tracked(str(source),tracks['track_data'],dict(type='image',image_path=str(logo)),output_dir=str(work))
        project,video=import_video(path,'Logo-Tracking')
        reader=FrameReader(str(video));centres=[];count=0
        while True:
            ok,frame=reader.read()
            if not ok: break
            mask=(frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90)
            ys,xs=np.where(mask)
            if count in {0,95}:
                assert len(xs)>1000
                centres.append([float(xs.mean()),float(ys.mean())])
            count+=1
        reader.release()
        assert count==96 and abs((centres[1][0]-centres[0][0])-95)<4,centres
        cli('--project',project,'render','--seconds','3.8','--out',out/'Logo-Tracking.png')
        return dict(output=str(video),frames=count,logo_centres=centres)
    check('logo_follows_tracked_object_after_filmcraft_export',logo_tracking)

    def blur_tracking():
        rendered=annotate_tracked(str(source),tracks['track_data'],dict(type='blur'),output_path=str(work/'blur.mp4'))
        _,video=import_video(rendered,'Tracking-Blur')
        reader=FrameReader(str(video));ok,frame=reader.read();reader.release();assert ok
        ratio=float(frame[85:125,35:75].var()/patch[5:45,5:45].var())
        assert ratio<.1,ratio
        return dict(output=str(video),blur_variance_ratio=ratio)
    check('tracked_blur_is_rendered_in_filmcraft',blur_tracking)

    def occlusion():
        missing=fixture('occluded',True)
        result=track_object(str(missing),(55,105),initial_bbox=(30,80,50,50),output_dir=str(work))
        assert result['lost_frames']>=30,result['lost_frames']
        annotated=annotate_tracked(str(missing),result['track_data'],dict(type='image',image_path=str(logo)),output_path=str(work/'hidden-logo.mp4'))
        project,video=import_video(annotated,'Tracking-Lost')
        cli('--project',project,'render','--seconds','3.5','--out',out/'Tracking-Lost.png')
        frame=np.asarray(Image.open(out/'Tracking-Lost.png').convert('RGB'))
        assert np.count_nonzero((frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90))==0
        return dict(output=str(video),lost_frames=result['lost_frames'],attachment_hidden_on_loss=True,automatic_reacquisition_tested=False)
    check('occlusion_reports_loss_and_hides_attachment',occlusion)

    def cleanup():
        project,_=import_video(source,'Project-Before-Cleanup')
        cli('--project',project,'--save','import',wave,logo)
        original=project.read_bytes()
        response=client.post('/editing/filmcraft/cleanup-preview',json={'filepath':str(project)},headers=headers)
        assert response.status_code==200,response.json
        plan=response.json
        assert {m['type'] for m in plan['moves']}=={'video','audio','image'},plan
        result=job('/editing/filmcraft/cleanup-apply',dict(filepath=str(project),plan_id=plan['plan_id'],output_dir=str(out)))
        organized=Path(result['output_path'])
        assert project.read_bytes()==original
        view=cli('--project',organized,'inspect','project')
        bins=[node for node in view['root']['children'] if 'children' in node]
        assert {'OpenCut Video','OpenCut Audio','OpenCut Images'} <= {b['name'] for b in bins}
        second=client.post('/editing/filmcraft/cleanup-preview',json={'filepath':str(organized)},headers=headers).json
        assert second['moves']==[],second
        video=out/'Organized-Project.mp4'
        cli('--project',organized,'export',video,'--format','h264','--gpu-rendering','off')
        command([get_ffmpeg_path(),'-v','error','-i',str(video),'-f','null','-'])
        return dict(output_project=str(organized),output=str(video),moved=result['moved_items'],
                    timeline_unchanged=result['timeline_unchanged'],media_paths_unchanged=result['media_paths_unchanged'],
                    original_project_unchanged=True,repeated_plan_has_no_moves=True,host_readback_verified=True)
    check('project_cleanup_applies_reviewed_plan_to_new_copy',cleanup)

    def joins():
        kit._ffmpeg(['-f','lavfi','-i','color=c=blue:s=320x240:r=24:d=4','-f','lavfi','-i',
                     "aevalsrc=if(lt(t\,2)\,0.5\,-0.5):s=48000:d=4",'-c:v','libx264',
                     '-c:a','pcm_s16le',str(work/'discontinuous.mkv')])
        dc=work/'discontinuous.mkv'
        values={}
        for fade in [0,5]:
            edited=render_ranges(str(dc),[[0,1],[3,4]],str(work),fade)
            _,exported=import_video(edited,'Cut-Join-'+('Faded' if fade else 'Hard'),2)
            raw=subprocess.run([get_ffmpeg_path(),'-v','error','-i',str(exported),'-vn','-ac','1','-ar','48000','-f','f32le','-'],capture_output=True,check=True).stdout
            samples=np.frombuffer(raw,dtype='<f4')
            values[fade]=float(np.max(np.abs(np.diff(samples[47920:48080]))))
        assert values[5]<values[0]*.3,values
        assert len(samples)/48000>=2 and len(samples)/48000<2.1
        return dict(hard_join_peak_delta=values[0],faded_join_peak_delta=values[5],fade_ms=5,
                    timeline_duration_changed=False,filmcraft_export_verified=True,
                    hard_join_video=str(out/'Cut-Join-Hard.mp4'),faded_join_video=str(out/'Cut-Join-Faded.mp4'))
    check('micro_fades_reduce_join_discontinuity_without_retiming',joins)

    def voice_diagnosis():
        hum=work/'hum.wav'
        kit._ffmpeg(['-f','lavfi','-i','sine=frequency=50:sample_rate=16000:duration=4',str(hum)])
        result=job('/editing/voice-diagnosis',dict(filepath=str(hum),output_dir=str(out),max_seconds=4))
        assert any(issue['id']=='possible_hum' for issue in result['issues'])
        assert result['neural_analysis'] is False and result['seconds_analyzed']==4
        assert Path(result['output_path']).is_file()
        assert not list(out.glob('voice_samples_*.raw'))
        return dict(report=result['output_path'],seconds=result['seconds_analyzed'],issues=result['issues'],neural_analysis=False)
    check('voice_measurement_detects_fixture_hum',voice_diagnosis)
    from opencut.workers import shutdown_pool
    shutdown_pool()
    print(json.dumps(dict(passed=sum(r['status']=='passed' for r in report['checks']),failed=sum(r['status']=='failed' for r in report['checks']))),flush=True)
    return any(r['status']=='failed' for r in report['checks'])


if __name__=='__main__': raise SystemExit(main())
