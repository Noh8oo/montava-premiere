"""Capture small official packages and vendor only the required Three.js modules."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen
import zipfile

ROOT=Path(__file__).resolve().parents[1]
PACKAGES=[
    ('jiwer-4.0.0-py3-none-any.whl','https://files.pythonhosted.org/packages/69/c9/172c525330c739a068c01050759a6f855ce16212db10a0359e690a03ac48/jiwer-4.0.0-py3-none-any.whl','7efaf0bd336b095d99ddef9dd67e1ee829d75d58aa2a81d9639870b01d6d95ea'),
    ('rapidfuzz-3.14.6-cp311-cp311-win_amd64.whl','https://files.pythonhosted.org/packages/41/72/638db21d63041ba17c4ed482a8cd1fe6dc4d90bc84b2a28aaccc2611ff84/rapidfuzz-3.14.6-cp311-cp311-win_amd64.whl','737a57cbca3e5c16decac86e205727bcd4b99c52f77c48bb44123078c5cd9a7a'),
]


def main():
    packages=ROOT.parent/'polish-packages';packages.mkdir(exist_ok=True)
    sources=[]
    for name,url,digest in PACKAGES:
        with urlopen(url,timeout=30) as response:payload=response.read(10_000_000)
        if hashlib.sha256(payload).hexdigest()!=digest:raise RuntimeError('Package SHA256 mismatch')
        path=packages/name;path.write_bytes(payload)
        with zipfile.ZipFile(path) as archive:
            entry=next(n for n in archive.namelist() if '.dist-info/' in n and n.rsplit('/',1)[-1].lower() in {'license','license.txt'})
            (ROOT/'third_party/licenses'/(name.split('-')[0]+'-'+name.split('-')[1]+'.txt')).write_bytes(archive.read(entry))
        sources.append(dict(filename=name,url=url,sha256=digest))
    url='https://registry.npmjs.org/three/-/three-0.186.1.tgz'
    with urlopen(url,timeout=45) as response:payload=response.read(20_000_000)
    expected='blFeqb49wRCSGUGj7gtpfnSGHy2lwDk94RhUmS1c/hTby70kvChbWpkJ4Pm1390LqzzvTmzgXKHPEafJwCb8jA=='
    if base64.b64encode(hashlib.sha512(payload).digest()).decode()!=expected:raise RuntimeError('Three.js npm integrity mismatch')
    archive_path=packages/'three-0.186.1.tgz';archive_path.write_bytes(payload)
    vendor=ROOT/'third_party/threejs';vendor.mkdir(exist_ok=True)
    files=[]
    with tarfile.open(archive_path,'r:gz') as archive:
        for member,name in [('package/build/three.module.js','three.module.js'),
                            ('package/build/three.core.js','three.core.js'),('package/LICENSE','LICENSE')]:
            data=archive.extractfile(member).read();(vendor/name).write_bytes(data)
            files.append(dict(filename=name,sha256=hashlib.sha256(data).hexdigest()))
    (ROOT/'third_party/licenses/three-0.186.1.txt').write_bytes((vendor/'LICENSE').read_bytes())
    spec=importlib.util.find_spec('faster_whisper');assets=Path(spec.origin).parent/'assets'
    models=[dict(filename=p.name,sha256=hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(assets.glob('silero_*_v5.onnx'))]
    if len(models)!=2:raise RuntimeError('Expected the installed Silero v5 encoder/decoder pair')
    with urlopen('https://raw.githubusercontent.com/snakers4/silero-vad/master/LICENSE',timeout=30) as response:
        (ROOT/'third_party/licenses/Silero-VAD-MIT.txt').write_bytes(response.read(100000))
    record=dict(captured='2026-10-24',python_packages=sources,
                three=dict(version='0.186.1',url=url,sha256=hashlib.sha256(payload).hexdigest(),files=files),
                silero=dict(provider='faster-whisper 1.1.1 bundled Silero v5',files=models))
    (ROOT/'third_party/polish-tools-sources.json').write_text(json.dumps(record,indent=2)+'\n',encoding='utf-8')
    print('Verified JiWER, RapidFuzz, Three.js and the existing Silero model pair')


if __name__=='__main__':main()
