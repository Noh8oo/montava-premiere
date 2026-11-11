"""Group tracking boundaries, layout and atomic publication on failure."""
import hashlib
import json

import pytest

from opencut.core import filmcraft_tracking as tracking
from opencut.core.filmcraft_graphics import TPS


@pytest.mark.parametrize('scalar,group',[(None,None),(True,None),(1.5,None),(-1,None),
    (None,[]),(None,'1,2'),(None,[1,1]),(None,[1,True]),(None,[1,-2]),(None,[1,2.5]),
    (None,list(range(17))),(1,[2])])
def test_invalid_group_rejected_before_reading_files(tmp_path,scalar,group):
    out=tmp_path/'output'
    with pytest.raises(ValueError):tracking.apply_tracking('missing.fcproj',out,'missing.json',scalar,target_clips=group)
    assert not out.exists()


def target(ident,x=80,y=50,start=0):
    return dict(id=ident,start=start,source_in=TPS,duration=4*TPS,speed=1,effects=[
        dict(effect='motion',params={
            'position':{'value':{'Vec2':dict(x=x,y=y)}},'anchor':{'value':{'Vec2':dict(x=25,y=25)}},
            'scale':{'value':{'Float':70}},'scale_width':{'value':{'Float':150}},
            'uniform_scale':{'value':{'Bool':True}},'rotation':{'value':{'Float':0}},
        }),dict(effect='opacity',params={'opacity':{'value':{'Float':80}}})])


def points():
    return [dict(seconds=1+i/24,x=55+i*2,y=105,width=50,visible=True) for i in range(4)]


def test_relative_mode_preserves_each_targets_layout():
    original=dict(start=0,source_in=0,duration=4*TPS)
    scene=lambda p:dict(x=p['x'],y=p['y'])
    a=tracking._target_plan(target(10),original,points(),24,scene,'attach','relative')
    b=tracking._target_plan(target(11,140,175),original,points(),24,scene,'attach','relative')
    pa=a['requested'][('motion','position')];pb=b['requested'][('motion','position')]
    assert pa[0][1]==[80,50] and pb[0][1]==[140,175]
    for (_,va),(_,vb) in zip(pa,pb):assert [vb[0]-va[0],vb[1]-va[1]]==[60,125]
    assert pa[-1][1]==[86,50]
    assert a['requested'][('opacity','opacity')][0]==(0,0)
    assert a['requested'][('opacity','opacity')][-1][1]==0


def test_center_mode_is_backwards_compatible_and_nonuniform_scale_tracks_width():
    item=target(10);params=item['effects'][0]['params'];params['uniform_scale']['value']['Bool']=False
    rows=points();rows[-1]['width']=100
    plan=tracking._target_plan(item,dict(start=0,source_in=0,duration=4*TPS),rows,24,
                               lambda p:dict(x=p['x'],y=p['y']),'attach','center')
    assert plan['requested'][('motion','position')][0][1]==[55,105]
    assert plan['requested'][('motion','scale')][-1][1]==140
    assert plan['requested'][('motion','scale_width')][-1][1]==300


def project(tmp_path):
    movie=tmp_path/'source.mp4';movie.write_bytes(b'fixture media identity; not decoded by these boundary tests')
    source=target(4);source['item']=2
    seq=dict(video_tracks=[dict(items=[source,target(10),target(11,140,175)])],audio_tracks=[])
    path=tmp_path/'source.fcproj';path.write_text(json.dumps(dict(view={'active_sequence':1},project=dict(root={},items={
        '1':{'kind':{'Sequence':seq}},'2':{'kind':{'Media':{'media':{'File':{'path':str(movie)}}}}},
    }))),encoding='utf-8')
    data=tmp_path/'track.json';data.write_text(json.dumps(dict(fps=24,video_width=320,video_height=240,
        source_sha256=hashlib.sha256(movie.read_bytes()).hexdigest(),points=[dict(timestamp=1+i/24,x=30+i*2,y=80,width=50,height=50,confidence=1) for i in range(4)])))
    return path,data


def test_invalid_later_target_never_runs_host_commands(tmp_path,monkeypatch):
    path,data=project(tmp_path);raw=json.loads(path.read_text())
    raw['project']['items']['1']['kind']['Sequence']['video_tracks'][0]['items'][-1]['reverse']=True
    path.write_text(json.dumps(raw));before=path.read_bytes();out=tmp_path/'output'
    def forbidden(*args):raise AssertionError('All targets must be planned before calling the host')
    monkeypatch.setattr(tracking,'_batch',forbidden)
    with pytest.raises(ValueError,match='forward clips'):
        tracking.apply_tracking(path,out,str(data),source_clip=4,target_clips=[10,11],attachment_mode='relative')
    assert path.read_bytes()==before and not list(out.rglob('*.fcproj'))


