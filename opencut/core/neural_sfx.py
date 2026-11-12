"""Optional, explicitly licensed local text-to-SFX. Never substitutes DSP."""
from array import array
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave

from opencut.core import editing_toolkit as kit
from opencut.core.workflow_review import digest
from opencut.core.neural_voice import _check_cancelled, _ffmpeg

ROOT=Path(__file__).resolve().parents[2]
ASSETS=ROOT/'.premiere-runtime/stable-audio-3-small-sfx'
RUNNER=ROOT/'third_party/stable_audio_3/scripts/sa3_tflite.py'
MANIFEST=ROOT/'third_party/neural-sfx-assets.json'
_LOCK=threading.BoundedSemaphore(1)
_INSTALL_LOCK=threading.Lock()
INSTALLER=ROOT/'scripts/Install-Neural-SFX.ps1'


def _worker_memory(pid):
    """Include the real interpreter behind Windows venv's launcher process."""
    import psutil
    parent=psutil.Process(pid)
    total=0
    for child in [parent,*parent.children(recursive=True)]:
        try:
            memory=child.memory_info()
            total+=getattr(memory,'private',memory.rss)
        except psutil.NoSuchProcess:pass
    return total


def _stop_worker(process):
    import psutil
    try:children=psutil.Process(process.pid).children(recursive=True)
    except psutil.NoSuchProcess:children=[]
    for child in reversed(children):
        try:child.kill()
        except psutil.NoSuchProcess:pass
    if process.poll() is None:process.kill()
    process.wait(timeout=10)
    psutil.wait_procs(children,timeout=10)


def status(verify=True):
    runtime=RUNNER.is_file() and all(
        importlib.machinery.PathFinder.find_spec(name, [str(ASSETS/'deps')]) is not None
        or importlib.util.find_spec(name) is not None
        for name in ('numpy','ai_edge_litert','sentencepiece')
    )
    receipt=ASSETS/'installation.json'
    acknowledged=False;permission_reported=False
    if receipt.is_file():
        try:
            declaration=json.loads(receipt.read_text(encoding='utf-8-sig'))
            acknowledged=declaration.get('commercial_registration_self_confirmed') is True
            permission_reported=declaration.get('rights_holder_permission_user_reported') is True
        except (ValueError,OSError):pass
    manifest=json.loads(MANIFEST.read_text(encoding='utf-8'))
    missing=[]
    for row in manifest['files']:
        path=ASSETS/row['file']
        if not path.is_file() or path.stat().st_size!=row['size'] or (verify and digest(path)!=row['sha256']):missing.append(row['file'])
    authorized=acknowledged or permission_reported
    return dict(installed=runtime and authorized and not missing,verified=verify and runtime and authorized and not missing,runtime_available=runtime,missing=missing,
                download_bytes=sum(row['size'] for row in manifest['files'] if row['file'] in missing),
                setup_available=RUNNER.is_file() and INSTALLER.is_file() and shutil.which('powershell.exe') is not None,
                license_registration_self_confirmed=acknowledged,model=manifest['repo'],revision=manifest['revision'],
                rights_holder_permission_user_reported=permission_reported,
                powered_by='Powered by Stability AI',license=manifest['license'],
                reason_ar='يلزم تجهيز الأوزان وتأكيد التسجيل المطلوب أو الإفادة بإذن صاحب الحقوق قبل التشغيل.' if not authorized or missing else ('يلزم تثبيت محرك LiteRT وملحقاته.' if not runtime else ''))


def install(declaration, on_progress):
    from opencut.core.neural_voice import _run

    if not _INSTALL_LOCK.acquire(blocking=False):
        raise RuntimeError('تنزيل Small-SFX قيد التنفيذ بالفعل.')
    try:
        current=status()
        if current['installed']:
            return current
        if not current['setup_available']:
            raise RuntimeError('التثبيت من اللوحة يتطلب مشغّل Small-SFX وWindows PowerShell.')
        if current['license_registration_self_confirmed'] or declaration == 'registered':
            flag='-CommercialRegistrationConfirmed'
        elif current['rights_holder_permission_user_reported'] or declaration == 'permission':
            flag='-RightsHolderPermissionReported'
        else:
            raise ValueError('أكّد التسجيل أو الإذن قبل تنزيل Small-SFX.')

        on_progress(5,'جارٍ تنزيل ملفات Small-SFX وتجهيز محرك التشغيل…')
        try:
            _run(['powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass',
                  '-File',str(INSTALLER),flag,'-Python',sys.executable],timeout=3600)
        except RuntimeError as error:
            _check_cancelled()
            raise RuntimeError('تعذّر تجهيز Small-SFX. '+str(error).split(': ',1)[-1]) from error
        current=status()
        if not current['installed']:
            raise RuntimeError(current['reason_ar'])
        on_progress(100,'Small-SFX جاهز للتوليد المحلي.')
        return current
    finally:
        _INSTALL_LOCK.release()


