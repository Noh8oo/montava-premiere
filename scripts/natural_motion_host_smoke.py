"""Verify real-footage RIFE frame count and duration through FilmCraft."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
OUT=ROOT.parents[1]/'outputs/Natural-Motion-2026-11-02';WORK=ROOT.parent/'natural-motion-qa'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    from opencut.core import editing_toolkit as kit
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core.workflow_review import digest
    from opencut.helpers import get_ffprobe_path
    from opencut.utils.media import probe
    rows=json.loads((OUT/'Acceptance.json').read_text(encoding='utf-8'))['samples'];results=[]
    for row in rows:
        source=Path(row['output_path']);before=digest(source);ident=row['id']
        xml=OUT/(ident+'.xml');export_premiere_xml(str(source),[TimeSegment(0,2)],str(xml))
        project=OUT/(ident+'.fcproj');host=WORK/'host-data'
        subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(host),'--save-as',str(project),'import',str(xml)],
            check=True,capture_output=True,timeout=120)
        original=digest(project);movie=OUT/(ident+'-FilmCraft.mp4')
        _run(str(project),host,'file.exportMedia',dict(path=str(movie),format='h264',wait=True))
        kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
        raw=subprocess.run([get_ffprobe_path(),'-v','error','-count_frames','-select_streams','v:0','-show_entries','stream=nb_read_frames','-of','json',str(movie)],
            check=True,capture_output=True,timeout=30).stdout
        frames=int(json.loads(raw)['streams'][0]['nb_read_frames']);info=probe(str(movie))
        assert frames==60 and abs(info.duration-2)<.05 and abs(info.video.fps-30)<.01
        assert digest(source)==before and digest(project)==original
        results.append(dict(id=ident,status='passed',frames=frames,fps=info.video.fps,duration=info.duration,
            movie=str(movie),source_unchanged=True,project_unchanged=True))
    (OUT/'FilmCraft-Acceptance.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS: both natural-footage clips through FilmCraft; 60 frames / 30fps / 2 seconds',flush=True)


if __name__=='__main__':main()
