"""Verify settings isolation using a fresh process, before module imports."""
import json
import os
from pathlib import Path
import subprocess
import sys


def test_settings_respect_custom_home(tmp_path):
    home = tmp_path / "بيانات الأداة"
    env = dict(os.environ, OPENCUT_HOME=str(home))
    result = subprocess.run(
        [sys.executable, "-c", "from opencut.user_data import write_user_file, read_user_file; "
         "write_user_file('isolation-test.json', {'value': 42}); "
         "assert read_user_file('isolation-test.json')['value'] == 42"],
        cwd=Path(__file__).resolve().parents[1], env=env,
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads((home / 'isolation-test.json').read_text(encoding='utf-8')) == {'value': 42}


def test_explicit_ffmpeg_directory(monkeypatch, tmp_path):
    from opencut.helpers import _bundled_binary_path
    monkeypatch.setenv('OPENCUT_FFMPEG_DIR', str(tmp_path))
    for name in ('ffmpeg', 'ffprobe'):
        binary = tmp_path / (name + '.exe' if os.name == 'nt' else name)
        binary.write_bytes(b'fixture, never executed')
        binary.chmod(0o755)
        assert Path(_bundled_binary_path(name)) == binary


def test_server_log_uses_custom_home(tmp_path):
    home = tmp_path / 'logs-isolated'
    result = subprocess.run(
        [sys.executable, '-c', 'from opencut.server import LOG_DIR; '
         'from opencut.crash_reporter import OPENCUT_DIR; '
         'import os; assert LOG_DIR == OPENCUT_DIR == os.environ["OPENCUT_HOME"]'],
        cwd=Path(__file__).resolve().parents[1],
        env=dict(os.environ, OPENCUT_HOME=str(home)),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert (home / 'server.log').is_file()
