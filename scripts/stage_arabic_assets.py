"""Stage only the reviewed dependency closure and captured model bytes."""
import hashlib
import json
from pathlib import Path
import shutil

root=Path(__file__).resolve().parents[1];review=root.parent/'araspell-review'
manifest=json.loads((review/'provenance.json').read_text(encoding='utf-8'))
runtime_source={'LICENSE','araspellx/__init__.py','araspellx/data/__init__.py','araspellx/data/labels.py',
    'araspellx/eval/__init__.py','araspellx/eval/categories.py','araspellx/eval/metrics.py',
    'araspellx/text/__init__.py','araspellx/text/charset.py','araspellx/text/normalize.py'}
manifest['source_files']=[row for row in manifest['source_files'] if row['filename'] in runtime_source]
manifest['runtime_adapter']='NumPy CPU; reviewed Torch implementation used only to capture parity fixtures'
for key,source,target in [('source_files',review/'source',root/'third_party/araspellx'),
                         ('model_files',review/'model',root/'.premiere-runtime/arabic-models/AraSpellX')]:
    for row in manifest[key]:
        name=row['filename'];data=(source/name).read_bytes()
        assert hashlib.sha256(data).hexdigest()==row['sha256'],name
        path=target/name;path.parent.mkdir(parents=True,exist_ok=True)
        if path.exists() and path.read_bytes()!=data:raise ValueError('Existing asset differs: '+str(path))
        if not path.exists():shutil.copyfile(source/name,path)
(root/'third_party/arabic-proofreader-assets.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copyfile(review/'source/LICENSE',root/'third_party/licenses/AraSpellX-MIT.txt')
print('Reviewed AraSpellX source and safe tensor assets staged')
