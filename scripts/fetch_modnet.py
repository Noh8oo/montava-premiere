"""Fetch public author-linked MODNet ONNX weights; verify before installation."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[1];DEST=ROOT.parent/'modnet-review'
URL='https://drive.google.com/uc?export=download&id=1cgycTQlYXpTh26gB9FTnthE7AvruV8hd'
SHA='07c308cf0fc7e6e8b2065a12ed7fc07e1de8febb7dc7839d7b7f15dd66584df9'


def main():
    DEST.mkdir(exist_ok=True);path=DEST/'modnet.onnx'
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=SHA:
        with urllib.request.urlopen(URL,timeout=60) as response:
            if 'html' in response.headers.get('Content-Type',''):raise RuntimeError('Public model link did not return weights')
            raw=response.read(25_888_641)
        if len(raw)!=25888640 or hashlib.sha256(raw).hexdigest()!=SHA:raise RuntimeError('Model size/hash mismatch')
        temporary=DEST/'modnet.partial';temporary.write_bytes(raw);temporary.replace(path)
    with urllib.request.urlopen('https://raw.githubusercontent.com/ZHKKKe/MODNet/master/LICENSE',timeout=30) as response:
        license_text=response.read(30000).decode('utf-8')
    if not license_text.lstrip().startswith('Apache License'):raise RuntimeError('Unexpected upstream license')
    (DEST/'LICENSE-MODNet.txt').write_text(license_text,encoding='utf-8')
    (DEST/'source.json').write_text(json.dumps(dict(url=URL,bytes=25888640,sha256=SHA,
        source_documentation='https://github.com/ZHKKKe/MODNet/tree/master/onnx',license='Apache-2.0',
        export='Community ONNX export linked by original project'),indent=2),encoding='utf-8')
    print('Verified MODNet: 25,888,640 bytes; Apache license preserved')


if __name__=='__main__':main()
