"""Natural footage temporal holdout: keep even frames, predict odd frames."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
WORK=ROOT.parent/'natural-motion-qa';OUT=ROOT.parents[1]/'outputs/Natural-Motion-2026-11-02'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    import cv2,numpy as np
    from opencut.core import editing_toolkit as kit
    from opencut.core.neural_interp import interpolate
    from opencut.helpers import get_ffmpeg_path
    from opencut.core.workflow_review import digest
    from opencut.utils.media import probe
    OUT.mkdir(exist_ok=True);sources=json.loads((WORK/'sources.json').read_text())
    report=dict(status='running',samples=[],protocol='Two 2-second natural traffic clips, 320x180. 30fps reference -> even frames at 15fps -> RIFE 30fps. Score held-out odd frames with future source available (indices 1..57).',
        scope='Small diagnostic test of traffic motion, not human/face performance or general model accuracy',
        metric_limit='RIFE is scored after its H264 CRF18 export; raw repeat/blend baselines are unencoded, so this is an end-to-end conservative comparison, not a pure model benchmark.')
    def save():(OUT/'Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def decode(path):
        p=subprocess.run([get_ffmpeg_path(),'-v','error','-i',str(path),'-an','-pix_fmt','rgb24','-f','rawvideo','-'],capture_output=True,check=True,timeout=120)
        return np.frombuffer(p.stdout,dtype=np.uint8).reshape(-1,180,320,3)
    def metrics(pred,target,mask):
        delta=pred.astype(np.float64)-target.astype(np.float64);mse=float(np.mean(delta**2))
        return dict(mae=float(np.mean(np.abs(delta))),psnr_db=10*math.log10(255**2/max(mse,1e-12)),
            motion_mae=float(np.mean(np.abs(delta)[mask])) if np.any(mask) else None)
    for index,source in enumerate(sources):
        file=WORK/source['name'];assert digest(file)==source['sha256']
        stem=f'traffic-{index}';reference=OUT/(stem+'-reference.mkv');low=OUT/(stem+'-15fps.mkv');movie=OUT/(stem+'-RIFE.mp4')
        kit._ffmpeg(['-v','error','-i',str(file),'-t','2','-an','-vf','fps=30,scale=320:180',
            '-frames:v','60','-c:v','ffv1',str(reference)])
        kit._ffmpeg(['-v','error','-i',str(reference),'-an','-vf',"select='not(mod(n,2))',setpts=N/15/TB",'-r','15','-c:v','ffv1',str(low)])
        began=time.monotonic();result=interpolate(str(low),30,'rife_cli',str(movie));seconds=time.monotonic()-began
        original=decode(reference);actual=decode(movie)
        assert len(original)==len(actual)==60 and abs(probe(str(movie)).duration-2)<.05
        target=original[1:59:2];previous=original[0:58:2];following=original[2:60:2]
        blend=(previous.astype(np.float64)+following.astype(np.float64))/2
        motion=np.max(np.abs(previous.astype(np.float64)-following.astype(np.float64)),axis=3)>10
        scores={name:metrics(pred,target,motion) for name,pred in [('repeat',previous),('blend',blend),('rife',actual[1:59:2])]}
        # Save one reference/prediction diagnostic grid, never hide a worse score.
        frame=15;tile=np.concatenate([original[frame],actual[frame],previous[frame//2],blend[frame//2].astype(np.uint8)],axis=1)
        canvas=np.zeros((204,1280,3),dtype=np.uint8);canvas[24:]=tile
        for col,label in enumerate(['Reference','RIFE','Repeat','Blend']):
            cv2.putText(canvas,label,(col*320+8,17),cv2.FONT_HERSHEY_SIMPLEX,.5,(255,255,255),1,cv2.LINE_AA)
        cv2.imencode('.png',cv2.cvtColor(canvas,cv2.COLOR_RGB2BGR))[1].tofile(str(OUT/(stem+'-comparison.png')))
        report['samples'].append(dict(id=stem,source=source,seconds=round(seconds,3),scores=scores,
            motion_fraction=float(motion.mean()),source_unchanged=digest(file)==source['sha256'],
            frames=60,output_path=str(movie),backend=result.backend))
        save();print(stem,json.dumps(scores),flush=True)
    report['status']='completed';save()


if __name__=='__main__':main()
