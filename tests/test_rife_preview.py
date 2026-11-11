from types import SimpleNamespace
import pytest
from opencut.core import neural_interp as rife


def setup(monkeypatch,available):
    monkeypatch.setattr(rife.os.path,'isfile',lambda _:True)
    monkeypatch.setattr(rife,'get_video_info',lambda _:dict(fps=12,duration=1))
    monkeypatch.setattr(rife,'_detect_backends',lambda:dict(rife_cli=available,rife_torch=False,ffmpeg=True))
    monkeypatch.setattr(rife,'_interp_ffmpeg',lambda *_:pytest.fail('Unrequested fallback'))


def test_explicit_missing_rife_never_substituted(monkeypatch):
    setup(monkeypatch,False)
    with pytest.raises(RuntimeError,match='no FFmpeg substitute'):
        rife.interpolate('video.mp4',24,backend='rife_cli',output='unused.mp4')


def test_source_cannot_be_used_as_output(monkeypatch):
    setup(monkeypatch,True)
    with pytest.raises(ValueError,match='cannot be overwritten'):
        rife.interpolate('video.mp4',24,backend='rife_cli',output='video.mp4')


def test_explicit_rife_failure_is_not_ai_success(monkeypatch):
    setup(monkeypatch,True)
    def fail(*_):raise RuntimeError('model failed')
    monkeypatch.setattr(rife,'_interp_rife_cli',fail)
    with pytest.raises(RuntimeError,match='model failed'):
        rife.interpolate('video.mp4',24,backend='rife_cli',output='unused.mp4')


def test_cancelled_auto_rife_does_not_launch_fallback(monkeypatch):
    from opencut.core import neural_voice
    setup(monkeypatch,True)
    def fail(*_):raise RuntimeError('cancelled')
    monkeypatch.setattr(rife,'_interp_rife_cli',fail)
    monkeypatch.setattr(neural_voice,'_check_cancelled',fail)
    with pytest.raises(RuntimeError,match='cancelled'):
        rife.interpolate('video.mp4',24,backend='auto',output='unused.mp4')


def test_reassembly_keeps_audio_and_does_not_truncate_to_shorter_stream(monkeypatch):
    from opencut.core import neural_voice
    calls=[];monkeypatch.setattr(neural_voice,'_ffmpeg',lambda args:calls.append(args))
    rife._reassemble('frames',24,'source.mp4','result.mp4')
    command=calls[0]
    assert command[command.index('-c:a')+1]=='copy'
    assert '-shortest' not in command
    assert command[command.index('-framerate')+1]=='24'


def test_hard_cut_replaces_only_inserted_frame(tmp_path):
    source = [tmp_path / f'source{i}.png' for i in range(3)]
    result = [tmp_path / f'result{i}.png' for i in range(6)]
    for index, path in enumerate(source):
        path.write_bytes(bytes([index]))
    for path in result:
        path.write_bytes(b'generated')
    rife._hold_frames_at_cuts(source, result, [2])
    assert result[3].read_bytes() == source[1].read_bytes()
    assert all(path.read_bytes() == b'generated' for i, path in enumerate(result) if i != 3)


def test_same_palette_cut_requires_quiet_transitions_on_both_sides(tmp_path):
    cv2 = pytest.importorskip('cv2')
    import numpy as np

    left = np.zeros((36, 64, 3), dtype=np.uint8)
    left[:, :32] = 255
    right = np.flip(left, axis=1).copy()
    paths = [tmp_path / name for name in ('left.png', 'right.png')]
    for path, frame in zip(paths, (left, right)):
        path.write_bytes(cv2.imencode('.png', frame)[1].tobytes())
    a, b = paths
    assert rife._hard_cut_boundaries([a, a, b, b]) == [2]
    assert rife._hard_cut_boundaries([a, a, b, a, b, b]) == []
