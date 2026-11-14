"""No model downloads or API calls: validate isolated audio-tool boundaries."""
from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from opencut.core import audio_tools as tools


def srt(path, start=3):
    path.write_text(f'1\n00:00:{start:02d},000 --> 00:00:{start+1:02d},000\nمرحبا بالعالم\n',encoding='utf-8')
    return path


def install_fake_sync(monkeypatch, change_text=False, scale=1):
    def worker(task, scratch):
        text=Path(task['subtitle']).read_text(encoding='utf-8').replace('00:00:03','00:00:02').replace('00:00:04','00:00:03')
        if change_text:text=text.replace('مرحبا','مختلف')
        Path(task['output']).write_text(text,encoding='utf-8')
        return dict(engine_version='0.5.1',offset_seconds=-1,framerate_scale_factor=scale)
    monkeypatch.setattr(tools,'_worker',worker)
    monkeypatch.setattr(tools.kit,'get_ffmpeg_path',lambda:'C:/verified/ffmpeg.exe')


def test_empty_alignment_has_actionable_error_and_publishes_nothing(tmp_path,monkeypatch):
    install_fake_sync(monkeypatch)
    def empty_worker(task,scratch):
        Path(task['output']).write_text('',encoding='utf-8')
        return dict(engine_version='0.5.1',offset_seconds=-1,framerate_scale_factor=1)
    monkeypatch.setattr(tools,'_worker',empty_worker)
    source=srt(tmp_path/'input.srt')
    with pytest.raises(RuntimeError,match='Check that the subtitles match'):
        tools.synchronize_subtitles(str(source),str(tmp_path/'out'),str(source))
    assert not list((tmp_path/'out').glob('synchronized_subtitles_*.srt'))


def test_sync_preserves_arabic_text_and_original_files(tmp_path,monkeypatch):
    install_fake_sync(monkeypatch)
    source=srt(tmp_path/'delayed.srt');reference=srt(tmp_path/'reference.srt',2)
    result=tools.synchronize_subtitles(str(reference),str(tmp_path/'out'),str(source))
    assert result['offset_seconds']==-1 and result['caption_count']==1
    assert result['requires_review'] and result['text_preserved']
    assert result['preview'][0]['before_start']==3 and result['preview'][0]['after_start']==2
    assert '00:00:03,000 --> 00:00:04' in source.read_text(encoding='utf-8')


@pytest.mark.parametrize('change_text,scale',[(True,1),(False,1.04)])
def test_modified_text_or_unrequested_drift_is_not_published(tmp_path,monkeypatch,change_text,scale):
    install_fake_sync(monkeypatch,change_text,scale)
    source=srt(tmp_path/'input.srt');ref=srt(tmp_path/'ref.srt')
    with pytest.raises(RuntimeError):tools.synchronize_subtitles(str(ref),str(tmp_path/'out'),str(source))
    assert not list((tmp_path/'out').glob('synchronized_subtitles_*.srt'))


@pytest.mark.parametrize('options',[dict(max_offset=True),dict(max_offset=float('nan')),dict(max_offset=601),dict(fix_framerate='false')])
def test_invalid_sync_parameters_never_start_worker(tmp_path,monkeypatch,options):
    source=srt(tmp_path/'input.srt')
    monkeypatch.setattr(tools,'_worker',lambda *a:pytest.fail('Invalid input reached worker'))
    with pytest.raises(ValueError):tools.synchronize_subtitles(str(source),str(tmp_path),str(source),**options)


def test_media_without_audio_cannot_be_used_for_separation(tmp_path,monkeypatch):
    from opencut.utils import media
    source=tmp_path/'silent.mp4';source.write_bytes(b'synthetic')
    monkeypatch.setattr(media,'probe',lambda p:SimpleNamespace(has_audio=False))
    with pytest.raises(ValueError,match='audio stream'):tools.separate_audio(str(source),str(tmp_path))


def separation_setup(tmp_path,monkeypatch,files=('vocals','instrumental'),wrong_duration=False):
    from opencut.utils import media
    source=tmp_path/'source.wav';source.write_bytes(b'synthetic-source')
    monkeypatch.setattr(media,'probe',lambda p:SimpleNamespace(has_audio=True,duration=(9 if wrong_duration and 'stems' in str(p) else 10)))
    monkeypatch.setattr(tools.kit,'get_ffmpeg_path',lambda:'C:/verified/ffmpeg.exe')
    monkeypatch.setattr(tools.kit,'_ffmpeg',lambda args:None)
    def worker(task,scratch):
        paths=[]
        for name in files:
            path=Path(task['output_dir'])/(name+'.wav');path.write_bytes(b'synthetic-stem');paths.append(str(path))
        return dict(engine_version='0.47.1',files=paths)
    monkeypatch.setattr(tools,'_worker',worker)
    return source


