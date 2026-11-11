"""Reproduce manual-stroke acceptance on the known translating portrait."""
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
OUT=ROOT.parents[1]/'outputs/Manual-Matte-2026-11-02'
os.environ.setdefault('OPENCUT_FFMPEG_DIR',str(next((ROOT.parent/'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    import cv2,numpy as np
    from opencut.core.matte_corrections import preview,apply,paint
    from opencut.core.workflow_review import digest
    from opencut.core import editing_toolkit as kit
    import modnet_filmcraft_smoke as host
    source=json.loads((ROOT.parents[1]/'outputs/Matte-Cleanup-2026-11-02/Inference-Acceptance.json').read_text(encoding='utf-8'))['video']
    OUT.mkdir(exist_ok=True);plan=preview(source['receipt_path']);frame=preview(source['receipt_path'],.5)
    assert frame['frame_index']==12 and frame['asset_sha256']==plan['asset_sha256']
    strokes=[]
    # Fixture annotations simulate separate per-frame manual edits. They are
    # deliberately not object tracking, motion propagation or AI predictions.
    for index in range(24):
        x=45+round(520*index/95)
        strokes.append(dict(mode='erase',radius=.012,start=index/24,end=(index+1)/24,
            points=[[x/959,285/539],[x/959,375/539]]))
    result=apply(plan['receipt_path'],plan['receipt_sha256'],plan['asset_sha256'],strokes,str(OUT))
    (OUT/'Inference-Acceptance.json').write_text(json.dumps(dict(video=result,editor_frame_check=12,
        scope='Explicit per-frame fixture annotations; not tracked corrections'),ensure_ascii=False,indent=2),encoding='utf-8')
    host.OUT=OUT;host.main()
    parent=Path(result['parent_receipt_path']);asset=parent.parent/'person.mov'
    assert digest(asset)==result['parent_asset_sha256']
    raw=OUT/'Before-Alpha.png';kit._ffmpeg(['-v','error','-i',str(asset),'-vf','alphaextract','-frames:v','1',str(raw)])
    a=cv2.imdecode(np.fromfile(str(raw),dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    b=cv2.imdecode(np.fromfile(str(OUT/'Matte-Alpha.png'),dtype=np.uint8),cv2.IMREAD_GRAYSCALE)
    error=np.abs(paint(a,strokes,0).astype(float)-b.astype(float))
    assert np.quantile(error,.999)<=2 and a[300,45]>128 and b[300,45]==0
    report=dict(status='passed',changed_frames=result['affected_frames'],original_asset_unchanged=True,
        editor_frame_index=12,alpha_error_999=float(np.quantile(error,.999)),
        manual_target_before=int(a[300,45]),manual_target_after=int(b[300,45]),
        scope='Manual fixture corrections only; visual residue remains outside painted areas')
    (OUT/'Correction-Acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('PASS manual alpha and native FilmCraft export',flush=True)


if __name__=='__main__':main()
