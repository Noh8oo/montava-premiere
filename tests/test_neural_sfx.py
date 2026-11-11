"""No model inference: licensing, format, cancellation and provenance boundaries."""
import json
from pathlib import Path
import wave
from types import SimpleNamespace

import pytest

from opencut.core import neural_sfx as sfx
from opencut.core.workflow_review import digest


def test_worker_memory_includes_windows_venv_descendants(monkeypatch):
    import psutil
    class Child:
        def memory_info(self):return SimpleNamespace(private=1024,rss=512)
    class Parent:
        def children(self,recursive=False):
            assert recursive
            return [Child()]
        def memory_info(self):return SimpleNamespace(private=8,rss=4)
    monkeypatch.setattr(psutil,'Process',lambda pid:Parent())
    assert sfx._worker_memory(123)==1032


def test_stop_worker_kills_descendants_before_launcher(monkeypatch):
    import psutil
    calls=[]
    child=SimpleNamespace(kill=lambda:calls.append('child'))
    parent=SimpleNamespace(children=lambda recursive:[child])
    monkeypatch.setattr(psutil,'Process',lambda pid:parent)
    monkeypatch.setattr(psutil,'wait_procs',lambda children,timeout:calls.append('wait_children'))
    launcher=SimpleNamespace(pid=123,poll=lambda:None,kill=lambda:calls.append('launcher'),
        wait=lambda timeout:calls.append('wait_launcher'))
    sfx._stop_worker(launcher)
    assert calls==['child','launcher','wait_launcher','wait_children']


@pytest.mark.parametrize('kwargs',[dict(prompt=''),dict(prompt='a'*501),dict(prompt='abc\x00def'),
    dict(duration=True),dict(duration=11),dict(duration=float('nan')),dict(seed=True),dict(seed=-1),dict(seed=2**32),
    dict(gain_db=True),dict(gain_db=1),dict(gain_db=float('nan'))])
def test_bad_request_rejected_before_loading_weights(tmp_path,monkeypatch,kwargs):
    monkeypatch.setattr(sfx,'status',lambda:pytest.fail('Invalid request reached model checks'))
    request=dict(prompt='A metal bell ringing',output_dir=str(tmp_path));request.update(kwargs)
    with pytest.raises(ValueError):sfx.generate(**request)


def test_unlicensed_or_uninstalled_engine_never_substitutes_dsp(tmp_path,monkeypatch):
    monkeypatch.setattr(sfx,'status',lambda:dict(installed=False,reason_ar='التسجيل غير مؤكد'))
    monkeypatch.setattr(sfx,'_stage',lambda *a,**k:pytest.fail('Engine started without installation'))
    with pytest.raises(RuntimeError,match='التسجيل'):
        sfx.generate('A metal bell ringing',str(tmp_path))
    assert not list(tmp_path.iterdir())


def test_receipt_bom_and_modified_weights_are_checked(tmp_path,monkeypatch):
    assets=tmp_path/'assets';assets.mkdir();weight=assets/'model.tflite';weight.write_bytes(b'fixture')
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps(dict(repo='review/model',revision='pinned',license='test',
        files=[dict(file='model.tflite',size=7,sha256=digest(weight))])))
    (assets/'installation.json').write_text(json.dumps(dict(commercial_registration_self_confirmed=True)),encoding='utf-8-sig')
    monkeypatch.setattr(sfx,'ASSETS',assets);monkeypatch.setattr(sfx,'MANIFEST',manifest)
    monkeypatch.setattr(sfx.importlib.util,'find_spec',lambda name:object())
    assert sfx.status()['installed']
    (assets/'installation.json').write_text(json.dumps(dict(rights_holder_permission_user_reported=True)),encoding='utf-8')
    assert sfx.status()['installed']
    assert sfx.status()['rights_holder_permission_user_reported']
    assert not sfx.status()['license_registration_self_confirmed']
    weight.write_bytes(b'changed')
    assert not sfx.status()['installed']


def test_install_requires_declaration_and_returns_verified_status(monkeypatch):
    from opencut.core import neural_voice

    ready = {'installed': False, 'setup_available': True,
             'license_registration_self_confirmed': False,
             'rights_holder_permission_user_reported': False}
    monkeypatch.setattr(sfx, 'status', lambda: dict(ready))
    commands = []

    def run(command, timeout):
        commands.append(command)
        ready.update(installed=True, verified=True)

    monkeypatch.setattr(neural_voice, '_run', run)
    with pytest.raises(ValueError):
        sfx.install(None, lambda *_: None)
    assert not commands
    result = sfx.install('registered', lambda *_: None)
    assert result['verified']
    assert '-CommercialRegistrationConfirmed' in commands[0]


def fake_install(monkeypatch,wrong_channels=False,fail_stage=None):
    monkeypatch.setattr(sfx,'status',lambda:dict(installed=True,model='test-only/synthetic',revision='fixture',license='test-only'))
    calls=[]
    def stage(name,request,scratch,on_progress=None):
        calls.append(name)
        if name==fail_stage:raise RuntimeError('controlled worker failure')
        if name=='generation':
            with wave.open(str(scratch/'generated.wav'),'wb') as handle:
                channels=1 if wrong_channels else 2
                handle.setparams((channels,2,44100,0,'NONE','not compressed'))
                handle.writeframes(b'\x00\x10'*round(request['duration']*44100)*channels)
        return dict(stage=name,seconds=.01,sampled_peak_private_mib=10)
    monkeypatch.setattr(sfx,'_stage',stage)
    return calls


def test_staged_contract_publishes_wav_and_model_provenance(tmp_path,monkeypatch):
    calls=fake_install(monkeypatch)
    result=sfx.generate('A fixture; no real model is used',str(tmp_path),duration=.75,seed=123)
    assert calls==['generation']
    assert result['model']=='test-only/synthetic' and result['seed']==123 and result['api_used'] is False
    with wave.open(result['output_path'],'rb') as handle:
        assert handle.getnframes()==33075 and handle.getnchannels()==2
    assert Path(result['metadata_path']).is_file()
    assert not list(tmp_path.glob('neural_sfx_*/'))


@pytest.mark.parametrize('wrong_channels,stage',[(True,None),(False,'generation')])
def test_invalid_or_failed_worker_never_publishes_partial_sound(tmp_path,monkeypatch,wrong_channels,stage):
    fake_install(monkeypatch,wrong_channels,stage)
    with pytest.raises(RuntimeError):sfx.generate('A sound fixture',str(tmp_path))
    assert not list(tmp_path.iterdir())
    assert sfx._LOCK.acquire(blocking=False)
    sfx._LOCK.release()
