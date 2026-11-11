"""Fetch one Arabic-specialized CTranslate2 candidate for isolated evaluation."""
import hashlib
import json
import os
from pathlib import Path
import sys
import urllib.request

REPO='Omar10lfc/whisper-small-arabic-ct2-int8'
REVISION='b17777cd7a2e5c50dc432c3b64990394d76a827d'
FILES={'config.json','model.bin','tokenizer.json','vocabulary.txt','vocabulary.json'}


def main():
    root=Path(__file__).resolve().parents[1];folder=root.parent/'arabic-asr-candidate';folder.mkdir(exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(folder/'profile'),HF_HOME=str(folder/'hub'),HF_HUB_DISABLE_XET='1',
        HF_HUB_DISABLE_IMPLICIT_TOKEN='1',HF_HUB_DOWNLOAD_TIMEOUT='45')
    sys.path.insert(0,str(root))
    from opencut.core.model_safety import safe_snapshot_download,require_immutable_hf_revision
    with urllib.request.urlopen(f'https://huggingface.co/api/models/{REPO}/revision/{REVISION}?blobs=true',timeout=45) as response:
        metadata=json.load(response)
    revision=require_immutable_hf_revision(metadata['sha'])
    if metadata.get('cardData',{}).get('license')!='apache-2.0':raise ValueError('Candidate license metadata changed; review before downloading')
    rows=[r for r in metadata['siblings'] if r['rfilename'] in FILES]
    if not {'config.json','model.bin','tokenizer.json'}.issubset({r['rfilename'] for r in rows}):raise ValueError('Missing CTranslate2 files')
    if sum(r.get('size',r.get('lfs',{}).get('size',0)) for r in rows)>400_000_000:raise ValueError('Candidate exceeds the bounded local evaluation size')
    model=folder/'model'
    safe_snapshot_download(REPO,revision=revision,local_dir=str(model),allow_patterns=[*FILES,'README.md','LICENSE*'],token=False)
    files=[]
    for row in rows:
        path=model/row['rfilename'];data=path.read_bytes();sha=hashlib.sha256(data).hexdigest()
        if row.get('lfs'):
            if sha!=row['lfs']['sha256']:raise ValueError('Candidate LFS checksum mismatch')
        elif row.get('blobId'):
            if hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()!=row['blobId']:raise ValueError('Candidate git blob checksum mismatch')
        else:raise ValueError('No upstream checksum for candidate file')
        files.append(dict(filename=path.name,sha256=sha,bytes=len(data)))
    result=dict(repo=REPO,revision=revision,license='apache-2.0',source=f'https://huggingface.co/{REPO}',
        model_path=str(model.resolve()),files=files,status='downloaded for evaluation; not a production default')
    (folder/'candidate-manifest.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Arabic candidate downloaded and checksummed at revision '+revision,flush=True)


if __name__=='__main__':main()
