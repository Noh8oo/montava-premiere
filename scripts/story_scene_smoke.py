"""Render a reviewed typed scene over real media, preserve speech, host-export."""
import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['source','ffmpeg-dir','work-dir','out-dir']:parser.add_argument('--'+name,required=True)
    a=parser.parse_args();work=Path(a.work_dir).resolve();out=Path(a.out_dir).resolve();work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),USERPROFILE=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(a.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core.semantic_exports import insert_scenes
    from opencut.core.editing_pipeline import execute_pipeline
    from opencut.core.verified_video_frames import FrameReader
    from opencut.helpers import get_ffmpeg_path
    import numpy as np
    source=str(Path(a.source).resolve());words=[dict(start=i,end=i+.6,text=t) for i,t in enumerate(['أول.','ثان.','ثالث.','رابع.'])]
    scene=dict(word=1,spec=dict(recipe='data_counter_gold',title='٣٥ ألف',values=[10,35],duration=1.5))
    rendered=insert_scenes(source,words,[scene],str(work))
    def pcm(path):
        r=subprocess.run([get_ffmpeg_path(),'-v','error','-i',path,'-map','0:a','-f','s16le','-'],check=True,capture_output=True,timeout=60)
        return hashlib.sha256(r.stdout).hexdigest()
    assert pcm(source)==pcm(rendered['output_path']),'Scene insertion changed decoded speech'
    def frames(path):
        reader=FrameReader(path);result=[]
        while True:
            ok,frame=reader.read()
            if not ok:break
            result.append(frame)
        reader.release();return result
    old=frames(source);new=frames(rendered['output_path']);assert len(old)==len(new)
    changes=[float(np.abs(a.astype(float)-b).mean()) for a,b in zip(old,new)]
    assert max(changes[:20])<3 and min(changes[28:55])>10 and max(changes[68:])<3,changes
    pipeline=execute_pipeline(source,[dict(type='planned_scenes',params=dict(events=[scene])),dict(type='captions',params=dict(language='ar',max_words=1))],str(work),words=words)
    cli='C:/Program Files/FilmCraft/filmcraft-cli.exe';project=work/'scenes.fcproj'
    def run(args):
        r=subprocess.run(args,capture_output=True,timeout=180)
        if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1600:])
    run([cli,'--data-dir',str(work/'host-data'),'--save-as',str(project),'import',pipeline['xml_path']])
    target=out/'Story-Animated-Scene.mp4'
    run([cli,'--data-dir',str(work/'host-data'),'--project',str(project),'export',str(target),'--format','h264','--gpu-rendering','off'])
    run([get_ffmpeg_path(),'-v','error','-i',str(target),'-f','null','-'])
    run([cli,'--project',str(project),'render','--seconds','1.5','--out',str(out/'Story-Animated-Scene.png')])
    result=dict(status='passed',host='FilmCraft',audio_pcm_identical_after_scene_insertion=True,picture_unchanged_outside_scene_with_encoding_tolerance=True,
                scene_changes_visible=True,pipeline_captions_and_scene=True,filmcraft_export_decoded=True,output=str(target),project=str(project))
    (out/'Story-Scene-Results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS reviewed scene insertion, unchanged decoded speech, bounded timing, pipeline captions and FilmCraft export')


if __name__=='__main__':main()
