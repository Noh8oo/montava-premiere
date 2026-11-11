"""Check the lightweight backend against captured Torch reference outputs."""
import json
import os
from pathlib import Path
import sys

root=Path(__file__).resolve().parents[1]
os.environ.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='2');sys.path.insert(0,str(root));sys.path.insert(0,str(root/'third_party/araspellx'))
from opencut.tools.install_arabic_assets import verify,MODEL
from opencut.tools.araspell_numpy import corrections
verify();golden=json.loads((root/'tests/fixtures/araspell-torch-reference.json').read_text(encoding='utf-8'))
for row in golden:
    actual=corrections(row['input'],MODEL);expected=row['corrections']
    assert len(actual)==len(expected),(row['input'],actual,expected)
    for a,b in zip(actual,expected):
        assert all(a[key]==b[key] for key in ['start','end','original','replacement','category']),(a,b)
        assert abs(a['confidence']-b['confidence'])<1e-5,(a,b)
assert 'torch' not in sys.modules and 'transformers' not in sys.modules
print(f'PASS NumPy matches captured Torch correction spans, labels and calibrated confidence on {len(golden)} reference cases; no Torch imported')
