"""Real DeepFilterNet, exact timing, silent input and FilmCraft round trip."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORK = (ROOT.parent / 'audio-denoise-review/acceptance').resolve()
WORK.mkdir(parents=True, exist_ok=True)
os.environ.setdefault('OPENCUT_HOME', str(WORK / 'profile'))


def main():
    import numpy as np
    from scipy.signal import correlate, correlation_lags
    from opencut.core import neural_voice as voice, editing_toolkit as kit
    from opencut.core.filmcraft_graphics import place_asset, active_sequence, TPS
    from opencut.core.filmcraft_project_tools import _run, _load
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.silence import TimeSegment
    from opencut.utils.media import probe
    out = ROOT.parents[1] / 'outputs/Audio-Polish-2026-10-30'
    report = dict(checks=[], engine='DeepFilterNet 0.5.6 native CPU')
    def check(name, **values):
        report['checks'].append(dict(name=name, status='passed', **values))
        (out / 'Acceptance-Results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
        print('PASS', name, flush=True)
    source = out / 'ar-0-white_5db.wav'
    digest = voice._digest(source)
    result = voice.enhance_voice(str(source), str(out), mix_percent=75, preview_start=1)
    assert result['audio_samples'] == round(probe(str(source)).duration * voice.RATE)
    assert voice._frames(result['model_output']) == result['audio_samples']
    assert result['comparison']['loudness_matched']
    assert voice._digest(source) == digest
    check('real_arabic_speech_exact_samples_and_matched_comparison', result=result)
    silence = WORK / 'silence.wav'
    with wave.open(str(silence), 'wb') as f:
        f.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        f.writeframes(bytes(48000 * 2))
    quiet = voice.enhance_voice(str(silence), str(WORK))
    assert quiet['audio_samples'] == 48000 and quiet['after']['integrated_lufs'] is None
    check('real_model_silence_preserved_without_infinite_json', result=quiet)
    # Deliberately use longer video than audio to catch accidental -shortest truncation.
    video = WORK / 'noisy-video.mp4'
    kit._ffmpeg(['-f', 'lavfi', '-i', 'color=c=0x17364d:s=480x270:r=24:d=10', '-itsoffset', '0.5', '-i', str(source),
                 '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-preset', 'fast', '-c:a', 'aac', str(video)])
    video_digest = voice._digest(video)
    enhanced_video = voice.enhance_voice(str(video), str(WORK))
    assert abs(probe(enhanced_video['output_path']).duration - 10) < .05
    with wave.open(enhanced_video['model_output'], 'rb') as f:
        beginning = np.frombuffer(f.readframes(48000 // 3), '<i2')
    assert np.max(np.abs(beginning)) < 5
    assert enhanced_video['audio_duration'] > result['audio_duration'] + .45
    assert voice._digest(video) == video_digest
    check('longer_video_and_delayed_audio_offset_preserved', result=enhanced_video)
    silent_video = WORK / 'silent-base.mp4'
    kit._ffmpeg(['-f', 'lavfi', '-i', 'color=c=0x17364d:s=480x270:r=24:d=10', '-an',
                 '-c:v', 'libx264', '-preset', 'fast', str(silent_video)])
    xml = WORK / 'source.xml'
    export_premiere_xml(str(silent_video), [TimeSegment(0, 10)], str(xml))
    project = WORK / 'source.fcproj'
    cli = subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe', '--data-dir', str(WORK / 'host-data'),
                          '--save-as', str(project), 'import', str(xml)], capture_output=True, encoding='utf-8', errors='replace', timeout=120)
    if cli.returncode: raise RuntimeError((cli.stderr or cli.stdout)[-1800:])
    original = project.read_bytes()
    placed = place_asset(str(project), str(WORK), result['output_path'], start=0, duration=result['audio_duration'])
    assert placed['verification_status'] == 'verified'
    seq = active_sequence(_load(placed['output_path'])[1])
    clips = [c for t in seq['audio_tracks'] for c in t['items'] if c.get('item') is not None]
    assert len(clips) == 1
    assert abs(clips[0]['start'] / TPS) < .001
    movie = out / 'Enhanced-Arabic-Voice-FilmCraft.mp4'
    _run(placed['output_path'], WORK / 'host-data', 'file.exportMedia', dict(path=str(movie), format='h264', wait=True))
    kit._ffmpeg(['-v', 'error', '-xerror', '-i', str(movie), '-f', 'null', '-'])
    decoded = WORK / 'filmcraft-audio.wav'
    kit._ffmpeg(['-i', str(movie), '-vn', '-ac', '1', '-ar', '48000', '-c:a', 'pcm_s16le', str(decoded)])
    def samples(path):
        with wave.open(str(path), 'rb') as f:
            return np.frombuffer(f.readframes(f.getnframes()), '<i2').astype(np.float64)
    reference, actual = samples(result['output_path']), samples(decoded)
    assert len(actual) >= len(reference)
    actual = actual[:len(reference)]
    correlation = float(np.corrcoef(reference, actual)[0, 1])
    cross = correlate(actual, reference, method='fft')
    lags = correlation_lags(len(actual), len(reference))
    lag = int(lags[np.argmax(cross)]) / 48
    gain = float(np.dot(actual, reference) / np.dot(reference, reference))
    assert correlation > .98 and abs(lag) <= 1 and .9 < gain < 1.1, (correlation, lag, gain)
    assert project.read_bytes() == original
    check('filmcraft_native_audio_track_export_and_sync', movie=str(movie), project=placed['output_path'],
          original_project_sha256=hashlib.sha256(original).hexdigest(), duration=probe(str(movie)).duration,
          correlation=correlation, lag_ms=lag, gain=gain, original_unchanged=True)


if __name__ == '__main__': main()
