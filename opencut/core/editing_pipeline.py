"""Bounded multi-step edits with one source, shared timing and a final receipt.

The plan is data, never a list of arbitrary HTTP calls or FFmpeg expressions.
Media engines remain OpenCut's. Only the completed result is offered to a host.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import uuid

from opencut.core import editing_toolkit as kit


ALIASES = {
    '/silence': 'silence', '/audio/denoise': 'denoise',
    '/audio/normalize': 'normalize', '/editing/voice': 'voice',
    '/editing/grade': 'grade', '/editing/motion': 'motion',
    '/video/reframe': 'reframe', '/editing/reel': 'reel',
    '/captions': 'captions', '/editing/word-captions': 'captions',
    '/editing/speech-zoom': 'speech_zoom', '/transcript': 'transcribe',
    '/editing/assembly': 'assembly', '/editing/planned-sfx': 'planned_sfx',
    '/editing/planned-scenes': 'planned_scenes',
}
FIELDS = {
    'silence': {'threshold', 'min_duration', 'padding_before', 'padding_after', 'method', 'audio_fade_ms'},
    'denoise': {'method', 'strength'}, 'normalize': {'preset', 'target_lufs'},
    'voice': {'platform'}, 'grade': {'mood'}, 'motion': {'preset', 'strength', 'curve'},
    'reframe': {'width', 'height', 'mode'}, 'reel': {'start', 'end', 'width', 'audio_fade_ms'},
    'captions': {'max_words', 'max_duration', 'language', 'model', 'format', 'render_video'},
    'speech_zoom': {'mode', 'amount'}, 'transcribe': {'language', 'model'},
    'assembly': {'ranges', 'audio_fade_ms'}, 'planned_sfx': {'events'},
    'planned_scenes': {'events'},
}


class PipelineCancelled(RuntimeError):
    pass


def _choice(value, choices, name):
    if value not in choices:
        raise ValueError(f'{name} must be one of: {", ".join(choices)}')
    return value


def normalize_plan(steps):
    """Validate the entire allowlisted plan before any media engine is run."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise ValueError('A pipeline needs between one and twelve steps')
    normalized = []
    captions_seen = False
    for index, raw in enumerate(steps):
        if not isinstance(raw, dict) or set(raw) - {'action', 'params', 'type'}:
            raise ValueError('Each step needs an action/type and params')
        action = raw.get('action', raw.get('type'))
        kind = ALIASES.get(action, action) if isinstance(action, str) else None
        if kind not in FIELDS:
            raise ValueError(f'Unsupported pipeline action at step {index + 1}')
        params = raw.get('params', {})
        if not isinstance(params, dict) or set(params) - FIELDS[kind]:
            raise ValueError(f'Unsupported parameters for {kind}; paths belong to the pipeline, not the model')
        p = dict(params)
        if captions_seen:
            raise ValueError('Captions must be the final step; place cuts and effects before captions')
        def num(key, default, lo, hi):
            p[key] = kit.number(p.get(key, default), lo, hi, key)
        if kind in {'silence', 'reel', 'assembly'}: num('audio_fade_ms', 5, 0, 50)
        if kind=='assembly':
            ranges=p.get('ranges')
            if not isinstance(ranges,list) or not 1<=len(ranges)<=200: raise ValueError('Assembly needs 1–200 reviewed ranges')
            cleaned=[]
            for row in ranges:
                if not isinstance(row,(list,tuple)) or len(row)!=2: raise ValueError('Invalid assembly range')
                start,end=[kit.number(v,0,86400,'assembly time') for v in row]
                if end<=start: raise ValueError('Assembly range is empty or reversed')
                if any(start<b and end>a for a,b in cleaned): raise ValueError('Assembly ranges must not overlap')
                cleaned.append([start,end])
            p['ranges']=cleaned
        elif kind=='planned_sfx':
            from opencut.core.semantic_exports import validate_events
            p['events']=validate_events(p.get('events'))
        elif kind=='planned_scenes':
            from opencut.core.semantic_exports import validate_scenes
            p['events']=validate_scenes(p.get('events'))
        elif kind == 'silence':
            _choice(p.get('method', 'energy'), ['energy'], 'silence method')
            p['method'] = 'energy'
            for key, default, lo, hi in [('threshold', -35, -60, 0), ('min_duration', .5, .05, 30),
                                         ('padding_before', .08, 0, 2), ('padding_after', .08, 0, 2)]:
                num(key, default, lo, hi)
        elif kind == 'denoise':
            p['method'] = _choice(p.get('method', 'afftdn'), ['afftdn', 'highpass', 'gate'], 'denoise method')
            num('strength', .45, 0, 1)
        elif kind in {'voice', 'normalize'}:
            from opencut.core.loudness_standards import get_loudness_presets
            key = 'platform' if kind == 'voice' else 'preset'
            p[key] = p.get(key, 'youtube')
            _choice(p[key], [item['name'] for item in get_loudness_presets()], 'loudness preset')
            if 'target_lufs' in p: num('target_lufs', -14, -40, -5)
        elif kind == 'grade':
            from opencut.core.auto_color import list_mood_presets
            p['mood'] = _choice(p.get('mood', 'teal orange'), list_mood_presets(), 'colour look')
        elif kind == 'motion':
            p.setdefault('preset', 'push_in'); p.setdefault('strength', 'medium')
            kit.motion_keyframes(p['preset'], 1, p['strength'], p.get('curve'))
        elif kind in {'reframe', 'reel'}:
            num('width', 1080, 180, 2160)
            if not p['width'].is_integer() or int(p['width']) % 2:
                raise ValueError('Width must be an even integer')
            p['width'] = int(p['width'])
            if kind == 'reframe':
                num('height', 1920, 180, 3840)
                if not p['height'].is_integer() or int(p['height']) % 2:
                    raise ValueError('Height must be an even integer')
                p['height'] = int(p['height'])
                p['mode'] = _choice(p.get('mode', 'crop'), ['crop', 'pad'], 'reframe mode')
            else:
                num('start', 0, 0, 86400); num('end', 0, 0, 86400)
                if p['end'] - p['start'] < .2: raise ValueError('Choose a positive reel range')
        elif kind in {'captions', 'transcribe'}:
            p['model'] = _choice(p.get('model', 'tiny'), ['tiny', 'base', 'small'], 'local ASR model')
            language = p.get('language', 'ar')
            if not isinstance(language, str) or len(language) > 8 or not language.replace('-', '').isalpha():
                raise ValueError('Use an ASR language code such as ar or en')
            p['language'] = language
            if kind == 'captions':
                num('max_words', 3, 1, 10); num('max_duration', 2.5, .2, 10)
                if not p['max_words'].is_integer(): raise ValueError('Caption word count must be an integer')
                p['max_words'] = int(p['max_words'])
                if p.get('render_video', True) is not True:
                    raise ValueError('The pipeline captions step renders captions; use the standalone tool for SRT only')
                if p.get('format', 'srt') not in {'srt', 'json'}: raise ValueError('Unsupported caption format')
                captions_seen = True
        elif kind == 'speech_zoom':
            p['mode'] = _choice(p.get('mode', 'smooth'), ['smooth', 'cut'], 'zoom mode')
            num('amount', 1.12, 1.01, 1.5)
        normalized.append(dict(type=kind, params=p))
    return normalized


