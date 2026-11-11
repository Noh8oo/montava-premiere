"""Integrity checks use a native stand-in; acceptance smoke runs the real model."""
import json
from pathlib import Path
import sys
import threading
import wave

import numpy as np
import pytest

from opencut.core import neural_voice as voice


def write(path, samples):
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, 48000, 0, 'NONE', 'not compressed'))
        f.writeframes(np.asarray(samples, dtype='<i2').tobytes())


def fake_native(monkeypatch, change=None, lost_frames=1440):
    original_run = voice._run
    monkeypatch.setattr(voice, 'binary_status', lambda: dict(verified=True, path='fake-deepfilter'))
    def run(command, timeout=600):
        if command[0] != 'fake-deepfilter':
            return original_run(command, timeout)
        source = Path(command[-1])
        with wave.open(str(source), 'rb') as f:
            # Emulate the observed native 30 ms tail loss after delay removal.
            samples = np.frombuffer(f.readframes(f.getnframes()), '<i2')[:-lost_frames]
        if change:
            change()
        write(Path(command[command.index('-o') + 1]) / 'padded.wav', samples)
        return ''
    monkeypatch.setattr(voice, '_run', run)


def speech(path):
    n = 48000 * 4 + 137
    samples = (5000 * np.sin(2 * np.pi * 437 * np.arange(n) / 48000)).astype('<i2')
    write(path, samples)
    return samples


def test_tail_samples_and_partial_frame_survive_and_previews_match(tmp_path, monkeypatch):
    source = tmp_path / 'speech.wav'
    samples = speech(source)
    original = source.read_bytes()
    fake_native(monkeypatch)
    result = voice.enhance_voice(str(source), str(tmp_path / 'out'), mix_percent=63, preview_start=1)
    assert result['audio_samples'] == len(samples)
    assert voice._frames(result['output_path']) == len(samples)
    with wave.open(result['model_output'], 'rb') as f:
        enhanced = np.frombuffer(f.readframes(f.getnframes()), '<i2')
    np.testing.assert_array_equal(enhanced[-1440:], samples[-1440:])
    assert source.read_bytes() == original and result['original_unchanged']
    assert result['comparison']['start_seconds'] == 1
    assert result['comparison']['loudness_matched']
    for path in result['comparison']['paths'].values():
        assert voice._frames(path) == len(samples) - 48000
    assert not list(Path(result['output_path']).parent.glob('padded.wav'))


def test_silence_is_finite_json_and_keeps_sample_count(tmp_path, monkeypatch):
    source = tmp_path / 'silence.wav'
    write(source, np.zeros(48000, dtype='<i2'))
    fake_native(monkeypatch)
    result = voice.enhance_voice(str(source), str(tmp_path / 'out'))
    assert result['before']['integrated_lufs'] is None
    assert not result['comparison']['loudness_matched']
    assert voice._frames(result['output_path']) == 48000
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize('kwargs', [dict(attenuation_db=True), dict(mix_percent=False), dict(preview_start=True),
    dict(mix_percent=0), dict(mix_percent=101), dict(mix_percent=float('nan')), dict(preview_start=-1), dict(platform='bogus')])
def test_invalid_controls_are_rejected_before_processing(tmp_path, kwargs):
    with pytest.raises(ValueError):
        voice.enhance_voice(str(tmp_path / 'missing.wav'), str(tmp_path / 'out'), **kwargs)
    assert not (tmp_path / 'out').exists()


def test_source_change_prevents_publication_and_removes_partial_output(tmp_path, monkeypatch):
    source = tmp_path / 'speech.wav'
    speech(source)
    fake_native(monkeypatch, lambda: source.write_bytes(source.read_bytes() + b'changed'))
    with pytest.raises(ValueError, match='Source changed'):
        voice.enhance_voice(str(source), str(tmp_path / 'out'))
    assert not list((tmp_path / 'out').iterdir())


def test_cancel_during_processing_removes_partial_output(tmp_path, monkeypatch):
    source = tmp_path / 'speech.wav'
    speech(source)
    fake_native(monkeypatch)
    cancelled = False
    def check():
        if cancelled:
            raise RuntimeError('cancelled')
    def progress(percent, message):
        nonlocal cancelled
        if percent == 20:
            cancelled = True
    monkeypatch.setattr(voice, '_check_cancelled', check)
    with pytest.raises(RuntimeError, match='cancelled'):
        voice.enhance_voice(str(source), str(tmp_path / 'out'), on_progress=progress)
    assert not list((tmp_path / 'out').iterdir())


def test_timeout_kills_child_and_does_not_leave_a_worker(tmp_path):
    with pytest.raises(RuntimeError, match='timed out'):
        voice._run([sys.executable, '-c', 'import time; time.sleep(30)'], timeout=.1)


def test_live_job_cancellation_kills_and_unregisters_child(monkeypatch):
    from opencut import jobs
    event = threading.Event()
    handles, unregistered = [], []
    monkeypatch.setattr(jobs, 'get_current_job_id', lambda: 'voice-test')
    monkeypatch.setattr(jobs, '_is_cancelled', lambda job: event.is_set())
    monkeypatch.setattr(jobs, '_register_job_process', lambda job, proc: handles.append(proc))
    monkeypatch.setattr(jobs, '_unregister_job_process', lambda job: unregistered.append(job))
    timer = threading.Timer(.3, event.set)
    timer.start()
    try:
        with pytest.raises(RuntimeError, match='cancelled'):
            voice._run([sys.executable, '-c', 'import time; time.sleep(30)'])
    finally:
        timer.cancel()
    assert len(handles) == 1 and handles[0].poll() is not None
    assert unregistered == ['voice-test']


def test_incomplete_model_audio_is_rejected_instead_of_padded(tmp_path, monkeypatch):
    source = tmp_path / 'speech.wav'
    speech(source)
    fake_native(monkeypatch, lost_frames=10000)
    with pytest.raises(RuntimeError, match='incomplete'):
        voice.enhance_voice(str(source), str(tmp_path / 'out'))
    assert not list((tmp_path / 'out').iterdir())


def test_decode_failure_removes_unverified_result(tmp_path, monkeypatch):
    source = tmp_path / 'speech.wav'
    speech(source)
    fake_native(monkeypatch)
    run = voice._ffmpeg
    def fail_decode(args):
        if '-xerror' in args:
            raise RuntimeError('corrupt decoded output')
        return run(args)
    monkeypatch.setattr(voice, '_ffmpeg', fail_decode)
    with pytest.raises(RuntimeError, match='corrupt'):
        voice.enhance_voice(str(source), str(tmp_path / 'out'))
    assert not list((tmp_path / 'out').iterdir())