def test_stems_publish_only_after_both_outputs_are_verified(tmp_path,monkeypatch):
    source=separation_setup(tmp_path,monkeypatch)
    result=tools.separate_audio(str(source),str(tmp_path/'out'),stems='vocals')
    assert [r['stem'] for r in result['stems']]==['vocals']
    assert Path(result['output_paths'][0]).is_file() and result['original_unchanged']
    assert source.read_bytes()==b'synthetic-source'


@pytest.mark.parametrize('files,wrong_duration',[(('vocals',),False),(('vocals','instrumental'),True),(('vocals','other'),False)])
def test_missing_unknown_or_truncated_stems_are_not_published(tmp_path,monkeypatch,files,wrong_duration):
    source=separation_setup(tmp_path,monkeypatch,files,wrong_duration)
    with pytest.raises(RuntimeError):tools.separate_audio(str(source),str(tmp_path/'out'))
    assert not list((tmp_path/'out').glob('separated_audio_*.stems'))


def test_tools_require_csrf(client):
    for route in ['/editing/sync-subtitles','/editing/separate-audio']:
        assert client.post(route,json={'filepath':'synthetic.wav'}).status_code==403


def test_verified_model_manifest_has_only_pinned_local_resource_names():
    data=json.loads((tools.ROOT/'third_party/audio-tools-assets.json').read_text(encoding='utf-8'))
    assert data['model']==tools.MODEL and tools.MODEL.endswith('.onnx')
    assert len(data['assets'])==4
    for row in data['assets']:
        assert Path(row['filename']).name==row['filename']
        assert len(row['sha256'])==64 and row['bytes']>0


def test_existing_separation_route_uses_isolated_default_without_native_import(tmp_path,monkeypatch):
    import inspect
    from opencut.routes import audio
    seen=[]
    def separate(filepath,output_dir,stems,on_progress):
        seen.append((filepath,output_dir,stems))
        return dict(stems=[],output_paths=['vocals.wav','instrumental.wav'])
    monkeypatch.setattr(tools,'separate_audio',separate)
    monkeypatch.setattr(audio,'check_audio_separator_available',lambda:pytest.fail('Isolated model must not need a native package'))
    monkeypatch.setattr(audio,'_resolve_output_dir',lambda *a:str(tmp_path))
    result=inspect.unwrap(audio.audio_separate)('test-job','source.wav',{})
    assert seen==[('source.wav',str(tmp_path),'both')]
    assert result['output_paths']==['vocals.wav','instrumental.wav']


def test_legacy_separator_alias_and_relative_instrumental_path(tmp_path,monkeypatch):
    import inspect
    import sys
    from opencut.routes import audio
    loaded=[]
    class Separator:
        def __init__(self,**kwargs):pass
        def load_model(self,model_filename):loaded.append(model_filename)
        def separate(self,source):
            for name in ['take_(Vocals).wav','take_(Instrumental).wav']:(tmp_path/name).write_bytes(b'mock')
            return ['take_(Vocals).wav','take_(Instrumental).wav']
    monkeypatch.setitem(sys.modules,'audio_separator.separator',SimpleNamespace(Separator=Separator))
    monkeypatch.setattr(audio,'check_audio_separator_available',lambda:True)
    monkeypatch.setattr(audio,'_resolve_output_dir',lambda *a:str(tmp_path))
    monkeypatch.setattr(audio,'_update_job',lambda *a,**kw:None)
    result=inspect.unwrap(audio.audio_separate)('test-job','source.wav',{'model':'bs_roformer','stems':['no_vocals']})
    assert loaded==['model_bs_roformer_ep_317_sdr_12.9755.ckpt']
    assert result['output_paths']==[str(tmp_path/'take_(Instrumental).wav')]


def test_worker_rejects_changed_model_before_importing_engine(tmp_path):
    from opencut.tools.audio_tools_worker import run
    model=tmp_path/'model.onnx';model.write_bytes(b'changed')
    manifest=tmp_path/'manifest.json';manifest.write_text(json.dumps(dict(assets=[dict(filename=model.name,sha256='0'*64)])))
    with pytest.raises(RuntimeError,match='changed'):
        run(dict(task='separate',cache=str(tmp_path),manifest=str(manifest)))


@pytest.mark.parametrize('samples',[[0]*100,[1]*100,[0]*100+[1]*9])
def test_alignment_requires_a_distinct_speech_pattern(samples):
    from opencut.tools.audio_tools_worker import _validate_speech_pattern
    with pytest.raises(RuntimeError,match='insufficient speech'):_validate_speech_pattern(samples)
