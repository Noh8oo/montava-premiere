"""Small, reproducible Arabic QA: real ASR, cut coverage and native FilmCraft captions."""
import hashlib
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--model',choices=['base','small'],default='small')
    name=parser.parse_args().model
    root=Path(__file__).resolve().parents[1];work=root.parent/'arabic-polish-qa'
    out=root.parents[1]/'outputs/Arabic-Polish-2026-10-30'
    work.mkdir(exist_ok=True);out.mkdir(exist_ok=True)
    os.environ.update(PYTHONUTF8='1',OPENCUT_HOME=str(work/'profile'),HF_HUB_OFFLINE='1',
        OPENCUT_FFMPEG_DIR=str(root.parent/'ffmpeg-test/winrar-extracted/ffmpeg-2026-10-15-git-afead44165-essentials_build/bin'))
    sys.path.insert(0,str(root))
    from opencut.core import editing_toolkit as kit
    from opencut.core.captions import transcribe,transcription_result_to_dict
    from opencut.utils.config import CaptionConfig
    from opencut.utils.media import probe
    from opencut.core.transcript_quality import compare_transcripts
    from opencut.core.speech_activity import preview_speech_cut,apply_speech_cut
    from opencut.core.open_editing_tools import import_subtitles
    from opencut.core.filmcraft_graphics import active_sequence,TPS
    from opencut.core.filmcraft_project_tools import _load,_run
    metadata=json.loads((root.parent/'arabic-qa-fleurs/sources.json').read_text(encoding='utf-8'))
    report=dict(dataset=metadata['source'],license=metadata['license'],attribution=metadata['attribution'],
        model=f'Faster-Whisper {name} / CPU int8',samples=[],checks=[],
        limitations=['Three read-speech clips are not a dialect benchmark',
            'Word protection measures coverage of ASR timestamps, not independently annotated word-boundary recall',
            'Quiet audio is a derived test variant, not a naturally recorded quiet speaker'])
    def save(): (out/'Arabic-Polish-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def check(name,**data):report['checks'].append(dict(name=name,status='passed',**data));save();print('PASS '+name,flush=True)
    originals={}
    for index,sample in enumerate(metadata['samples']):
        source=Path(sample['path']);originals[source]=sample['sha256']
        assert hashlib.sha256(source.read_bytes()).hexdigest()==sample['sha256']
        pcm=work/f'ar-{index}.wav';kit._ffmpeg(['-i',str(source),'-ac','1','-ar','16000','-c:a','pcm_s16le',str(pcm)])
        began=time.monotonic()
        result=transcribe(str(pcm),CaptionConfig(engine='faster-whisper',model=str(root.parent/f'arabic-qa-{name}-model'),
            language='ar',word_timestamps=True,batched=False,hotwords=''),use_cache=False)
        payload=transcription_result_to_dict(result)
        asr_seconds=time.monotonic()-began
        transcript=out/f'ar-{index}-transcript.json';transcript.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
        reference=out/f'ar-{index}-reference.txt';reference.write_text(sample['reference'],encoding='utf-8')
        scores=compare_transcripts(str(reference),str(transcript),str(out),'arabic_basic')
        words=[dict(text=w['text'],start=w['start']+1,end=w['end']+1) for seg in payload['segments'] for w in seg['words']]
        invalid=[w for w in words if w['end']<=w['start']]
        valid=[w for w in words if w['end']>w['start']]
        kit.validate_words(valid)
        duration=probe(str(pcm)).duration+2
        video=work/f'ar-{index}.mp4'
        kit._ffmpeg(['-f','lavfi','-i',f'color=c=0x17364d:s=640x360:r=24:d={duration}',
            '-i',str(pcm),'-af','adelay=1000,apad=pad_dur=1','-c:v','libx264','-preset','fast','-c:a','aac','-t',str(duration),str(video)])
        bare=preview_speech_cut(str(video),str(out),keep_pause=0)
        protected=preview_speech_cut(str(video),str(out),words=valid,keep_pause=.35)
        assert protected['word_protection']['fully_kept_after']==len(valid)
        applied=apply_speech_cut(protected['plan_path'],protected['plan_id'],str(out))
        assert applied['status']=='complete' and applied['decode_ok']
        row=dict(id=sample['id'],sha256=sample['sha256'],asr_seconds=round(asr_seconds,2),
            strict_wer=scores['strict']['wer'],arabic_basic_wer=scores['selected']['wer'],
            word_count=len(words),zero_duration_words=len(invalid),raw_vad_kept=bare['kept_seconds'],
            protected_kept=protected['kept_seconds'],word_protection=protected['word_protection'],transcript=str(transcript),
            cut_video=applied['output_path'],score_report=scores['output_path'])
        report['samples'].append(row);check('arabic_asr_and_protected_cut_'+str(index),word_count=len(words))
        if index==0:
            # A second real ONNX pass with the same timing and 30 dB lower audio.
            quiet=work/'quiet-arabic.mp4';kit._ffmpeg(['-i',str(video),'-c:v','copy','-af','volume=0.0316227766','-c:a','aac',str(quiet)])
            quiet_plan=preview_speech_cut(str(quiet),str(out),words=valid)
            assert quiet_plan['word_protection']['fully_kept_after']==len(valid)
            check('quiet_arabic_timestamp_protection',protection=quiet_plan['word_protection'])
            project=work/'protected-cuts.fcproj'
            cli=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(work/'host-data'),
                '--save-as',str(project),'import',applied['source_xml_path']],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
            if cli.returncode:raise RuntimeError((cli.stderr or cli.stdout)[-1500:])
            seq=active_sequence(_load(str(project))[1]);clips=[c for t in seq['video_tracks'] for c in t['items'] if c.get('item') is not None]
            assert len(clips)==len(applied['source_spans'])
            assert all(abs(c['source_in']/TPS-s['source_start'])<.002 for c,s in zip(clips,applied['source_spans']))
            # Captions use the edited timeline's remapped timestamps, not the original offsets.
            remapped=json.loads(Path(applied['transcript_path']).read_text(encoding='utf-8'))['words']
            captions=kit.write_word_captions(remapped,str(out),max_words=3)
            imported=import_subtitles(str(project),str(work),captions['output_path'],font_pixels=32,language='ar')
            assert imported['verification_status']=='verified'
            movie=out/'Arabic-Protected-Cuts-And-Captions-FilmCraft.mp4'
            _run(imported['output_path'],work/'host-data','file.exportMedia',dict(path=str(movie),format='h264',burnCaptions=True,wait=True))
            kit._ffmpeg(['-i',str(movie),'-f','null','-'])
            preview=out/'FilmCraft-Arabic-Captions.png'
            at=max(.1,captions['captions'][0]['start']+.1)
            kit._ffmpeg(['-ss',str(at),'-i',str(movie),'-frames:v','1',str(preview)])
            check('filmcraft_native_source_cuts_and_remapped_arabic_captions_export',video=str(movie),project=imported['output_path'],
                captions=imported['caption_count'],timing_error_seconds=imported['max_timing_error_seconds'],preview=str(preview))
    assert all(hashlib.sha256(p.read_bytes()).hexdigest()==digest for p,digest in originals.items())
    check('original_arabic_dataset_clips_unchanged')


if __name__=='__main__':main()
