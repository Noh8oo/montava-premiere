"""Six workflows, real media and public FilmCraft CLI only."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = (ROOT.parent / 'workflow-expansion').resolve()
WORK.mkdir(exist_ok=True)
os.environ.setdefault('OPENCUT_HOME', str(WORK / 'profile'))


def main():
    import numpy as np
    from PIL import Image
    from opencut.core import workflow_review as review, workflow_media as media, editing_toolkit as kit, editing_pipeline as pipeline
    from opencut.core.filmcraft_project_tools import _run, _load
    from opencut.core.filmcraft_graphics import active_sequence
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.utils.media import probe
    out = ROOT.parents[1] / 'outputs/Editing-Expansion-2026-10-30'
    out.mkdir(exist_ok=True)
    report = dict(checks=[], scope='Deterministic fixtures and moved NASA portrait; not a general face/dialect benchmark')
    def check(name, **data):
        report['checks'].append(dict(name=name, status='passed', **data))
        (out / 'Workflow-Acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print('PASS', name, flush=True)
    def host_import(xml, name):
        project = WORK / (name + '.fcproj')
        result = subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe', '--data-dir', str(WORK / 'host-data'),
            '--save-as', str(project), 'import', str(xml)], capture_output=True, encoding='utf-8', errors='replace', timeout=120)
        if result.returncode: raise RuntimeError((result.stderr or result.stdout)[-1800:])
        return project
    def export(project, name):
        target = out / name
        _run(str(project), WORK / 'host-data', 'file.exportMedia', dict(path=str(target), format='h264', wait=True))
        kit._ffmpeg(['-v','error','-xerror','-i',str(target),'-f','null','-'])
        return target
    source = WORK / 'source.mp4'
    kit._ffmpeg(['-f','lavfi','-i','testsrc2=s=640x360:r=24:d=6', '-f','lavfi','-i','sine=frequency=330:sample_rate=48000:duration=6',
        '-c:v','libx264','-preset','fast','-c:a','aac','-t','6',str(source)])
    source_hash = review.digest(source)
    words = [dict(text=t,start=i+.2,end=i+.7) for i,t in enumerate(['أول','فقرة.','نحذف','هذه.','آخر','فقرة.'])]
    transcript = WORK / 'words.json'; transcript.write_text(json.dumps(dict(words=words),ensure_ascii=False),encoding='utf-8')
    preview = review.text_preview(str(source),str(transcript),str(out),deleted_indices=[2],block_order=[2,0,1])
    edited = review.apply_text_edit(preview['plan_path'],preview['plan_id'],str(out))
    after_words = json.loads(Path(edited['transcript_path']).read_text(encoding='utf-8'))['words']
    assert [w['text'] for w in after_words] == ['آخر','فقرة.','أول','فقرة.','هذه.']
    project = host_import(edited['xml_path'],'text-edit')
    seq = active_sequence(_load(str(project))[1])
    clips = [c for t in seq['video_tracks'] for c in t['items'] if c.get('item') is not None]
    assert len(clips) == len(preview['ranges'])
    rendered = export(project,'Text-Edit-FilmCraft.mp4')
    assert abs(probe(str(rendered)).duration - edited['duration']) < .13
    check('text_delete_reorder_native_source_cuts_and_export', result=edited, project=str(project), movie=str(rendered))
    bad_srt = WORK / 'review.srt'
    bad_srt.write_text('1\n00:00:00,000 --> 00:00:00,500\nهذا سطر عربي طويل وسريع جدا للمراجعة\n\n2\n00:00:00,400 --> 00:00:01,500\nالكابشن التالي\n',encoding='utf-8')
    qa = review.subtitle_review(str(bad_srt),str(out))
    assert {'cps','overlap'} <= {x['rule'] for x in qa['issues']}
    check('arabic_caption_qa_no_automatic_text_or_time_changes', result=qa)
    t = np.arange(6*48000)/48000
    voice_signal = .45*np.sin(2*np.pi*330*t)*((t>=2)&(t<4))
    music_signal = .2*np.sin(2*np.pi*880*t)
    for name, signal in [('voice',voice_signal),('music',music_signal)]:
        with wave.open(str(WORK/(name+'.wav')),'wb') as f:
            f.setparams((1,2,48000,0,'NONE','not compressed'));f.writeframes((signal*32767).astype('<i2').tobytes())
    voice_video = WORK / 'voice-video.mp4'
    kit._ffmpeg(['-i',str(source),'-i',str(WORK/'voice.wav'),'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac',str(voice_video)])
    ducked = media.duck_music(str(voice_video),str(WORK/'music.wav'),str(out),music_db=0)
    xml = WORK/'ducked.xml';export_premiere_xml(ducked['output_path'],[TimeSegment(0,6)],str(xml))
    duck_project = host_import(xml,'ducked')
    duck_movie = export(duck_project,'Ducked-Music-FilmCraft.mp4')
    check('ducked_music_video_and_filmcraft_export',result=ducked,movie=str(duck_movie))
    xml = WORK/'source.xml';export_premiere_xml(str(source),[TimeSegment(0,6)],str(xml))
    original_project = host_import(xml,'proxy-source'); project_hash=review.digest(original_project)
    from opencut.core.open_editing_tools import import_subtitles
    good_srt=WORK/'valid-captions.srt'
    good_srt.write_text('1\n00:00:00,200 --> 00:00:01,800\nمراجعة الكابشن العربي\n\n2\n00:00:03,000 --> 00:00:04,800\nنص وتوقيت محفوظان\n',encoding='utf-8')
    valid=review.subtitle_review(str(good_srt),str(out));assert valid['passed']
    native=import_subtitles(str(original_project),str(WORK),valid['srt_path'],font_pixels=32,language='ar')
    native_movie=out/'Reviewed-Arabic-Captions-FilmCraft.mp4'
    _run(native['output_path'],WORK/'host-data','file.exportMedia',dict(path=str(native_movie),format='h264',burnCaptions=True,wait=True))
    kit._ffmpeg(['-v','error','-xerror','-i',str(native_movie),'-f','null','-'])
    assert review.digest(original_project)==project_hash and native['caption_count']==2
    check('passed_caption_qa_imports_as_native_arabic_captions_and_exports',result=valid,native=native,movie=str(native_movie))
    proxied = media.create_attached_proxy(str(original_project),str(source),str(out),'half')
    proxy_export = export(proxied['output_path'],'Original-Export-With-Proxy-FilmCraft.mp4')
    assert probe(str(proxy_export)).video.width == 640
    # Compare the same full-resolution frame with/without attached proxy.
    normal_export = export(original_project,'Original-Export-Without-Proxy-FilmCraft.mp4')
    frames=[]
    for i,path in enumerate([proxy_export,normal_export]):
        frame=WORK/f'proxy-check-{i}.png';kit._ffmpeg(['-ss','1','-i',str(path),'-frames:v','1',str(frame)])
        frames.append(np.asarray(Image.open(frame).convert('RGB')).astype(float))
    difference=float(np.mean(np.abs(frames[0]-frames[1])))
    assert difference < .1, difference
    assert review.digest(original_project)==project_hash
    check('proxy_attached_original_media_retained_and_full_quality_export',result=proxied,movie=str(proxy_export),pixel_mae=difference)
    # Move a real, public-domain face across a wider frame. Use the same trusted
    # FFmpeg frame writer as production; no OpenCV/PyAV codec path.
    from opencut.core.verified_video_frames import FrameWriter
    portrait=Image.open(WORK/'astronaut.png').convert('RGB').resize((320,320))
    moving=WORK/'moving-face.mp4'
    writer=FrameWriter(str(moving),dict(width=960,height=540,fps=24))
    try:
        for i in range(96):
            canvas=Image.new('RGB',(960,540),'#17364d');canvas.paste(portrait,(40+round(520*i/95),100))
            writer.write(np.asarray(canvas)[:,:,::-1].copy())
    finally:writer.release()
    crop = media.reframe_preview(str(moving),str(out),360)
    assert crop['detected_samples'] > 8
    assert crop['points'][-1]['x']-crop['points'][0]['x'] > .25
    vertical = media.apply_reframe(crop['plan_path'],crop['plan_id'],str(out))
    assert (probe(vertical['output_path']).video.width,probe(vertical['output_path']).video.height)==(360,640)
    xml=WORK/'vertical.xml';export_premiere_xml(vertical['output_path'],[TimeSegment(0,4)],str(xml))
    vertical_project=host_import(xml,'vertical')
    vertical_movie=export(vertical_project,'Face-Reframe-FilmCraft.mp4')
    check('real_face_detected_moving_vertical_crop_and_filmcraft_export',preview=crop,result=vertical,movie=str(vertical_movie))
    corrected=media.reframe_preview(str(moving),str(WORK),360,[dict(time=0,x=.35,y=.5),dict(time=3.9,x=.65,y=.5)])
    assert corrected['points'][0]['x']==.35
    check('manual_crop_corrections_override_automatic_path',plan=corrected['plan_path'])
    plan=[dict(type='motion',params=dict(preset='push_in',strength='gentle')),dict(type='grade',params=dict(mood='noir'))]
    def interrupt(pct,message):
        if message.startswith('2/2:'):raise RuntimeError('Controlled second-step failure for resume test')
    try:pipeline.execute_pipeline(str(source),plan,str(WORK),words=words,on_progress=interrupt)
    except RuntimeError as error:assert 'Controlled' in str(error)
    else:raise AssertionError('Expected controlled failure')
    receipt=max(WORK.glob('pipeline_*/pipeline-receipt.json'),key=lambda p:p.stat().st_mtime)
    first=json.loads(receipt.read_text(encoding='utf-8'))['steps'][0]
    first_hash=review.digest(first['output']);first_mtime=Path(first['output']).stat().st_mtime_ns
    resume=pipeline.preview_resume(str(receipt));assert resume['completed_steps']==1
    resumed=pipeline.execute_pipeline(str(source),plan,str(WORK),resume_path=str(receipt),resume_id=resume['resume_id'])
    assert resumed['resumed_from_step']==1 and review.digest(first['output'])==first_hash and Path(first['output']).stat().st_mtime_ns==first_mtime
    resume_project=host_import(resumed['xml_path'],'resumed')
    resume_movie=export(resume_project,'Resumed-Workflow-FilmCraft.mp4')
    assert review.digest(source)==source_hash
    check('resume_verified_checkpoint_skips_completed_render_and_exports',receipt=resumed['receipt_path'],movie=str(resume_movie),first_step_rerendered=False)


if __name__=='__main__':main()
