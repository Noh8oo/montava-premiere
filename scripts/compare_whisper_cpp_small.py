"""Evaluate pinned Small Q5 on the existing Arabic acceptance set, offline."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DEST = ROOT.parent / 'whisper-cpp-small-q5'
OUT = ROOT.parents[1] / 'outputs/Whisper-Small-Q5-2026-11-02'
os.environ.setdefault('OPENCUT_HOME', str(DEST / 'profile'))
os.environ.setdefault('OPENCUT_FFMPEG_DIR', str(next((ROOT.parent / 'ffmpeg-test/winrar-extracted').glob('*/bin'))))


def main():
    from opencut.core import editing_toolkit as kit
    from opencut.core.transcript_quality import normalize, _metrics
    from opencut.utils.media import probe
    from opencut.core.whisper_cpp_light import parse
    OUT.mkdir(parents=True, exist_ok=True)
    samples = json.loads((ROOT.parent / 'arabic-quality-2026-11-01/sources.json').read_text(encoding='utf-8'))['samples']
    baseline = json.loads((ROOT.parents[1] / 'outputs/Arabic-Quality-2026-11-01/Arabic-Quality-Acceptance.json').read_text(encoding='utf-8'))
    report = dict(status='running', engine='whisper.cpp v1.8.2 CPU Small Q5_1', samples=[],
        model_bytes=190085487, runtime_download_bytes=3832432,
        scope='Same 12 diagnostic recordings as Faster-Whisper small; small set, not representative dialect accuracy. CPU timings include per-clip model loading.',
        timing_scope='Backend word-sized segment estimates, not independently annotated speech boundaries',
        baseline_groups=baseline['baseline_by_group'])
    def save():
        (OUT / 'Comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    save()
    try:
        for sample in samples:
            ident=sample['id'];raw_path=OUT/(ident+'-raw.json');log_path=OUT/(ident+'-runtime.log')
            if hashlib.sha256(Path(sample['path']).read_bytes()).hexdigest()!=sample['sha256']:
                raise ValueError('Source digest changed')
            if not raw_path.exists():
                kit._ffmpeg(['-v','error','-i',sample['path'],'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(DEST/'input.wav')])
                began=time.monotonic()
                # Relative ASCII paths avoid legacy CRT Unicode path limitations.
                command=[str(DEST/'runtime/Release/whisper-cli.exe'),'-m','ggml-small-q5_1.bin','-f','input.wav',
                    '-l','ar','-ng','-t','4','-ojf','-of','result','-ml','1','-sow']
                with log_path.open('wb') as log:
                    subprocess.run(command,cwd=DEST,stdout=log,stderr=log,check=True,timeout=240,
                        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                elapsed=time.monotonic()-began
                raw_path.write_bytes((DEST/'result.json').read_bytes())
                (OUT/(ident+'-time.json')).write_text(json.dumps(dict(seconds=elapsed)),encoding='utf-8')
            elapsed=json.loads((OUT/(ident+'-time.json')).read_text())['seconds']
            raw=json.loads(raw_path.read_text(encoding='utf-8'));rows=[r for r in raw['transcription'] if r['text'].strip()]
            text=' '.join(r['text'].strip() for r in rows)
            words=[];issues=[];duration=probe(sample['path']).duration
            for row in rows:
                start=row['offsets']['from']/1000;end=row['offsets']['to']/1000
                entry=dict(text=row['text'].strip(),start=start,end=end)
                if len(entry['text'].split())!=1:issues.append('multiword_segment')
                if not 0<=start<end<=duration+.05:issues.append('invalid_word_time')
                if words and start<words[-1]['end']:issues.append('overlap')
                words.append(entry)
            payload=dict(text=text,words=words,segments=[dict(text=w['text'],start=w['start'],end=w['end'],words=[w]) for w in words],
                language='ar',duration=duration,engine='whisper.cpp',model='small-q5_1',
                human_review_required=True,timestamp_source='whisper.cpp word-sized segment estimates',cloud_used=False)
            (OUT/(ident+'-transcript.json')).write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            if not issues:kit.write_word_captions(words,str(OUT),max_words=3)
            prior=next(r for r in baseline['samples'] if r['id']==ident)
            record=dict(id=ident,group=sample['group'],hypothesis=text,reference=sample['reference'],seconds=round(elapsed,3),
                arabic_basic=_metrics(normalize(sample['reference'],True),normalize(text,True)),
                baseline_metric=prior['arabic_basic'],baseline_seconds=prior['asr_seconds'],timing_issues=issues)
            try:
                checked=parse(raw,duration)
                checked.update({k:v for k,v in payload.items() if k not in ('text','words','segments')})
                checked['timestamp_source']='whisper.cpp lexical spans or flagged native word rows; estimated, unaligned'
                (OUT/(ident+'-checked-transcript.json')).write_text(json.dumps(checked,ensure_ascii=False,indent=2),encoding='utf-8')
                record['adapter_word_times']='passed'
                record['point_token_review_words']=sum(w['timing_method']=='native_word_row_point_token_review' for w in checked['words'])
            except ValueError as error:
                record.update(adapter_word_times='rejected',adapter_timing_reason=str(error))
            report['samples'].append(record);save()
            print(ident,'WER',round(record['arabic_basic']['wer'],4),'seconds',round(elapsed,2),'timing_issues',issues,flush=True)
        groups={}
        for sample in report['samples']:
            group=groups.setdefault(sample['group'],dict(reference_words=0,errors=0))
            m=sample['arabic_basic'];group['reference_words']+=m['reference_words']
            group['errors']+=sum(m[k] for k in ['substitutions','insertions','deletions'])
        for g in groups.values():g['wer']=g['errors']/g['reference_words']
        errors=sum(g['errors'] for g in groups.values());count=sum(g['reference_words'] for g in groups.values())
        report.update(status='completed',groups=groups,overall_wer=errors/count,errors=errors,reference_words=count,
            seconds=sum(s['seconds'] for s in report['samples']),timing_issues=sum(len(s['timing_issues']) for s in report['samples']))
        report['adapter_timing_passed']=sum(s['adapter_word_times']=='passed' for s in report['samples'])
        report['adapter_timing_rejected']=[s['id'] for s in report['samples'] if s['adapter_word_times']=='rejected']
        report['baseline_overall_wer']=sum(s['baseline_metric'][k] for s in report['samples'] for k in ('insertions','deletions','substitutions'))/count
        report['baseline_total_seconds']=sum(s['baseline_seconds'] for s in report['samples'])
        report['selection']='Optional experimental backend; standard default unchanged because text quality and speed were not improved. Flagged native word rows handle point-token estimates; independent alignment still pending.'
        save();print('COMPLETE',report['overall_wer'],flush=True)
    except Exception as error:
        report.update(status='incomplete',error=str(error));save();raise


if __name__=='__main__':main()
