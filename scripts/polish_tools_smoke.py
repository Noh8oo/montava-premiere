"""Real Silero inference, transparent Three.js renders and FilmCraft CLI exports."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['source','project','work-dir','out-dir','ffmpeg-dir']:parser.add_argument('--'+name,required=True)
    args=parser.parse_args();work=Path(args.work_dir).resolve();out=Path(args.out_dir).resolve()
    work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from PIL import Image,ImageDraw
    from opencut.core import editing_toolkit as kit
    from opencut.core.transcript_quality import compare_transcripts
    from opencut.core.speech_activity import preview_speech_cut,apply_speech_cut
    from opencut.core.carousel import render_carousel,LOOKS
    from opencut.core.filmcraft_graphics import place_asset,active_sequence,TPS
    from opencut.core.filmcraft_project_tools import _run,_load
    from opencut.utils.media import probe
    source=Path(args.source).resolve();project=Path(args.project).resolve()
    originals={p:hashlib.sha256(p.read_bytes()).hexdigest() for p in [source,project]}
    report=dict(checks=[],limitations=['English speech fixture; Arabic VAD recall not established',
        'Three image layouts, rendered ProRes overlay; no native editable 3D or video cards',
        'JiWER measures supplied text references, not subtitle timing'])
    def check(name,**data):
        report['checks'].append(dict(name=name,status='passed',**data))
        (out/'Polish-Tools-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('PASS '+name,flush=True)
    ref=work/'reference.txt';ref.write_text('أَهْلًا، رقم ١٢',encoding='utf-8')
    hyp=work/'transcript.json';hyp.write_text(json.dumps({'text':'اهلا رقم 12'}),encoding='utf-8')
    quality=compare_transcripts(str(ref),str(hyp),str(out),'arabic_basic')
    assert quality['strict']['wer']>0 and quality['selected']['wer']==0
    check('jiwer_arabic_reference_and_strict_metrics',report=quality['output_path'],strict=quality['strict'],selected=quality['selected'])
    preview=preview_speech_cut(str(source),str(out));assert preview['removed_seconds']>1 and len(preview['ranges'])>1
    result=apply_speech_cut(preview['plan_path'],preview['plan_id'],str(out))
    assert result['decode_ok'] and result['status']=='complete'
    cut_project=work/'speech-cuts.fcproj'
    process=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(work/'host-data'),
        '--save-as',str(cut_project),'import',result['source_xml_path']],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
    if process.returncode:raise RuntimeError((process.stderr or process.stdout)[-1500:])
    sequence=active_sequence(_load(str(cut_project))[1])
    clips=[c for track in sequence['video_tracks'] for c in track['items'] if c.get('item') is not None]
    assert len(clips)==len(preview['ranges']),(len(clips),len(preview['ranges']))
    assert all(abs(c['source_in']/TPS-span['source_start'])<.002 and
               abs(c['duration']/TPS-(span['source_end']-span['source_start']))<.002
               for c,span in zip(clips,result['source_spans']))
    movie=out/'Silero-Cuts-FilmCraft.mp4'
    _run(str(cut_project),work/'host-data','file.exportMedia',dict(path=str(movie),format='h264',wait=True))
    kit._ffmpeg(['-i',str(movie),'-f','null','-'])
    assert abs(probe(str(movie)).duration-probe(result['output_path']).duration)<.15
    check('silero_preview_apply_native_source_cuts_and_export',plan=preview['plan_path'],kept_seconds=preview['kept_seconds'],
          removed_seconds=preview['removed_seconds'],native_clip_count=len(clips),project=str(cut_project),video=str(movie))
    cards=[]
    for i,color in enumerate(['#bd4b42','#2f9390','#d1a53a','#7467bb']):
        card=work/f'card-{i}.png';image=Image.new('RGB',(600,400),color);draw=ImageDraw.Draw(image)
        draw.rectangle((40,45,180,350),fill='white');draw.ellipse((280,100,450,270),fill='#17364d')
        draw.text((205,320),'CARD '+str(i+1),fill='white');image.save(card);cards.append(str(card))
    placed=str(project);rendered=[]
    for i,look in enumerate(LOOKS):
        item=render_carousel(cards,str(out),look=look,duration=1,width=640)
        assert item['alpha_verified'] and item['decode_ok']
        native=place_asset(placed,str(work),item['output_path'],start=i,duration=1)
        assert native['verification_status']=='verified';placed=native['output_path'];rendered.append(item)
        check('three_'+look+'_alpha_and_native_placement',result=item,project=placed)
    movie=out/'Three-Layouts-FilmCraft.mp4'
    _run(placed,work/'host-data','file.exportMedia',dict(path=str(movie),format='h264',wait=True))
    kit._ffmpeg(['-i',str(movie),'-f','null','-'])
    # The opaque base is the existing blue fixture. A transparent overlay must leave it visible.
    for i,look in enumerate(LOOKS):
        frame=out/f'FilmCraft-{look}.png'
        kit._ffmpeg(['-ss',str(i+.25),'-i',str(movie),'-frames:v','1',str(frame)])
        with Image.open(frame) as image:
            image=image.convert('RGB');corner=image.getpixel((5,5));center=image.getpixel((image.width//2,image.height//2))
            assert corner[2]>corner[0]+20 and sum(corner)>70,('Background was not preserved',look,corner)
            assert max(abs(a-b) for a,b in zip(corner,center))>25,('Missing visible card',look,corner,center)
        check('filmcraft_'+look+'_visible_cards_and_transparent_background',corner_rgb=corner,center_rgb=center,preview=str(frame))
    check('filmcraft_three_layouts_export',video=str(movie),project=placed)
    assert all(hashlib.sha256(p.read_bytes()).hexdigest()==digest for p,digest in originals.items())
    check('source_video_and_project_unchanged')


if __name__=='__main__':main()
