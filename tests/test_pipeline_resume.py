import json
from pathlib import Path

import pytest

from opencut.core import editing_pipeline as pipeline
from opencut.core.workflow_review import digest


@pytest.fixture
def receipt(tmp_path):
    source=tmp_path/'source.mp4';source.write_bytes(b'original fixture')
    folder=tmp_path/'pipeline_test';folder.mkdir()
    output=folder/'motion.mp4';output.write_bytes(b'completed motion fixture')
    state=folder/'state.json'
    state.write_text(json.dumps(dict(words=[dict(text='مرحبا',start=.2,end=.7)],
        spans=[dict(source_start=0,source_end=2,timeline_start=0,timeline_end=2)],srt_path=None,captions_applied=False)),encoding='utf-8')
    plan=pipeline.normalize_plan([dict(type='motion'),dict(type='grade',params=dict(mood='noir'))])
    data=dict(resume_version=1,status='failed',source=str(source),source_sha256=digest(source),plan=plan,
        initial_checkpoint=str(state),initial_checkpoint_sha256=digest(state),steps=[dict(index=1,type='motion',
        output=str(output),output_sha256=digest(output),checkpoint_path=str(state),checkpoint_sha256=digest(state))])
    path=folder/'pipeline-receipt.json';path.write_text(json.dumps(data),encoding='utf-8')
    return path,data


def test_review_lists_only_unfinished_steps(receipt):
    result=pipeline.preview_resume(str(receipt[0]))
    assert result['completed_steps']==1 and result['remaining']==['grade']
    assert result['resume_id']==digest(receipt[0])


@pytest.mark.parametrize('target',['source','output','state'])
def test_changed_source_or_checkpoint_cannot_resume(receipt,target):
    path,data=receipt
    value={'source':data['source'],'output':data['steps'][0]['output'],'state':data['steps'][0]['checkpoint_path']}[target]
    Path(value).write_bytes(b'tampered')
    with pytest.raises(ValueError,match='changed'):
        pipeline.preview_resume(str(path))


def test_receipt_changed_since_review_is_rejected(receipt):
    path,data=receipt;review=pipeline.preview_resume(str(path))
    data['error']='new failure';path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError,match='receipt changed'):
        pipeline._load_resume(str(path),review['resume_id'])


def test_checkpoint_path_cannot_escape_the_pipeline_folder(receipt,tmp_path):
    path,data=receipt;outside=tmp_path/'outside.json';outside.write_text('{}')
    data['steps'][0]['checkpoint_path']=str(outside);data['steps'][0]['checkpoint_sha256']=digest(outside)
    path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError,match='invalid checkpoint'):
        pipeline.preview_resume(str(path))


def test_step_plan_mismatch_is_rejected(receipt):
    path,data=receipt;data['steps'][0]['type']='grade';path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError,match='does not match'):
        pipeline.preview_resume(str(path))


def test_nonfinite_restored_word_times_are_rejected(receipt):
    path,data=receipt;state=Path(data['steps'][0]['checkpoint_path']);payload=json.loads(state.read_text())
    payload['words'][0]['start']=float('nan');state.write_text(json.dumps(payload))
    data['initial_checkpoint_sha256']=data['steps'][0]['checkpoint_sha256']=digest(state)
    path.write_text(json.dumps(data),encoding='utf-8')
    with pytest.raises(ValueError):pipeline.preview_resume(str(path))
