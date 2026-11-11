"""Install only the model resources pinned in the shipped SHA256 manifest."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--check-only',action='store_true');args=parser.parse_args()
    root=Path(__file__).resolve().parents[2];cache=root/'.premiere-runtime/audio-models'
    manifest=json.loads((root/'third_party/audio-tools-assets.json').read_text(encoding='utf-8'))
    if not args.check_only:cache.mkdir(parents=True,exist_ok=True)
    for row in manifest['assets']:
        name=row['filename'];url=row['url'];parsed=urlparse(url)
        if Path(name).name!=name or parsed.scheme!='https' or parsed.hostname not in {'github.com','raw.githubusercontent.com'}:
            raise ValueError('Invalid pinned model resource')
        path=cache/name
        def valid(candidate):
            if not candidate.is_file() or candidate.stat().st_size!=row['bytes']:return False
            with candidate.open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()==row['sha256']
        if not valid(path):
            if args.check_only:raise RuntimeError('Missing or changed model resource: '+name)
            partial=path.with_suffix(path.suffix+'.part')
            try:
                with urlopen(url,timeout=120) as response,partial.open('wb') as output:
                    count=0
                    while chunk:=response.read(1024*1024):
                        count+=len(chunk)
                        if count>row['bytes']:raise RuntimeError('Model resource exceeds pinned size')
                        output.write(chunk)
                if not valid(partial):raise RuntimeError('Model resource SHA256 mismatch: '+name)
                partial.replace(path)
            finally:partial.unlink(missing_ok=True)
        print('Verified '+name,flush=True)


if __name__=='__main__':main()
