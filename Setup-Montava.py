"""Install the bundled Montava CEP panel for the current Windows user."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
import time

ROOT = Path(__file__).resolve().parent
MARKER = ".montava-installed"


def main():
    parser = argparse.ArgumentParser(description='Montava panel setup')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--remove', action='store_true')
    args = parser.parse_args()
    target = Path(os.environ['APPDATA']) / 'Adobe/CEP/extensions/com.opencut.panel'
    if target.is_symlink() or target.is_junction():
        raise RuntimeError('The extension destination must not be a link or junction')
    if args.remove:
        if not target.exists():
            print('No Montava CEP panel to remove. FilmCraft mode is portable.')
        elif not (target / MARKER).is_file():
            raise RuntimeError('This panel was not installed by this version of Montava Setup.')
        else:
            recovery = Path(os.environ['LOCALAPPDATA']) / 'Montava/backups'
            recovery.mkdir(parents=True, exist_ok=True)
            retired = recovery / f'removed-{time.time_ns()}'
            shutil.move(str(target), str(retired))
            print('Montava panel removed from the Extensions menu. Restart the editor.')
            print(f'Recovery copy: {retired}')
        print('Project files, service settings and shared CEP development settings were kept.')
        return
    panel = ROOT / 'extension/com.opencut.panel'
    required = ['CSXS/manifest.xml', 'client/dist/index.html', 'client/dist/opencut-panel.js']
    for name in required:
        if not (panel / name).is_file():
            raise RuntimeError('Incomplete Montava package: ' + name)
    for name in ['runtime/python/python.exe', 'runtime/ffmpeg/bin/ffmpeg.exe', 'runtime/ffmpeg/bin/ffprobe.exe']:
        if not (ROOT / name).is_file():
            raise RuntimeError('Missing bundled component: ' + name)
    if args.dry_run:
        print(json.dumps(dict(status='validated',target=str(target),registry='CEP unsigned-panel development mode'),ensure_ascii=True))
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    with tempfile.TemporaryDirectory(prefix='montava-setup-', dir=target.parent) as temporary:
        prepared = Path(temporary) / 'com.opencut.panel'
        shutil.copytree(panel, prepared)
        (prepared / MARKER).touch()
        if target.exists():
            backup_root = Path(os.environ['LOCALAPPDATA']) / 'Montava/backups'
            backup_root.mkdir(parents=True, exist_ok=True)
            backup = backup_root / str(time.time_ns())
            shutil.move(str(target),str(backup))
        try:
            shutil.move(str(prepared),str(target))
        except Exception:
            if backup is not None:
                shutil.move(str(backup),str(target))
            raise
    import winreg
    for version in range(9, 13):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, 'Software\\Adobe\\CSXS.' + str(version)) as key:
            winreg.SetValueEx(key,'PlayerDebugMode',0,winreg.REG_SZ,'1')
    print('Montava installed for this Windows user.')
    print('The launcher will now start the service. Open Premiere > Window > Extensions > Montava.')
    print('Restart Premiere if the panel is not listed.')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Montava setup failed: ' + str(error))
        raise SystemExit(1)
