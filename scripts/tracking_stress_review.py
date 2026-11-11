"""Review saved synthetic stress exports and build a diagnostic comparison.

Both comparison panels are native FilmCraft exports. Green boxes show fixture
ground truth; they are added only to this diagnostic, after tracking/export.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results',required=True)
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--ffmpeg-dir',required=True)
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();path=Path(args.results).resolve();out=path.parent
    os.environ.update(OPENCUT_HOME=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import cv2
    import numpy as np
    from opencut.core.verified_video_frames import FrameReader,FrameWriter
    from opencut.core.filmcraft_graphics import place_asset,active_sequence,_clips
    from opencut.core.filmcraft_tracking import apply_tracking
    from opencut.core import editing_toolkit as kit
    report=json.loads(path.read_text(encoding='utf-8'))
    for case in report['cases']:
        source=Path(case['source'])
        assert hashlib.sha256(source.read_bytes()).hexdigest()==case['source_sha256']
        track_path=work/(case['name']+('-corrected.json' if case['manual_anchors'] else '-raw.json'))
        payload=json.loads(track_path.read_text(encoding='utf-8'));rows=payload['points']
        assert payload['source_sha256']==case['source_sha256']
        reader=FrameReader(case['rendered_output']);verified=0
        try:
            for index,row in enumerate(rows):
                ok,frame=reader.read();assert ok
                mask=(frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90)
                count,_,stats,centres=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
                candidates=[i for i in range(1,count) if stats[i,cv2.CC_STAT_AREA]>200]
                if not row['confidence']:assert not candidates,(case['name'],index)
                else:
                    assert candidates,(case['name'],index)
                    centre=centres[max(candidates,key=lambda i:stats[i,cv2.CC_STAT_AREA])]
                    assert max(abs(centre[0]-row['x']-row['width']/2),abs(centre[1]-row['y']-row['height']/2))<2
                verified+=1
            assert not reader.read()[0]
        finally:reader.release()
        case['rendered_frames_verified']=verified
        print('PASS rendered export '+case['name']+' '+str(verified)+' frames',flush=True)
    case=next(c for c in report['cases'] if c['name']=='lookalike')
    project=work/'lookalike.fcproj';original=project.read_bytes()
    placed=place_asset(str(project),str(work),str(work/'logo.png'),0,4)
    source_id=_clips(active_sequence(json.loads(original)))[0]['id']
    baseline=apply_tracking(placed['output_path'],str(work),str(work/'lookalike-raw.json'),placed['placed_clip'],source_id)
    baseline_video=out/'lookalike-baseline-native.mp4'
    result=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(work/'host-data'),
                           '--project',baseline['output_path'],'export',str(baseline_video),'--format','h264','--gpu-rendering','off'],
                          capture_output=True,encoding='utf-8',errors='replace',timeout=180)
    if result.returncode:raise RuntimeError((result.stderr or result.stdout)[-1800:])
    assert project.read_bytes()==original
    truth=json.loads((work/'lookalike-truth.json').read_text(encoding='utf-8'))
    left=FrameReader(str(baseline_video));right=FrameReader(case['native_output'])
    silent=work/'comparison-silent.mp4';writer=FrameWriter(str(silent),dict(width=640,height=280,fps=24))
    try:
        for expected in truth:
            ok,a=left.read();ok_b,b=right.read();assert ok and ok_b
            if expected['visible']:
                x,y,w,h=expected['bbox']
                for frame in [a,b]:cv2.rectangle(frame,(x,y),(x+w,y+h),(0,220,0),1)
            frame=np.full((280,640,3),22,dtype=np.uint8);frame[40:,:320]=a;frame[40:,320:]=b
            cv2.putText(frame,'BEFORE',(12,16),cv2.FONT_HERSHEY_SIMPLEX,.45,(240,240,240),1,cv2.LINE_AA)
            cv2.putText(frame,'MANUAL HIDE + RESELECT',(330,16),cv2.FONT_HERSHEY_SIMPLEX,.4,(240,240,240),1,cv2.LINE_AA)
            cv2.putText(frame,'Green = known target; pink = attached logo',(12,33),cv2.FONT_HERSHEY_SIMPLEX,.4,(150,220,150),1,cv2.LINE_AA)
            writer.write(frame)
        assert not left.read()[0] and not right.read()[0]
    finally:left.release();right.release();writer.release()
    comparison=out/'Tracking-Stress-Comparison.mp4'
    kit._ffmpeg(['-i',str(silent),'-i',case['source'],'-map','0:v','-map','1:a?',
                 '-c:v','copy','-c:a','aac','-shortest',str(comparison)])
    reader=FrameReader(str(comparison));decoded=0
    try:
        while reader.read()[0]:decoded+=1
    finally:reader.release()
    assert decoded==96
    case['baseline_native_output']=str(baseline_video)
    report['comparison']=dict(output=str(comparison),panels='native FilmCraft exports',frames=96,decoded_frames_verified=decoded,
                              green_outline='synthetic fixture ground truth, not tracker output')
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS native baseline / corrected comparison',flush=True)


if __name__=='__main__':main()
