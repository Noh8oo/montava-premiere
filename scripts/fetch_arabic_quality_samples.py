"""Acquire a bounded 12-recording Arabic evaluation set; no dataset code runs."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT.parent/'arabic-quality-2026-11-01'


def get(url,maximum):
    host=urllib.parse.urlparse(url)
    if host.scheme!='https' or host.hostname not in {'huggingface.co','datasets-server.huggingface.co'}:
        raise ValueError('Unexpected evaluation source')
    with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'OpenCut-Arabic-QA'}),timeout=45) as response:
        data=response.read(maximum+1)
    if len(data)>maximum:raise ValueError('Evaluation download exceeds bound')
    return data


def main():
    global WORK
    holdout='--holdout' in sys.argv
    if holdout:WORK=ROOT.parent/'arabic-quality-holdout-2026-11-01'
    WORK.mkdir(parents=True,exist_ok=True)
    fleurs=json.loads((ROOT.parent/'arabic-qa-fleurs/sources.json').read_text(encoding='utf-8'))
    if holdout:
        url='https://datasets-server.huggingface.co/rows?'+urllib.parse.urlencode(dict(dataset='google/fleurs',config='ar_eg',split='test',offset=3,length=3))
        fetched=[]
        for entry in json.loads(get(url,2_000_000))['rows']:
            row=entry['row'];index=entry['row_idx']
            path=WORK/f'fleurs-{index}.audio';data=get(row['audio'][0]['src'],5_000_000);path.write_bytes(data)
            fetched.append(dict(row_index=index,path=str(path),sha256=hashlib.sha256(data).hexdigest(),reference=row['transcription']))
        if len(fetched)!=3:raise ValueError('Missing holdout FLEURS samples')
        fleurs['samples']=fetched
    samples=[]
    for i,row in enumerate(fleurs['samples']):
        if hashlib.sha256(Path(row['path']).read_bytes()).hexdigest()!=row['sha256']:raise ValueError('FLEURS sample changed')
        samples.append(dict(id=f"fleurs-{row.get('row_index',i)}",path=row['path'],sha256=row['sha256'],reference=row['reference'],
            dataset='google/fleurs',source=fleurs['source'],license=fleurs['license'],attribution=fleurs['attribution'],
            group='read_msa',locale=fleurs['config'],environment='read_speech',word_boundary_reference=None))
    # Rows selected to cover three locale labels and three recording conditions.
    # Do not claim an independent, balanced dialect benchmark from nine queries.
    requested=[(0,'ar_eg'),(4000,'ar_eg'),(8000,'ar_eg'),
               (16000,'ar_x_gulf'),(20000,'ar_x_gulf'),(24000,'ar_x_gulf'),
               (28000,'ar_x_levant'),(32000,'ar_x_levant'),(36000,'ar_x_levant')]
    if holdout:requested=[(index+257,locale) for index,locale in requested]
    card=get('https://huggingface.co/datasets/google/svq/raw/main/README.md',1_000_000)
    if b'license: cc-by-4.0' not in card:raise ValueError('SVQ license metadata changed; review before acquisition')
    (WORK/'SVQ-Dataset-Card.md').write_bytes(card)
    for index,locale in requested:
        endpoint='https://datasets-server.huggingface.co/rows?'+urllib.parse.urlencode(dict(dataset='google/svq',config='audio',split='test',offset=index,length=1))
        entries=json.loads(get(endpoint,2_000_000))['rows']
        if len(entries)!=1 or entries[0]['row_idx']!=index:raise ValueError('Unexpected dataset row')
        row=entries[0]['row']
        if row['locale']!=locale or not row.get('transcript_truth') or not row.get('transcriptions/speech'):
            raise ValueError('Selected row does not have the expected locale and reference')
        url=row['waveform'][0]['src'];audio=get(url,5_000_000)
        if audio[:4]!=b'RIFF' or audio[8:12]!=b'WAVE':raise ValueError('Expected public PCM WAV sample')
        path=WORK/f'svq-{index}.wav';path.write_bytes(audio)
        revision=urllib.parse.urlparse(url).path.split('/--/')[1]
        samples.append(dict(id=f'svq-{index}',path=str(path),sha256=hashlib.sha256(audio).hexdigest(),
            reference=row['transcript_truth'],prompt=row['text'],dataset='google/svq',config='audio',split='test',row_index=index,
            viewer_revision=revision,source='https://huggingface.co/datasets/google/svq',license='CC-BY-4.0',
            attribution='Google, Simple Voice Questions (SVQ), 2.0.0; unmodified evaluation recordings',
            group=locale,locale=locale,environment=row['environment'],speaker_id=row['speaker_id'],
            salient_terms=row.get('topk_salient_terms'),salient_term_times=row.get('topk_salient_terms_timestamps'),
            word_boundary_reference=None))
        print('ACQUIRED',index,locale,row['environment'],len(audio),flush=True)
    (WORK/'sources.json').write_text(json.dumps(dict(samples=samples,
        scope='12 independent recordings: 3 FLEURS read-speech and 9 SVQ locale-labelled queries; no independent full-word boundary annotations',
        selection='Fixed rows across locale and environment; small convenience sample, not statistically representative',
        purpose='New-recording holdout; not used to choose initial decoder variants' if holdout else 'Initial diagnostic comparison',
        license_card_sha256=hashlib.sha256(card).hexdigest()),ensure_ascii=False,indent=2),encoding='utf-8')
    print('Saved 12-source evaluation manifest',flush=True)


if __name__=='__main__':main()
