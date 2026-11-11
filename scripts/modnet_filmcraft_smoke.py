"""Verify actual alpha survives MODNet -> ProRes -> FilmCraft composition."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
OUT=ROOT.parents[1]/'outputs/MODNet-2026-11-02'
WORK=ROOT.parent/'modnet-review'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    import cv2,numpy as np
    from opencut.core import editing_toolkit as kit
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.filmcraft_graphics import place_asset
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core.workflow_review import digest
    from opencut.utils.media import probe
    tests=json.loads((OUT/'Inference-Acceptance.json').read_text(encoding='utf-8'));result=tests['video']
    w,h=result['width'],result['height'];duration=result['duration']
    assert result['frames']==24 and duration==1
    source=OUT/'Background.mp4'
    kit._ffmpeg(['-f','lavfi','-i',f'color=c=0x205080:s={w}x{h}:r=24','-f','lavfi','-i','sine=frequency=440:sample_rate=48000',
        '-t',str(duration),'-c:v','libx264','-preset','fast','-c:a','aac',str(source)])
    xml=OUT/'Background.xml';export_premiere_xml(str(source),[TimeSegment(0,duration)],str(xml))
    project=OUT/'Background.fcproj';host=WORK/'host-data'
    subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(host),'--save-as',str(project),'import',str(xml)],
        capture_output=True,check=True,timeout=120)
    before=digest(project);placed=place_asset(str(project),str(OUT),result['output_path'],0,duration)
    assert placed['verification_status']=='verified'
    movie=OUT/'MODNet-FilmCraft.mp4'
    _run(placed['output_path'],host,'file.exportMedia',dict(path=str(movie),format='h264',wait=True))
    kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
    assert abs(probe(str(movie)).duration-duration)<.1 and probe(str(movie)).has_audio
    assert digest(project)==before
    shot=OUT/'MODNet-FilmCraft.png';raw=OUT/'Matte-Alpha.png'
    kit._ffmpeg(['-i',str(movie),'-frames:v','1',str(shot)])
    kit._ffmpeg(['-i',result['output_path'],'-vf','alphaextract','-frames:v','1',str(raw)])
    alpha=cv2.imdecode(np.fromfile(str(raw),dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    image=cv2.imdecode(np.fromfile(str(shot),dtype=np.uint8),cv2.IMREAD_COLOR)
    transparent=alpha<10;opaque=alpha>245
    assert transparent.mean()>.05 and opaque.mean()>.05
    # Flat background visible through exported matte proves compositing, rather
    # than merely testing that a file has an alpha-capable codec label.
    background=np.array([128,80,32]);error=np.abs(image.astype(float)-background).mean(axis=2)
    assert float(np.median(error[transparent]))<12
    report=dict(status='passed',movie=str(movie),preview=str(shot),project=placed['output_path'],
        transparency_fraction=float(transparent.mean()),opaque_fraction=float(opaque.mean()),
        median_background_error=float(np.median(error[transparent])),source_project_unchanged=True,
        audio_present=True,frames=24,scope='One second of animated portrait footage; no temporal stability or general segmentation-quality claim')
    (OUT/'FilmCraft-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True),flush=True)


if __name__=='__main__':main()
