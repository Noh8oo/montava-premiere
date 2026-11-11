"""Freeze acquired wheel bytes and preserve dependency license evidence."""
import email
import hashlib
import json
from pathlib import Path
import re
import zipfile


def main():
    root=Path(__file__).resolve().parents[1];folder=root.parent/'arabic-tools-packages';rows=[];requirements=[]
    licenses=root/'third_party/licenses/arabic-tools';licenses.mkdir(parents=True,exist_ok=True)
    for path in sorted(folder.glob('*.whl')):
        with path.open('rb') as handle:digest=hashlib.file_digest(handle,'sha256').hexdigest()
        with zipfile.ZipFile(path) as archive:
            name=next(n for n in archive.namelist() if n.endswith('.dist-info/METADATA'))
            metadata=email.message_from_bytes(archive.read(name));package=metadata['Name'];version=metadata['Version']
            if package.lower() not in {'numpy','safetensors','rapidfuzz'}:continue
            texts=[n for n in archive.namelist() if '.dist-info/' in n and any(term in Path(n).name.lower() for term in ['license','copying','notice'])]
            for index,name in enumerate(texts):
                if archive.getinfo(name).file_size>2_000_000:raise ValueError('License unexpectedly large')
                target=licenses/(re.sub('[^A-Za-z0-9_.-]','_',package+'-'+version)+f'-{index}.txt')
                target.write_bytes(archive.read(name))
            rows.append(dict(name=package,version=version,wheel=path.name,sha256=digest,license=metadata.get('License-Expression') or metadata.get('License'),license_files=len(texts)))
            requirements.append(f'{package}=={version} --hash=sha256:{digest}')
    (root/'requirements-arabic-tools-windows-py311.lock').write_text('\n'.join(requirements)+'\n',encoding='utf-8')
    (root/'third_party/arabic-tools-dependencies.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    print('Frozen '+str(len(rows))+' wheel hashes and license evidence')


if __name__=='__main__':main()