def protect_ranges(ranges, words, duration, fps):
    """Frame-aligned kept ranges, extended to retain overlapping whole words."""
    kept = []
    for start, end in ranges:
        start = kit.number(start, 0, duration, 'range start')
        end = kit.number(end, 0, duration, 'range end')
        if end <= start: raise ValueError('Empty or reversed keep range')
        # Frame alignment may touch a neighbouring word. Repeat until neither
        # quantization nor whole-word protection can introduce another fragment.
        previous = None
        while previous != (start, end):
            previous = (start, end)
            start = max(0, math.floor(start * fps + 1e-6) / fps)
            end = min(round(duration * fps) / fps, math.ceil(end * fps - 1e-6) / fps)
            for word in words:
                if word['end'] > start and word['start'] < end:
                    start = min(start, word['start']); end = max(end, word['end'])
        if end - start >= 1/fps - 1e-6: kept.append([start, end])
    kept.sort()
    merged = []
    for start, end in kept:
        if merged and start <= merged[-1][1] + 1e-6: merged[-1][1] = max(merged[-1][1], end)
        else: merged.append([start, end])
    if not merged: raise ValueError('The edit removes all video')
    if len(merged) > 200: raise ValueError('This pipeline supports at most 200 kept ranges; use the XML cut tool for larger jobs')
    return merged


