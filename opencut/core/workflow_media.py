"""Bounded local ducking, attached FilmCraft proxies and reviewed face framing."""
import json
import math
from pathlib import Path
import shutil
import tempfile

from opencut.core import editing_toolkit as kit
from opencut.core.neural_voice import _ffmpeg, _check_cancelled
from opencut.core.workflow_review import digest, read_json
from opencut.security import validate_filepath


def _source(path, video=False, maximum=1800):
    from opencut.utils.media import probe
    source = validate_filepath(path)
    info = probe(source)
    if (video and not info.has_real_video) or not .1 <= info.duration <= maximum:
        raise ValueError('Choose decodable media within the duration limit')
    return source, info


def _number(value, lo, hi, label):
    if isinstance(value, bool):
        raise ValueError(label + ' must be numeric')
    return kit.number(value, lo, hi, label)


def duck_music(filepath, music_path, output_dir, music_db=-15, threshold=.02, ratio=8, attack=30, release=400, on_progress=None):
    from opencut.utils.media import probe
    from opencut.core.neural_voice import _frames, RATE
    source, info = _source(filepath)
    music, music_info = _source(music_path, maximum=7200)
    if not info.has_audio or not music_info.has_audio:
        raise ValueError('Voice and music must each contain audio')
    volume = _number(music_db, -40, 0, 'music dB')
    threshold = _number(threshold, .001, .5, 'speech threshold')
    ratio = _number(ratio, 2, 20, 'ducking ratio')
    attack = _number(attack, 1, 200, 'attack ms')
    release = _number(release, 50, 3000, 'release ms')
    hashes = [digest(source), digest(music)]
    folder = Path(kit.artifact(output_dir, 'ducked_music', 'work')).resolve()
    folder.mkdir()
    try:
        if on_progress: on_progress(10, 'تجهيز الصوت والموسيقى محليًا')
        voice = folder / 'voice.wav'
        args = ['-i', source, '-vn']
        if info.has_real_video: args += ['-af', 'aresample=48000:async=1:first_pts=0']
        _ffmpeg([*args, '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', str(voice)])
        frames = _frames(voice)
        bed = folder / 'music-bed.wav'
        _ffmpeg(['-stream_loop', '-1', '-i', music, '-vn', '-af',
                 f'volume={volume}dB,aresample=48000,atrim=end_sample={frames},asetpts=PTS-STARTPTS',
                 '-t', str(frames / RATE), '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s16le', str(bed)])
        if on_progress: on_progress(35, 'خفض الموسيقى عند وجود الكلام')
        ducked = folder / 'ducked-music.wav'
        # Same FFmpeg sidechaincompress used by OpenCut audio_duck, with explicit
        # input routing and unnormalized gain for the subsequent reviewed mix.
        _ffmpeg(['-i', str(bed), '-i', str(voice), '-filter_complex',
                 f'[0:a]apad=pad_dur=0.5[main];[1:a]apad=pad_dur=0.5[sidechain];[main][sidechain]sidechaincompress=threshold={threshold}:ratio={ratio}:'
                 f'attack={attack}:release={release},atrim=end_sample={frames}[ducked]',
                 '-map', '[ducked]', '-c:a', 'pcm_s16le', str(ducked)])
        import wave
        with wave.open(str(ducked), 'rb') as handle:
            if handle.getnframes() != frames or handle.getframerate() != RATE:
                raise RuntimeError('Ducked music length changed')
        mixed = folder / 'mixed.wav'
        _ffmpeg(['-i', str(voice), '-i', str(ducked), '-filter_complex',
                 f'[0:a][1:a]amix=inputs=2:normalize=0:duration=first,alimiter=limit=0.95:level=false:latency=true,'
                 f'aresample=48000,apad,atrim=end_sample={frames}[mixed]',
                 '-map', '[mixed]', '-ac', '2', '-ar', '48000', '-c:a', 'pcm_s16le', str(mixed)])
        output = str(mixed)
        if info.has_real_video:
            output = str(folder / 'video-with-ducked-music.mp4')
            _ffmpeg(['-i', source, '-i', str(mixed), '-map', '0:v:0', '-map', '1:a:0',
                     '-c:v', 'copy', '-c:a', 'aac', '-aac_coder', 'fast', output])
        if abs(probe(output).duration - info.duration) > .12:
            raise RuntimeError('Music mixing changed media duration')
        _ffmpeg(['-v', 'error', '-xerror', '-i', output, '-f', 'null', '-'])
        if [digest(source), digest(music)] != hashes:
            raise ValueError('Input changed while mixing music')
        voice.unlink(); bed.unlink()
        if on_progress: on_progress(100, 'المزيج جاهز للاستماع')
        return dict(output_path=output, mixed_audio_path=str(mixed), ducked_music_path=str(ducked),
                    engine='OpenCut / FFmpeg sidechaincompress', music_db=volume, threshold=threshold,
                    ratio=ratio, attack_ms=attack, release_ms=release, audio_samples=frames,
                    original_unchanged=True, decode_ok=True, requires_host_review=True,
                    warning='اختر مسار كلام منفصلًا وموسيقى تملك حق استخدامها. الموسيقى القصيرة تتكرر؛ كل صوت مرتفع في مسار الكلام قد يسبب الخفض.')
    except Exception:
        shutil.rmtree(folder)
        raise


