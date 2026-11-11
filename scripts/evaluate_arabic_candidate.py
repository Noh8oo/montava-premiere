"""Compare the Arabic-specific candidate against the current small model."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import wave


def main():
    root=Path(__file__).resolve().parents[1];work=root.parent/'arabic-asr-candidate';out=root.parents[1]/'outputs/Arabic-ASR-Candidate-2026-10-30'
    out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),HF_HUB_OFFLINE='1',
        OPENCUT_FFMPEG_DIR=str(root.parent/'ffmpeg-test/winrar-extracted/ffmpeg-2026-10-15-git-afead44165-essentials_build/bin'))
    sys.path.insert(0,str(root))
    from opencut.core.captions import transcribe,transcription_result_to_dict
    from opencut.core.transcript_quality import normalize,_metrics
    from opencut.core.editing_toolkit import validate_words
    from opencut.utils.config import CaptionConfig
    candidate=json.loads((work/'candidate-manifest.json').read_text(encoding='utf-8'))
    for row in candidate['files']:
        with (Path(candidate['model_path'])/row['filename']).open('rb') as handle:
            assert hashlib.file_digest(handle,'sha256').hexdigest()==row['sha256']
    dataset=json.loads((root.parent/'arabic-qa-fleurs/sources.json').read_text(encoding='utf-8'))
    report=dict(dataset=dataset['source'],license=dataset['license'],attribution=dataset['attribution'],candidate=candidate,
        scope='Three Arabic read-speech clips; not a dialect benchmark. Word timings have no independent manual reference.',models=[])
    def save(): (out/'Candidate-Comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    for name,folder in [('small',root.parent/'arabic-qa-small-model'),('small-arabic-int8',Path(candidate['model_path']))]:
        scores=[]
        for index,sample in enumerate(dataset['samples']):
            pcm=root.parent/'arabic-polish-qa'/f'ar-{index}.wav'
            began=time.monotonic()
            result=transcribe(str(pcm),CaptionConfig(engine='faster-whisper',model=str(folder),language='ar',
                word_timestamps=True,batched=False,hotwords=''),use_cache=False)
            elapsed=time.monotonic()-began;payload=transcription_result_to_dict(result)
            path=out/f'{name}-{index}.json';path.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            hypothesis=' '.join(s['text'] for s in payload['segments'])
            words=[w for s in payload['segments'] for w in s['words']]
            error=None
            try:validate_words(words)
            except ValueError as exc:error=str(exc)
            strict=_metrics(normalize(sample['reference']),normalize(hypothesis))
            basic=_metrics(normalize(sample['reference'],True),normalize(hypothesis,True))
            scores.append(dict(id=sample['id'],seconds=round(elapsed,3),strict=strict,arabic_basic=basic,
                word_count=len(words),word_timing_validation_error=error,transcript=str(path)))
            print(f'PASS {name} clip {index}: WER={basic["wer"]:.3f}; words={len(words)}; timing_error={error}',flush=True)
        silence=work/'silence.wav'
        with wave.open(str(silence),'wb') as handle:
            handle.setnchannels(1);handle.setsampwidth(2);handle.setframerate(16000);handle.writeframes(b'\0\0'*32000)
        empty=transcribe(str(silence),CaptionConfig(engine='faster-whisper',model=str(folder),language='ar',
            word_timestamps=True,batched=False,hotwords=''),use_cache=False)
        def aggregate(policy):
            reference=sum(s[policy]['reference_words'] for s in scores)
            errors=sum(sum(s[policy][k] for k in ['substitutions','deletions','insertions']) for s in scores)
            return dict(wer=errors/reference,errors=errors,reference_words=reference)
        report['models'].append(dict(model=name,samples=scores,strict=aggregate('strict'),arabic_basic=aggregate('arabic_basic'),
            seconds=round(sum(s['seconds'] for s in scores),3),silence_text=empty.text,
            usable_word_timestamps=all(not s['word_timing_validation_error'] for s in scores)))
        save()
    baseline,arabic=report['models']
    report['candidate_improved_on_this_sample']=(arabic['arabic_basic']['wer']<baseline['arabic_basic']['wer'] and
        arabic['usable_word_timestamps'] and not arabic['silence_text'].strip())
    save();print('Candidate improved on this sample: '+str(report['candidate_improved_on_this_sample']),flush=True)


if __name__=='__main__':main()