def _stage(stage,request,scratch,on_progress=None):
    import psutil
    from opencut.jobs import get_current_job_id,_register_job_process,_unregister_job_process
    _check_cancelled();job=get_current_job_id()
    command=[sys.executable,'-u',str(RUNNER),'--dit','sm-sfx','--decoder','same-s',
             '--precision','w8a8','--threads','8','--prompt='+request['prompt'],
             '--seconds',str(request['duration']),'--seed',str(request['seed']),
             '--out',str(scratch/'generated.wav')]
    log_path=scratch/(stage+'.log')
    env={**os.environ,'PYTHONUTF8':'1','HF_HUB_OFFLINE':'1','OPENCUT_SFX_ASSETS':str(ASSETS),
         'PYTHONPATH':os.pathsep.join(filter(None,(str(ASSETS/'deps'),os.environ.get('PYTHONPATH'))))}
    peak=0;began=time.monotonic();last_progress=5
    with log_path.open('wb') as log:
        process=subprocess.Popen(command,cwd=ASSETS,stdout=log,stderr=log,env=env,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if job:_register_job_process(job,process)
        try:
            while process.poll() is None:
                _check_cancelled()
                if time.monotonic()-began>300:raise RuntimeError('Neural sound stage timed out; no result published')
                try:
                    used=_worker_memory(process.pid);peak=max(peak,used)
                    if used>4*1024**3:raise RuntimeError('Small-SFX exceeded its 4 GiB memory limit')
                except psutil.NoSuchProcess:pass
                if on_progress:
                    log_text=log_path.read_text(encoding='utf-8',errors='replace')
                    steps=log_text.count('sampling step ')
                    progress=80 if '[3/3] Decoder' in log_text else (25+steps*6 if '[2/3] DiT' in log_text else 5)
                    if progress!=last_progress:
                        on_progress(progress,'توليد المؤثر محليًا عبر Small-SFX')
                        last_progress=progress
                try:process.wait(timeout=.2)
                except subprocess.TimeoutExpired:pass
            _check_cancelled()
            if process.returncode:
                detail=(scratch/(stage+'.log')).read_text(encoding='utf-8',errors='replace')[-1800:]
                raise RuntimeError('Neural sound '+stage+' failed: '+detail)
        finally:
            if process.poll() is None:_stop_worker(process)
            if job:_unregister_job_process(job)
    return dict(stage=stage,seconds=round(time.monotonic()-began,3),sampled_peak_private_mib=round(peak/2**20,2))


def generate(prompt,output_dir,duration=2,seed=42,on_progress=None,*,gain_db=-9):
    if not isinstance(prompt,str) or not 3<=len(prompt.strip())<=500 or any(ord(c)<32 and c not in '\n\t' for c in prompt):
        raise ValueError('Describe the sound in 3–500 characters')
    if isinstance(duration,bool):raise ValueError('Sound duration must be numeric')
    duration=kit.number(duration,.5,10,'sound duration')
    if isinstance(gain_db,bool):raise ValueError('Sound gain must be numeric')
    gain_db=kit.number(gain_db,-30,0,'sound gain dB')
    if type(seed) is not int or not 0<=seed<=2**32-1:raise ValueError('Seed must be an unsigned 32-bit integer')
    checked=status()
    if not checked['installed']:raise RuntimeError(checked['reason_ar'] or 'Install the optional Small-SFX runtime first')
    if not _LOCK.acquire(blocking=False):raise RuntimeError('Another local neural sound is running; wait for it to finish')
    try:
        output_dir=Path(output_dir).resolve()
        output_dir.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='neural_sfx_',dir=output_dir) as temporary:
            scratch=Path(temporary);request=dict(prompt=prompt.strip(),duration=duration,seed=seed,gain_db=gain_db)
            if on_progress:on_progress(5,'فهم وصف المؤثر محليًا')
            stages=[_stage('generation',request,scratch,on_progress)]
            generated=scratch/'generated.wav'
            with wave.open(str(generated),'rb') as handle:
                frames=handle.getnframes()
                if (frames!=round(duration*44100) or handle.getnchannels()!=2
                        or handle.getframerate()!=44100 or handle.getsampwidth()!=2):
                    raise RuntimeError('Generated sound format or duration changed')
                samples=array('h')
                samples.frombytes(handle.readframes(frames))
            if sys.byteorder!='little':samples.byteswap()
            peak=max(map(abs,samples),default=0)/32768
            if peak==0:raise RuntimeError('Small-SFX returned silence')
            gain=min(1.,.95/peak)*10**(gain_db/20)
            adjusted=scratch/'adjusted.wav'
            # Keep sharp attacks while tapering the boundary to avoid clicks.
            filters=f'volume={gain},afade=t=in:d=0.002,afade=t=out:st={frames/44100-.01}:d=0.01'
            _ffmpeg(['-v','error','-xerror','-i',str(generated),'-af',filters,
                     '-c:a','pcm_s16le',str(adjusted)])
            result=dict(frames=frames,sample_rate=44100,channels=2,raw_peak=peak,gain=gain)
            _check_cancelled()
            output=Path(kit.artifact(output_dir,'neural_sound','wav'));metadata=output.with_suffix('.json')
            provenance=dict(engine='Stable Audio 3 Small-SFX / LiteRT CPU',model=checked['model'],revision=checked['revision'],
                prompt=prompt.strip(),duration=round(duration*44100)/44100,seed=seed,gain_db=gain_db,stages=stages,
                powered_by='Powered by Stability AI',license=checked['license'],neural_generation=True,
                local_processing=True,api_used=False,torch_used=False,decode_ok=True,requires_review=True,
                output_path=str(output),metadata_path=str(metadata),audio=result,
                warning='توليد عصبي محلي؛ الوصف الإنجليزي القصير أوضح للنموذج. الجودة والالتزام بالوصف يحتاجان استماعًا. ليس تعليقًا صوتيًا أو تقليدًا مضمونًا لصوت معين.')
            shutil.copyfile(adjusted,output)
            try:metadata.write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8')
            except Exception:output.unlink(missing_ok=True);raise
        if on_progress:on_progress(100,'المؤثر جاهز للاستماع — Powered by Stability AI')
        return provenance
    finally:_LOCK.release()