def test_failed_later_readback_never_publishes_partial_group(tmp_path,monkeypatch):
    path,data=project(tmp_path);before=path.read_bytes();out=tmp_path/'output';calls=[];verified=[]
    monkeypatch.setattr(tracking,'_batch',lambda project,folder,commands:calls.append(commands))
    def verify(after,plan):
        verified.append(plan['target']['id'])
        if len(verified)==2:raise RuntimeError('simulated second-target read-back failure')
    monkeypatch.setattr(tracking,'_verify_target',verify)
    with pytest.raises(RuntimeError,match='second-target'):
        tracking.apply_tracking(path,out,str(data),source_clip=4,target_clips=[10,11])
    assert len(calls)==1 and {cmd[1]['clip'] for cmd in calls[0]}=={10,11}
    assert verified==[10,11] and path.read_bytes()==before
    assert not list(out.rglob('*.fcproj'))
    receipt=json.loads(next(out.rglob('host-receipt.json')).read_text())
    assert receipt['status']=='failed' and 'output_path' not in receipt


def test_source_cannot_be_an_attachment_target(tmp_path,monkeypatch):
    path,data=project(tmp_path)
    monkeypatch.setattr(tracking,'_batch',lambda *args:pytest.fail('Source cannot be attached to itself'))
    with pytest.raises(ValueError,match='separate'):
        tracking.apply_tracking(path,tmp_path/'output',str(data),source_clip=4,target_clips=[10,4])


def test_target_catalog_excludes_source_and_marks_unsupported_elements(tmp_path):
    path,_=project(tmp_path);raw=json.loads(path.read_text())
    rows=raw['project']['items']['1']['kind']['Sequence']['video_tracks'][0]['items']
    rows[1]['name']='الشعار';rows[2]['name']='عنوان معكوس';rows[2]['reverse']=True
    path.write_text(json.dumps(raw));before=path.read_bytes()
    preview=tracking.preview_targets(path,source_path=tmp_path/'source.mp4')
    assert preview['source_clip']==4 and preview['plan_id']==hashlib.sha256(before).hexdigest()
    assert [r['id'] for r in preview['targets']]==[10,11]
    assert preview['targets'][0]['name']=='الشعار' and preview['targets'][0]['available']
    assert not preview['targets'][1]['available'] and preview['targets'][1]['reason']
    assert path.read_bytes()==before


def test_changed_project_cannot_apply_a_selected_target_list(tmp_path,monkeypatch):
    path,data=project(tmp_path);preview=tracking.preview_targets(path,source_clip=4)
    path.write_bytes(path.read_bytes()+b' ');before=path.read_bytes();out=tmp_path/'output'
    monkeypatch.setattr(tracking,'_batch',lambda *args:pytest.fail('Stale lists cannot write host commands'))
    with pytest.raises(ValueError,match='Project changed after selecting'):
        tracking.apply_tracking(path,out,str(data),source_clip=4,target_clips=[10,11],plan_id=preview['plan_id'])
    assert path.read_bytes()==before and not list(out.rglob('*.fcproj'))


def test_target_catalog_route_requires_csrf_and_returns_names(client,csrf_token,tmp_path):
    path,_=project(tmp_path);payload=dict(filepath=str(path),source_clip=4)
    assert client.post('/editing/filmcraft/tracking-targets',json=payload).status_code==403
    response=client.post('/editing/filmcraft/tracking-targets',json=payload,headers={'X-OpenCut-Token':csrf_token})
    assert response.status_code==200 and response.json['source_clip']==4
    assert [r['id'] for r in response.json['targets']]==[10,11]


def test_api_accepts_legacy_single_and_full_group_boundary():
    assert tracking._target_ids(10,None,'attach')==[10]
    assert tracking._target_ids(None,list(range(16)),'attach')==list(range(16))


def test_target_catalog_is_bounded_for_large_sequences(tmp_path):
    path,_=project(tmp_path);data=json.loads(path.read_text())
    clips=data['project']['items']['1']['kind']['Sequence']['video_tracks'][0]['items']
    clips[:]=[clips[0]]+[target(ident) for ident in range(10,1010)]
    path.write_text(json.dumps(data));assert len(tracking.preview_targets(path,source_clip=4)['targets'])==1000
    clips.append(target(1010));path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='over 1000'):tracking.preview_targets(path,source_clip=4)
