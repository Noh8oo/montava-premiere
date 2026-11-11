"""Manual reacquisition must not resurrect a guessed object or interpolate a jump."""
import json
import sys
from types import SimpleNamespace

import pytest

from opencut.core import motion_tracking as motion
from opencut.core import filmcraft_tracking as native
from opencut.core.filmcraft_graphics import TPS


@pytest.mark.parametrize('selections', [
    {}, '6', [None], [dict(frame_idx=2,bbox=[0,0,10,10])],
    [dict(frame_idx=10,bbox=[0,0,10,10])], [dict(frame_idx=6.0,bbox=[0,0,10,10])],
    [dict(frame_idx=True,bbox=[0,0,10,10])], [dict(frame_idx=6,bbox=[0,0,1,10])],
    [dict(frame_idx=6,bbox=[315,0,10,10])], [dict(frame_idx=6,bbox=[-1,0,10,10])],
    [dict(frame_idx=6,bbox=[False,0,10,10])], [dict(frame_idx=6,bbox=[0,0,10.5,10])],
    [dict(frame_idx=6,bbox=[0,0,10])], [dict(frame_idx=6,bbox=None)],
    [dict(frame_idx=i,bbox=[0,0,10,10]) for i in [6,6]],
    [dict(frame_idx=i,bbox=[0,0,10,10]) for i in [7,6]],
    [dict(frame_idx=i,bbox=[0,0,10,10]) for i in range(3,36)],
])
def test_invalid_reselections_cannot_open_a_decoder(tmp_path,monkeypatch,selections):
    source=tmp_path/'source.mp4';source.write_bytes(b'identity')
    monkeypatch.setattr(motion,'ensure_package',lambda *args:True)
    monkeypatch.setattr(motion,'get_video_info',lambda *args:dict(width=320,height=240,fps=24,duration=10/24))
    monkeypatch.setattr(motion,'FrameReader',lambda *args,**kw:pytest.fail('Invalid reselections must not open a decoder'))
    with pytest.raises(ValueError):
        motion.track_object(str(source),(20,20),start_frame=2,recovery_points=selections)
    assert not (tmp_path/'source_track.json').exists()


def test_multiple_reselections_reset_tracker_and_keep_loss_hidden(tmp_path,monkeypatch):
    source=tmp_path/'source.mp4';source.write_bytes(b'identity');readers=[];trackers=[]
    class Reader:
        def __init__(self,*args,**kw):
            self.start_frame=2;self.source_frame_count=10;self.index=2;self.released=False;readers.append(self)
        def read(self):
            frame=self.index;self.index+=1;return frame<10,frame
        def release(self):self.released=True
    class Tracker:
        def __init__(self):self.calls=[];trackers.append(self)
        def init(self,frame,box):self.frame=frame;self.box=box
        def update(self,frame):
            self.calls.append(frame)
            # After the first failure, this fake would report success on a
            # different object. The engine must never ask it again.
            return (False,self.box) if frame==3 else (True,(self.box[0]+2,self.box[1],self.box[2],self.box[3]))
    monkeypatch.setitem(sys.modules,'cv2',SimpleNamespace(TrackerCSRT_create=Tracker))
    monkeypatch.setattr(motion,'ensure_package',lambda *args:True)
    monkeypatch.setattr(motion,'get_video_info',lambda *args:dict(width=320,height=240,fps=24,duration=10/24))
    monkeypatch.setattr(motion,'FrameReader',Reader)
    recoveries=[dict(frame_idx=6,bbox=[150,80,40,40]),dict(frame_idx=8,bbox=[200,90,30,30])]
    result=motion.track_object(str(source),(20,20),initial_bbox=[10,10,20,20],start_frame=2,recovery_points=recoveries)
    rows=result['track_data']
    assert [r['frame_idx'] for r in rows]==list(range(2,10))
    assert [r['confidence'] for r in rows]==[1,0,0,0,1,1,1,1]
    assert [r['segment_id'] for r in rows]==[0,0,0,0,1,1,2,2]
    assert result['lost_ranges']==[dict(start_frame=3,end_frame=5)]
    assert result['recovery_count']==2 and result['recovery_frames']==[6,8]
    assert result['frame_count']==8 and result['source_frame_count']==10
    assert [t.calls for t in trackers]==[[3],[7],[9]]
    assert trackers[1].frame==6 and trackers[1].box==(150,80,40,40)
    assert readers[0].released and rows[4]['timestamp']==6/24
    saved=json.loads((tmp_path/'source_track.json').read_text())
    assert saved['points']==rows and saved['recovery_points']==recoveries
    assert saved['loss_policy']=='hide_until_reselection'


def test_failed_reinitialization_releases_decoder_and_publishes_no_track(tmp_path,monkeypatch):
    source=tmp_path/'source.mp4';source.write_bytes(b'identity');closed=[]
    class Reader:
        start_frame=0;source_frame_count=2
        def __init__(self,*args,**kw):self.frame=-1
        def read(self):self.frame+=1;return True,self.frame
        def release(self):closed.append(True)
    class Tracker:
        def init(self,frame,box):return False if frame==1 else None
    monkeypatch.setitem(sys.modules,'cv2',SimpleNamespace(TrackerCSRT_create=Tracker))
    monkeypatch.setattr(motion,'ensure_package',lambda *args:True)
    monkeypatch.setattr(motion,'get_video_info',lambda *args:dict(width=320,height=240,fps=24,duration=2/24))
    monkeypatch.setattr(motion,'FrameReader',Reader)
    with pytest.raises(RuntimeError,match='initialize'):
        motion.track_object(str(source),(20,20),recovery_points=[dict(frame_idx=1,bbox=[10,10,20,20])])
    assert closed==[True] and not (tmp_path/'source_track.json').exists()


