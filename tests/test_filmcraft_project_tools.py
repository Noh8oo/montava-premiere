import json
from pathlib import Path

import pytest

from opencut.core.filmcraft_project_tools import preview_cleanup, apply_cleanup


def project(tmp_path):
    data={'project':{'root':{'id':0,'name':'test','children':[{'Item':1},{'Item':2},
          {'Bin':{'id':3,'name':'OpenCut Audio','children':[{'Item':4}]}}]},
          'items':{'1':{'id':1,'name':'edit','kind':{'Sequence':{'video_tracks':[]}}},
                   '2':{'id':2,'name':'clip.mov','kind':{'Media':{'media':{'File':{'path':'C:/media/clip.mov'}}}}},
                   '4':{'id':4,'name':'voice.wav','kind':{'Media':{'media':{'File':{'path':'C:/media/voice.wav'}}}}}}}}
    path=tmp_path/'project.fcproj';path.write_text(json.dumps(data),encoding='utf-8')
    return path


def test_preview_skips_sequences_and_already_organized_items(tmp_path):
    source=project(tmp_path);before=source.read_bytes()
    plan=preview_cleanup(source)
    assert [m['item'] for m in plan['moves']]==[2]
    assert plan['moves'][0]['to_bin']=='OpenCut Video'
    assert source.read_bytes()==before
    assert plan['media_files_moved'] is False


def test_stale_plan_rejected_before_creating_output(tmp_path):
    source=project(tmp_path);plan=preview_cleanup(source)
    source.write_bytes(source.read_bytes()+b' ')
    out=tmp_path/'output'
    with pytest.raises(ValueError,match='changed after preview'):
        apply_cleanup(source,plan['plan_id'],out)
    assert not out.exists()


def test_failed_host_write_never_publishes_project(tmp_path,monkeypatch):
    from opencut.core import filmcraft_project_tools as host
    source=project(tmp_path);before=source.read_bytes();plan=preview_cleanup(source)
    def fail(*args): raise RuntimeError('host refused')
    monkeypatch.setattr(host,'_run',fail)
    with pytest.raises(RuntimeError,match='host refused'):
        apply_cleanup(source,plan['plan_id'],tmp_path/'output')
    assert source.read_bytes()==before
    assert not list((tmp_path/'output').rglob('organized.fcproj'))
    assert not list((tmp_path/'output').rglob('working.fcproj'))
    receipt=list((tmp_path/'output').rglob('cleanup-receipt.json'))[0]
    assert json.loads(receipt.read_text())['status']=='failed'


def test_cleanup_preview_route_requires_csrf_and_reads_saved_project(client,csrf_token,tmp_path):
    source=project(tmp_path)
    assert client.post('/editing/filmcraft/cleanup-preview',json={'filepath':str(source)}).status_code==403
    response=client.post('/editing/filmcraft/cleanup-preview',json={'filepath':str(source)},
                         headers={'X-OpenCut-Token':csrf_token})
    assert response.status_code==200,response.json
    assert len(response.json['moves'])==1


def test_cleanup_apply_requires_preview_token(client,csrf_token,tmp_path):
    response=client.post('/editing/filmcraft/cleanup-apply',json={'filepath':str(project(tmp_path))},
                         headers={'X-OpenCut-Token':csrf_token})
    assert response.status_code==400 and 'job_id' not in response.json


@pytest.mark.parametrize('payload',[[],{'project':[]},{'project':{'items':{},'root':{}}}])
def test_invalid_project_structure_is_a_readable_validation_error(tmp_path,payload):
    source=tmp_path/'invalid.fcproj';source.write_text(json.dumps(payload))
    with pytest.raises(ValueError,match='structure'): preview_cleanup(source)
