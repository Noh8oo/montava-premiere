"""Download a pinned source dependency closure and safe tensor model for review."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import urllib.request

SOURCE_REVISION='d5d66c736b974c81215645468af40a5253c651e6'
MODEL_REVISION='c17b45bbecd80cc68c2d5e8907225949294d1ff0'


def fetch(url,limit=2_000_000):
    request=urllib.request.Request(url,headers={'User-Agent':'OpenCut-Arabic-Review'})
    with urllib.request.urlopen(request,timeout=45) as response:data=response.read(limit+1)
    if len(data)>limit:raise ValueError('Review resource exceeds size bound')
    return data


def main():
    root=Path(__file__).resolve().parents[1];folder=root.parent/'araspell-review';folder.mkdir(exist_ok=True)
    repo='mahmoudalrefaey/AraSpellX'
    commit=SOURCE_REVISION
    if not re.fullmatch('[a-f0-9]{40}',commit):raise ValueError('Invalid source revision')
    tree=json.loads(fetch(f'https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1'))['tree']
    available={r['path']:r for r in tree if r['type']=='blob'}
    pending=['araspellx/correct/corrector.py'];seen=set();rows=[];source=folder/'source'
    while pending:
        name=pending.pop()
        if name in seen:continue
        seen.add(name)
        if name not in available or available[name].get('size',0)>100_000:raise ValueError('Unexpected source dependency '+name)
        data=fetch(f'https://raw.githubusercontent.com/{repo}/{commit}/{name}',100_000)
        actual=hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()
        if actual!=available[name]['sha']:raise ValueError('Source checksum mismatch')
        path=source/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
        rows.append(dict(filename=name,sha256=hashlib.sha256(data).hexdigest()))
        for node in ast.walk(ast.parse(data)):
            if isinstance(node,ast.ImportFrom) and node.module and node.module.startswith('araspellx.'):
                pending.append(node.module.replace('.','/')+'.py')
        for parent in Path(name).parents:
            init=(parent/'__init__.py').as_posix()
            if init in available:pending.append(init)
    for name in ['LICENSE','pyproject.toml']:
        data=fetch(f'https://raw.githubusercontent.com/{repo}/{commit}/{name}',100_000)
        (source/name).write_bytes(data);rows.append(dict(filename=name,sha256=hashlib.sha256(data).hexdigest()))
    model_meta=json.loads(fetch(f'https://huggingface.co/api/models/{repo}/revision/{MODEL_REVISION}?blobs=true'))
    revision=model_meta['sha'];allowed=['config.json','model.safetensors','labels.json','calibration.json','README.md','LICENSE']
    os.environ.update(OPENCUT_HOME=str(folder/'profile'),HF_HOME=str(folder/'hub'),HF_HUB_DISABLE_XET='1',
        HF_HUB_DISABLE_IMPLICIT_TOKEN='1',HF_HUB_DOWNLOAD_TIMEOUT='45')
    sys.path.insert(0,str(root))
    from opencut.core.model_safety import safe_snapshot_download
    safe_snapshot_download(repo,revision=revision,local_dir=str(folder/'model'),allow_patterns=allowed,token=False)
    model_files=[]
    for row in model_meta['siblings']:
        if row['rfilename'] not in allowed:continue
        path=folder/'model'/row['rfilename'];data=path.read_bytes();sha=hashlib.sha256(data).hexdigest()
        expected=row.get('lfs',{}).get('sha256')
        if expected and sha!=expected:raise ValueError('Model checksum mismatch')
        if not expected and hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()!=row['blobId']:raise ValueError('Model metadata checksum mismatch')
        model_files.append(dict(filename=path.name,sha256=sha,bytes=len(data)))
    (folder/'provenance.json').write_text(json.dumps(dict(repo=repo,source_revision=commit,source_files=rows,
        model_revision=revision,model_files=model_files,license=model_meta.get('cardData',{}).get('license')),
        ensure_ascii=False,indent=2),encoding='utf-8')
    print('Source ready for review: '+str(len(rows))+' files; source '+commit+'; model '+revision,flush=True)


if __name__=='__main__':main()
