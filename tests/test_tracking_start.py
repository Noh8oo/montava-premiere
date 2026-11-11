"""Start-frame boundaries and the API's source-relative frame contract."""
import inspect

import pytest

from opencut.core.verified_video_frames import FrameReader, start_frame_index


@pytest.mark.parametrize('bad',[-1, .5, True, False, None, float('inf'), float('nan'), 'text', 96])
def test_invalid_start_never_launches_a_decoder(monkeypatch,bad):
    def forbidden(*args,**kwargs):raise AssertionError('Invalid input must not spawn FFmpeg')
    monkeypatch.setattr(FrameReader,'_start',forbidden)
    with pytest.raises(ValueError,match='Start frame'):
        FrameReader('fixture.mp4',dict(width=320,height=240,fps=24,duration=4),start_frame=bad)


def test_valid_frame_count_and_decode_grid(monkeypatch):
    captured=[]
    monkeypatch.setattr(FrameReader,'_start',lambda self,args,**kw:captured.append(args))
    reader=FrameReader('fixture.mp4',dict(width=320,height=240,fps=24,duration=4),start_frame=24)
    assert reader.frame_count==72 and reader.source_frame_count==96 and reader.start_frame==24
    args=captured[0]
    assert args[args.index('-vf')+1]=='fps=24.000000000000,trim=start_frame=24,setpts=PTS-STARTPTS'
    assert start_frame_index(95,96)==95


def test_tracking_route_keeps_the_selected_frame(monkeypatch):
    from opencut.core import motion_tracking
    from opencut.routes.video_vfx_routes import track_object_route
    captured=[]
    monkeypatch.setattr(motion_tracking,'track_object',lambda **kw:captured.append(kw) or {'frame_count':12})
    recovery=[dict(frame_idx=42,bbox=[72,80,50,50])]
    inspect.unwrap(track_object_route)('test','fixture.mp4',{'start_frame':36,'bbox':[66,80,50,50],'max_frames':12,'recovery_points':recovery})
    assert captured[0]['start_frame']==36 and captured[0]['max_frames']==12
    assert captured[0]['initial_bbox']==[66,80,50,50]
    assert captured[0]['recovery_points']==recovery


def test_poster_route_keeps_the_selected_frame(monkeypatch,tmp_path):
    from opencut.core import library_preview
    from opencut.routes import editing_toolkit_routes as routes
    captured=[]
    monkeypatch.setattr(routes,'_directory',lambda *args:str(tmp_path))
    monkeypatch.setattr(library_preview,'poster_frame',lambda path,out,start:captured.append(start) or {'start_frame':start})
    assert inspect.unwrap(routes.tracking_poster)('test','fixture.mp4',{'start_frame':24})=={'start_frame':24}
    assert captured==[24]
