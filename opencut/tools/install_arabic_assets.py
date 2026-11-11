"""Explicit acquisition / offline verification of pinned AraSpellX assets."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT=Path(__file__).resolve().parents[2]
MODEL=ROOT/'.premiere-runtime/arabic-models/AraSpellX'


def verify():
    manifest=json.loads((ROOT/'third_party/arabic-proofreader-assets.json').read_text(encoding='utf-8'))
    for folder,key in [(ROOT/'third_party/araspellx','source_files'),(MODEL,'model_files')]:
        for row in manifest[key]:
            name=row['filename']
            if Path(name).is_absolute() or '..' in Path(name).parts:raise ValueError('Invalid asset path')
            with (folder/name).open('rb') as handle:actual=hashlib.file_digest(handle,'sha256').hexdigest()
            if actual!=row['sha256']:raise RuntimeError('Arabic proofreader asset changed: '+name)
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--check-only',action='store_true');args=parser.parse_args()
    data=json.loads((ROOT/'third_party/arabic-proofreader-assets.json').read_text(encoding='utf-8'))
    if not args.check_only:
        MODEL.mkdir(parents=True,exist_ok=True)
        for row in data['model_files']:
            path=MODEL/row['filename']
            if path.is_file():continue
            url=f"https://huggingface.co/{data['repo']}/resolve/{data['model_revision']}/{row['filename']}"
            with urllib.request.urlopen(url,timeout=60) as response:payload=response.read(row['bytes']+1)
            if len(payload)!=row['bytes'] or hashlib.sha256(payload).hexdigest()!=row['sha256']:raise RuntimeError('Model checksum mismatch')
            path.write_bytes(payload)
    verify();print('Pinned Arabic proofreader source and model hashes verified')


if __name__=='__main__':main()
