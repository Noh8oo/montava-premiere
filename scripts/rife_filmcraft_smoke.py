"""Real RIFE CPU acceptance: frame counts, copied audio, native host export."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
OUT=ROOT.parents[1]/'outputs/RIFE-2026-11-02';WORK=ROOT.parent/'rife-small'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    from opencut.core import editing_toolkit as kit
    from opencut.core.neural_interp import interpolate
    from opencut.helpers import get_ffmpeg_path,get_ffprobe_path
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core.workflow_review import digest
    from opencut.utils.media import probe
    def run(args):
        return subprocess.run(args,capture_output=True,check=True,timeout=120).stdout
    def frames(path):
        raw=run([get_ffprobe_path(),'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames','-of','json',str(path)])
        return int(json.loads(raw)['streams'][0]['nb_read_frames'])
    def audio_hash(path):
        return run([get_ffmpeg_path(),'-v','error','-i',str(path),'-map','0:a:0','-c','copy','-f','hash','-hash','sha256','-']).decode().strip()
    source=OUT/'Source.mp4';video=OUT/'RIFE-24fps.mp4';original=digest(source)
    assert frames(source)==12 and frames(video)==24 and audio_hash(source)==audio_hash(video)
    # Non-doubling output and a source without audio exercise both mux paths.
    silent=OUT/'Silent.mp4';kit._ffmpeg(['-i',str(source),'-an','-c:v','copy',str(silent)])
    resampled=OUT/'RIFE-20fps.mp4';r=interpolate(str(silent),20,'rife_cli',str(resampled))
    assert frames(resampled)==20 and r.frames_added==8 and not probe(str(resampled)).has_audio
    xml=OUT/'RIFE.xml';export_premiere_xml(str(video),[TimeSegment(0,1)],str(xml))
    project=OUT/'RIFE.fcproj';host=WORK/'host-data'
    subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(host),'--save-as',str(project),'import',str(xml)],
        check=True,capture_output=True,timeout=120)
    before=digest(project);movie=OUT/'RIFE-FilmCraft.mp4'
    _run(str(project),host,'file.exportMedia',dict(path=str(movie),format='h264',wait=True))
    kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
    assert frames(movie)==24 and probe(str(movie)).has_audio and abs(probe(str(movie)).duration-1)<.1
    assert digest(project)==before and digest(source)==original
    report=dict(status='passed',engine='RIFE v4.6 / ncnn 20221029 CPU (-g -1)',
        source_frames=12,output_frames=24,non_doubling_output_frames=20,source_audio_packets_unchanged=True,
        audio_hash=audio_hash(source),movie=str(movie),source_unchanged=True,project_unchanged=True,
        scope='Small synthetic 128x96 one-second clip; no broad motion-quality or GPU-speed claim')
    (OUT/'FilmCraft-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True),flush=True)


if __name__=='__main__':main()
