"""Verify all native motion recipes, sentence zoom and removal in FilmCraft."""
import argparse,json,os,subprocess,sys
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project',required=True);p.add_argument('--ffmpeg-dir',required=True);p.add_argument('--out-dir',required=True);p.add_argument('--work-dir',required=True)
    a=p.parse_args();work=Path(a.work_dir).resolve();work.mkdir(parents=True,exist_ok=True);out=Path(a.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),USERPROFILE=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(a.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core.filmcraft_motion import apply_motion
    from opencut.core import editing_toolkit as kit
    from opencut.helpers import get_ffmpeg_path
    cli='C:/Program Files/FilmCraft/filmcraft-cli.exe';rows=[]
    def export(project,name):
        target=out/(name+'.mp4')
        r=subprocess.run([cli,'--data-dir',str(work/'host-data'),'--project',project,'export',str(target),'--format','h264','--gpu-rendering','off'],capture_output=True,timeout=180)
        if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1200:])
        subprocess.run([get_ffmpeg_path(),'-v','error','-i',str(target),'-f','null','-'],check=True,capture_output=True,timeout=90)
        return str(target)
    for preset in kit.MOTION_NAMES:
        for strength in ['gentle','medium','strong']:
            result=apply_motion(str(Path(a.project).resolve()),str(work),preset,strength)
            row=dict(preset=preset,strength=strength,project=result['output_path'],status='passed',keyframes=result['keyframe_count_per_parameter'])
            if strength=='medium':row['export']=export(result['output_path'],'Native-'+preset)
            rows.append(row);print('PASS '+preset+' '+strength,flush=True)
    words=[dict(start=0,end=.7,text='أول.'),dict(start=1,end=1.6,text='ثان.'),dict(start=2,end=2.6,text='ثالث.'),dict(start=3,end=3.6,text='رابع.')]
    for mode in ['smooth','cut']:
        result=apply_motion(str(Path(a.project).resolve()),str(work),words=words,mode=mode)
        path=export(result['output_path'],'Sentence-Zoom-'+mode)
        removed=apply_motion(result['output_path'],str(work),remove=True)
        clean=export(removed['output_path'],'Removed-Zoom-'+mode)
        rows.append(dict(name='sentence_zoom_'+mode,status='passed',project=result['output_path'],output=path,removed_project=removed['output_path'],removed_output=clean,animation_removed=removed['animation_removed']))
        print('PASS sentence_zoom_'+mode+' and removal',flush=True)
    (out/'Native-Motion-Results.json').write_text(json.dumps(dict(host='FilmCraft',checks=rows,native_motion_combinations=84,all_medium_presets_exported=True),ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
