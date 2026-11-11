"""Acquire three public CC-BY-4.0 FLEURS evaluation clips, without datasets code."""
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request


def get(url,limit):
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'OpenCut-local-QA'}),timeout=60) as response:
        data=response.read(limit+1)
    if len(data)>limit:raise ValueError('Public QA download exceeds size bound')
    return data


def main():
    folder=Path(__file__).resolve().parents[2]/'arabic-qa-fleurs';folder.mkdir(exist_ok=True)
    endpoint='https://datasets-server.huggingface.co/rows?dataset=google%2Ffleurs&config=ar_eg&split=test&offset=0&length=3'
    rows=json.loads(get(endpoint,2_000_000))['rows'];samples=[]
    for entry in rows:
        row=entry['row'];audio=row['audio']
        if not isinstance(audio,list) or not audio:raise ValueError('Unexpected public dataset audio metadata')
        url=audio[0]['src'];parsed=urllib.parse.urlparse(url)
        if parsed.scheme!='https' or parsed.hostname not in {'datasets-server.huggingface.co','huggingface.co'}:raise ValueError('Unexpected audio host')
        path=folder/f"fleurs-ar-eg-test-{entry['row_idx']}.audio";payload=get(url,5_000_000);path.write_bytes(payload)
        samples.append(dict(row_index=entry['row_idx'],id=row['id'],path=str(path.resolve()),
            sha256=hashlib.sha256(payload).hexdigest(),reference=row['transcription'],raw_reference=row['raw_transcription']))
    metadata=dict(dataset='google/fleurs',config='ar_eg',split='test',acquired='2026-10-30',
        source='https://huggingface.co/datasets/google/fleurs',license='CC-BY-4.0',
        attribution='FLEURS: Few-shot Learning Evaluation of Universal Representations of Speech, Google, Conneau et al. (2022)',
        modifications='Unmodified downloaded samples; later test variants must be identified separately',samples=samples)
    (folder/'sources.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'Downloaded {len(samples)} bounded public Arabic evaluation samples with attribution and SHA256')


if __name__=='__main__':main()