def create_attached_proxy(project_path, media_path, output_dir, preset='half', on_progress=None):
    from opencut.core.proxy_gen import generate_proxy, ProxyConfig
    from opencut.core.filmcraft_project_tools import _load, _run
    from opencut.core.filmcraft_graphics import active_sequence
    from opencut.utils.media import probe
    if preset not in {'half', 'quarter'}:
        raise ValueError('Choose half or quarter proxy size')
    source, info = _source(media_path, video=True, maximum=7200)
    project, before, project_hash = _load(project_path)
    ident = None
    for key, item in before['project']['items'].items():
        original = item.get('kind', {}).get('Media', {}).get('media', {}).get('File', {}).get('path')
        if original and Path(original).resolve() == Path(source).resolve():
            ident = item.get('id', int(key)); break
    if ident is None:
        raise ValueError('Choose source media that already belongs to the saved project')
    source_hash = digest(source)
    folder = Path(kit.artifact(output_dir, 'attached_proxy', 'work')).resolve()
    folder.mkdir()
    staging = folder / 'working.fcproj'
    try:
        proxy = folder / 'preview-proxy.mov'
        # PCM avoids another lossy audio encode and keeps proxy audio cheap to decode.
        result = generate_proxy(source, output_path=str(proxy), output_dir=str(folder),
                                config=ProxyConfig(preset=preset, audio_codec='pcm_s16le'), on_progress=on_progress)
        actual = probe(str(proxy))
        if abs(actual.duration - info.duration) > .1 or actual.has_audio != info.has_audio:
            raise RuntimeError('Proxy stream timing verification failed')
        _ffmpeg(['-v', 'error', '-xerror', '-i', str(proxy), '-f', 'null', '-'])
        _check_cancelled()
        shutil.copyfile(project, staging)
        _run(staging, folder / 'host-data', 'media.attachProxies', dict(item=ident, path=str(proxy)))
        _run(staging, folder / 'host-data', 'media.toggleProxies', dict(enabled=True))
        _, after, _ = _load(staging)
        if active_sequence(before) != active_sequence(after):
            raise RuntimeError('Proxy attachment changed the timeline')
        media = after['project']['items'][str(ident)]['kind']['Media']
        if Path(media['media']['File']['path']).resolve() != Path(source).resolve():
            raise RuntimeError('Proxy attachment replaced the original media')
        # Verify through the saved host state, including the exact attached path.
        if str(proxy).replace('\\', '/') not in json.dumps(media, ensure_ascii=False).replace('\\\\', '/'):
            raise RuntimeError('Attached proxy path could not be verified')
        if digest(source) != source_hash or _load(project)[2] != project_hash:
            raise ValueError('Project or media changed during proxy creation')
        target = folder / 'project-with-proxy.fcproj'
        staging.rename(target)
        return dict(output_path=str(target), proxy_path=str(proxy), original_path=source,
                    source_sha256=source_hash, source_project_sha256=project_hash,
                    proxy_sha256=digest(proxy), proxy_width=result.proxy_width, proxy_height=result.proxy_height,
                    attached=True, originals_retained=True, timeline_unchanged=True, verification_status='verified',
                    requires_host_review=True, warning='المعاينة من البروكسي؛ الأصل يبقى مربوطًا للتصدير. لا تنقل ملف البروكسي بعد ربطه.')
    except Exception:
        shutil.rmtree(folder)
        raise


