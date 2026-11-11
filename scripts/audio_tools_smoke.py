"""Real local ffsubsync/ONNX inference and FilmCraft public-CLI acceptance."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import wave


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['work-dir','out-dir','ffmpeg-dir','speech-sample']:parser.add_argument('--'+name,required=True)
    parser.add_argument('--sync-only',action='store_true')
    args=parser.parse_args();work=Path(args.work_dir).resolve();out=Path(args.out_dir).resolve()
    work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import numpy as np
    import pysubs2
    from opencut.core.audio_tools import synchronize_subtitles,separate_audio
    from opencut.core import editing_toolkit as kit
    from opencut.core.open_editing_tools import import_subtitles
    from opencut.core.filmcraft_graphics import place_asset,active_sequence,TPS
    from opencut.core.filmcraft_project_tools import _run,_load
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.utils.media import probe
    report=dict(engines=['ffsubsync 0.5.1','Audio Separator 0.47.1'],checks=[],speech_source='whisper.cpp samples/jfk.wav; public test fixture')
    def check(name,**details):
        report['checks'].append(dict(name=name,status='passed',**details))
        (out/'Audio-Tools-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('PASS '+name,flush=True)
    def subtitles(name,rows):
        subs=pysubs2.SSAFile()
        for i,(a,b) in enumerate(rows):subs.append(pysubs2.SSAEvent(start=round(a*1000),end=round(b*1000),text='نص عربي '+str(i+1)))
        path=work/name;path.write_text(subs.to_string('srt'),encoding='utf-8');return path
    expected=[(2,4),(7.3,10.6),(19.2,20.5),(31.7,35.8),(54.1,56.3),(87.3,90.9),(119.2,122.7),(146.7,151.9)]
    reference=subtitles('reference.srt',expected)
    for name,scale in [('offset',1),('drift',25/24)]:
        shifted=subtitles(name+'.srt',[((a+1.75)/scale,(b+1.75)/scale) for a,b in expected])
        result=synchronize_subtitles(str(reference),str(work),str(shifted),10,scale!=1)
        actual=pysubs2.load(result['output_path'],encoding='utf-8')
        error=max(abs(cue.start/1000-a) for cue,(a,b) in zip(actual,expected))
        assert error<.12,(name,error,result)
        check('reference_'+name,offset=result['offset_seconds'],scale=result['framerate_scale_factor'],max_error_seconds=error)
    # Place real spoken excerpts at known positions, with distinct silent gaps.
    pcm=work/'speech-pcm.wav';kit._ffmpeg(['-i',str(Path(args.speech_sample).resolve()),'-ac','1','-ar','44100','-c:a','pcm_s16le',str(pcm)])
    with wave.open(str(pcm)) as handle:sample=np.frombuffer(handle.readframes(handle.getnframes()),dtype='<i2').astype(float)/32768
    rate=44100;seconds=21;voice=np.zeros(seconds*rate)
    regions=[(2,0,3),(8,3.2,6.7),(14,7,10.8)]
    for at,a,b in regions:
        clip=sample[round(a*rate):round(b*rate)];voice[round(at*rate):round(at*rate)+len(clip)]=clip
    t=np.arange(len(voice))/rate
    # An independently known musical accompaniment for leakage measurements.
    notes=np.array([220,277.18,329.63,440,369.99,329.63,277.18])
    frequency=notes[(np.arange(len(t))/(rate*.6)).astype(int)%len(notes)]
    phase=np.cumsum(frequency)*2*np.pi/rate
    envelope=np.sin(np.pi*(t%.6)/.6)**2
    music=.035*envelope*(np.sin(phase)+.35*np.sin(2*phase)+.15*np.sin(3*phase))
    mixture=voice*.7+music
    def wav(path,values):
        with wave.open(str(path),'wb') as handle:
            handle.setnchannels(1);handle.setsampwidth(2);handle.setframerate(rate)
            handle.writeframes((np.clip(values,-.99,.99)*32767).astype('<i2').tobytes())
    dry=out/'Speech-Original.wav';mixed=out/'Speech-With-Music.wav';wav(dry,voice*.7);wav(mixed,mixture)
    delayed=subtitles('audio-delayed.srt',[(at+1.8,at+b-a+1.8) for at,a,b in regions])
    result=synchronize_subtitles(str(dry),str(work),str(delayed),6)
    assert abs(result['offset_seconds']+1.8)<.5,result
    check('real_speech_vad_alignment',offset=result['offset_seconds'],known_delay=1.8,
          offset_error_seconds=abs(result['offset_seconds']+1.8),output=result['output_path'])
    silent=work/'silent.wav';wav(silent,np.zeros(seconds*rate))
    try:synchronize_subtitles(str(silent),str(work),str(delayed),6)
    except RuntimeError as error:assert 'insufficient speech' in str(error),str(error)
    else:raise AssertionError('Silent reference produced an invented subtitle offset')
    check('silent_reference_rejected_without_publishing')
    if args.sync_only:return
    began=time.monotonic();separated=separate_audio(str(mixed),str(out))
    by_stem={row['stem']:row['output_path'] for row in separated['stems']}
    metrics={}
    for stem,path in by_stem.items():
        raw=subprocess.run([kit.get_ffmpeg_path(),'-v','error','-i',path,'-ac','1','-ar',str(rate),'-f','f32le','-'],capture_output=True,check=True,timeout=60).stdout
        samples=np.frombuffer(raw,dtype='<f4').astype(float)[:len(music)]
        gain=float(np.dot(samples,music)/np.dot(music,music))
        metrics[stem]=dict(music_projection_gain=gain,rms=float(np.sqrt(np.mean(samples**2))))
        assert np.isfinite(samples).all() and len(samples)==len(music)
    assert metrics['vocals']['rms']>1e-5 and metrics['instrumental']['rms']>1e-5
    check('real_cpu_onnx_separation',seconds=round(time.monotonic()-began,2),model=separated['model'],metrics=metrics,paths=by_stem)
    video=work/'source.mp4'
    kit._ffmpeg(['-f','lavfi','-i','color=c=0x17364d:s=480x270:r=24:d='+str(seconds),'-i',str(mixed),
                 '-c:v','libx264','-preset','fast','-c:a','aac','-shortest',str(video)])
    xml=work/'source.xml';export_premiere_xml(str(video),[TimeSegment(0,seconds)],str(xml))
    project=work/'source.fcproj'
    cli=subprocess.run(['C:/Program Files/FilmCraft/filmcraft-cli.exe','--data-dir',str(work/'host-data'),'--save-as',str(project),'import',str(xml)],capture_output=True,encoding='utf-8',errors='replace',timeout=120)
    if cli.returncode:raise RuntimeError((cli.stderr or cli.stdout)[-1500:])
    original=project.read_bytes()
    imported=import_subtitles(str(project),str(work),result['output_path'],font_pixels=24,language='ar')
    movie=out/'Synchronized-Captions-FilmCraft.mp4'
    _run(imported['output_path'],work/'host-data','file.exportMedia',dict(path=str(movie),format='h264',burnCaptions=True,wait=True))
    kit._ffmpeg(['-i',str(movie),'-f','null','-'])
    assert imported['caption_count']==3 and abs(probe(str(movie)).duration-seconds)<.15
    check('filmcraft_native_synced_captions_and_export',project=imported['output_path'],video=str(movie),max_timing_error_seconds=imported['max_timing_error_seconds'])
    placed=imported['output_path']
    for stem,path in by_stem.items():
        applied=place_asset(placed,str(work),path,start=0,duration=seconds)
        assert applied['verification_status']=='verified'
        placed=applied['output_path'];sequence=active_sequence(_load(placed)[1])
        native=next(c for track in sequence['audio_tracks'] for c in track['items'] if c.get('id')==applied['placed_clip'])
        assert abs(native['duration']/TPS-seconds)<.05
        check('filmcraft_'+stem+'_new_track',project=placed,clip=applied['placed_clip'],duration_seconds=native['duration']/TPS)
    assert project.read_bytes()==original
    check('source_project_unchanged')


if __name__=='__main__':main()
