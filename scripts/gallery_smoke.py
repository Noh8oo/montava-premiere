"""Render and inspect all 120 local variants, then round-trip through FilmCraft."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir',required=True)
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--filmcraft-cli',default='C:/Program Files/FilmCraft/filmcraft-cli.exe')
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()),OPENCUT_HOME=str(work/'profile'))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core.motion_gallery import catalog,render_scene
    from opencut.core.verified_video_frames import FrameReader
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import write_concat_list,get_ffmpeg_path,get_video_info
    from opencut.core import editing_toolkit as kit
    from PIL import Image,ImageDraw,ImageFont
    import numpy as np
    report=dict(base_templates=24,palettes=5,variants=120,checks=[],new_llm_request=False)
    rows=catalog();assert len(rows)==120
    videos=[];sheet=Image.new('RGB',(1600,1200),'#10141C');draw=ImageDraw.Draw(sheet);font=ImageFont.truetype('arial.ttf',10)
    for index,row in enumerate(rows):
        spec=dict(recipe=row['id'],title='OpenCut Motion',brand='قناتي',duration=1,values=[10,35,70,100])
        result=render_scene(spec,str(work),320,180,12)
        reader=FrameReader(result['output_path']);frames=[]
        while True:
            ok,frame=reader.read()
            if not ok:break
            frames.append(frame)
        reader.release()
        assert len(frames)==12,(row['id'],len(frames))
        delta=max(float(np.mean(np.abs(f.astype(float)-frames[0]))) for f in frames[1:])
        assert delta>.05,(row['id'],'No visible motion measured',delta)
        videos.append(result['output_path']);report['checks'].append(dict(recipe=row['id'],frames=12,pixel_delta=delta,status='passed'))
        sample=Image.fromarray(frames[8][:,:,::-1]).resize((160,90))
        x=(index%10)*160;y=(index//10)*100;sheet.paste(sample,(x,y))
        draw.text((x+2,y+90),row['id'][:29],font=font,fill='white')
        print('PASS '+row['id'],flush=True)
        (out/'Gallery-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    sheet.save(out/'Gallery-120.png')
    listing=write_concat_list(videos,str(work/'gallery-concat.txt'));montage=str(work/'gallery-all.mp4')
    kit._ffmpeg(['-f','concat','-safe','0','-i',listing,'-c','copy',montage])
    timeline=str(work/'gallery.xml');export_premiere_xml(montage,[TimeSegment(0,get_video_info(montage)['duration'])],timeline)
    project=str(work/'gallery.fcproj')
    def run(argv):
        result=subprocess.run(argv,capture_output=True,encoding='utf-8',errors='replace',timeout=240)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout)[-1800:])
        return result.stdout
    imported=json.loads(run([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--save-as',project,'import',timeline]))
    assert not imported.get('errors') and not imported['documents'][0].get('offlineMedia')
    output=str(out/'Gallery-120-FilmCraft.mp4')
    run([args.filmcraft_cli,'--data-dir',str(work/'host-data'),'--project',project,'export',output,'--format','h264','--gpu-rendering','off'])
    run([get_ffmpeg_path(),'-v','error','-i',output,'-f','null','-'])
    report.update(output=output,filmcraft_roundtrip=True,all_rendered_and_motion_checked=True,
                  author='Local OpenCut recipes; 24 templates in five palettes, not 120 creators',
                  duration=get_video_info(output)['duration'])
    (out/'Gallery-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(dict(variants=120,filmcraft_roundtrip=True)))


if __name__=='__main__':main()