@pytest.mark.parametrize('hide',[0,2,6,7,True,5.5,'4',-1,float('nan'),float('inf')])
def test_manual_hide_must_be_an_integer_strictly_inside_its_segment(hide):
    with pytest.raises(ValueError,match='Manual hide'):
        motion._recovery_selections([dict(frame_idx=6,bbox=[10,10,20,20],hide_from_frame=hide)],2,8,320,240)


def test_manual_hide_cannot_overwrite_an_earlier_recovery_segment():
    points=[dict(frame_idx=6,bbox=[10,10,20,20]),dict(frame_idx=9,bbox=[20,20,20,20],hide_from_frame=5)]
    with pytest.raises(ValueError,match='Manual hide'):
        motion._recovery_selections(points,2,8,320,240)
    points[-1]['hide_from_frame']=7
    assert motion._recovery_selections(points,2,8,320,240)[9]['hide_from_frame']==7


def test_manual_hide_overrides_a_successful_wrong_tracker(tmp_path,monkeypatch):
    source=tmp_path/'source.mp4';source.write_bytes(b'identity');closed=[];trackers=[]
    class Reader:
        start_frame=0;source_frame_count=10
        def __init__(self,*args,**kw):self.frame=-1
        def read(self):self.frame+=1;return self.frame<10,self.frame
        def release(self):closed.append(True)
    class Tracker:
        def __init__(self):self.calls=[];trackers.append(self)
        def init(self,frame,box):self.box=box
        def update(self,frame):self.calls.append(frame);return True,self.box
    monkeypatch.setitem(sys.modules,'cv2',SimpleNamespace(TrackerCSRT_create=Tracker))
    monkeypatch.setattr(motion,'ensure_package',lambda *args:True)
    monkeypatch.setattr(motion,'get_video_info',lambda *args:dict(width=320,height=240,fps=24,duration=10/24))
    monkeypatch.setattr(motion,'FrameReader',Reader)
    anchors=[dict(frame_idx=6,bbox=[150,80,40,40],hide_from_frame=3),dict(frame_idx=9,bbox=[200,90,30,30],hide_from_frame=8)]
    result=motion.track_object(str(source),(20,20),initial_bbox=[10,10,20,20],recovery_points=anchors)
    assert [p['confidence'] for p in result['track_data']]==[1,1,1,0,0,0,1,1,0,1]
    assert [t.calls for t in trackers]==[[1,2],[7],[]]
    assert result['manual_hidden_frames']==4 and result['tracker_lost_frames']==0
    assert result['hidden_ranges']==[dict(start_frame=3,end_frame=5),dict(start_frame=8,end_frame=8)]
    assert all(p['manually_hidden']==(p['frame_idx'] in [3,4,5,8]) for p in result['track_data'])
    assert result['recovery_count']==2 and closed==[True]


@pytest.mark.parametrize('mode',['attach','stabilize'])
def test_native_recovery_holds_jump_and_preserves_both_sides(mode):
    from tests.test_tracking_group import target
    rows=[dict(seconds=i/24,x=50+i,y=100,width=40,visible=i not in [2,3],segment_id=0 if i<4 else 1) for i in range(7)]
    for row in rows[4:]:row.update(x=row['x']+130,width=60)
    plan=native._target_plan(target(10),dict(start=0,source_in=0,duration=4*TPS),rows,24,
                             lambda p:dict(x=p['x'],y=p['y']),mode,'relative')
    keys=dict(plan['requested'][('motion','position')])
    assert all(round(i*TPS/24) in keys for i in [1,2,3,4])
    assert ('motion','position',round(3*TPS/24)) in plan['holds']
    assert ('motion','position',round(TPS/24)) in plan['holds']
    assert plan['report']['recovery_count']==1
    if mode=='attach':
        opacity=dict(plan['requested'][('opacity','opacity')])
        assert opacity[round(2*TPS/24)]==0 and opacity[round(4*TPS/24)]==80
        assert ('motion','scale',round(3*TPS/24)) in plan['holds']
    else:
        assert keys[round(2*TPS/24)]==keys[round(3*TPS/24)]==[80,50]


def test_visible_reselection_does_not_smooth_into_new_box():
    rows=[dict(time=i,x=i if i<3 else i+100,y=0,scale=100,visible=True,segment_id=0 if i<3 else 1) for i in range(6)]
    reduced=native._simplify(rows)
    assert {2,3}<={p['time'] for p in reduced}


@pytest.mark.parametrize('segment',[True,-1,1.5,2,33,'1'])
def test_invalid_native_segments_rejected_before_host_edit(tmp_path,monkeypatch,segment):
    payload=dict(video_width=320,video_height=240,fps=24,points=[dict(timestamp=0,x=10,y=10,width=40,height=40,confidence=1,segment_id=segment)])
    data=tmp_path/'track.json';data.write_text(json.dumps(payload))
    monkeypatch.setattr(native,'_edit_copy',lambda *args:pytest.fail('Invalid segments must never edit a project'))
    with pytest.raises(ValueError,match='segment'):
        native.apply_tracking('missing.fcproj',tmp_path,str(data),target_clip=10)
