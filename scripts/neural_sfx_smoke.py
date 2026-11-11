"""Run after the user's commercial-license confirmation and optional setup."""
import json
import os
from pathlib import Path
import sys
import wave

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
WORK=ROOT.parent/'neural-sfx-review/acceptance';WORK.mkdir(exist_ok=True,parents=True)
os.environ.setdefault('OPENCUT_HOME',str(WORK/'profile'))


def main():
    import numpy as np
    from opencut.core import neural_sfx as sfx,editing_toolkit as kit
    from opencut.core.workflow_review import digest
    from opencut.core.filmcraft_graphics import place_asset
    from opencut.core.filmcraft_project_tools import _run
    from opencut.utils.media import probe
    out=ROOT.parents[1]/'outputs/Editing-Expansion-2026-10-30'
    report=dict(status='running',checks=[],scope='Actual local generation and host placement; no human/semantic quality score')
    def save():(out/'Neural-SFX-Acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    def check(name,**data):report['checks'].append(dict(name=name,status='passed',**data));save();print('PASS',name,flush=True)
    try:
        ready=sfx.status();report['installation']=ready;save()
        if not ready['installed']:raise RuntimeError(ready['reason_ar'])
        first=None;hashes=[]
        prompts=['A small metal bell ringing once, clean recording, no speech',
                 'A wooden door closing with a short thud, no speech',
                 'A small metal bell ringing once, clean recording, no speech']
        for i,prompt in enumerate(prompts):
            result=sfx.generate(prompt,str(out),duration=1,seed=42,on_progress=lambda p,m:print(p,m,flush=True))
            with wave.open(result['output_path'],'rb') as handle:
                samples=np.frombuffer(handle.readframes(handle.getnframes()),'<i2')
                assert handle.getframerate()==44100 and handle.getnchannels()==2 and handle.getnframes()==44100
            assert np.max(np.abs(samples))>10 and np.max(np.abs(samples))<=32767
            assert result['torch_used'] is False and result['api_used'] is False
            hashes.append(digest(result['output_path']))
            if first is None:first=result
            check('actual_local_neural_sound_'+str(i),result=result,sha256=hashes[-1])
        assert hashes[0]!=hashes[1] and hashes[0]==hashes[2]
        check('prompt_changes_output_and_fixed_seed_repeats_exactly')
        project=ROOT.parent/'workflow-expansion/proxy-source.fcproj';original=digest(project)
        placed=place_asset(str(project),str(WORK),first['output_path'],start=.5,duration=1)
        assert placed['verification_status']=='verified'
        movie=out/'Neural-Sound-Effect-FilmCraft.mp4'
        _run(placed['output_path'],WORK/'host-data','file.exportMedia',dict(path=str(movie),format='h264',wait=True))
        kit._ffmpeg(['-v','error','-xerror','-i',str(movie),'-f','null','-'])
        assert abs(probe(str(movie)).duration-6)<.05 and digest(project)==original
        check('neural_sound_placed_on_native_audio_track_and_exported',project=placed['output_path'],movie=str(movie))
        report['status']='passed';save()
    except Exception as error:
        report.update(status='not_completed',error=str(error));save();raise


def export_audio_check(out,first):
    import numpy as np
    from opencut.core import editing_toolkit as kit
    def pcm(source,label):
        target=WORK/(label+'.f32')
        kit._ffmpeg(['-v','error','-i',str(source),'-vn','-ar','44100','-ac','2','-f','f32le',str(target)])
        return np.fromfile(target,dtype='<f4').reshape(-1,2).astype(np.float64)
    mix=pcm(out/'Neural-Sound-Effect-FilmCraft.mp4','exported-mix')
    source=pcm(ROOT.parent/'workflow-expansion/source.mp4','original-audio')
    effect=pcm(first['output_path'],'generated-effect')
    begin=round(.5*44100);end=begin+len(effect)
    x=source[begin:end].ravel();y=mix[begin:end].ravel();sound=effect.ravel()
    fit=np.linalg.lstsq(np.column_stack([x,sound,np.ones_like(x)]),y,rcond=None)[0]
    correlation=float(np.corrcoef(y-fit[0]*x-fit[2],sound)[0,1])
    assert correlation>.9 and fit[1]>.2,(correlation,fit.tolist())
    return dict(status='passed',correlation=correlation,gain=float(fit[1]))


def resource_recheck():
    """Repeat a representative sample with descendant-aware memory enforcement."""
    from opencut.core import neural_sfx as sfx
    from opencut.core.workflow_review import digest
    out=ROOT.parents[1]/'outputs/Editing-Expansion-2026-10-30'
    path=out/'Neural-SFX-Acceptance.json'
    report=json.loads(path.read_text(encoding='utf-8'))
    if report['status']!='passed':raise RuntimeError('Functional acceptance must pass first')
    for row in report['checks']:
        for stage in row.get('result',{}).get('stages',[]):
            stage['sampled_peak_private_mib']=None
            stage['memory_note']='Original launcher-only reading discarded; see resource_recheck'
    report['resource_recheck']=dict(status='running')
    def save():path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    save()
    try:
        first=report['checks'][0]['result']
        result=sfx.generate(first['prompt'],str(out),duration=first['duration'],seed=first['seed'],
            gain_db=first['gain_db'],on_progress=lambda p,m:print(p,m,flush=True))
        assert all(50<stage['sampled_peak_private_mib']<=2.6*1024 for stage in result['stages'])
        assert digest(result['output_path'])==report['checks'][0]['sha256']
        report['export_audio_check']=export_audio_check(out,first)
        report['resource_recheck']=dict(status='passed',result=result,
            note='One representative one-second sample, process-tree memory sampled every 0.2s; not a long-duration benchmark')
        save();print('PASS descendant_memory_and_repeated_waveform',flush=True)
    except Exception as error:
        report['resource_recheck']=dict(status='failed',error=str(error));save();raise


if __name__=='__main__':
    if '--resource-recheck' in sys.argv:resource_recheck()
    elif '--export-recheck' in sys.argv:
        out=ROOT.parents[1]/'outputs/Editing-Expansion-2026-10-30'
        path=out/'Neural-SFX-Acceptance.json'
        report=json.loads(path.read_text(encoding='utf-8'))
        report['export_audio_check']=export_audio_check(out,report['checks'][0]['result'])
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(report['export_audio_check'])
    else:main()
