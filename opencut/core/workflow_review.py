"""Reviewable transcript edits and Arabic subtitle checks using existing engines."""
import hashlib
import json
from pathlib import Path
import tempfile
import unicodedata

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath


def digest(path):
    with open(path, 'rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def read_json(path, maximum=5_000_000):
    path = Path(validate_filepath(path))
    if path.suffix.lower() != '.json' or path.stat().st_size > maximum:
        raise ValueError('Choose a bounded JSON file')
    return path, json.loads(path.read_text(encoding='utf-8-sig'))


def load_words(path):
    source, data = read_json(path)
    raw = data.get('words') if isinstance(data, dict) else None
    if raw is None and isinstance(data, dict) and isinstance(data.get('segments'), list):
        raw = [word for segment in data['segments'] for word in segment.get('words', [])]
    words = kit.validate_words(raw)
    if len(words) > 20000:
        raise ValueError('Review at most 20,000 timestamped words at once')
    return source, words


def word_timing_review(filepath, transcript_path, output_dir, *, corrections=None, revision=None):
    """Inspect or explicitly correct timestamps while preserving transcript text."""
    from opencut.utils.media import probe
    from opencut.core.neural_voice import _check_cancelled

    media = validate_filepath(filepath)
    info = probe(media)
    if not info.has_audio or not 0 < info.duration <= 86400:
        raise ValueError('Choose the original recording for the transcript')
    path = Path(validate_filepath(transcript_path))
    if path.suffix.lower() != ".json" or path.stat().st_size > 5_000_000:
        raise ValueError("Choose a bounded JSON file")
    raw = path.read_bytes()
    if len(raw) > 5_000_000:
        raise ValueError("Choose a bounded JSON file")
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError('Choose a timestamped transcript object')
    current = hashlib.sha256(raw).hexdigest()
    segments = data.get('segments', [])
    if not isinstance(segments, list) or any(not isinstance(s, dict) or not isinstance(s.get('words', []), list) for s in segments):
        raise ValueError('Invalid transcript segments')
    nested = [word for segment in segments for word in segment.get('words', [])]
    words = data.get('words', nested)
    if not isinstance(words, list) or not 1 <= len(words) <= 20000:
        raise ValueError('Choose a transcript with up to 20,000 words')

    def details(word):
        if not isinstance(word, dict):
            raise ValueError('Invalid transcript word')
        text = word.get('text', word.get('word'))
        if not isinstance(text, str) or not text.strip():
            raise ValueError('Invalid transcript word text')
        return dict(text=text, start=kit.number(word.get('start'), 0, 86400),
                    end=kit.number(word.get('end'), 0, 86400))

    original = [details(word) for word in words]
    if 'words' in data and nested and [details(word) for word in nested] != original:
        raise ValueError('The transcript has conflicting word tables')
    if corrections is None:
        return dict(words=original, revision=current, duration=info.duration)
    if revision != current:
        raise ValueError('Transcript changed. Reopen the timing review.')
    if not isinstance(corrections, list) or not 1 <= len(corrections) <= 200:
        raise ValueError('Provide between one and 200 timing edits')
    if any(not isinstance(edit, dict) for edit in corrections):
        raise ValueError('Invalid timing edit')
    indices = _ids([edit.get('index') for edit in corrections], len(words), 'word indices')
    for index, edit in zip(indices, corrections):
        if any(isinstance(edit.get(key), bool) for key in ('start', 'end')):
            raise ValueError('Use numeric word times')
        start = kit.number(edit.get('start'), 0, info.duration, 'word start')
        end = kit.number(edit.get('end'), 0, info.duration, 'word end')
        words[index].update(start=start, end=end)
        if 'words' in data and nested:
            nested[index].update(start=start, end=end)
    validated = kit.validate_words(words)
    if validated[-1]['end'] > info.duration + .000001:
        raise ValueError('Word timing extends past the recording')
    first = 0
    for segment in segments:
        segment_words = segment.get('words', [])
        end_index = first + len(segment_words)
        if any(first <= index < end_index for index in indices):
            segment['start'] = segment_words[0]['start']
            segment['end'] = segment_words[-1]['end']
        first = end_index
    data['manual_word_timing'] = dict(indices=indices, parent_sha256=current)
    target = Path(kit.artifact(output_dir, 'corrected_word_timing', 'json'))
    with tempfile.TemporaryDirectory(prefix='word_timing_', dir=target.parent) as temporary:
        staged = Path(temporary) / 'transcript.json'
        staged.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        if digest(path) != current:
            raise ValueError('Transcript changed during timing review')
        _check_cancelled()
        staged.replace(target)
    return dict(output_path=str(target), corrected_words=len(indices))


def _ids(values, limit, name):
    if not isinstance(values, list) or any(type(i) is not int or not 0 <= i < limit for i in values) or len(set(values)) != len(values):
        raise ValueError('Invalid ' + name)
    return values


def text_preview(filepath, transcript_path, output_dir, deleted_indices=None, block_order=None):
    from opencut.utils.media import probe
    from opencut.core.transcript_timeline_edit import parse_transcript, delete_words
    source = validate_filepath(filepath)
    info = probe(source)
    if not info.has_real_video or not .1 <= info.duration <= 7200:
        raise ValueError('Choose a video up to two hours long')
    transcript, words = load_words(transcript_path)
    if words[-1]['end'] > info.duration + .001:
        raise ValueError('Transcript extends beyond the video')
    deleted = _ids(deleted_indices if deleted_indices is not None else [], len(words), 'deleted word IDs')
    if len(deleted) == len(words):
        raise ValueError('Keep at least one word')
    # Source cells retain pauses for a no-op, unlike gap-based auto-silence cuts.
    boundaries = [0.] + [(a['end'] + b['start']) / 2 for a, b in zip(words, words[1:])] + [info.duration]
    blocks, first = [], 0
    for i, word in enumerate(words):
        if i == len(words) - 1 or i - first >= 19 or word['text'].endswith(('.', '!', '?', '؟', '…')) or words[i + 1]['start'] - word['end'] > 1:
            blocks.append(dict(id=len(blocks), first=first, last=i, start=boundaries[first], end=boundaries[i + 1],
                               text=' '.join(w['text'] for w in words[first:i + 1])))
            first = i + 1
    order = _ids(block_order if block_order is not None else list(range(len(blocks))), len(blocks), 'block order')
    if len(order) != len(blocks):
        raise ValueError('Block order must contain every block exactly once')
    mapping = parse_transcript(dict(words=words), source_file=source)
    delete_words(mapping, deleted)
    active = {w.index for w in mapping.get_active_words()}
    ranges, edited_words, running = [], [], 0.
    for ident in order:
        block = blocks[ident]
        local = []
        for i in range(block['first'], block['last'] + 1):
            if i not in active:
                continue
            a, b = boundaries[i], boundaries[i + 1]
            if local and abs(local[-1][1] - a) < 1e-8:
                local[-1][1] = b
            else:
                local.append([a, b])
        for a, b in local:
            for word in words[block['first']:block['last'] + 1]:
                if word['start'] >= a - 1e-8 and word['end'] <= b + 1e-8:
                    edited_words.append(dict(text=word['text'], start=word['start'] - a + running, end=word['end'] - a + running))
            ranges.append([a, b])
            running += b - a
    # Coalesce contiguous source spans; never merge across a removed cell or reorder.
    joined = []
    for a, b in ranges:
        if joined and abs(joined[-1][1] - a) < 1e-8:
            joined[-1][1] = b
        else:
            joined.append([a, b])
    if len(joined) > 200:
        raise ValueError('This edit exceeds 200 cuts; split it into smaller reviews')
    plan = dict(version=1, source=source, source_sha256=digest(source), transcript_path=str(transcript),
                transcript_sha256=digest(transcript), deleted_indices=deleted, block_order=order,
                source_duration=info.duration, duration=running, ranges=joined, words=edited_words)
    output = kit.artifact(output_dir, 'text_edit_plan', 'json')
    Path(output).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    return dict(plan_path=output, plan_id=digest(output), blocks=blocks,
                words=[dict(w, id=i, deleted=i not in active) for i, w in enumerate(words)],
                block_order=order, duration=running, original_duration=info.duration, deleted_count=len(deleted),
                ranges=joined, original_unchanged=True, requires_review=True,
                note_ar='راجع توقيت التفريغ قبل القص. حذف كلمة يحذف خليتها الزمنية والوقفات المحيطة حتى منتصف الفاصل؛ ترتيب الفقرات لا يعيد الكلمات المحذوفة.')


def apply_text_edit(plan_path, plan_id, output_dir):
    from opencut.core.editing_pipeline import render_ranges
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.utils.media import probe
    from opencut.core.neural_voice import _ffmpeg, _check_cancelled
    path, plan = read_json(plan_path, 10_000_000)
    if digest(path) != plan_id or plan.get('version') != 1:
        raise ValueError('Text edit plan changed; preview again')
    source = validate_filepath(plan['source'])
    if digest(source) != plan['source_sha256'] or digest(validate_filepath(plan['transcript_path'])) != plan['transcript_sha256']:
        raise ValueError('Video or transcript changed; preview again')
    Path(output_dir).mkdir(parents=True, exist_ok=True)
    # Rebuild the allowlisted edit; caller-supplied ranges/output paths are never trusted.
    with tempfile.TemporaryDirectory(prefix='text_edit_review_', dir=output_dir) as scratch:
        rebuilt = text_preview(source, plan['transcript_path'], scratch, plan['deleted_indices'], plan['block_order'])
        canonical = json.loads(Path(rebuilt['plan_path']).read_text(encoding='utf-8'))
        if canonical != plan:
            raise ValueError('Text edit plan no longer matches its inputs')
        output = render_ranges(source, plan['ranges'], scratch, ffmpeg_runner=_ffmpeg)
        _ffmpeg(['-v', 'error', '-xerror', '-i', output, '-f', 'null', '-'])
        duration = probe(output).duration
        if abs(duration - plan['duration']) > .12 or digest(source) != plan['source_sha256']:
            raise RuntimeError('Text edit media verification failed')
        import shutil
        staged = Path(scratch) / 'publish'; staged.mkdir()
        shutil.copyfile(output, staged/'edited.mp4')
        (staged/'edited-transcript.json').write_text(json.dumps(dict(words=plan['words']), ensure_ascii=False, indent=2), encoding='utf-8')
        export_premiere_xml(source, [TimeSegment(a, b) for a, b in plan['ranges']], str(staged/'editable-source-cuts.xml'))
        _check_cancelled()
        if digest(source) != plan['source_sha256']:raise ValueError('Source changed during text edit publication')
        folder = Path(kit.artifact(output_dir, 'text_edit', 'work'))
        try:shutil.copytree(staged,folder)
        except Exception:
            if folder.exists():shutil.rmtree(folder)
            raise
        target, transcript, xml = folder/'edited.mp4', folder/'edited-transcript.json', folder/'editable-source-cuts.xml'
    return dict(output_path=str(target), xml_path=str(xml), transcript_path=str(transcript),
                duration=duration, deleted_count=len(plan['deleted_indices']), source_sha256=plan['source_sha256'],
                original_unchanged=True, decode_ok=True, native_source_cuts=True, requires_host_review=True)


def subtitle_review(subtitle_path, output_dir, profile='youtube'):
    from dataclasses import asdict
    from opencut.core.open_editing_tools import normalize_subtitles
    from opencut.core.subtitle_qa import validate, PROFILES
    if profile not in PROFILES:
        raise ValueError('Unknown caption profile')
    normalized = normalize_subtitles(subtitle_path, output_dir)
    # Reuse the upstream checks on an analysis-only text copy. Arabic vowel
    # marks and bidi formatting do not count as extra readable characters.
    import pysubs2
    analysis=pysubs2.SSAFile()
    for cue in normalized['captions']:
        text=''.join(c for c in cue['text'] if unicodedata.category(c) not in {'Mn','Me','Cf'})
        analysis.append(pysubs2.SSAEvent(start=round(cue['start']*1000),end=round(cue['end']*1000),text=text.replace('\n',r'\N')))
    with tempfile.TemporaryDirectory(prefix='caption_measure_',dir=output_dir) as temporary:
        metric=Path(temporary)/'visible-characters.srt';analysis.save(str(metric),format_='srt',encoding='utf-8')
        report = validate(str(metric), profile)
    labels = dict(cps='سرعة قراءة مرتفعة', line_length='سطر طويل', max_lines='عدد سطور كبير',
                  min_gap='فاصل قصير بين الكابشن', overlap='تداخل في التوقيت')
    issues = []
    for item in report.issues:
        row = asdict(item)
        if 1<=row['index']<=len(normalized['captions']):row['text']=normalized['captions'][row['index']-1]['text']
        row['message_ar'] = labels.get(row['rule'], row['rule'])
        issues.append(row)
    # Arabic combining marks do not add independently readable letters. Expose
    # this secondary count without silently replacing the existing QA profile.
    arabic = []
    for i, cue in enumerate(normalized['captions']):
        visible = ''.join(c for c in cue['text'] if unicodedata.category(c) not in {'Mn', 'Me', 'Cf'} and c != '\n')
        arabic.append(dict(index=i + 1, start=cue['start'], end=cue['end'], text=cue['text'],
                           visible_characters=len(visible), visible_cps=round(len(visible) / (cue['end'] - cue['start']), 2)))
    result = dict(engine='OpenCut subtitle QA + pysubs2', profile=profile, passed=report.passed,
                  caption_count=report.total_cues, issues=issues, captions=arabic,
                  srt_path=normalized['output_path'], source_sha256=normalized['source_sha256'],
                  original_unchanged=True, text_changed=False, timing_changed=False,styling_preserved=False,
                  arabic_visible_character_count=True,
                  warning='فحص قراءة وتوقيت؛ لا يثبت صحة التفريغ أو الإملاء. الملفات ذات التوقيت غير الصالح تُرفض بدل إصلاحها تلقائيًا.')
    output = kit.artifact(output_dir, 'subtitle_review', 'json')
    result['output_path'] = output
    Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result
