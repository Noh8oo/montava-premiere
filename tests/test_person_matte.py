from pathlib import Path
import numpy as np
import pytest
from opencut.core import person_matte as matte


def test_inference_dimensions_preserve_aspect_and_network_stride():
    w,h=matte.inference_size(720,1280)
    assert w%32==h%32==0 and h==512 and abs(w/h-1280/720)<.05
    with pytest.raises(ValueError):matte.inference_size(100,1000)


def test_rgb_normalization_and_alpha_shape_contract():
    class Session:
        def get_inputs(self):
            from types import SimpleNamespace
            return [SimpleNamespace(name='input')]
        def run(self,_,data):
            tensor=data['input'];assert tensor.shape==(1,3,512,512)
            assert np.all(tensor[:,0]==1) and np.all(tensor[:,1:]==-1)
            return [np.full((1,1,512,512),.5,dtype=np.float32)]
    bgr=np.zeros((64,64,3),dtype=np.uint8);bgr[:,:,2]=255
    alpha=matte._alpha(Session(),bgr)
    assert alpha.shape==(64,64) and alpha.dtype==np.uint8 and np.all(alpha==128)


@pytest.mark.parametrize('bad',[np.full((1,1,512,512),float('nan')),np.ones((512,512))])
def test_invalid_model_output_not_published(bad):
    class Session:
        def get_inputs(self):
            from types import SimpleNamespace
            return [SimpleNamespace(name='input')]
        def run(self,*_):return [bad]
    with pytest.raises(RuntimeError,match='Invalid'):
        matte._alpha(Session(),np.zeros((64,64,3),dtype=np.uint8))


def test_preview_composites_straight_alpha():
    source=np.full((32,32,3),200,dtype=np.uint8)
    assert np.all(matte._preview(source,np.full((32,32),255,dtype=np.uint8))==source)
    assert np.max(matte._preview(source,np.zeros((32,32),dtype=np.uint8)))==110


def test_cancel_removes_staging_and_preserves_source(tmp_path,monkeypatch):
    source=tmp_path/'source.png';matte._write(source,np.zeros((64,64,3),dtype=np.uint8))
    before=source.read_bytes();output=tmp_path/'out'
    monkeypatch.setattr(matte,'_session',lambda:object())
    def cancel():raise RuntimeError('cancelled')
    monkeypatch.setattr(matte,'_check_cancelled',cancel)
    with pytest.raises(RuntimeError,match='cancelled'):matte.matte(str(source),str(output))
    assert list(output.iterdir())==[] and source.read_bytes()==before


def test_no_model_no_silent_chroma_fallback(tmp_path,monkeypatch):
    monkeypatch.setenv('OPENCUT_MODNET_MODEL',str(tmp_path/'missing.onnx'))
    assert matte.status()['available'] is False
    with pytest.raises(RuntimeError,match='Install verified'):matte._session()


def test_single_subject_cleanup_preserves_soft_edges_and_raw_input():
    alpha=np.zeros((100,100),dtype=np.uint8);alpha[30:70,40:80]=255
    alpha[29,40:80]=18;alpha[5:15,5:15]=220
    original=alpha.copy();cleaned,report=matte.clean_islands(alpha,'largest')
    assert np.array_equal(alpha,original)
    assert np.all(cleaned[5:15,5:15]==0) and np.all(cleaned[30:70,40:80]==255)
    assert np.all(cleaned[29,40:80]==18)
    assert report['components']==2 and report['removed_pixels']==100


def test_cleanup_disabled_preserves_multiple_people():
    alpha=np.zeros((100,100),dtype=np.uint8);alpha[10:30,10:30]=255;alpha[60:80,60:80]=255
    clean,report=matte.clean_islands(alpha)
    assert np.array_equal(clean,alpha) and report['removed_pixels']==0


def test_empty_matte_is_not_filled_by_cleanup():
    alpha=np.zeros((64,64),dtype=np.uint8)
    clean,report=matte.clean_islands(alpha,'largest')
    assert np.all(clean==0) and report['removed_pixels']==0


def test_invalid_cleanup_mode_rejected_before_inference(tmp_path,monkeypatch):
    source=tmp_path/'source.png';matte._write(source,np.zeros((64,64,3),dtype=np.uint8))
    monkeypatch.setattr(matte,'_session',lambda:pytest.fail('Inference should not start'))
    with pytest.raises(ValueError):matte.matte(str(source),str(tmp_path/'out'),cleanup='anything')


def test_invalid_temporal_mode_rejected_before_inference(tmp_path,monkeypatch):
    source=tmp_path/'source.png';matte._write(source,np.zeros((64,64,3),dtype=np.uint8))
    monkeypatch.setattr(matte,'_session',lambda:pytest.fail('Inference should not start'))
    with pytest.raises(ValueError):matte.matte(str(source),str(tmp_path/'out'),temporal='anything')
