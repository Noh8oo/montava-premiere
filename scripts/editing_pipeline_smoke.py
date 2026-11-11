"""Exercise the real async pipeline and FilmCraft; no LLM or host is mocked."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',help='Optional disposable six-second tone/silence/tone fixture; otherwise generate it')
    parser.add_argument('--ffmpeg-dir',required=True)
    parser.add_argument('--filmcraft-cli',required=True)
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    profile=work/'profile';profile.mkdir(exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(profile/'.opencut'),HOME=str(profile),USERPROFILE=str(profile),
                      OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.helpers import get_ffmpeg_path,get_ffprobe_path
    from opencut.utils.media import probe
    from opencut.server import create_app
    from opencut.core import editing_pipeline as pipeline
    import cv2
    if sys.platform == 'win32':
        assert cv2.CAP_FFMPEG not in cv2.videoio_registry.getBackends(), 'Embedded FFmpeg must remain disabled'
    source=Path(args.source).resolve() if args.source else work/'six-second-fixture.mp4'
    if not args.source:
        from opencut.core.editing_toolkit import _ffmpeg
        _ffmpeg(['-f','lavfi','-i','color=c=blue:s=320x180:r=24:d=6',
                 '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=6',
                 '-af',"volume=0:enable='between(t,2,4)'",'-c:v','libx264','-pix_fmt','yuv420p',
                 '-c:a','aac','-shortest',str(source)])
    assert abs(probe(str(source)).duration-6)<.1,'Use the generated six-second fixture'
    source_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    app=create_app()
    client=app.test_client()
    headers={'X-OpenCut-Token':client.get('/health').json['csrf_token']}
    report={'planner':'explicit fixture plan, no new LLM request','premiere_host_tested':False,'checks':[]}

    def check(name,fn):
        try:
            result=fn() or {}
            report['checks'].append(dict(name=name,status='passed',**result));print('PASS '+name,flush=True)
        except Exception as error:
            report['checks'].append(dict(name=name,status='failed',error=str(error)));print('FAIL '+name+': '+str(error),flush=True)
            import traceback
            traceback.print_exc()
        (out/'Pipeline-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

    def start(steps,words=None):
        body=dict(filepath=str(source),output_dir=str(work),steps=steps)
        if words is not None: body['words']=words
        response=client.post('/editing/pipeline',json=body,headers=headers)
        assert response.status_code==200,response.json
        job=response.json['job_id']
        for _ in range(1200):
            status=client.get('/status/'+job).json
            if status['status'] in {'complete','error','failed','cancelled'}: return status
            time.sleep(.1)
        raise RuntimeError('Pipeline acceptance timed out')

    def command(cmd):
        result=subprocess.run(cmd,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
        if result.returncode: raise RuntimeError((result.stderr or result.stdout)[-1600:])
        return result.stdout

    def preflight():
        response=client.post('/editing/pipeline',headers=headers,json=dict(filepath=str(source),steps=[{'action':'/settings/llm'}]))
        assert response.status_code==400 and 'job_id' not in response.json
        return dict(http_status=response.status_code)
    check('rejects_unsupported_plan_before_job',preflight)

    def success():
        words=[dict(start=.5,end=1,text='أهلاً'),dict(start=4.5,end=5,text='بالعالم')]
        steps=[dict(action='/silence',params=dict(method='energy',threshold=-35,min_duration=.5,padding_before=0,padding_after=0)),
               dict(action='/audio/normalize',params=dict(preset='youtube')),
               dict(action='/editing/grade',params=dict(mood='warm sunset')),
               dict(action='/editing/motion',params=dict(preset='push_in',strength='gentle')),
               dict(action='/video/reframe',params=dict(width=180,height=320,mode='crop')),
               dict(action='/captions',params=dict(max_words=1,language='ar'))]
        job=start(steps,words)
        assert job['status']=='complete',job
        result=job['result'];trace=result['steps']
        assert len(trace)==6
        assert all(b['input']==a['output'] for a,b in zip(trace,trace[1:]))
        assert abs(result['duration']-4)<.12,result['duration']
        transcript=json.loads(Path(result['transcript_path']).read_text(encoding='utf-8'))
        assert transcript['words'][0]['start']==.5
        assert abs(transcript['words'][1]['start']-2.5)<.05,transcript
        assert Path(result['srt_path']).is_file()
        assert hashlib.sha256(source.read_bytes()).hexdigest()==source_hash
        project=work/'pipeline.fcproj'
        imported=json.loads(command([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),
                                     '--save-as',str(project),'import',result['xml_path']]))
        assert not imported.get('errors') and imported.get('documents')
        assert not imported['documents'][0].get('offlineMedia')
        exported=out/'Complete-Editing-Pipeline.mp4'
        command([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),'--project',str(project),
                 'export',str(exported),'--format','h264','--gpu-rendering','off'])
        info=json.loads(command([get_ffprobe_path(),'-v','error','-show_entries','format=duration:stream=codec_type,width,height','-of','json',str(exported)]))
        assert abs(float(info['format']['duration'])-4)<.12
        assert info['streams'][0]['width']==180 and info['streams'][0]['height']==320
        command([get_ffmpeg_path(),'-v','error','-i',str(exported),'-f','null','-'])
        command([args.filmcraft_cli,'--data-dir',str(work/'filmcraft-data'),'--project',str(project),
                 'render','--seconds','2.7','--out',str(out/'Pipeline-Captions.png')])
        return dict(output=str(exported),project=str(project),receipt=result['receipt_path'],
                    seconds=float(info['format']['duration']),steps=len(trace),remapped_words=transcript['words'],
                    final_xml_imported=True,source_unchanged=True,decode_ok=True,caption_timing='manually timed fixture')
    check('six_steps_share_media_and_preserve_caption_timing',success)

    def repeated_cuts():
        job=start([dict(type='reel',params=dict(start=1,end=5,width=180)),
                   dict(type='silence',params=dict(threshold=-35,min_duration=.5,padding_before=0,padding_after=0))],
                  [dict(start=.5,end=1,text='removed'),dict(start=4.5,end=5,text='kept')])
        assert job['status']=='complete',job
        result=job['result']
        assert abs(result['duration']-2)<.12
        words=json.loads(Path(result['transcript_path']).read_text(encoding='utf-8'))['words']
        assert len(words)==1 and words[0]['text']=='kept' and abs(words[0]['start']-1.5)<.05,words
        assert len(result['source_spans'])==2
        assert abs(result['source_spans'][1]['source_start']-4)<.05
        return dict(seconds=result['duration'],source_spans=result['source_spans'],remapped_words=words)
    check('repeated_cuts_map_back_to_original_source',repeated_cuts)

    def failure():
        before=set(work.glob('pipeline_*'))
        job=start([dict(type='grade',params=dict(mood='noir')),dict(type='reel',params=dict(start=0,end=500,width=180))])
        assert job['status']=='error',job
        created=set(work.glob('pipeline_*'))-before
        assert len(created)==1
        folder=created.pop();receipt=json.loads((folder/'pipeline-receipt.json').read_text(encoding='utf-8'))
        assert receipt['status']=='failed' and len(receipt['steps'])==1
        assert not (folder/'finished-timeline.xml').exists()
        return dict(failed_after_completed_steps=1,final_timeline_published=False)
    check('failure_never_publishes_partial_timeline',failure)

    def cancelled():
        before=set(work.glob('pipeline_*'))
        try:
            pipeline.execute_pipeline(str(source),[dict(type='grade',params=dict(mood='noir'))],str(work),cancelled=lambda:True)
            raise AssertionError('Cancellation did not stop the pipeline')
        except pipeline.PipelineCancelled: pass
        created=set(work.glob('pipeline_*'))-before
        assert len(created)==1
        folder=created.pop()
        assert json.loads((folder/'pipeline-receipt.json').read_text(encoding='utf-8'))['status']=='cancelled'
        assert not (folder/'finished-timeline.xml').exists()
        return dict(final_timeline_published=False)
    check('cancelled_plan_never_imports',cancelled)

    def cancelled_between_steps():
        before=set(work.glob('pipeline_*'));calls=0
        def cancel_after_first():
            nonlocal calls
            calls+=1
            return calls==4
        try:
            pipeline.execute_pipeline(str(source),[dict(type='grade',params=dict(mood='noir')),
                                                    dict(type='reframe',params=dict(width=180,height=320))],
                                      str(work),cancelled=cancel_after_first)
            raise AssertionError('Cancellation did not stop the next step')
        except pipeline.PipelineCancelled: pass
        folder=(set(work.glob('pipeline_*'))-before).pop()
        receipt=json.loads((folder/'pipeline-receipt.json').read_text(encoding='utf-8'))
        assert receipt['status']=='cancelled' and len(receipt['steps'])==1
        assert not (folder/'finished-timeline.xml').exists()
        return dict(completed_steps=1,final_timeline_published=False)
    check('cancel_between_steps_never_publishes',cancelled_between_steps)
    from opencut.workers import shutdown_pool
    shutdown_pool()
    print(json.dumps(dict(passed=sum(r['status']=='passed' for r in report['checks']),failed=sum(r['status']=='failed' for r in report['checks']))),flush=True)
    return any(r['status']=='failed' for r in report['checks'])


if __name__=='__main__': raise SystemExit(main())