def reframe_preview(filepath, output_dir, width=360, corrections=None, on_progress=None):
    import cv2
    from opencut.core.verified_video_frames import FrameReader
    from opencut.core.face_reframe import FaceTrack, _smooth_tracks
    if type(width) is not int or width not in {360, 720, 1080}:
        raise ValueError('Choose 360, 720 or 1080 vertical width')
    source, info = _source(filepath, video=True, maximum=300)
    correction_rows = []
    if corrections is not None:
        if not isinstance(corrections, list) or len(corrections) > 200:
            raise ValueError('Use at most 200 crop corrections')
        for row in corrections:
            if not isinstance(row, dict) or set(row) != {'time', 'x', 'y'}:
                raise ValueError('Crop corrections need time, x and y')
            correction_rows.append(dict(time=_number(row['time'], 0, info.duration, 'correction time'),
                                        x=_number(row['x'], 0, 1, 'crop center x'), y=_number(row['y'], 0, 1, 'crop center y')))
        if len({r['time'] for r in correction_rows}) != len(correction_rows):
            raise ValueError('Correction times must be distinct')
    reader = FrameReader(source)
    # OpenCV's native file reader cannot open some Arabic Windows paths. Read
    # the bundled XML through Python and pass its contents through FileStorage.
    cascade = Path(cv2.data.haarcascades) / 'haarcascade_frontalface_default.xml'
    storage = cv2.FileStorage(cascade.read_text(encoding='utf-8'), cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY)
    model = cv2.CascadeClassifier()
    model.read(storage.getFirstTopLevelNode()); storage.release()
    if model.empty():
        reader.release(); raise RuntimeError('The bundled OpenCV face detector is unavailable')
    fps = reader.info['fps']; interval = max(1, round(fps / 4))
    tracks, samples, previous, frame_index, first_frame = [], [], None, 0, None
    try:
        while True:
            _check_cancelled()
            ok, frame = reader.read()
            if not ok: break
            if first_frame is None: first_frame = frame.copy()
            if frame_index % interval == 0:
                scale = min(1., 640 / frame.shape[1])
                gray = cv2.cvtColor(cv2.resize(frame, None, fx=scale, fy=scale), cv2.COLOR_BGR2GRAY)
                faces = model.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(24, 24))
                centers = [((x + w / 2) / gray.shape[1], (y + h / 2) / gray.shape[0], w / gray.shape[1], h / gray.shape[0]) for x, y, w, h in faces]
                best = (max(centers, key=lambda c:c[2] * c[3]) if previous is None else min(centers, key=lambda c:(c[0] - previous[0]) ** 2 + (c[1] - previous[1]) ** 2)) if centers else None
                if best and previous and math.hypot(best[0] - previous[0], best[1] - previous[1]) > .3:
                    best = None
                samples.append(dict(time=frame_index / fps, faces=len(centers), found=best is not None))
                if best:
                    previous = best
                    tracks.append(FaceTrack(frame_index, frame_index / fps, *best, 1.))
                if on_progress: on_progress(min(75, round(75 * frame_index / reader.frame_count)), 'تحليل موضع الوجه محليًا')
            frame_index += 1
    finally:
        reader.release()
    if not tracks and not correction_rows:
        raise ValueError('لم يُكتشف وجه أمامي؛ أضف مواضع قص يدوية أو اختر فيديو أوضح. لم يُستخدم قص مركزي صامت.')
    if tracks:
        positions = _smooth_tracks(tracks, .85, frame_index, fps)
    else:
        positions = [(correction_rows[0]['x'], correction_rows[0]['y'])] * frame_index
    # Manual controls override the automatic trajectory by interpolation between
    # explicit time/center anchors; keep the automatic path outside that interval.
    if correction_rows:
        import numpy as np
        anchors = sorted(correction_rows, key=lambda r:r['time'])
        for i in range(frame_index):
            t = i / fps
            if len(anchors) == 1 or anchors[0]['time'] <= t <= anchors[-1]['time']:
                positions[i] = (float(np.interp(t, [r['time'] for r in anchors], [r['x'] for r in anchors])),
                                float(np.interp(t, [r['time'] for r in anchors], [r['y'] for r in anchors])))
    points = [dict(time=i / fps, x=positions[i][0], y=positions[i][1]) for i in range(0, frame_index, max(1, round(fps / 8)))]
    if points[-1]['time'] < (frame_index - 1) / fps:
        points.append(dict(time=(frame_index - 1) / fps, x=positions[-1][0], y=positions[-1][1]))
    crop_h = min(info.video.height, math.floor(info.video.width * 16 / 9 / 2) * 2)
    crop_w = math.floor(crop_h * 9 / 16 / 2) * 2
    plan = dict(version=1, source=source, source_sha256=digest(source), width=width, height=width * 16 // 9,
                source_width=info.video.width, source_height=info.video.height, duration=info.duration,
                crop_width=crop_w, crop_height=crop_h, points=points, corrections=correction_rows)
    path = kit.artifact(output_dir, 'face_reframe_plan', 'json')
    Path(path).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding='utf-8')
    from PIL import Image, ImageDraw
    poster = Image.fromarray(cv2.cvtColor(first_frame, cv2.COLOR_BGR2RGB))
    px = max(0, min(info.video.width - crop_w, points[0]['x'] * info.video.width - crop_w / 2))
    py = max(0, min(info.video.height - crop_h, points[0]['y'] * info.video.height - crop_h / 2))
    ImageDraw.Draw(poster).rectangle((px,py,px+crop_w-1,py+crop_h-1),outline='#00ff99',width=max(2,poster.width//200))
    poster.thumbnail((960,960))
    poster_path = kit.artifact(output_dir, 'face_reframe_review', 'png'); poster.save(poster_path)
    return dict(plan_path=path, plan_id=digest(path), points=points, detections=samples,
                poster_path=poster_path,
                detected_samples=sum(s['found'] for s in samples), missing_samples=sum(not s['found'] for s in samples),
                multiple_face_samples=sum(s['faces'] > 1 for s in samples), width=width, height=plan['height'],
                original_unchanged=True, requires_review=True,
                warning='كاشف وجوه أمامية خفيف مع تتبع موضع؛ ليس تعرفًا على هوية المتحدث. راجع الفقد والوجوه المتعددة وأضف التصحيح قبل التطبيق.')


def _trajectory_expression(points, key, full, crop):
    values = [(p['time'], max(0., min(full - crop, p[key] * full - crop / 2))) for p in points]
    def interval(lo, hi):
        if lo == hi:
            if lo == len(values) - 1: return f'{values[lo][1]:.6f}'
            t, a = values[lo]; end, b = values[lo + 1]
            return f'({a:.6f}+({b-a:.6f})*clip((t-{t:.9f})/{end-t:.9f},0,1))'
        mid = (lo + hi) // 2
        return f'if(lt(t,{values[mid+1][0]:.9f}),{interval(lo,mid)},{interval(mid+1,hi)})'
    return interval(0, len(values) - 1)


def apply_reframe(plan_path, plan_id, output_dir):
    from opencut.utils.media import probe
    path, plan = read_json(plan_path)
    if digest(path) != plan_id or plan.get('version') != 1:
        raise ValueError('Crop plan changed; preview again')
    source, info = _source(plan['source'], video=True, maximum=300)
    if digest(source) != plan['source_sha256']:
        raise ValueError('Video changed; analyze again')
    # Validate every persisted numeric field before it becomes an FFmpeg expression.
    if plan['width'] not in {360,720,1080} or plan['height'] != plan['width'] * 16 // 9:
        raise ValueError('Invalid crop output size')
    if not isinstance(plan['points'], list) or not 1 <= len(plan['points']) <= 3000:
        raise ValueError('Invalid crop trajectory')
    previous = -1
    for point in plan['points']:
        t = _number(point['time'], 0, info.duration, 'trajectory time')
        if t <= previous: raise ValueError('Trajectory times must increase')
        previous = t
        _number(point['x'], 0, 1, 'center x'); _number(point['y'], 0, 1, 'center y')
    for key, expected in [('source_width',info.video.width), ('source_height',info.video.height)]:
        if plan[key] != expected: raise ValueError('Source geometry changed')
    cw = _number(plan['crop_width'], 2, info.video.width, 'crop width')
    ch = _number(plan['crop_height'], 2, info.video.height, 'crop height')
    x = _trajectory_expression(plan['points'], 'x', info.video.width, cw)
    y = _trajectory_expression(plan['points'], 'y', info.video.height, ch)
    folder = Path(kit.artifact(output_dir, 'face_reframe', 'work')); folder.mkdir()
    try:
        graph = folder / 'crop.txt'
        graph.write_text(f"[0:v]crop=w={cw}:h={ch}:x='{x}':y='{y}',scale={plan['width']}:{plan['height']}[v]", encoding='utf-8')
        target = folder / 'vertical.mp4'
        _ffmpeg(['-i', source, '-/filter_complex', str(graph), '-map', '[v]', '-map', '0:a?',
                 '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-c:a', 'copy', str(target)])
        _ffmpeg(['-v', 'error', '-xerror', '-i', str(target), '-f', 'null', '-'])
        actual = probe(str(target))
        if abs(actual.duration - info.duration) > .12 or actual.video.width != plan['width'] or actual.video.height != plan['height']:
            raise RuntimeError('Vertical crop verification failed')
        if digest(source) != plan['source_sha256']: raise ValueError('Source changed during rendering')
        return dict(output_path=str(target), duration=actual.duration, width=actual.video.width, height=actual.video.height,
                    original_unchanged=True, decode_ok=True, requires_host_review=True, trajectory_path=str(path))
    except Exception:
        shutil.rmtree(folder); raise
