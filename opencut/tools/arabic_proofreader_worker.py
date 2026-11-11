"""Local-only CPU inference in the optional Arabic virtual environment."""
import json
import os
from pathlib import Path
import sys


def main():
    root=Path(__file__).resolve().parents[2];sys.path.insert(0,str(root))
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',OMP_NUM_THREADS='2',MKL_NUM_THREADS='2',
        OPENBLAS_NUM_THREADS='1',NUMEXPR_NUM_THREADS='1')
    from opencut.tools.install_arabic_assets import verify,MODEL
    identity=verify()
    task=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    if not isinstance(task.get('text'),str) or not 1<=len(task['text'])<=12000:raise ValueError('Invalid proofreader input')
    import socket
    def no_network(*a,**kw):raise RuntimeError('Arabic proofreader inference is offline')
    socket.socket.connect=no_network;socket.create_connection=no_network
    sys.path.insert(0,str(root/'third_party/araspellx'))
    from opencut.tools.araspell_numpy import corrections
    result=corrections(task['text'],MODEL)
    if 'torch' in sys.modules or 'transformers' in sys.modules:raise RuntimeError('Unexpected heavy runtime imported')
    Path(sys.argv[2]).write_text(json.dumps(dict(engine='AraSpellX',source_revision=identity['source_revision'],
        model_revision=identity['model_revision'],backend='NumPy CPU',corrections=result),ensure_ascii=False),encoding='utf-8')


if __name__=='__main__':
    try:main()
    except Exception as error:
        Path(sys.argv[2]).write_text(json.dumps(dict(error=str(error)),ensure_ascii=False),encoding='utf-8');raise
