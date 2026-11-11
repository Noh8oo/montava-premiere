import json
from pathlib import Path
import numpy as np
import pytest
from opencut.core import matte_corrections as edit
from opencut.core.person_matte import _write,_preview
from opencut.core.workflow_review import digest


def stroke(**changes):
    return dict(mode='erase',radius=.05,start=0,end=1,points=[[.5,.5]],**{})|changes


@pytest.fixture
def source(tmp_path):
    folder=tmp_path/'source';folder.mkdir()
    rgba=np.full((64,64,4),255,dtype=np.uint8);rgba[:,:,:3]=[10,70,160]
    _write(folder/'person.png',rgba);_write(folder/'preview.png',_preview(rgba[:,:,:3],rgba[:,:,3]))
    receipt=folder/'receipt.json';receipt.write_text(json.dumps(dict(engine='MODNet ONNX CPU',neural_matting=True,
        frames=1,width=64,height=64,asset_sha256=digest(folder/'person.png'))),encoding='utf-8')
    return receipt


def test_paint_order_and_time_interval_do_not_modify_original():
    alpha=np.full((64,64),255,dtype=np.uint8)
    erased=edit.paint(alpha,[stroke()],0)
    assert alpha[32,32]==255 and erased[32,32]==0 and erased[0,0]==255
    restored=edit.paint(alpha,[stroke(),stroke(mode='show')],0)
    assert restored[32,32]==255
    assert np.array_equal(edit.paint(alpha,[stroke()],1),alpha)


def test_one_frame_ui_interval_does_not_spill_into_next_frame():
    alpha=np.full((64,64),255,dtype=np.uint8)
    one=stroke(start=7/24,end=7/24+1/24)
    assert edit.paint(alpha,[one],7/24)[32,32]==0
    assert np.array_equal(edit.paint(alpha,[one],8/24),alpha)


@pytest.mark.parametrize('change',[dict(radius=float('nan')),dict(radius=True),dict(points=[[2,0]]),dict(points=[[True,0]]),dict(end=0),dict(start=-1),dict(mode='guess')])
def test_invalid_strokes_rejected(change):
    with pytest.raises(ValueError):edit.validate_strokes([stroke(**change)],1)


def test_copy_published_with_source_identity_and_unchanged_rgb(source,tmp_path):
    before=digest(source.parent/'person.png');plan=edit.preview(str(source))
    result=edit.apply(str(source),plan['receipt_sha256'],plan['asset_sha256'],[stroke()],str(tmp_path/'out'))
    final=edit._rgba(result['output_path'])
    assert final[32,32,3]==0 and np.all(final[:,:,:3]==[10,70,160])
    assert digest(source.parent/'person.png')==before
    assert result['parent_asset_sha256']==before and result['affected_frames']==1
    assert Path(result['receipt_path']).is_file()


def test_stale_asset_and_receipt_rejected(source,tmp_path):
    plan=edit.preview(str(source));source.write_text(source.read_text()+' ')
    with pytest.raises(ValueError,match='changed'):
        edit.apply(str(source),plan['receipt_sha256'],plan['asset_sha256'],[stroke()],str(tmp_path/'out'))
    assert not (tmp_path/'out').exists()


def test_cancel_does_not_publish_partial_copy(source,tmp_path,monkeypatch):
    plan=edit.preview(str(source))
    def cancel():raise RuntimeError('cancelled')
    monkeypatch.setattr(edit,'_check_cancelled',cancel)
    with pytest.raises(RuntimeError,match='cancelled'):
        edit.apply(str(source),plan['receipt_sha256'],plan['asset_sha256'],[stroke()],str(tmp_path/'out'))
    assert list((tmp_path/'out').iterdir())==[]


def test_changed_asset_rejected_without_publishing(source,tmp_path):
    plan=edit.preview(str(source));path=source.parent/'person.png'
    rgba=edit._rgba(path);rgba[0,0,3]=0;_write(path,rgba)
    with pytest.raises(ValueError,match='changed'):
        edit.apply(str(source),plan['receipt_sha256'],plan['asset_sha256'],[stroke()],str(tmp_path/'out'))
    assert not (tmp_path/'out').exists()


def test_point_budget_and_invalid_frame_bounds(source):
    with pytest.raises(ValueError):edit.validate_strokes([stroke(points=[[.5,.5]]*301)],1)
    with pytest.raises(ValueError):edit.preview(str(source),float('inf'))


def test_tracked_stroke_moves_and_stays_stopped_after_loss():
    import cv2
    from opencut.core.matte_brush_tracking import BrushTrack
    gray = np.random.default_rng(7).integers(0, 256, (80, 96), dtype=np.uint8)
    gray = cv2.GaussianBlur(gray, (5, 5), 1.2)
    alpha = np.full_like(gray, 255)
    tracker = BrushTrack(gray, alpha, stroke())
    shifted = cv2.warpAffine(gray, np.float32([[1, 0, 5], [0, 1, 0]]), (96, 80))
    points = tracker.step(shifted, alpha)
    assert points[0][0] == pytest.approx(.5 + 5/95, abs=.01)
    assert tracker.step(shifted, np.zeros_like(alpha)) is None
    assert tracker.step(shifted, alpha) is None


def test_manual_edits_do_not_claim_new_temporal_stabilization(source,tmp_path):
    data=json.loads(source.read_text());data['temporally_stabilized']=True;source.write_text(json.dumps(data))
    plan=edit.preview(str(source))
    result=edit.apply(str(source),plan['receipt_sha256'],plan['asset_sha256'],[stroke()],str(tmp_path/'out'))
    assert result['parent_temporally_stabilized'] is True
    assert result['temporally_stabilized'] is False and result['temporal_filter_after_manual_edits'] is False
