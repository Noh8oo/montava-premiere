"""Verified speech cleanup: exact sample count, cancellation and listening review."""
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import wave

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath

VERSION = '0.5.6'
SHA256 = '75e11fa16445f560cb6b021521ddb89e89270d13b83089705d98776f58fd7915'
URL = 'https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/deep-filter-0.5.6-x86_64-pc-windows-msvc.exe'
RATE = 48000


def _digest(path):
    with open(path, 'rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def binary_status():
    path = Path(__file__).resolve().parents[2] / '.premiere-runtime/deepfilter/deep-filter-0.5.6.exe'
    if not path.is_file():
        return dict(installed=False, verified=False, version=VERSION, reason='Run scripts/Install-DeepFilter.ps1 first')
    verified = _digest(path) == SHA256
    return dict(installed=True, verified=verified, path=str(path), version=VERSION,
                reason='' if verified else 'DeepFilter executable does not match the reviewed download')


def _check_cancelled():
    from opencut.jobs import get_current_job_id, _is_cancelled
    job = get_current_job_id()
    if job and _is_cancelled(job):
        raise RuntimeError('Voice enhancement cancelled; no result published')


def _run(command, timeout=600):
    """File-backed logs prevent pipe deadlock; all children obey job cancellation."""
    from opencut.jobs import get_current_job_id, _register_job_process, _unregister_job_process
    _check_cancelled()
    job = get_current_job_id()
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, stdout=log, stderr=log,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if job:
            _register_job_process(job, process)
        began = time.monotonic()
        try:
            while process.poll() is None:
                _check_cancelled()
                if time.monotonic() - began > timeout:
                    raise RuntimeError('Voice enhancement stage timed out; no result published')
                try:
                    process.wait(timeout=.2)
                except subprocess.TimeoutExpired:
                    pass
            _check_cancelled()
            log.seek(0, 2)
            size = log.tell()
            log.seek(max(0, size - 12000))
            detail = log.read().decode('utf-8', errors='replace')
            if process.returncode:
                raise RuntimeError('Voice enhancement failed: ' + detail[-1800:])
            return detail
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            if job:
                _unregister_job_process(job)


def _ffmpeg(args):
    return _run([kit.get_ffmpeg_path(), '-hide_banner', '-nostdin', '-y', *args])


def _frames(path):
    with wave.open(str(path), 'rb') as handle:
        if handle.getframerate() != RATE or handle.getnchannels() != 1 or handle.getsampwidth() != 2:
            raise RuntimeError('Expected mono 48 kHz PCM16 review audio')
        return handle.getnframes()


def _measure(path, target=None):
    target = target or dict(i=-16, tp=-1, lra=11)
    detail = _ffmpeg(['-i', str(path), '-vn', '-af',
                     f"loudnorm=I={target['i']}:TP={target['tp']}:LRA={target['lra']}:print_format=json",
                     '-f', 'null', '-'])
    try:
        raw = json.loads(detail[detail.rfind('{'):detail.rfind('}') + 1])
        values = {key: float(raw[key]) for key in ['input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset']}
    except (ValueError, KeyError, TypeError):
        raise RuntimeError('Audio loudness measurement failed') from None
    # JSON null represents silence rather than non-standard Infinity.
    return {key: value if math.isfinite(value) else None for key, value in values.items()}


def _normalize(source, output, frames, target):
    measured = _measure(source, target)
    if any(value is None for value in measured.values()):
        af = 'anull'
    else:
        af = (f"loudnorm=I={target['i']}:TP={target['tp']}:LRA={target['lra']}:"
              f"measured_I={measured['input_i']}:measured_TP={measured['input_tp']}:"
              f"measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}:"
              f"offset={measured['target_offset']}:linear=true")
    _ffmpeg(['-i', str(source), '-vn', '-af',
             af + f',aresample={RATE},apad,atrim=end_sample={frames},asetpts=PTS-STARTPTS',
             '-ac', '1', '-ar', str(RATE), '-c:a', 'pcm_s16le', str(output)])
    if _frames(output) != frames:
        raise RuntimeError('Normalized audio length changed; no result published')


def _comparison(source, enhanced, folder, start, count):
    offset = round(start * RATE)
    if offset >= count:
        raise ValueError('Comparison start must be inside the decoded audio')
    frames = min(5 * RATE, count - offset)
    paths, levels = {}, {}
    target = dict(i=-16, tp=-1, lra=11)
    for name, path in [('before', source), ('after', enhanced)]:
        segment = folder / (name + '-segment.wav')
        preview = folder / (name + '-review.wav')
        _ffmpeg(['-i', str(path), '-af', f'atrim=start_sample={offset}:end_sample={offset + frames},asetpts=PTS-STARTPTS',
                 '-c:a', 'pcm_s16le', str(segment)])
        _normalize(segment, preview, frames, target)
        segment.unlink()
        paths[name] = str(preview)
        levels[name] = _measure(preview)['input_i']
    matched = (all(value is not None and abs(value + 16) <= .5 for value in levels.values())
               and abs(levels['before'] - levels['after']) <= .5)
    return dict(paths=paths, start_seconds=offset / RATE, duration_seconds=frames / RATE,
                target_lufs=-16, measured_lufs=levels, loudness_matched=matched,
                note_ar='معاينتان عند هدف −16 LUFS؛ المستويات المقاسة معروضة. قد يتعذر تحقيق الهدف للصمت أو المقطع القصير جدًا.')


def enhance_voice(filepath, output_dir, platform='youtube', attenuation_db=60,
                  mix_percent=100, preview_start=0, on_progress=None):
    from opencut.utils.media import probe
    from opencut.core.loudness_standards import get_loudness_presets, get_loudness_preset
    if platform not in {p['name'] for p in get_loudness_presets()}:
        raise ValueError('Unknown loudness platform')
    if any(isinstance(v, bool) for v in [attenuation_db, mix_percent, preview_start]):
        raise ValueError('Voice controls must be numeric')
    attenuation = kit.number(attenuation_db, 0, 100, 'attenuation limit')
    mix = kit.number(mix_percent, 1, 100, 'cleanup mix percentage') / 100
    start = kit.number(preview_start, 0, 1800, 'comparison start')
    source = validate_filepath(filepath)
    info = probe(source)
    if not info.has_audio:
        raise ValueError('Neural voice enhancement requires audio')
    kit.number(info.duration, .1, 1800, 'voice duration seconds')
    if start >= info.duration:
        raise ValueError('Comparison start must be inside the audio')
    status = binary_status()
    if not status['verified']:
        raise RuntimeError(status['reason'])
    digest = _digest(source)
    began = time.monotonic()
    directory = Path(kit.artifact(output_dir, 'neural_voice', 'work')).resolve()
    directory.mkdir()
    def progress(value, message):
        _check_cancelled()
        if on_progress:
            on_progress(value, message)
    try:
        progress(5, 'فك الصوت محليًا مع حفظ عدد العينات')
        extracted = directory / 'input.wav'
        decode_args = ['-i', source, '-vn']
        if info.has_real_video:
            # Keep an audio stream's offset relative to the video's beginning.
            # WAV has no timestamps, so represent a positive offset as silence.
            decode_args += ['-af', f'aresample={RATE}:async=1:first_pts=0']
        _ffmpeg([*decode_args, '-ac', '1', '-ar', str(RATE), '-c:a', 'pcm_s16le', str(extracted)])
        count = _frames(extracted)
        if count < RATE // 10 or count > 1800 * RATE:
            raise ValueError('Use decoded audio between 0.1 seconds and 30 minutes')
        if start * RATE >= count:
            raise ValueError('Comparison start must be inside the decoded audio')
        padded = directory / 'padded.wav'
        # -D compensates native delay but drops the last 30 ms. Supply trailing
        # context, then trim by decoded sample count, not container duration.
        _ffmpeg(['-i', str(extracted), '-af', 'apad=pad_dur=0.1', '-c:a', 'pcm_s16le', str(padded)])
        native_out = directory / 'model-output'
        native_out.mkdir()
        progress(20, 'تنظيف الكلام عبر DeepFilterNet على CPU')
        _run([status['path'], '-D', '-a', str(attenuation), '-o', str(native_out), str(padded)],
             timeout=max(120, min(3600, int(count / RATE * 10))))
        outputs = list(native_out.glob('*.wav'))
        if len(outputs) != 1 or _frames(outputs[0]) < count:
            raise RuntimeError('Neural engine returned incomplete audio; no result published')
        enhanced = directory / 'enhanced.wav'
        _ffmpeg(['-i', str(outputs[0]), '-af', f'atrim=end_sample={count},asetpts=PTS-STARTPTS',
                 '-c:a', 'pcm_s16le', str(enhanced)])
        mixed = directory / 'mixed.wav'
        _ffmpeg(['-i', str(extracted), '-i', str(enhanced), '-filter_complex',
                 f'[0:a][1:a]amix=inputs=2:weights={1 - mix} {mix}:normalize=0:duration=shortest',
                 '-c:a', 'pcm_s16le', str(mixed)])
        if _frames(enhanced) != count or _frames(mixed) != count:
            raise RuntimeError('Enhanced audio length changed; no result published')
        progress(65, 'ضبط مستوى المنصة وتجهيز مقارنة الاستماع')
        normalized = directory / 'normalized.wav'
        _normalize(mixed, normalized, count, get_loudness_preset(platform))
        comparison = _comparison(extracted, mixed, directory, start, count)
        before, after = _measure(extracted), _measure(normalized)
        output = str(normalized)
        if info.has_real_video:
            output = str(directory / 'enhanced-video.mp4')
            # Keep the full video even when its audio stream ends earlier.
            _ffmpeg(['-i', source, '-i', str(normalized), '-map', '0:v:0', '-map', '1:a:0',
                     '-c:v', 'copy', '-c:a', 'aac', '-aac_coder', 'fast', output])
            final = probe(output)
            if not final.has_audio or not final.has_real_video or abs(final.duration - info.duration) > .12:
                raise RuntimeError('Enhanced video duration changed; no result published')
        progress(90, 'فحص فك النتيجة كاملة وحفظ الأصل')
        _ffmpeg(['-v', 'error', '-xerror', '-i', output, '-f', 'null', '-'])
        if _digest(source) != digest:
            raise ValueError('Source changed during enhancement; no result published')
        # Keep the reviewed results, not the larger temporary input/context copies.
        for temporary in [extracted, padded, mixed]:
            temporary.unlink()
        shutil.rmtree(native_out)
        progress(100, 'الصوت جاهز للمقارنة والاستيراد')
        def summary(values):
            return dict(integrated_lufs=values['input_i'], true_peak_db=values['input_tp'], loudness_range=values['input_lra'])
        return dict(output_path=output, original_path=source, model_output=str(enhanced),
                    before=summary(before), after=summary(after), comparison=comparison,
                    engine='DeepFilterNet native CPU', neural_processing=True, version=VERSION,
                    delay_compensated=True, attenuation_db=attenuation, mix_percent=mix * 100,
                    channels_out=1, sample_rate=RATE, audio_samples=count, audio_duration=count / RATE,
                    sample_count_preserved=True, source_sha256=digest, original_unchanged=True,
                    decode_ok=True, processing_seconds=round(time.monotonic() - began, 3), requires_host_review=True,
                    warning='تنظيف ضجيج الكلام بناتج أحادي القناة. استمع قبل الاعتماد؛ إصلاح الصدى وجودة الاستوديو غير مضمونين.')
    except Exception:
        shutil.rmtree(directory)
        raise