def remap_words(words, ranges):
    mapped = []; cursor = 0.0
    for start, end in ranges:
        for word in words:
            if word['start'] >= start - 1e-5 and word['end'] <= end + 1e-5:
                mapped.append(dict(text=word['text'], start=round(cursor + word['start'] - start, 6),
                                   end=round(cursor + word['end'] - start, 6)))
        cursor += end - start
    return mapped


def compose_spans(spans, ranges):
    output = []; cursor = 0.0
    for start, end in ranges:
        for span in spans:
            lo = max(start, span['timeline_start']); hi = min(end, span['timeline_end'])
            if hi <= lo + 1e-7: continue
            source = span['source_start'] + lo - span['timeline_start']
            output.append(dict(source_start=source, source_end=source + hi - lo,
                               timeline_start=cursor, timeline_end=cursor + hi - lo))
            cursor += hi - lo
    return output


def render_ranges(filepath, ranges, output_dir, audio_fade_ms=5, ffmpeg_runner=None):
    from opencut.utils.media import probe
    info = probe(filepath)
    if not info.has_real_video: raise ValueError('The editing pipeline requires a video stream')
    output = kit.artifact(output_dir, 'cut', 'mp4')
    fade = kit.number(audio_fade_ms, 0, 50, 'audio fade milliseconds') / 1000
    filters = []; labels = []
    for i, (start, end) in enumerate(ranges):
        filters.append(f'[0:v]trim=start={start:.9f}:end={end:.9f},setpts=PTS-STARTPTS[v{i}]')
        labels.append(f'[v{i}]')
        if info.has_audio:
            chain = f'[0:a]atrim=start={start:.9f}:end={end:.9f},asetpts=PTS-STARTPTS'
            length = end-start
            ramp = min(fade, length/4)
            # Micro-fades touch only joins, keeping every video/word timestamp.
            if ramp and i: chain += f',afade=t=in:st=0:d={ramp:.9f}'
            if ramp and i < len(ranges)-1: chain += f',afade=t=out:st={length-ramp:.9f}:d={ramp:.9f}'
            filters.append(chain + f'[a{i}]')
            labels.append(f'[a{i}]')
    filters.append(''.join(labels) + f'concat=n={len(ranges)}:v=1:a={int(info.has_audio)}[v]' + ('[a]' if info.has_audio else ''))
    graph = Path(kit.artifact(output_dir, 'cut_graph', 'txt'))
    graph.write_text(';'.join(filters), encoding='utf-8')
    # FFmpeg's slash option loads the graph from a file without Windows argv limits.
    command = ['-i', filepath, '-/filter_complex', str(graph), '-map', '[v]']
    if info.has_audio: command += ['-map', '[a]', '-c:a', 'aac']
    command += ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p', output]
    (ffmpeg_runner or kit._ffmpeg)(command)
    return output


