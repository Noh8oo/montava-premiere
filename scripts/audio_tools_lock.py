"""Capture the audited Windows CPython 3.11 CPU wheel set as a hash lock."""
from email.parser import BytesParser
import hashlib
from pathlib import Path
import zipfile

root=Path(__file__).resolve().parents[1]
wheels=root.parent/'audio-tools-packages/all'
rows=['# Isolated audio tools: Windows x64 / CPython 3.11 / CPU. Captured 2026-10-24.',
      '# Built auditok/srt wheels are permitted for offline installation; official source hashes permit rebuilding.']
for wheel in sorted(wheels.glob('*.whl')):
    with zipfile.ZipFile(wheel) as archive:
        metadata=BytesParser().parsebytes(archive.read(next(n for n in archive.namelist() if n.endswith('.dist-info/METADATA'))))
    name,version=metadata['Name'],metadata['Version']
    requirement=name+'=='+version
    if name.lower()=='torch':requirement='torch @ https://download-r2.pytorch.org/whl/cpu/'+wheel.name.replace('+','%2B')
    hashes=[hashlib.sha256(wheel.read_bytes()).hexdigest()]
    for source in wheels.glob(name.replace('-','_')+'-'+version+'.tar.gz'):hashes.append(hashlib.sha256(source.read_bytes()).hexdigest())
    rows.append(requirement+' '+' '.join('--hash=sha256:'+digest for digest in hashes))
(root/'requirements-audio-tools-windows-py311.lock').write_text('\n'.join(rows)+'\n',encoding='utf-8')
print('Captured',len(rows)-2,'pinned distributions')
