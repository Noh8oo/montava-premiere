"""Isolated, reference-blind decoder comparison; never changes the product default."""
import json
import os
from pathlib import Path
import sys
import time
import wave

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
WORK=ROOT.parent/'arabic-quality-2026-11-01'
OUT=ROOT.parents[1]/'outputs/Arabic-ASR-2026-11-01'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'comparison-profile'))
os.environ['HF_HUB_OFFLINE']='1'


def main():
    import numpy as np
    import psutil
    from faster_whisper import WhisperModel
    from opencut.core import editing_toolkit as kit
    from opencut.core.workflow_review import digest
    from opencut.core.transcript_quality import normalize,_metrics
    from opencut.core.captions import DECODER_COMPRESSION_RATIO_THRESHOLD,DECODER_NO_SPEECH_THRESHOLD
    samples=json.loads((WORK/'sources.json').read_text(encoding='utf-8'))['samples']
    old=json.loads((ROOT.parents[1]/'outputs/Arabic-Quality-2026-11-01/Arabic-Quality-Acceptance.json').read_text(encoding='utf-8'))
    OUT.mkdir(parents=True,exist_ok=True)
    models=[('small',ROOT.parent/'arabic-qa-small-model'),('small_arabic',ROOT.parent/'arabic-asr-candidate/model')]
    report=dict(status='running',scope='12 fixed convenience recordings; tuning evidence, not independent generalization',
        variants_chosen_before_scoring=['baseline_vad','full_audio','padded_full_audio'],models=[])
    def save():
        temporary=OUT/'Decoder-Comparison.partial.json'
        temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        temporary.replace(OUT/'Decoder-Comparison.json')
    audio=[]
    for sample in samples:
        assert digest(sample['path'])==sample['sha256']
        target=WORK/(sample['id']+'-comparison.wav')
        kit._ffmpeg(['-v','error','-i',sample['path'],'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(target)])
        with wave.open(str(target)) as f:pcm=np.frombuffer(f.readframes(f.getnframes()),'<i2').astype(np.float32)/32768
        audio.append(pcm)
    for name,path in models:
        row=dict(name=name,path=str(path),files=[dict(file=p.name,sha256=digest(p)) for p in sorted(path.iterdir()) if p.is_file()],variants=[])
        report['models'].append(row);save()
        model=WhisperModel(str(path),device='cpu',compute_type='int8',cpu_threads=4,num_workers=1)
        for variant in (report['variants_chosen_before_scoring'] if name=='small' else ['baseline_vad']):
            rows=[]
            for sample,pcm in zip(samples,audio):
                padding=.5 if variant=='padded_full_audio' else 0
                data=np.pad(pcm,(8000,8000)) if padding else pcm
                if name=='small' and variant=='baseline_vad':
                    previous=next(r for r in old['samples'] if r['id']==sample['id'])
                    payload=json.loads(Path(previous['transcript']).read_text(encoding='utf-8'))
                    words=[w for s in payload['segments'] for w in s['words']]
                    rows.append(dict(id=sample['id'],group=sample['group'],environment=sample['environment'],
                        hypothesis=previous['hypothesis'],seconds=0,recorded_product_seconds=previous['asr_seconds'],
                        cached_product_baseline=True,words=words,invalid_word_times=previous['nonpositive_word_times'],
                        arabic_basic=previous['arabic_basic']))
                    continue
                began=time.monotonic()
                iterator,_=model.transcribe(data,language='ar',task='transcribe',word_timestamps=True,
                    vad_filter=variant=='baseline_vad',compression_ratio_threshold=DECODER_COMPRESSION_RATIO_THRESHOLD,
                    no_speech_threshold=DECODER_NO_SPEECH_THRESHOLD,hotwords=None)
                segments=list(iterator);seconds=time.monotonic()-began
                hypothesis=' '.join(s.text.strip() for s in segments)
                words=[dict(text=w.word.strip(),start=round(max(0,w.start-padding),6),
                    end=round(min(len(pcm)/16000,max(0,w.end-padding)),6),confidence=w.probability) for s in segments for w in (s.words or [])]
                result=dict(id=sample['id'],group=sample['group'],environment=sample['environment'],hypothesis=hypothesis,
                    seconds=round(seconds,3),words=words,
                    invalid_word_times=int(sum(w['end']<=w['start'] or w['start']>w['end'] for w in words)),
                    arabic_basic=_metrics(normalize(sample['reference'],True),normalize(hypothesis,True)))
                if name=='small' and variant=='baseline_vad':
                    previous=next(r for r in old['samples'] if r['id']==sample['id'])
                    result['matches_previous_hypothesis']=hypothesis==previous['hypothesis']
                rows.append(result)
                print(name,variant,sample['id'],'WER',round(result['arabic_basic']['wer'],3),flush=True)
            groups={}
            for result in rows:
                group=groups.setdefault(result['group'],dict(words=0,errors=0))
                metric=result['arabic_basic'];group['words']+=metric['reference_words']
                group['errors']+=sum(metric[k] for k in ['substitutions','deletions','insertions'])
            for group in groups.values():group['wer']=group['errors']/group['words']
            row['variants'].append(dict(name=variant,samples=rows,groups=groups,
                wer=sum(g['errors'] for g in groups.values())/sum(g['words'] for g in groups.values()),
                seconds=round(sum(r['seconds'] for r in rows),3),
                process_private_mib=round(psutil.Process().memory_info().private/2**20,2)))
            save()
        del model
    report['status']='complete';save()


if __name__=='__main__':main()
