"""Exercise speech search, native seek and detected music beat markers."""
import argparse,json,os,subprocess,sys,wave
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['project','ffmpeg-dir','work-dir','out-dir']:p.add_argument('--'+name,required=True)
    a=p.parse_args();work=Path(a.work_dir).resolve();out=Path(a.out_dir).resolve();work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),USERPROFILE=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(a.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core.filmcraft_graphics import source_markers
    from opencut.core.editing_toolkit import transcript_search
    from opencut.core.audio_suite import detect_beats
    import numpy as np
    project=str(Path(a.project).resolve())
    words=[dict(start=i,end=i+.5,text=t) for i,t in enumerate(['مرحبا','أَهْلًا','مرحبا','اليوم'])]
    matches=transcript_search(words,'اهلا');assert len(matches['matches'])==1
    seek=source_markers(project,str(work),matches['markers'],seek=True)
    marked=source_markers(seek['output_path'],str(work),transcript_search(words,'مرحبا')['markers'])
    assert seek['saved_playhead_verified'] and marked['marker_count']==2
    print('PASS Arabic search to saved native playhead and word markers',flush=True)
    sr=44100;samples=np.zeros(sr*4,dtype=np.float32);expected=np.arange(.5,4,.5)
    click=np.random.default_rng(7).normal(0,.4,int(sr*.025))*np.exp(-np.arange(int(sr*.025))/(sr*.007))
    for second in expected:samples[round(second*sr):round(second*sr)+len(click)]+=click
    sound=work/'clicks.wav'
    with wave.open(str(sound),'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(sr);f.writeframes(np.clip(samples*32767,-32767,32767).astype('<i2').tobytes())
    beat=detect_beats(str(sound));assert len(beat.beat_times)>=6,beat
    error=max(min(abs(t-b) for b in beat.beat_times) for t in expected)
    assert error<.06,error
    native=source_markers(marked['output_path'],str(work),[dict(time=t,name='Beat '+str(i)) for i,t in enumerate(beat.beat_times)])
    cli='C:/Program Files/FilmCraft/filmcraft-cli.exe';video=out/'Search-and-Beat-Markers.mp4'
    r=subprocess.run([cli,'--data-dir',str(work/'host-data'),'--project',native['output_path'],'export',str(video),'--format','h264','--gpu-rendering','off'],capture_output=True,timeout=180)
    if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1400:])
    result=dict(status='passed',host='FilmCraft',arabic_search=True,saved_playhead_verified=True,word_markers=2,detected_beat_markers=native['marker_count'],
                max_click_detection_error_seconds=error,project=native['output_path'],output=str(video))
    (out/'Native-Marker-Results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('PASS detected click beats mapped to native markers and FilmCraft export',flush=True)


if __name__=='__main__':main()
