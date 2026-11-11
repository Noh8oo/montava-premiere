"""Measure temporal mattes. --infer reruns MODNet; --host exports FilmCraft."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
OUT=ROOT.parents[1]/'outputs/Temporal-Matte-2026-11-02'
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    import cv2,numpy as np
    from opencut.core.matte_temporal import TemporalMatte
    from opencut.core import editing_toolkit as kit
    from opencut.helpers import get_ffmpeg_path
    if '--infer' in sys.argv:
        from opencut.core.person_matte import matte
        OUT.mkdir(exist_ok=True)
        value=matte(str(ROOT.parent/'workflow-expansion/moving-face.mp4'),str(OUT),duration=1,cleanup='largest',temporal='motion')
        (OUT/'Inference-Acceptance.json').write_text(json.dumps(dict(video=value),ensure_ascii=False,indent=2),encoding='utf-8')
    OUT.mkdir(exist_ok=True);report=dict(controlled=[],actual=None,
        scope='Controlled known-alpha fixtures plus one translating portrait. No real-world human matting-quality acceptance.')
    rng=np.random.default_rng(26);background=rng.integers(20,80,(120,180,3),dtype=np.uint8)
    texture=rng.integers(130,240,(120,180,3),dtype=np.uint8)
    for name,speed in [('static',0),('moving',3),('fast',10)]:
        filter=TemporalMatte();raw_errors=[];filtered_errors=[];trails=[];soft_trails=[];maximum=0
        for index in range(16):
            x=30+(index*speed)%120
            hard=np.zeros((120,180),dtype=np.uint8);cv2.ellipse(hard,(x,60),(18,30),0,0,360,255,-1)
            truth=cv2.GaussianBlur(hard,(7,7),1.2)
            shifted=np.roll(texture,index*speed,axis=1);mix=truth[:,:,None].astype(np.float32)/255
            image=np.rint(shifted*mix+background*(1-mix)).astype(np.uint8)
            edge=(truth>7)&(truth<248);raw=truth.astype(np.int16)
            raw[edge]+=12 if index%2 else -12;raw=np.clip(raw,0,255).astype(np.uint8)
            result,record=filter.filter(image,raw)
            raw_errors.append(float(np.abs(raw.astype(float)-truth)[edge].mean()))
            filtered_errors.append(float(np.abs(result.astype(float)-truth)[edge].mean()))
            trails.append(float(np.mean(result[truth==0]>16)))
            soft_trails.append(int(result[truth==0].max()))
            maximum=max(maximum,record.get('max_alpha_change',0))
        report['controlled'].append(dict(name=name,raw_edge_mae=float(np.mean(raw_errors[2:])),filtered_edge_mae=float(np.mean(filtered_errors[2:])),
            maximum_opaque_trail_fraction=max(trails),max_alpha_change=maximum,
            maximum_faint_trail_alpha=max(soft_trails),
            limitations='Injected alternating edge noise and known synthetic alpha; flow is not supplied from ground truth'))
    acceptance=OUT/'Inference-Acceptance.json'
    if acceptance.is_file():
        new=json.loads(acceptance.read_text(encoding='utf-8'))['video']
        old=json.loads((OUT.parent/'Matte-Cleanup-2026-11-02/Inference-Acceptance.json').read_text(encoding='utf-8'))['video']
        assert new['source_sha256']==old['source_sha256'] and new['model_sha256']==old['model_sha256'] and new['cleanup']==old['cleanup']
        h,w=new['height'],new['width']
        def decode(path):
            result=subprocess.run([get_ffmpeg_path(),'-v','error','-i',path,'-vf','alphaextract','-pix_fmt','gray','-f','rawvideo','-'],capture_output=True,check=True,timeout=120)
            return np.frombuffer(result.stdout,dtype=np.uint8).reshape(-1,h,w)
        before=decode(old['output_path']);after=decode(new['output_path'])
        assert before.shape==after.shape and len(after)==24
        total=0;raw_change=0.;filtered_change=0.;raw_background=[];new_background=[]
        def shift(a,dx):
            b=np.zeros_like(a);b[:,dx:]=a[:,:w-dx] if dx else a;return b
        for index in range(1,24):
            dx=round(520*index/95)-round(520*(index-1)/95)
            prev=shift(before[index-1],dx);smoothed=shift(after[index-1],dx)
            band=((before[index]>7)&(before[index]<248))|((prev>7)&(prev<248));band[:,:dx]=False
            total+=int(band.sum());raw_change+=float(np.abs(before[index].astype(float)-prev)[band].sum())
            filtered_change+=float(np.abs(after[index].astype(float)-smoothed)[band].sum())
            outside=np.ones((h,w),dtype=bool);x=40+round(520*index/95);outside[98:422,max(0,x-2):min(w,x+322)]=False
            raw_background.append(float(np.mean(before[index][outside]>16)));new_background.append(float(np.mean(after[index][outside]>16)))
        report['actual']=dict(raw_compensated_edge_delta=raw_change/total,filtered_compensated_edge_delta=filtered_change/total,
            raw_background_fraction_over_16=max(raw_background),filtered_background_fraction_over_16=max(new_background),
            changed_frames=sum(r['changed_pixels']>0 for r in new['temporal_records']),max_reported_alpha_change=max(r.get('max_alpha_change',0) for r in new['temporal_records']),
            warning='Lower compensated edge change may also mean smoothing; no independent alpha ground truth for the portrait. Known fixture translation used only for evaluation.')
        for label,data in [('Before',old),('After',new)]:
            kit._ffmpeg(['-v','error','-ss','0.5','-i',data['output_path'],'-vf','format=rgba','-frames:v','1',str(OUT/(label+'.png'))])
            from opencut.core.person_matte import _preview,_write
            rgba=cv2.imdecode(np.fromfile(str(OUT/(label+'.png')),dtype=np.uint8),cv2.IMREAD_UNCHANGED)
            _write(OUT/(label+'-Checker.png'),_preview(rgba[:,:,:3],rgba[:,:,3]))
    (OUT/'Temporal-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if '--host' in sys.argv:
        import modnet_filmcraft_smoke as host
        host.OUT=OUT;host.main()
    print(json.dumps(report,ensure_ascii=True),flush=True)


if __name__=='__main__':main()
