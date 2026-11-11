"""One-time provenance capture from the official package/model publishers."""
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / '.premiere-runtime/audio-models'
RESOURCES = {
    'download_checks.json': 'https://raw.githubusercontent.com/TRvlvr/application_data/main/filelists/download_checks.json',
    'mdx_model_data.json': 'https://raw.githubusercontent.com/TRvlvr/application_data/main/mdx_model_data/model_data_new.json',
    'vr_model_data.json': 'https://raw.githubusercontent.com/TRvlvr/application_data/main/vr_model_data/model_data_new.json',
    'UVR-MDX-NET-Inst_HQ_3.onnx': 'https://github.com/TRvlvr/model_repo/releases/download/all_public_uvr_models/UVR-MDX-NET-Inst_HQ_3.onnx',
}


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen('https://api.github.com/repos/TRvlvr/application_data/commits/main',timeout=30) as response:
        revision=json.load(response)['sha']
    if len(revision)!=40 or any(c not in '0123456789abcdef' for c in revision):raise RuntimeError('Invalid metadata revision')
    records=[]
    for name,url in RESOURCES.items():
        if 'raw.githubusercontent.com/TRvlvr/application_data/main/' in url:
            url=url.replace('/main/','/'+revision+'/')
        path=CACHE/name
        if not path.exists():
            partial=path.with_suffix(path.suffix+'.part')
            with urllib.request.urlopen(url,timeout=120) as response, partial.open('wb') as output:
                count=0
                while chunk:=response.read(1024*1024):
                    count+=len(chunk)
                    if count>200_000_000:raise RuntimeError('Model resource too large')
                    output.write(chunk)
            partial.replace(path)
        records.append(dict(filename=name,url=url,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),bytes=path.stat().st_size))
        if name.endswith('.json'):
            with urllib.request.urlopen(url,timeout=30) as response:remote=response.read(2_000_000)
            if hashlib.sha256(remote).hexdigest()!=records[-1]['sha256']:raise RuntimeError('Pinned metadata revision differs from downloaded data')
        print(name,path.stat().st_size,flush=True)
    model=(CACHE/'UVR-MDX-NET-Inst_HQ_3.onnx').read_bytes()
    # UVR identifies model parameters by MD5 of its last 10000 KiB.
    digest=hashlib.md5(model[-10000*1024:]).hexdigest()
    params=json.loads((CACHE/'mdx_model_data.json').read_text(encoding='utf-8'))
    if digest not in params:raise RuntimeError('Model hash has no official UVR parameters')
    document=dict(captured='2026-10-24',model='UVR-MDX-NET-Inst_HQ_3.onnx',
                  uvr_parameter_hash=digest,parameters=params[digest],assets=records,
                  credits='Audio Separator by Nomad Karaoke; UVR by Anjok07 and auFR33')
    (ROOT/'third_party/audio-tools-assets.json').write_text(json.dumps(document,indent=2)+'\n',encoding='utf-8')
    wheels=ROOT.parent/'audio-tools-packages'
    expected={'ffsubsync':'a312ea5d3c7e3e15a13565b2327022e2568ed6f12104b3ecf940ec4566d9ab4e',
              'audio_separator':'0709bc45b7d1a0672d822acb975dff0a6b7abd13c8581e03bdb11a48becac87b'}
    for stem,digest in expected.items():
        wheel=next(wheels.glob(stem+'-*.whl'))
        if hashlib.sha256(wheel.read_bytes()).hexdigest()!=digest:raise RuntimeError('Package SHA256 mismatch')
        with zipfile.ZipFile(wheel) as archive:
            entry=next(n for n in archive.namelist() if '.dist-info/' in n and n.rsplit('/',1)[-1].upper()=='LICENSE')
            (ROOT/'third_party/licenses'/(wheel.name.split('-')[0]+'-'+wheel.name.split('-')[1]+'.txt')).write_bytes(archive.read(entry))
    with urllib.request.urlopen('https://raw.githubusercontent.com/Anjok07/ultimatevocalremovergui/master/README.md',timeout=30) as response:
        readme=response.read(100000).decode('utf-8')
    notice=readme.split('## License',1)[1].split('## Contributing',1)[0]
    (ROOT/'third_party/licenses/UVR-NOTICE.txt').write_text(
        'UVR model credit and upstream license notice\nSource: https://github.com/Anjok07/ultimatevocalremovergui\n'
        'UVR core developers: Anjok07 and auFR33.\n\n'+notice,encoding='utf-8')
    print('Official model identity and package licenses captured',flush=True)


if __name__=='__main__':main()
