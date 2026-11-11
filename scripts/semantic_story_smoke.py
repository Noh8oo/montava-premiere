"""Real story rendering and FilmCraft verification; local plan, no cloud call."""
import argparse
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
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--filmcraft-cli',default='C:/Program Files/FilmCraft/filmcraft-cli.exe')
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    profile=work/'profile';profile.mkdir(exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(profile/'.opencut'),USERPROFILE=str(profile),
                      OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core import editing_toolkit as kit
    from opencut.core.verified_video_frames import FrameWriter
    from opencut.core.semantic_editing import load_reviewed_plan,apply_plan
    from opencut.server import create_app
    from opencut.helpers import get_video_info,get_ffmpeg_path
    import cv2
    import numpy as np
    app=create_app();client=app.test_client();headers={'X-OpenCut-Token':client.get('/health').json['csrf_token']}
    phrases=['مرحبًا بكم.','الفيديو يبدأ اليوم.','الفيديو يبدأ اليوم.','كيف تربح وقتك؟','هذه سيارة سريعة.','هذا نجاح.']
    words=[dict(start=2*i+.2+.3*j,end=2*i+.45+.3*j,text=text) for i,p in enumerate(phrases) for j,text in enumerate(p.split())]
    silent=work/'story-silent.mp4';writer=FrameWriter(str(silent),dict(width=320,height=240,fps=24))
    palette=[(20,20,180),(20,150,20),(20,150,20),(180,20,20),(20,120,180),(120,120,120)]
    for index in range(288):
        segment=index//48;frame=np.full((240,320,3),palette[segment],dtype=np.uint8)
        cv2.putText(frame,f'Segment {segment}',(60,80),cv2.FONT_HERSHEY_SIMPLEX,.8,(255,255,255),2)
        writer.write(frame)
    writer.release();source=work/'story.mp4'
    kit._ffmpeg(['-i',str(silent),'-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=12',
                 '-c:v','copy','-c:a','aac','-shortest',str(source)])
    report={'planner':'explicit local heuristics; no live DeepSeek request','checks':[]}
    def check(name,fn):
        try: report['checks'].append(dict(name=name,status='passed',**(fn() or {})));print('PASS '+name,flush=True)
        except Exception as error:
            report['checks'].append(dict(name=name,status='failed',error=str(error)));print('FAIL '+name+': '+str(error),flush=True);traceback.print_exc()
        (out/'Story-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def command(argv):
        result=subprocess.run(argv,capture_output=True,encoding='utf-8',errors='replace',timeout=180)
        if result.returncode: raise RuntimeError((result.stderr or result.stdout)[-1800:])
        return result.stdout
    def job(route,data):
        response=client.post(route,json=data,headers=headers);assert response.status_code==200,response.json
        deadline=time.monotonic()+240
        while time.monotonic()<deadline:
            state=client.get('/status/'+response.json['job_id']).json
            if state['status'] in {'complete','error','cancelled'}:
                assert state['status']=='complete',state
                return state['result']
            time.sleep(.1)
        raise TimeoutError('Job did not complete')
    state={}
    def preview():
        result=job('/editing/semantic/preview',dict(filepath=str(source),output_dir=str(work),words=words,
                                                   mode='local',dialect='levantine',request='اختر سؤالًا في البداية واحذف إعادة الجملة'))
        assert result['selection']['hook']==3,result
        assert result['selection']['remove']==[1],result
        assert result['model']['provider']=='local heuristics'
        state['plan']=result
        return dict(hook=3,removed_sentences=[1],sound_cues=len(result['selection']['sounds']),plan=result['plan_path'])
    check('preview_selects_real_question_and_repeated_take',preview)

    def render():
        plan=state['plan']
        result=job('/editing/semantic/apply',dict(plan_path=plan['plan_path'],plan_id=plan['plan_id'],output_dir=str(work)))
        assert result['selected_sentence_order']==[3,0,2,4,5],result
        assert result['source_spans'][0]['source_start']>=6
        assert result['sfx_cues']==2
        transcript=json.loads(Path(result['transcript_path']).read_text(encoding='utf-8'))['words']
        assert transcript[0]['text']=='كيف' and len(transcript)==len(words)-3
        project=work/'story.fcproj'
        imported=json.loads(command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--save-as',str(project),'import',result['xml_path']]))
        assert not imported.get('errors') and not imported['documents'][0].get('offlineMedia')
        saved=json.loads(project.read_text(encoding='utf-8'))
        markers=[m for item in saved['project']['items'].values() for m in item.get('kind',{}).get('Sequence',{}).get('markers',[])]
        assert len(markers)==len(result['chapters'])>=2
        video=out/'Semantic-Story.mp4'
        command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--project',str(project),'export',str(video),'--format','h264','--gpu-rendering','off'])
        command([get_ffmpeg_path(),'-v','error','-i',str(video),'-f','null','-'])
        command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--project',str(project),'render','--seconds','.4','--out',str(out/'Semantic-Story.png')])
        state['result']=result
        return dict(output=str(video),duration=get_video_info(str(video))['duration'],native_markers=len(markers),
                    sentence_order=result['selected_sentence_order'],word_count=len(transcript),sfx_cues=result['sfx_cues'],
                    chapters_file=result['chapters_path'],youtube_duration_rules_met=result['youtube_chapter_duration_rules_met'])
    check('reviewed_story_exports_in_filmcraft_with_chapters_captions_and_sound',render)

    def reel():
        plan=state['plan']
        result=job('/editing/semantic/apply',dict(plan_path=plan['plan_path'],plan_id=plan['plan_id'],output_dir=str(work),reel=0))
        info=get_video_info(result['output_path'])
        assert (info['width'],info['height'])==(360,640)
        project=work/'reel.fcproj'
        command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--save-as',str(project),'import',result['xml_path']])
        output=out/'Suggested-Reel.mp4'
        command([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--project',str(project),'export',str(output),'--format','h264','--gpu-rendering','off'])
        command([get_ffmpeg_path(),'-v','error','-i',str(output),'-f','null','-'])
        return dict(output=str(output),width=360,height=640,selection='local heuristic fixture')
    check('reviewed_reel_is_vertical_and_exportable',reel)

    def spelling():
        plan=load_reviewed_plan(state['plan']['plan_path'],state['plan']['plan_id'])
        plan['selection']['corrections']=[dict(word=0,text='أهلًا')]
        result=apply_plan(plan,str(work))
        before=json.loads(Path(state['result']['transcript_path']).read_text(encoding='utf-8'))['words']
        after=json.loads(Path(result['transcript_path']).read_text(encoding='utf-8'))['words']
        assert [(w['start'],w['end']) for w in before]==[(w['start'],w['end']) for w in after]
        assert any(w['text']=='أهلًا' for w in after) and not any(w['text']=='مرحبًا' for w in after)
        return dict(correction_source='manual approved fixture, not an AI accuracy test',timestamps_unchanged=True)
    check('approved_spelling_changes_keep_all_word_timestamps',spelling)
    from opencut.workers import shutdown_pool
    shutdown_pool()
    print(json.dumps(dict(passed=sum(c['status']=='passed' for c in report['checks']),failed=sum(c['status']=='failed' for c in report['checks']))),flush=True)
    return any(c['status']=='failed' for c in report['checks'])


if __name__=='__main__': raise SystemExit(main())