def _audio_step(filepath, directory, kind, params):
    from opencut.core.audio_suite import denoise_audio, normalize_loudness
    audio = kit.artifact(directory, kind, 'wav')
    if kind == 'denoise': denoise_audio(filepath, audio, **params)
    else: normalize_loudness(filepath, audio, **params)
    output = kit.artifact(directory, kind, 'mp4')
    kit._ffmpeg(['-i', filepath, '-i', audio, '-map', '0:v', '-map', '1:a',
                 '-c:v', 'copy', '-c:a', 'aac', '-shortest', output])
    return output


def _file_hash(path):
    with open(path, 'rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def _write_state(path, data):
    temporary = path.with_suffix('.partial')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(path)


def _load_resume(path, expected=None):
    from opencut.security import validate_filepath
    path = Path(validate_filepath(path))
    if path.name != 'pipeline-receipt.json' or path.stat().st_size > 2_000_000:
        raise ValueError('Choose a pipeline receipt smaller than 2 MB')
    receipt_id = _file_hash(path)
    if expected is not None and receipt_id != expected:
        raise ValueError('Pipeline receipt changed; review resume again')
    receipt = json.loads(path.read_text(encoding='utf-8'))
    if receipt.get('resume_version') != 1 or receipt.get('status') not in {'failed','cancelled','running'}:
        raise ValueError('This receipt cannot be resumed')
    source = validate_filepath(receipt['source'])
    if _file_hash(source) != receipt['source_sha256']:
        raise ValueError('Original source changed; cannot reuse completed steps')
    plan = normalize_plan(receipt['plan'])
    if not isinstance(receipt['steps'], list) or len(receipt['steps']) > len(plan):
        raise ValueError('Invalid completed pipeline steps')
    folder = path.parent.resolve()
    def inside(value):
        candidate = Path(value).resolve()
        if not candidate.is_relative_to(folder) or not candidate.is_file():
            raise ValueError('Missing or invalid checkpoint artifact')
        return candidate
    state_path = inside(receipt['initial_checkpoint'])
    state_hash = receipt['initial_checkpoint_sha256']
    for index, step in enumerate(receipt['steps']):
        if step['index'] != index + 1 or step['type'] != plan[index]['type']:
            raise ValueError('Completed step does not match the original plan')
        output = Path(source) if Path(step['output']).resolve() == Path(source).resolve() else inside(step['output'])
        if _file_hash(output) != step['output_sha256']:
            raise ValueError('Completed output changed; do not reuse it')
        state_path = inside(step['checkpoint_path'])
        state_hash = step['checkpoint_sha256']
    if state_path.stat().st_size > 20_000_000 or _file_hash(state_path) != state_hash:
        raise ValueError('Pipeline checkpoint changed')
    state = json.loads(state_path.read_text(encoding='utf-8'))
    state['words'] = kit.validate_words(state['words']) if state['words'] else []
    if not isinstance(state['spans'], list) or not state['spans'] or len(state['spans']) > 2000:
        raise ValueError('Invalid source timing map')
    for span in state['spans']:
        if set(span) != {'source_start','source_end','timeline_start','timeline_end'}:
            raise ValueError('Invalid timing map fields')
        for key in span:
            kit.number(span[key], 0, 86400, 'checkpoint time')
        if span['source_end'] <= span['source_start'] or span['timeline_end'] <= span['timeline_start']:
            raise ValueError('Empty checkpoint timing map')
    if type(state.get('captions_applied')) is not bool:
        raise ValueError('Invalid caption checkpoint flag')
    if state.get('srt_path') is not None: inside(state['srt_path'])
    return path, receipt, receipt_id, state


def preview_resume(receipt_path):
    path, receipt, receipt_id, state = _load_resume(receipt_path)
    return dict(receipt_path=str(path), resume_id=receipt_id, source=receipt['source'],
                completed_steps=len(receipt['steps']), total_steps=len(receipt['plan']),
                remaining=[s['type'] for s in receipt['plan'][len(receipt['steps']):]],
                status=receipt['status'], requires_review=True, original_unchanged=True)


def execute_pipeline(filepath, steps, output_dir, *, words=None, on_progress=None, cancelled=None,
                     resume_path=None, resume_id=None):
    """Execute one reviewed plan; exceptions/cancellation never publish final XML."""
    from opencut.core.silence import TimeSegment, detect_speech
    from opencut.utils.config import SilenceConfig, CaptionConfig
    from opencut.utils.media import probe
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.auto_color import auto_grade
    plan = normalize_plan(steps)
    info = probe(filepath)
    if not info.has_real_video or info.duration <= 0: raise ValueError('Provide a decodable video')
    if not info.has_audio and any(s['type'] in {'silence', 'voice', 'normalize', 'denoise', 'transcribe'} for s in plan):
        raise ValueError('This plan requires an audio stream')
    initial_words = kit.validate_words(words) if words else []
    if initial_words and initial_words[-1]['end'] > info.duration + .05:
        raise ValueError('Transcript timestamps extend beyond the source video')
    if resume_path:
        if not isinstance(resume_id, str) or len(resume_id) != 64:
            raise ValueError('Review the pipeline receipt before resuming')
        receipt_path, receipt, _, restored = _load_resume(resume_path, resume_id)
        if Path(receipt['source']).resolve() != Path(filepath).resolve() or plan != receipt['plan']:
            raise ValueError('Resume must keep the original source and exact plan')
        directory = receipt_path.parent
    else:
        directory = Path(output_dir) / ('pipeline_' + uuid.uuid4().hex[:12])
        directory.mkdir(parents=True, exist_ok=False)
        receipt_path = directory / 'pipeline-receipt.json'
        receipt = dict(status='running', plan=plan, source=str(Path(filepath).resolve()),
                       steps=[], effects_baked=True, premiere_host_tested=False, resume_version=1)
    def save(): _write_state(receipt_path, receipt)
    def check_cancel():
        if cancelled and cancelled(): raise PipelineCancelled('The editing pipeline was cancelled')
    current = filepath; current_words = initial_words
    spans = [dict(source_start=0., source_end=info.duration, timeline_start=0., timeline_end=info.duration)]
    srt_path = None; captions_applied = False
    lock_path = directory / 'run.lock'
    if lock_path.exists():
        import psutil
        try:
            lock = json.loads(lock_path.read_text(encoding='utf-8'))
            process = psutil.Process(lock['pid'])
            alive = abs(process.create_time() - lock['created']) < .01
        except (psutil.NoSuchProcess, ValueError, KeyError): alive = False
        if alive: raise ValueError('This pipeline is still running; wait for it or cancel it first')
        lock_path.unlink()
    import psutil
    descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        json.dump(dict(pid=os.getpid(), created=psutil.Process().create_time()), handle)
    completed = len(receipt['steps'])
    if resume_path:
        current = receipt['steps'][-1]['output'] if completed else filepath
        current_words, spans = restored['words'], restored['spans']
        srt_path, captions_applied = restored['srt_path'], restored['captions_applied']
        receipt.update(status='running', resumed_from_step=completed, resume_count=receipt.get('resume_count',0)+1)
        receipt.pop('error', None)
    def checkpoint(label):
        state_path = directory / (label + '.json')
        _write_state(state_path, dict(words=current_words, spans=spans, srt_path=srt_path, captions_applied=captions_applied))
        return str(state_path), _file_hash(state_path)
    try:
        check_cancel()
        # Hashing is streamed so long user videos do not enter memory at once.
        with open(filepath, 'rb') as handle:
            receipt['source_sha256'] = hashlib.file_digest(handle, 'sha256').hexdigest()
        if not resume_path:
            receipt['initial_checkpoint'], receipt['initial_checkpoint_sha256'] = checkpoint('initial-checkpoint')
        needs_words = next((s for s in plan if s['type'] in {'captions', 'speech_zoom', 'planned_sfx'}), None)
        if needs_words and not current_words and not completed:
            if not info.has_audio: raise ValueError('Captions need an audio stream or a timed transcript')
            from opencut.core.captions import transcribe, transcription_result_to_dict
            params = next((s['params'] for s in plan if s['type'] in {'captions', 'transcribe'}), needs_words['params'])
            if on_progress: on_progress(2, 'Transcribing source before cuts to protect word boundaries')
            result = transcribe(filepath, CaptionConfig(model=params.get('model', 'tiny'), language=params.get('language', 'ar'),
                                                        engine='faster-whisper'), use_cache=True)
            payload = transcription_result_to_dict(result)
            current_words = kit.validate_words([w for s in payload['segments'] for w in s['words'] if w['end'] > w['start']])
            receipt['transcript_source'] = 'local faster-whisper on original source'
        if not completed:
            receipt['initial_checkpoint'], receipt['initial_checkpoint_sha256'] = checkpoint('initial-checkpoint')
        save()
        for index, step in enumerate(plan):
            if index < completed: continue
            check_cancel()
            kind = step['type']; p = step['params']; before = current
            if on_progress: on_progress(5 + int(index/len(plan)*85), f'{index+1}/{len(plan)}: {kind}')
            current_info = probe(current)
            detail = {}
            if kind in {'silence', 'reel', 'assembly'}:
                if kind == 'silence':
                    config = SilenceConfig(threshold_db=p['threshold'], min_duration=p['min_duration'],
                                            padding_before=p['padding_before'], padding_after=p['padding_after'])
                    detected = detect_speech(current, config, method='energy', file_duration=current_info.duration)
                    ranges = [(s.start, s.end) for s in detected]
                elif kind=='reel':
                    if p['end'] > current_info.duration + .001: raise ValueError('Reel range extends beyond the current edited video')
                    ranges = [(p['start'], p['end'])]
                else: ranges=p['ranges']
                if kind=='assembly':
                    ranges=[protect_ranges([r],current_words,current_info.duration,current_info.video.fps)[0] for r in ranges]
                    if any(a<d and b>c for i,(a,b) in enumerate(ranges) for c,d in ranges[i+1:]):
                        raise ValueError('Assembly ranges overlap after protecting word boundaries')
                else: ranges = protect_ranges(ranges, current_words, current_info.duration, current_info.video.fps)
                current = render_ranges(current, ranges, str(directory), p['audio_fade_ms'])
                current_words = remap_words(current_words, ranges)
                spans = compose_spans(spans, ranges)
                detail['kept_ranges'] = ranges
                detail['audio_fade_ms'] = p['audio_fade_ms']
                if kind == 'reel':
                    output = kit.artifact(str(directory), 'reel', 'mp4')
                    from opencut.core.long_to_shorts import _reframe_vertical
                    _reframe_vertical(current, output, p['width'], round(p['width']*16/9/2)*2)
                    current = output
            elif kind in {'normalize', 'denoise'}: current = _audio_step(current, str(directory), kind, p)
            elif kind == 'voice': current = kit.studio_voice(current, str(directory), p['platform'])['output_path']
            elif kind == 'grade':
                current = auto_grade(current, mood=p['mood'], output_path=kit.artifact(str(directory), 'grade', 'mp4'))['output_path']
            elif kind == 'motion': current = kit.render_motion(current, str(directory), **p)['output_path']
            elif kind == 'planned_scenes':
                from opencut.core.semantic_exports import insert_scenes
                current=insert_scenes(current,current_words,p['events'],str(directory))['output_path']
            elif kind == 'planned_sfx':
                from opencut.core.semantic_exports import mix_cues
                rendered=mix_cues(current,current_words,p['events'],str(directory))
                current=rendered['output_path'];detail.update(sfx_track=rendered['sfx_track'],sfx_engine=rendered['sfx_engine'],cue_count=rendered['cue_count'])
            elif kind == 'reframe':
                output = kit.artifact(str(directory), 'reframe', 'mp4')
                w, h = p['width'], p['height']
                vf = (f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}' if p['mode'] == 'crop'
                      else f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2')
                kit._ffmpeg(['-i', current, '-vf', vf, '-c:v', 'libx264', '-c:a', 'copy', output])
                current = output
            elif kind in {'captions', 'transcribe', 'speech_zoom'}:
                if not current_words or kind == 'transcribe':
                    if not current_info.has_audio: raise ValueError('No timestamped transcript or audio is available')
                    from opencut.core.captions import transcribe, transcription_result_to_dict
                    transcribed = transcribe(current, CaptionConfig(model=p.get('model', 'tiny'), language=p.get('language', 'ar'),
                                                                    engine='faster-whisper'), use_cache=True)
                    data = transcription_result_to_dict(transcribed)
                    raw = [w for segment in data['segments'] for w in segment['words'] if w['end'] > w['start']]
                    current_words = kit.validate_words(raw)
                    detail['transcript_source'] = 'local faster-whisper'
                if kind == 'captions':
                    rendered = kit.render_word_captions(current, current_words, str(directory), p['max_words'], p['max_duration'])
                    current = rendered['output_path']; srt_path = rendered['srt_path']; captions_applied = True
                elif kind == 'speech_zoom': current = kit.speech_zoom(current, current_words, str(directory), **p)['output_path']
            check_cancel()
            after = probe(current)
            if abs(after.duration - current_info.duration) > .15 and kind not in {'silence', 'reel', 'assembly'}:
                raise RuntimeError(f'{kind} changed duration unexpectedly; no result was published')
            checkpoint_path, checkpoint_hash = checkpoint('checkpoint-' + str(index + 1))
            receipt['steps'].append(dict(index=index+1, type=kind, input=before, output=current,
                                          output_sha256=_file_hash(current), checkpoint_path=checkpoint_path, checkpoint_sha256=checkpoint_hash,
                                          duration_before=current_info.duration, duration_after=after.duration, **detail))
            save()
        check_cancel()
        final_info = probe(current)
        # A decode gate runs before any final timeline is exposed to the panel.
        kit._ffmpeg(['-v', 'error', '-xerror', '-i', current, '-f', 'null', '-'])
        if _file_hash(filepath) != receipt['source_sha256']:
            raise ValueError('Original source changed during the pipeline')
        transcript = directory / 'edited-transcript.json'
        transcript.write_text(json.dumps(dict(words=current_words, duration=final_info.duration), ensure_ascii=False, indent=2), encoding='utf-8')
        if current_words and not captions_applied:
            srt_path = kit.write_word_captions(current_words, str(directory))['output_path']
        final_xml = directory / 'finished-timeline.xml'
        source_xml = directory / 'source-cut-map.xml'
        export_premiere_xml(filepath, [TimeSegment(s['source_start'], s['source_end']) for s in spans], str(source_xml))
        # Prepare final interchange last; it points at the fully processed file.
        export_premiere_xml(current, [TimeSegment(0, final_info.duration)], str(final_xml))
        check_cancel()
        receipt.update(status='complete', output_path=current, xml_path=str(final_xml),
                       source_xml_path=str(source_xml), source_spans=spans, srt_path=srt_path,
                       transcript_path=str(transcript), duration=final_info.duration,
                       word_count=len(current_words), decode_ok=True)
        save()
        if on_progress: on_progress(100, 'Finished; review the processed video before importing')
        return dict(receipt, receipt_path=str(receipt_path), requires_host_review=True)
    except Exception as error:
        receipt.update(status='cancelled' if isinstance(error, PipelineCancelled) else 'failed', error=str(error))
        (directory / 'finished-timeline.xml').unlink(missing_ok=True)
        save()
        error.args = (str(error) + '\nسجل الاستكمال: ' + str(receipt_path),)
        raise
    finally:
        lock_path.unlink(missing_ok=True)
