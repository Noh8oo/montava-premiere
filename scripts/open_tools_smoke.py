"""Run the two optional OSS engines and verify actual native FilmCraft results."""
import argparse,json,os,subprocess,sys
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['ffmpeg-dir','work-dir','out-dir']:p.add_argument('--'+name,required=True)
    a=p.parse_args();work=Path(a.work_dir).resolve();out=Path(a.out_dir).resolve()
    work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(a.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import cv2,numpy as np,pysubs2
    from opencut.core.verified_video_frames import FrameWriter,FrameReader
    from opencut.core.open_editing_tools import detect_scene_changes,apply_scene_markers,import_subtitles
    from opencut.core import editing_toolkit as kit
    from opencut.core.filmcraft_graphics import active_sequence,_clips,TPS
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import get_ffmpeg_path
    report=dict(host='FilmCraft',checks=[])
    def cli(*args):
        result=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(work/'host-data'),*map(str,args)],capture_output=True,encoding='utf-8',errors='replace',timeout=180)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout)[-1800:])
    silent=work/'source-silent.mp4';writer=FrameWriter(str(silent),dict(width=320,height=240,fps=24))
    try:
        for i in range(120):
            frame=np.full((240,320,3),[(180,40,20),(20,150,30),(20,40,180)][min(i//48,2)],dtype=np.uint8)
            cv2.circle(frame,(35+i%240,65),14,(160,170,170),-1);writer.write(frame)
    finally:writer.release()
    video=work/'source.mp4';kit._ffmpeg(['-i',str(silent),'-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=5',
                                     '-c:v','copy','-c:a','aac','-shortest',str(video)])
    xml=work/'source.xml';export_premiere_xml(str(video),[TimeSegment(0,5)],str(xml))
    project=work/'source.fcproj';cli('--save-as',project,'import',xml);original=project.read_bytes()
    detected=None
    for method in ['adaptive','content']:
        detected=detect_scene_changes(str(video),str(work),method,min_seconds=.25)
        assert [c['frame_idx'] for c in detected['cuts']]==[48,96],detected
        assert detected['frame_count']==120 and detected['scene_count']==3
        report['checks'].append(dict(name='known_shot_boundaries_'+method,status='passed',frames=[48,96],scenes=3))
        print('PASS known_shot_boundaries_'+method,flush=True)
    marked=apply_scene_markers(str(project),str(work),detected['output_path'])
    assert marked['marker_count']==2 and project.read_bytes()==original
    report['checks'].append(dict(name='source_bound_native_scene_markers',status='passed',project=marked['output_path'],marker_count=2))
    print('PASS source_bound_native_scene_markers',flush=True)
    trimmed_xml=work/'trimmed.xml';export_premiere_xml(str(video),[TimeSegment(1,4.5)],str(trimmed_xml))
    trimmed=work/'trimmed.fcproj';cli('--save-as',trimmed,'import',trimmed_xml)
    trim_marked=apply_scene_markers(str(trimmed),str(work),detected['output_path'])
    actual=active_sequence(json.loads(Path(trim_marked['output_path']).read_text(encoding='utf-8')))['markers']
    assert len(actual)==2 and all(abs(m['start']/TPS-t)<.045 for m,t in zip(actual,[1,3])),actual
    report['checks'].append(dict(name='scene_markers_map_trimmed_source_times',status='passed',times=[m['start']/TPS for m in actual],project=trim_marked['output_path']))
    print('PASS scene_markers_map_trimmed_source_times',flush=True)
    bad=json.loads(Path(detected['output_path']).read_text(encoding='utf-8'));bad['source_sha256']='0'*64
    bad_path=work/'wrong-source.json';bad_path.write_text(json.dumps(bad))
    try:apply_scene_markers(str(project),str(work),str(bad_path))
    except ValueError as error:assert 'different source' in str(error)
    else:raise AssertionError('Wrong source analysis was accepted')
    report['checks'].append(dict(name='different_source_analysis_rejected',status='passed'))
    print('PASS different_source_analysis_rejected',flush=True)
    subs=pysubs2.SSAFile();subs.append(pysubs2.SSAEvent(start=500,end=1500,text='مرحبا بالعالم'))
    subs.append(pysubs2.SSAEvent(start=2000,end=3500,text='نص ثان\\NSecond line'))
    def decode(path):
        result=subprocess.run([get_ffmpeg_path(),'-v','error','-i',str(path),'-f','null','-'],capture_output=True,timeout=60)
        assert result.returncode==0,result.stderr
    for format_ in ['srt','vtt','ass','ssa']:
        source=work/('input.'+format_);source.write_text(subs.to_string(format_),encoding='utf-8')
        result=import_subtitles(marked['output_path'],str(work),str(source),.25,22,'ar')
        assert result['caption_count']==2 and result['native_editable_captions']
        movie=out/('Imported-'+format_.upper()+'-Captions.mp4')
        _run(result['output_path'],work/'host-data','file.exportMedia',dict(path=str(movie),format='h264',burnCaptions=True,wait=True));decode(movie)
        reader=FrameReader(str(movie),start_frame=28);base=FrameReader(str(video),start_frame=28)
        try:
            ok,frame=reader.read();ok2,original_frame=base.read();assert ok and ok2
            # Rendering must actually show subtitles, beyond read-back metadata.
            diff=float(np.abs(frame[150:].astype(float)-original_frame[150:]).mean());assert diff>2,diff
        finally:reader.release();base.release()
        report['checks'].append(dict(name='native_'+format_+'_caption_import_and_export',status='passed',project=result['output_path'],
            output=str(movie),captions=2,offset_seconds=.25,max_timing_error_seconds=result['max_timing_error_seconds'],rendered_bottom_mean_difference=diff))
        print('PASS native_'+format_+'_caption_import_and_export',flush=True)
    assert project.read_bytes()==original
    from PIL import Image
    reader=FrameReader(str(movie),start_frame=28)
    try:
        ok,frame=reader.read();assert ok
        Image.fromarray(frame[:,:,::-1]).save(out/'Imported-Arabic-Captions.png')
    finally:reader.release()
    (out/'Open-Tools-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
