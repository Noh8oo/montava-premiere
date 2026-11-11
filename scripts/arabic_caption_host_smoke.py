"""Verify Arabic name/number preservation through a native FilmCraft export."""
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
WORK=ROOT.parent/'arabic-quality-2026-11-01'
OUT=ROOT.parents[1]/'outputs/Arabic-Quality-2026-11-01'
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))


def main():
    from opencut.core.captions import CaptionSegment,TranscriptionResult,Word
    from opencut.export.srt import export_srt
    from opencut.core.workflow_review import digest,subtitle_review
    from opencut.core.open_editing_tools import import_subtitles
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core import editing_toolkit as kit
    from opencut.utils.media import probe
    segments=[]
    for offset,text in [(0,'عبدالله إبراهيم الرحمن'),(3,'مؤتمر مدريد 1991')]:
        words=[Word(text=t,start=offset+i,end=offset+i+1,confidence=1) for i,t in enumerate(text.split())]
        segments.append(CaptionSegment(text=text,start=offset,end=offset+3,words=words,language='ar'))
    source=ROOT.parent/'workflow-expansion/proxy-source.fcproj';original=digest(source)
    srt=OUT/'Names-And-Year.srt'
    export_srt(TranscriptionResult(segments=segments,language='ar',duration=6),str(srt),max_line_length=12,max_lines=2)
    reviewed=subtitle_review(str(srt),str(OUT))
    assert ''.join(c['text'].replace('\n','').replace(' ','') for c in reviewed['captions'])=='عبداللهإبراهيمالرحمنمؤتمرمدريد1991'
    imported=import_subtitles(str(source),str(WORK),str(srt),font_pixels=32,language='ar')
    assert imported['verification_status']=='verified'
    movie=OUT/'Names-And-Year-FilmCraft.mp4'
    _run(imported['output_path'],WORK/'host-data','file.exportMedia',dict(path=str(movie),format='h264',wait=True,burnCaptions=True))
    kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
    assert abs(probe(str(movie)).duration-6)<.05 and digest(source)==original
    for name,at in [('Restored-Name',2.5),('Preserved-Year',4.5)]:
        kit._ffmpeg(['-ss',str(at),'-i',str(movie),'-frames:v','1',str(OUT/(name+'.png'))])
    path=OUT/'Arabic-Quality-Acceptance.json';report=json.loads(path.read_text(encoding='utf-8'))
    report['checks']=[c for c in report['checks'] if c['name']!='native_names_and_final_numeric_line']
    report['checks'].append(dict(name='native_names_and_final_numeric_line',status='passed',
        movie=str(movie),project=imported['output_path'],captions=reviewed['captions'],
        max_timing_error_seconds=imported['max_timing_error_seconds'],source_project_unchanged=True,
        scope='Synthetic text/timing fixture over test-pattern video, not an ASR accuracy or speech-boundary test'))
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS native_name_and_final_year_preserved',flush=True)


if __name__=='__main__':main()
