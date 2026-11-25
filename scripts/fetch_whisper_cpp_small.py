"""Download pinned upstream CPU runtime and multilingual Small Q5 weights."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT.parent / 'whisper-cpp-small-q5'
ASSETS = [
    ('runtime.zip', 'https://github.com/ggml-org/whisper.cpp/releases/download/v1.8.2/whisper-bin-x64.zip', 3832432,
     'b1514ebc099765e39fa37eb780b92a140a94c86bb0b3b3d98226b38825979732'),
    ('ggml-small-q5_1.bin', 'https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q5_1.bin', 190085487,
     'ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb'),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEST)
    dest = parser.parse_args().dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    records = []
    for name, url, size, sha in ASSETS:
        target = dest / name
        def valid():
            return target.is_file() and target.stat().st_size == size and hashlib.sha256(target.read_bytes()).hexdigest() == sha
        if not valid():
            temp = target.with_suffix('.partial')
            with urllib.request.urlopen(url, timeout=60) as response, temp.open('wb') as handle:
                count = 0
                while chunk := response.read(1024 * 1024):
                    count += len(chunk)
                    if count > size:
                        raise ValueError('Download exceeded pinned size')
                    handle.write(chunk)
            temp.replace(target)
        if not valid():
            raise ValueError('Upstream asset hash/size mismatch: ' + name)
        records.append(dict(name=name, source=url, bytes=size, sha256=sha))
        print('Verified', name, size, flush=True)
    runtime = dest / 'runtime'
    runtime.mkdir(exist_ok=True)
    with zipfile.ZipFile(dest / 'runtime.zip') as archive:
        if sum(x.file_size for x in archive.infolist()) > 50_000_000:
            raise ValueError('Unexpected archive expansion')
        for member in archive.infolist():
            path = (runtime / member.filename).resolve()
            if not path.is_relative_to(runtime.resolve()):
                raise ValueError('Invalid archive path')
        archive.extractall(runtime)
    (dest / 'manifest.json').write_text(json.dumps(dict(runtime_version='v1.8.2', model='small multilingual Q5_1',
        files=records, license='MIT; preserve upstream notices when distributing', status='candidate; acceptance pending'), indent=2), encoding='utf-8')
    print('Runtime files:', [str(p.relative_to(runtime)) for p in runtime.rglob('*') if p.is_file()], flush=True)


if __name__ == '__main__':
    main()
