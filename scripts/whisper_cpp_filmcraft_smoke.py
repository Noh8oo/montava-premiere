"""Real offline inference -> editable native captions -> FilmCraft H264 export."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
WORK=ROOT.parent/'whisper-cpp-small-q5'
OUT=ROOT.parents[1]/'outputs/Whisper-Small-Q5-2026-11-02'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    from opencut.core.whisper_cpp_light import transcribe
    from opencut.core import editing_toolkit as kit
    from opencut.core.workflow_review import digest
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.open_editing_tools import import_subtitles
    from opencut.core.filmcraft_project_tools import _run
    from opencut.utils.media import probe
    samples=json.loads((ROOT.parent/'arabic-quality-2026-11-01/sources.json').read_text(encoding='utf-8'))['samples']
    source=next(s for s in samples if s['id']=='svq-32000')
    result=transcribe(source['path'],str(OUT),'ar')
    assert result['words'] and result['cloud_used'] is False
    duration=result['duration']+2
    video=OUT/'Voice-Source.mp4'
    kit._ffmpeg(['-f','lavfi','-i','color=c=0x18202a:s=640x360:r=24', '-i',source['path'],
        '-af','adelay=1000|1000,apad=pad_dur=1','-c:v','libx264','-preset','fast','-c:a','aac','-t',str(duration),str(video)])
    xml=OUT/'Voice-Source.xml';export_premiere_xml(str(video),[TimeSegment(0,duration)],str(xml))
    project=OUT/'Light-ASR.fcproj';hostdata=WORK/'host-data'
    subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(hostdata),'--save-as',str(project),
        'import',str(xml)],check=True,capture_output=True,timeout=120)
    shifted=[dict(w,start=w['start']+1,end=w['end']+1) for w in result['words']]
    captions=kit.write_word_captions(shifted,str(OUT))
    before=digest(project)
    native=import_subtitles(str(project),str(OUT),captions['output_path'],font_pixels=32,language='ar')
    assert native['verification_status']=='verified'
    movie=OUT/'Light-ASR-FilmCraft.mp4'
    _run(native['output_path'],hostdata,'file.exportMedia',dict(path=str(movie),format='h264',wait=True,burnCaptions=True))
    kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
    assert abs(probe(str(movie)).duration-duration)<.15
    assert digest(project)==before and digest(source['path'])==source['sha256']
    preview=OUT/'Light-ASR-FilmCraft.png'
    kit._ffmpeg(['-ss','2','-i',str(movie),'-frames:v','1',str(preview)])
    report=dict(status='passed',source_id=source['id'],transcript=result['output_path'],
        movie=str(movie),preview=str(preview),project=native['output_path'],
        max_timing_error_seconds=native['max_timing_error_seconds'],source_unchanged=True,
        inference_seconds=result['seconds'],cloud_used=False,
        limitation='Technical import/export acceptance only; recognition and estimated word boundaries still require review.')
    (OUT/'FilmCraft-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True),flush=True)


if __name__=='__main__':main()
