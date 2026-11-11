"""Optional offline Small Q5 backend; explicit selection, no cloud fallback."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time

from opencut.core import editing_toolkit as kit
from opencut.core.neural_voice import _check_cancelled, _ffmpeg
from opencut.core.workflow_review import digest
from opencut.security import validate_filepath

MODEL_SHA = 'ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb'
MODEL_BYTES = 190085487
_busy = threading.BoundedSemaphore(1)


def assets():
    folder = Path(os.environ.get('OPENCUT_WHISPER_CPP_DIR', Path(__file__).resolve().parents[3] / 'whisper-cpp-small-q5')).resolve()
    return folder, folder / 'runtime/Release/whisper-cli.exe', folder / 'ggml-small-q5_1.bin'


def status():
    folder, executable, model = assets()
    return dict(available=executable.is_file() and model.is_file() and model.stat().st_size == MODEL_BYTES,
        engine='whisper.cpp', model='small-q5_1', model_bytes=MODEL_BYTES,
        offline=True, folder=str(folder), experimental=True,
        warning='توقيت الكلمات تقدير من المحرك ويحتاج مراجعة؛ الحجم الصغير لا يضمن دقة اللهجات.')


def parse(raw, duration):
    if not isinstance(raw, dict) or not isinstance(raw.get('transcription'), list):
        raise ValueError('Invalid whisper.cpp response')
    rows = raw['transcription']
    if len(rows) > 50000:
        raise ValueError('Too many transcription rows')
    words = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('text'), str):
            raise ValueError('Invalid local transcript text')
        text = row['text'].strip()
        if not text:
            continue  # Native empty timestamp/control-token row.
        if len(text.split()) != 1 or '\ufffd' in text or len(text) > 300:
            raise ValueError('Backend did not return complete word-sized text; no invented timing substituted')
        offsets = row.get('offsets', {})
        timing_method = 'native_word_row'
        tokens = row.get('tokens')
        if tokens is not None:
            if not isinstance(tokens, list) or any(not isinstance(t, dict) or not isinstance(t.get('text'), str) for t in tokens):
                raise ValueError('Invalid local timestamp tokens')
            lexical = [t for t in tokens if not (t['text'].startswith('[_') and t['text'].endswith(']'))]
            if ''.join(t['text'] for t in lexical).strip() != text or not lexical:
                raise ValueError('Local word tokens do not cover the text')
            # The word-sized row can include an end-of-segment control token
            # extending into Whisper's padding. Use lexical token spans only.
            starts=[];ends=[]
            for token in lexical:
                bounds=token.get('offsets',{})
                if any(isinstance(bounds.get(k),bool) for k in ['from','to']):
                    raise ValueError('Invalid lexical timestamp')
                a=kit.number(bounds.get('from'),0,duration*1000+50,'token start')
                b=kit.number(bounds.get('to'),0,duration*1000+50,'token end')
                if b<a or (ends and a<ends[-1]):
                    raise ValueError('Invalid lexical timestamp order')
                starts.append(a);ends.append(b)
            if ends[-1] > starts[0]:
                offsets={'from':starts[0],'to':ends[-1]}
                timing_method='lexical_token_span'
            else:
                # Some single-token words have a point token estimate while
                # their native word row has a nonzero interval. Keep that
                # backend-provided interval, visibly flagged for review; never
                # extrapolate from neighboring words or text length.
                timing_method='native_word_row_point_token_review'
        if any(isinstance(offsets.get(k), bool) for k in ['from', 'to']):
            raise ValueError('Invalid word offsets')
        start = kit.number(offsets.get('from'), 0, duration * 1000 + 50, 'word start') / 1000
        end = kit.number(offsets.get('to'), 0, duration * 1000 + 50, 'word end') / 1000
        end = min(end, duration)
        if end <= start or (words and start < words[-1]['end']):
            raise ValueError('Invalid local word timing; review/alignment required')
        words.append(dict(text=text, start=start, end=end, timing_method=timing_method,
                          human_review_required=True))
    return dict(text=' '.join(w['text'] for w in words), words=words,
        segments=[dict(w, words=[dict(w)]) for w in words])


def _run(command, cwd, timeout):
    from opencut.jobs import get_current_job_id, _register_job_process, _unregister_job_process
    job = get_current_job_id()
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, cwd=cwd, stdout=log, stderr=log,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if job:
            _register_job_process(job, process)
        began = time.monotonic()
        try:
            while process.poll() is None:
                _check_cancelled()
                if time.monotonic() - began > timeout:
                    raise TimeoutError('Local lightweight transcription timed out')
                try:
                    process.wait(timeout=.2)
                except subprocess.TimeoutExpired:
                    pass
            _check_cancelled()
            if process.returncode:
                raise RuntimeError('whisper.cpp failed; no alternate engine was substituted')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            if job:
                _unregister_job_process(job)


def transcribe(filepath, output_dir, language='ar', hotwords=''):
    from opencut.utils.media import probe
    if language not in {'ar', 'en', 'auto'}:
        raise ValueError('Light backend currently supports ar, en or auto')
    if hotwords:
        raise ValueError('Terminology hints are not supported by this lightweight mode yet; clear the field')
    source = validate_filepath(filepath)
    info = probe(source)
    if not info.has_audio or not .1 <= info.duration <= 1800:
        raise ValueError('Select a clip with audio, up to 30 minutes')
    folder, executable, model = assets()
    if not status()['available']:
        raise RuntimeError('Install optional Small Q5 assets using scripts/fetch_whisper_cpp_small.py')
    if digest(model) != MODEL_SHA:
        raise RuntimeError('Small Q5 model checksum mismatch')
    if not _busy.acquire(blocking=False):
        raise RuntimeError('Another lightweight local transcription is running')
    began = time.monotonic()
    try:
        output = Path(output_dir).resolve()
        output.mkdir(parents=True, exist_ok=True)
        original = digest(source)
        # ASCII relative file names also work on Windows with Arabic user paths.
        with tempfile.TemporaryDirectory(prefix='trial_', dir=folder) as temp:
            work = Path(temp)
            _ffmpeg(['-v', 'error', '-i', source, '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(work/'input.wav')])
            _run([str(executable), '-m', '../ggml-small-q5_1.bin', '-f', 'input.wav', '-l', language,
                '-ng', '-t', '4', '-ojf', '-of', 'result', '-ml', '1', '-sow'], work,
                min(7200, max(240, info.duration*30)))
            raw_file = work / 'result.json'
            if not raw_file.is_file() or raw_file.stat().st_size > 20_000_000:
                raise RuntimeError('Invalid local transcript output')
            raw = json.loads(raw_file.read_text(encoding='utf-8'))
            result = parse(raw, info.duration)
            if digest(source) != original:
                raise RuntimeError('Source changed during transcription')
            result.update(engine='whisper.cpp', model='small-q5_1', model_sha256=MODEL_SHA,
                language=raw.get('result', {}).get('language', language), duration=info.duration, cloud_used=False, neural_transcription=True,
                human_review_required=True, timestamp_source='whisper.cpp lexical spans or flagged native word rows; estimated, unaligned',
                point_token_review_words=sum(w['timing_method']=='native_word_row_point_token_review' for w in result['words']),
                source_sha256=original, seconds=round(time.monotonic()-began,3),
                warning='تفريغ محلي مضغوط تجريبي؛ راجع الكلمات وتوقيتها قبل القص. لا يتطلب مفتاح API.')
            staged=work/'publish';staged.mkdir()
            (staged/'transcript.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            if result['words']:
                srt=kit.write_word_captions(result['words'],str(work))
                (staged/'captions.srt').write_bytes(Path(srt['output_path']).read_bytes())
            _check_cancelled()
            # Publish together, without cross-volume directory rename assumptions.
            with tempfile.TemporaryDirectory(prefix='light_publish_',dir=output) as publishing:
                import shutil
                target=Path(publishing)/'result';shutil.copytree(staged,target)
                final=Path(kit.artifact(output,'light_transcript','work'));target.rename(final)
            return dict(result,output_path=str(final/'transcript.json'),srt_path=str(final/'captions.srt') if result['words'] else None)
    finally:
        _busy.release()
