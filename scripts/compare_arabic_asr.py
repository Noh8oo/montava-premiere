"""Compare two pinned local models on the same three attributed FLEURS clips."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time


def main():
    root=Path(__file__).resolve().parents[1];work=root.parent/'arabic-polish-qa';out=root.parents[1]/'outputs/Arabic-Polish-2026-10-30'
    out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),HF_HUB_OFFLINE='1',
        OPENCUT_FFMPEG_DIR=str(root.parent/'ffmpeg-test/winrar-extracted/ffmpeg-2026-10-15-git-afead44165-essentials_build/bin'))
    sys.path.insert(0,str(root))
    from opencut.core.captions import transcribe,transcription_result_to_dict
    from opencut.utils.config import CaptionConfig
    from opencut.core.transcript_quality import normalize,_metrics
    from opencut.core.asr_provenance import model_identity
    samples=json.loads((root.parent/'arabic-qa-fleurs/sources.json').read_text(encoding='utf-8'))['samples']
    results=[]
    for name in ['base','small']:
        model=root.parent/f'arabic-qa-{name}-model';files=[]
        for path in sorted(model.iterdir()):
            if path.is_file():
                with path.open('rb') as handle:digest=hashlib.file_digest(handle,'sha256').hexdigest()
                files.append(dict(filename=path.name,sha256=digest,bytes=path.stat().st_size))
        repo,revision=model_identity('faster-whisper',name);scores=[]
        for index,sample in enumerate(samples):
            began=time.monotonic()
            result=transcribe(str(work/f'ar-{index}.wav'),CaptionConfig(engine='faster-whisper',model=str(model),
                language='ar',word_timestamps=True,batched=False,hotwords=''),use_cache=False)
            elapsed=time.monotonic()-began
            payload=transcription_result_to_dict(result);path=out/f'comparison-{name}-{index}.json'
            path.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            hyp=' '.join(seg['text'] for seg in payload['segments'])
            strict=_metrics(normalize(sample['reference']),normalize(hyp))
            basic=_metrics(normalize(sample['reference'],True),normalize(hyp,True))
            scores.append(dict(id=sample['id'],seconds=round(elapsed,3),strict=strict,arabic_basic=basic,transcript=str(path)))
            print(f'PASS {name} sample {index}: Arabic basic WER={basic["wer"]:.3f}, seconds={elapsed:.2f}',flush=True)
        def aggregate(policy):
            reference=sum(s[policy]['reference_words'] for s in scores)
            errors=sum(sum(s[policy][key] for key in ['substitutions','deletions','insertions']) for s in scores)
            return dict(wer=errors/reference,errors=errors,reference_words=reference)
        results.append(dict(model=name,repo=repo,revision=revision,files=files,samples=scores,
            strict=aggregate('strict'),arabic_basic=aggregate('arabic_basic'),seconds=sum(s['seconds'] for s in scores)))
    (out/'ASR-Comparison.json').write_text(json.dumps(dict(models=results,
        scope='Three read-speech FLEURS ar_eg test clips; not a dialect or timing-accuracy benchmark',
        device='CPU fallback / int8; timings include model loading'),ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
