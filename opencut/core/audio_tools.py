"""Reviewable subtitle synchronization and source separation using isolated OSS engines."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath

ROOT=Path(__file__).resolve().parents[2]
RUNTIME=ROOT/'.premiere-runtime'
MODEL='UVR-MDX-NET-Inst_HQ_3.onnx'
SUBTITLE_EXTENSIONS={'.srt','.vtt','.ass','.ssa'}


def _digest(path):
    with open(path,'rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


def _python():
    path=RUNTIME/'audio-tools'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not path.is_file():raise RuntimeError('Install ffsubsync and Audio Separator with scripts/Install-Audio-Tools.ps1')
    return path


def _worker(task,scratch):
    from opencut.jobs import get_current_job_id,_register_job_process,_unregister_job_process
    job=get_current_job_id()
    request=Path(scratch)/'request.json';result=Path(scratch)/'result.json'
    request.write_text(json.dumps(task),encoding='utf-8')
    env={**os.environ,'PYTHONUTF8':'1','OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2',
         'PATH':task['ffmpeg_dir']+os.pathsep+os.environ.get('PATH','')}
    # Model/cache operations use local files; subprocess is cancellable and bounded.
    with (Path(scratch)/'worker.log').open('w',encoding='utf-8') as log:
        process=subprocess.Popen([str(_python()),str(ROOT/'opencut/tools/audio_tools_worker.py'),str(request),str(result)],
                                 stdout=log,stderr=log,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if job:_register_job_process(job,process)
        try:
            try:code=process.wait(timeout=1800)
            except subprocess.TimeoutExpired:
                process.kill();process.wait(timeout=10)
                raise RuntimeError('Audio tool timed out after 30 minutes; no result published') from None
        finally:
            if process.poll() is None:process.kill();process.wait(timeout=10)
            if job:_unregister_job_process(job)
    data=json.loads(result.read_text(encoding='utf-8')) if result.is_file() else {}
    if code or data.get('error'):raise RuntimeError(data.get('error') or 'Optional audio engine failed; no result published')
    if not data:raise RuntimeError('Optional audio engine returned no result')
    return data


def _audio_source(filepath,maximum=7200):
    from opencut.utils.media import probe
    source=validate_filepath(filepath);info=probe(source)
    if not info.has_audio:raise ValueError('Choose a video or sound file with an audio stream')
    kit.number(info.duration,.1,maximum,'audio duration seconds')
    return source,info


def synchronize_subtitles(filepath,output_dir,subtitle_path,max_offset=60,fix_framerate=False,on_progress=None):
    from opencut.core.open_editing_tools import normalize_subtitles
    reference=validate_filepath(filepath)
    if type(fix_framerate) is not bool:raise ValueError('fix_framerate must be boolean')
    if isinstance(max_offset,bool):raise ValueError('max_offset must be numeric')
    maximum=kit.number(max_offset,.1,600,'maximum sync offset')
    if Path(reference).suffix.lower() not in SUBTITLE_EXTENSIONS:_audio_source(reference)
    source=validate_filepath(subtitle_path);source_hash=_digest(source);ref_hash=_digest(reference)
    Path(output_dir).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='subtitle_sync_',dir=output_dir) as scratch:
        original=normalize_subtitles(source,scratch)
        if original['captions'][-1]['end']>7200:raise ValueError('Use subtitles shorter than two hours')
        if Path(reference).suffix.lower() in SUBTITLE_EXTENSIONS:
            ref=normalize_subtitles(reference,scratch)
            if ref['captions'][-1]['end']>7200:raise ValueError('Reference subtitles exceed two hours')
            worker_ref=ref['output_path']
        else:worker_ref=reference
        aligned=Path(scratch)/'aligned.srt'
        if on_progress:on_progress(10,'Synchronizing subtitles locally')
        data=_worker(dict(task='sync',reference=worker_ref,subtitle=original['output_path'],output=str(aligned),
                          max_offset=maximum,fix_framerate=fix_framerate,ffmpeg_dir=str(Path(kit.get_ffmpeg_path()).parent)),scratch)
        try:
            result=normalize_subtitles(str(aligned),scratch)
        except ValueError as error:
            raise RuntimeError(
                'Subtitle alignment returned unusable captions. Check that the subtitles match '
                'the reference audio and review the allowed offset; no result published'
            ) from error
        if [r['text'] for r in original['captions']] != [r['text'] for r in result['captions']]:
            raise RuntimeError('Alignment changed or dropped subtitle text; no result published')
        offset=kit.number(data.get('offset_seconds'),-maximum,maximum,'alignment offset')
        scale=kit.number(data.get('framerate_scale_factor'),.8,1.25,'alignment scale')
        if not fix_framerate and abs(scale-1)>1e-6:raise RuntimeError('Unexpected frame-rate correction')
        if _digest(source)!=source_hash or _digest(reference)!=ref_hash:raise ValueError('Input changed while synchronizing')
        output=kit.artifact(output_dir,'synchronized_subtitles','srt');shutil.copyfile(result['output_path'],output)
        preview=[dict(text=a['text'],before_start=a['start'],after_start=b['start'],
                      before_end=a['end'],after_end=b['end']) for a,b in zip(original['captions'],result['captions'])][:20]
    if on_progress:on_progress(100,'Synchronized subtitle copy ready for review')
    return dict(engine='ffsubsync',engine_version=data['engine_version'],output_path=output,caption_count=result['caption_count'],
                source_sha256=source_hash,reference_sha256=ref_hash,offset_seconds=offset,framerate_scale_factor=scale,
                preview=preview,text_preserved=True,requires_review=True,original_unchanged=True,styling_preserved=False)


def separate_audio(filepath,output_dir,stems='both',on_progress=None):
    if stems not in {'both','vocals','instrumental'}:raise ValueError('Choose both, vocals or instrumental stems')
    source,info=_audio_source(filepath,1800);digest=_digest(source)
    manifest=ROOT/'third_party/audio-tools-assets.json'
    if not manifest.is_file():raise RuntimeError('Missing verified separation model manifest')
    Path(output_dir).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='audio_separation_',dir=output_dir) as scratch:
        audio=Path(scratch)/'source.wav';out=Path(scratch)/'stems';out.mkdir()
        if on_progress:on_progress(5,'Decoding source audio')
        kit._ffmpeg(['-i',source,'-vn','-ar','44100','-ac','2','-c:a','pcm_f32le',str(audio)])
        if on_progress:on_progress(15,'Separating vocals and instrumental on CPU')
        data=_worker(dict(task='separate',source=str(audio),output_dir=str(out),cache=str(RUNTIME/'audio-models'),
                          manifest=str(manifest),ffmpeg_dir=str(Path(kit.get_ffmpeg_path()).parent)),scratch)
        found={}
        from opencut.utils.media import probe
        for value in data.get('files',[]):
            path=Path(value)
            if not path.is_absolute():path=out/path
            path=path.resolve()
            if not path.is_relative_to(out.resolve()) or not path.is_file():raise RuntimeError('Separator returned an invalid stem path')
            stem=path.stem.lower()
            if stem not in {'vocals','instrumental'} or stem in found:raise RuntimeError('Unexpected or duplicate stem name')
            stem_info=probe(str(path))
            if not stem_info.has_audio or abs(stem_info.duration-info.duration)>.12:raise RuntimeError('Separated audio duration mismatch')
            # Decode every output before publishing either stem.
            kit._ffmpeg(['-i',str(path),'-vn','-f','null','-'])
            found[stem]=path
        if set(found)!={'vocals','instrumental'}:raise RuntimeError('Both separated stems must be present')
        if _digest(source)!=digest:raise ValueError('Source changed during separation')
        folder=Path(kit.artifact(output_dir,'separated_audio','stems'));folder.mkdir()
        rows=[]
        try:
            for stem,path in sorted(found.items()):
                if stems!='both' and stem!=stems:continue
                target=folder/(stem+'.wav');shutil.copyfile(path,target)
                rows.append(dict(stem=stem,output_path=str(target),duration=info.duration,sha256=_digest(target)))
        except Exception:
            shutil.rmtree(folder);raise
    if on_progress:on_progress(100,'Separated audio ready for listening and review')
    return dict(engine='Audio Separator',engine_version=data['engine_version'],model=MODEL,device='cpu',
                stems=rows,output_paths=[r['output_path'] for r in rows],source_sha256=digest,
                requires_review=True,original_unchanged=True,
                warning='Musical vocal/instrumental model; spoken dialogue and background effects may leak between stems.')
