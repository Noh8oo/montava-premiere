"""Measure real Arabic ASR and caption preservation on a fixed 12-source set."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT.parent/'arabic-quality-2026-11-01'
OUT=ROOT.parents[1]/'outputs/Arabic-Quality-2026-11-01'
sys.path.insert(0,str(ROOT))
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))
os.environ['HF_HUB_OFFLINE']='1'


def main():
    import pysubs2
    from opencut.core import editing_toolkit as kit
    from opencut.core.captions import transcribe,transcription_result_to_dict,transcription_result_from_dict
    from opencut.utils.config import CaptionConfig
    from opencut.core.workflow_review import digest
    from opencut.core.transcript_quality import normalize,_metrics
    from opencut.core.subtitle_reader import load_subtitle_text
    from opencut.export.srt import export_srt,export_vtt
    from opencut.core.speech_activity import _review_ranges,preview_speech_cut,apply_speech_cut
    from opencut.core.open_editing_tools import import_subtitles
    from opencut.core.filmcraft_project_tools import _run
    from opencut.utils.media import probe
    manifest=json.loads((WORK/'sources.json').read_text(encoding='utf-8'))
    OUT.mkdir(parents=True,exist_ok=True)
    previous=None
    if '--reuse-transcripts' in sys.argv:
        previous=json.loads((OUT/'Arabic-Quality-Acceptance.json').read_text(encoding='utf-8'))
    report=dict(status='running',sources=str(WORK/'sources.json'),samples=[],checks=[],
        model='Existing Faster-Whisper small / CPU int8; no decoder changes in this batch',
        scope='Small locale-labelled/read-speech set; supplied reference accuracy, not a representative dialect benchmark',
        limitations=['No independent full-word boundary annotations or human listening acceptance',
            'ASR timestamps are checked for coverage, not independently proven accurate',
            'SVQ locale labels do not prove every sentence uses colloquial dialect'])
    def save():(OUT/'Arabic-Quality-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def check(name,**extra):report['checks'].append(dict(name=name,status='passed',**extra));save();print('PASS',name,flush=True)
    def content(text):return ''.join(text.split())
    model=ROOT.parent/'arabic-qa-small-model'
    report['model_files']=[dict(file=p.name,sha256=digest(p)) for p in sorted(model.iterdir()) if p.is_file()]
    if previous and previous['model_files']!=report['model_files']:raise ValueError('Model changed; rerun ASR')
    save()
    try:
        for index,sample in enumerate(manifest['samples']):
            assert digest(sample['path'])==sample['sha256']
            transcript=OUT/(sample['id']+'-transcript.json')
            began=time.monotonic()
            prior=next((s for s in previous['samples'] if s['id']==sample['id']),None) if previous else None
            if prior and transcript.is_file():
                payload=json.loads(transcript.read_text(encoding='utf-8'))
                result=transcription_result_from_dict(payload);elapsed=prior['asr_seconds']
            else:
                result=transcribe(sample['path'],CaptionConfig(engine='faster-whisper',model=str(model),language='ar',
                    word_timestamps=True,batched=False,hotwords=''),use_cache=False)
                payload=transcription_result_to_dict(result);elapsed=time.monotonic()-began
            transcript.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
            text=' '.join(seg.text.strip() for seg in result.segments)
            row=dict(id=sample['id'],group=sample['group'],environment=sample['environment'],
                reference=sample['reference'],hypothesis=text,transcript=str(transcript),asr_seconds=round(elapsed,3),
                strict=_metrics(normalize(sample['reference']),normalize(text)),
                arabic_basic=_metrics(normalize(sample['reference'],True),normalize(text,True)))
            for extension,writer in [('srt',export_srt),('vtt',export_vtt)]:
                target=OUT/(sample['id']+'-narrow.'+extension)
                writer(result,str(target),max_line_length=12,max_lines=2)
                captions=load_subtitle_text(target.read_text(encoding='utf-8'),extension)
                assert content(' '.join(e.plaintext for e in captions))==content(text),(sample['id'],extension,'text lost')
                assert all(len(e.plaintext.splitlines())<=2 for e in captions)
                assert all(e.end>e.start>=0 for e in captions),(sample['id'],'invalid exported duration')
                assert all(a.end<=b.start for a,b in zip(captions,captions[1:])),(sample['id'],'exported overlap')
            words=[dict(text=w['text'],start=w['start'],end=w['end']) for s in payload['segments'] for w in s.get('words',[])]
            invalid=[w for w in words if w['end']<=w['start']]
            valid=[w for w in words if w['end']>w['start']]
            row['nonpositive_word_times']=len(invalid)
            if valid:
                kit.validate_words(valid)
                duration=max(probe(sample['path']).duration,valid[-1]['end'])
                ranges,_,coverage=_review_ranges([[max(0,valid[0]['start']+.05),max(valid[0]['end']-.05,valid[0]['start']+.06)]],
                    valid,duration,24,.35)
                assert coverage['fully_kept_after']==len(valid)
                row['timestamp_coverage']=coverage
            report['samples'].append(row)
            check('caption_roundtrip_and_timestamp_guard_'+sample['id'],words=len(words),nonpositive_times=len(invalid))
            print('BASELINE',sample['group'],sample['id'],'WER',round(row['arabic_basic']['wer'],4),flush=True)
        groups={}
        for row in report['samples']:
            group=groups.setdefault(row['group'],dict(samples=0,reference_words=0,errors=0))
            metric=row['arabic_basic'];group['samples']+=1;group['reference_words']+=metric['reference_words']
            group['errors']+=sum(metric[k] for k in ['substitutions','deletions','insertions'])
        for group in groups.values():group['wer']=group['errors']/group['reference_words']
        report['baseline_by_group']=groups;save()
        # Actual speech -> VAD review -> native source cuts -> remapped captions.
        # Three locale-labelled clean samples; preserve source files throughout.
        for sample in [s for s in manifest['samples'] if s.get('environment')=='clean']:
            data=json.loads((OUT/(sample['id']+'-transcript.json')).read_text(encoding='utf-8'))
            words=[dict(text=w['text'],start=w['start']+1,end=w['end']+1) for s in data['segments'] for w in s.get('words',[]) if w['end']>w['start']]
            seconds=probe(sample['path']).duration+2;video=WORK/(sample['id']+'.mp4')
            kit._ffmpeg(['-f','lavfi','-i',f'color=c=0x17364d:s=640x360:r=24:d={seconds}',
                '-i',sample['path'],'-af','adelay=1000,apad=pad_dur=1','-c:v','libx264','-preset','fast',
                '-c:a','aac','-t',str(seconds),str(video)])
            reviewed=preview_speech_cut(str(video),str(OUT),words=words)
            edited=apply_speech_cut(reviewed['plan_path'],reviewed['plan_id'],str(OUT))
            assert edited['status']=='complete' and edited['decode_ok']
            project=WORK/(sample['id']+'-cuts.fcproj')
            process=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(WORK/'host-data'),
                '--save-as',str(project),'import',edited['source_xml_path']],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
            if process.returncode:raise RuntimeError((process.stderr or process.stdout)[-1500:])
            remapped=json.loads(Path(edited['transcript_path']).read_text(encoding='utf-8'))['words']
            captions=kit.write_word_captions(remapped,str(OUT),max_words=3)
            original=digest(project)
            imported=import_subtitles(str(project),str(WORK),captions['output_path'],font_pixels=32,language='ar')
            assert imported['verification_status']=='verified'
            movie=OUT/(sample['id']+'-FilmCraft.mp4')
            _run(imported['output_path'],WORK/'host-data','file.exportMedia',dict(path=str(movie),format='h264',wait=True,burnCaptions=True))
            kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
            assert abs(probe(str(movie)).duration-edited['duration'])<.15
            assert digest(project)==original and digest(sample['path'])==sample['sha256']
            preview=OUT/(sample['id']+'-FilmCraft.png')
            kit._ffmpeg(['-ss',str(captions['captions'][0]['start']+.1),'-i',str(movie),'-frames:v','1',str(preview)])
            check('native_reviewed_cuts_and_captions_'+sample['id'],movie=str(movie),project=imported['output_path'],
                preview=str(preview),max_timing_error_seconds=imported['max_timing_error_seconds'])
        assert all(digest(s['path'])==s['sha256'] for s in manifest['samples'])
        check('all_twelve_original_recordings_unchanged')
        report['status']='passed';save()
    except Exception as error:
        report.update(status='not_completed',error=str(error));save();raise


if __name__=='__main__':main()
