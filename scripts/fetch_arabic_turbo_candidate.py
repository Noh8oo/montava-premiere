"""Acquire one pinned, bounded CT2 turbo candidate without a duplicate Hub cache."""
import hashlib
import json
from pathlib import Path
import shutil
import urllib.request

REPO='dropbox-dash/faster-whisper-large-v3-turbo'
REVISION='0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf'
ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT.parent/'arabic-asr-turbo-review'
FILES={'config.json','model.bin','tokenizer.json','preprocessor_config.json','vocabulary.json','vocabulary.txt','README.md'}


def main():
    with urllib.request.urlopen(f'https://huggingface.co/api/models/{REPO}/revision/{REVISION}?blobs=true',timeout=45) as response:
        metadata=json.load(response)
    if metadata['sha']!=REVISION or metadata.get('cardData',{}).get('license')!='mit' or metadata.get('gated'):
        raise ValueError('Model identity or public license/access metadata changed')
    rows=[r for r in metadata['siblings'] if r['rfilename'] in FILES]
    if not {'config.json','model.bin','tokenizer.json'}.issubset({r['rfilename'] for r in rows}):raise ValueError('Missing model assets')
    size=sum(r.get('size',r.get('lfs',{}).get('size',0)) for r in rows)
    if size>1_800_000_000:raise ValueError('Candidate exceeds the 1.8 GB evaluation bound')
    model=FOLDER/'model';model.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(FOLDER).free<size+1_800_000_000:raise ValueError('Insufficient disk reserve for optional model evaluation')
    verified=[]
    for row in rows:
        name=row['rfilename'];target=model/name;partial=model/(name+'.partial')
        expected=row.get('size',row.get('lfs',{}).get('size',0))
        def valid(path):
            if not path.is_file() or path.stat().st_size!=expected:return False
            with path.open('rb') as f:
                sha=hashlib.file_digest(f,'sha256').hexdigest()
            if row.get('lfs'):return sha==row['lfs']['sha256']
            data=path.read_bytes()
            return hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==row['blobId']
        if not valid(target):
            with urllib.request.urlopen(f'https://huggingface.co/{REPO}/resolve/{REVISION}/{name}',timeout=60) as response,partial.open('wb') as output:
                total=0;last=0
                while chunk:=response.read(1024*1024):
                    total+=len(chunk)
                    if total>expected:raise ValueError('Download exceeded declared size')
                    output.write(chunk)
                    if total-last>=128*1024**2:
                        print(name,round(total/2**20),'MiB',flush=True);last=total
            if not valid(partial):raise ValueError('Candidate checksum mismatch: '+name)
            partial.replace(target)
        with target.open('rb') as f:sha=hashlib.file_digest(f,'sha256').hexdigest()
        verified.append(dict(file=name,bytes=expected,sha256=sha))
        print('VERIFIED',name,flush=True)
    (FOLDER/'candidate-manifest.json').write_text(json.dumps(dict(repo=REPO,revision=REVISION,license='mit',files=verified,
        model_path=str(model),status='Isolated evaluation candidate; not installed as the product default'),indent=2),encoding='utf-8')


if __name__=='__main__':main()
