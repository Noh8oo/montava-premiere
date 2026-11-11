"""Real AraSpellX suggestions, selected-only edits and native FilmCraft captions."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
    root=Path(__file__).resolve().parents[1];work=root.parent/'arabic-proofreader-qa';out=root.parents[1]/'outputs/Arabic-Proofreader-2026-10-30'
    work.mkdir(exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),
        OPENCUT_FFMPEG_DIR=str(root.parent/'ffmpeg-test/winrar-extracted/ffmpeg-2026-10-15-git-afead44165-essentials_build/bin'))
    sys.path.insert(0,str(root))
    from opencut.core import arabic_proofreader as proof,editing_toolkit as kit
    from opencut.core.transcript_quality import _metrics,normalize
    from opencut.core.open_editing_tools import import_subtitles
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.filmcraft_project_tools import _run
    report=dict(engine='AraSpellX local CPU',checks=[],cases=[],
        scope='Small authored spelling/control fixtures, not a dialect or ASR benchmark; model edits are reviewed suggestions')
    def save():(out/'Proofreader-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def check(name,**data):report['checks'].append(dict(name=name,status='passed',**data));save();print('PASS '+name,flush=True)
    cases=[
        ('اريد زياره المدينه غدا والذهاب الي المكتبه.','أريد زيارة المدينة غدا والذهاب إلى المكتبة.',[]),
        ('هذه التجربه تساعد علي تحسين جوده الكتابه العربيه.','هذه التجربة تساعد على تحسين جودة الكتابة العربية.',[]),
        ('موعد أحمد علي في OpenCut هو 12:30 يوم 2026/10/30.','موعد أحمد علي في OpenCut هو 12:30 يوم 2026/10/30.',['أحمد علي']),
        ('الضيف احمد علي حضر الي الجامعه.','الضيف احمد علي حضر إلى الجامعة.',['احمد علي']),
        ('أَهْلًا بِكُمْ فِي هَذَا الْمَشْرُوعِ.','أَهْلًا بِكُمْ فِي هَذَا الْمَشْرُوعِ.',[]),
        ('شو بدك نعمل هسا؟','شو بدك نعمل هسا؟',[]),
    ]
    corrected_first=None
    for index,(text,reference,terms) in enumerate(cases):
        words=[dict(text=t,start=i*.6,end=(i+1)*.6) for i,t in enumerate(text.split())]
        path=work/f'case-{index}.json';path.write_text(json.dumps(dict(words=words),ensure_ascii=False),encoding='utf-8');original=path.read_bytes()
        began=time.monotonic();preview=proof.preview_proofreading(str(path),str(out),terms)
        ids=[row['id'] for row in preview['suggestions']]
        if ids:
            result=proof.apply_proofreading(preview['plan_path'],preview['plan_id'],ids,str(out))
            after=json.loads(Path(result['output_path']).read_text(encoding='utf-8'))['words']
        else:result=None;after=words
        before_score=_metrics(normalize(reference),normalize(text));after_text=' '.join(w['text'] for w in after)
        after_score=_metrics(normalize(reference),normalize(after_text))
        assert after_score['wer']<=before_score['wer'],(index,before_score,after_score)
        assert [(w['start'],w['end']) for w in after]==[(w['start'],w['end']) for w in words]
        assert path.read_bytes()==original
        if index in {2,4,5}:assert after_text==text,(index,after_text)
        if index==0:
            assert result and len(ids)>=2
            corrected_first=after
            # A separate output containing only one selected suggestion leaves the others alone.
            single=proof.apply_proofreading(preview['plan_path'],preview['plan_id'],ids[:1],str(out))
            single_words=json.loads(Path(single['output_path']).read_text(encoding='utf-8'))['words']
            assert sum(a['text']!=b['text'] for a,b in zip(words,single_words))==1
            check('selected_only_one_word_changes',output=single['output_path'])
        report['cases'].append(dict(index=index,input=text,reference=reference,output=after_text,
            suggestions=preview['suggestions'],suppressed=preview['suppressed'],strict_wer_before=before_score['wer'],
            strict_wer_after=after_score['wer'],seconds=round(time.monotonic()-began,3),timing_preserved=True))
        check('real_local_spelling_case_'+str(index),suggestions=len(ids))
    # Observe behaviour on actual ASR output, without applying unreviewed suggestions.
    for i in range(3):
        path=root.parents[1]/'outputs/Arabic-Polish-2026-10-30'/f'comparison-small-{i}.json'
        preview=proof.preview_proofreading(str(path),str(out),['جيري'])
        check('real_asr_suggestions_preview_only_'+str(i),suggestions=preview['suggestions'],suppressed=len(preview['suppressed']))
    words=corrected_first;seconds=words[-1]['end']+.6;video=work/'source.mp4'
    kit._ffmpeg(['-f','lavfi','-i',f'color=c=0x17364d:s=640x360:r=24:d={seconds}',
        '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-c:v','libx264','-preset','fast','-c:a','aac','-t',str(seconds),str(video)])
    xml=work/'source.xml';export_premiere_xml(str(video),[TimeSegment(0,seconds)],str(xml));project=work/'source.fcproj'
    cli=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(work/'host-data'),
        '--save-as',str(project),'import',str(xml)],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
    if cli.returncode:raise RuntimeError((cli.stderr or cli.stdout)[-1500:])
    original=project.read_bytes();captions=kit.write_word_captions(words,str(out),max_words=3)
    native=import_subtitles(str(project),str(work),captions['output_path'],font_pixels=32,language='ar')
    assert native['verification_status']=='verified' and native['max_timing_error_seconds']<1/24+.001
    movie=out/'Reviewed-Arabic-Captions-FilmCraft.mp4'
    _run(native['output_path'],work/'host-data','file.exportMedia',dict(path=str(movie),format='h264',burnCaptions=True,wait=True))
    kit._ffmpeg(['-i',str(movie),'-f','null','-']);assert project.read_bytes()==original
    frame=out/'Reviewed-Arabic-Captions.png';kit._ffmpeg(['-ss','0.3','-i',str(movie),'-frames:v','1',str(frame)])
    check('filmcraft_reviewed_captions_export_and_original_preserved',video=str(movie),project=native['output_path'],
        captions=native['caption_count'],max_timing_error_seconds=native['max_timing_error_seconds'],preview=str(frame))


if __name__=='__main__':main()
