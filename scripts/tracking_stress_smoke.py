"""Measure tracking against known boxes, then verify native FilmCraft exports.

These are synthetic stress fixtures, not an estimate of real-world accuracy.
"""
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir',required=True)
    parser.add_argument('--work-dir',required=True)
    parser.add_argument('--out-dir',required=True)
    parser.add_argument('--measure-only',action='store_true')
    parser.add_argument('--filmcraft-cli',default='C:/Program Files/FilmCraft/filmcraft-cli.exe')
    args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True)
    out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import cv2
    import numpy as np
    from PIL import Image
    from opencut.core.verified_video_frames import FrameReader,FrameWriter
    from opencut.core.motion_tracking import track_object,annotate_tracked
    from opencut.core import editing_toolkit as kit
    from opencut.core.filmcraft_tracking import apply_tracking
    from opencut.core.filmcraft_graphics import place_asset,active_sequence,_clips
    from opencut.export.premiere import export_premiere_xml
    from opencut.core.silence import TimeSegment
    from opencut.helpers import get_ffmpeg_path

    def run(argv):
        result=subprocess.run(list(map(str,argv)),capture_output=True,encoding='utf-8',errors='replace',timeout=180)
        if result.returncode:raise RuntimeError((result.stderr or result.stdout)[-1800:])
        return result.stdout
    def cli(*values):return run([args.filmcraft_cli,'--data-dir',work/'host-data',*values])
    rng=np.random.default_rng(20261023)
    texture=rng.integers(45,210,(64,64,3),dtype=np.uint8)
    # A coherent, asymmetric texture survives scaling and H.264 compression.
    cv2.circle(texture,(19,19),12,(210,190,40),-1)
    cv2.line(texture,(10,55),(55,35),(40,210,180),5)
    background=rng.integers(18,40,(240,320,3),dtype=np.uint8)
    logo=work/'logo.png';Image.new('RGB',(36,36),(255,0,255)).save(logo)
    def geometry(name,i):
        if name=='scale':
            size=40+round(24*math.sin(math.pi*i/95))
            return [round(70+1.3*i-size/2),round(110+5*math.sin(i/13)-size/2),size,size],True
        if name=='lookalike':return [30+2*i,90,44,44],not 42<=i<66
        if i<36:return [150+4*i,80,44,44],i<32
        if i<60:return None,False
        return [20+round(1.5*(i-60)),130,44,44],True
    def paste(frame,box):
        if box is None:return
        x,y,w,h=box;patch=cv2.resize(texture,(w,h))
        x1,y1=max(0,x),max(0,y);x2,y2=min(320,x+w),min(240,y+h)
        if x1<x2 and y1<y2:frame[y1:y2,x1:x2]=patch[y1-y:y2-y,x1-x:x2-x]
    def fixture(name):
        silent=work/(name+'-silent.mp4');writer=FrameWriter(str(silent),dict(width=320,height=240,fps=24))
        truth=[]
        try:
            for i in range(96):
                frame=background.copy();box,visible=geometry(name,i);paste(frame,box)
                if name=='lookalike':paste(frame,[240-2*i,90,44,44])
                writer.write(frame);truth.append(dict(frame_idx=i,bbox=box,visible=visible))
        finally:writer.release()
        video=work/(name+'.mp4')
        kit._ffmpeg(['-i',str(silent),'-f','lavfi','-i','sine=frequency=660:sample_rate=48000:duration=4',
                     '-c:v','copy','-c:a','aac','-shortest',str(video)])
        (work/(name+'-truth.json')).write_text(json.dumps(truth,indent=2),encoding='utf-8')
        return video,truth
    def accuracy(rows,truth):
        errors=[];ious=[];misses=wrong=0
        for row,expected in zip(rows,truth):
            if not expected['visible']:continue
            if row['confidence']<=.3:misses+=1;continue
            x,y,w,h=expected['bbox'];px,py,pw,ph=[row[key] for key in ['x','y','width','height']]
            error=math.hypot(px+pw/2-x-w/2,py+ph/2-y-h/2);errors.append(error)
            inter=max(0,min(x+w,px+pw)-max(x,px))*max(0,min(y+h,py+ph)-max(y,py))
            ious.append(inter/max(1,w*h+pw*ph-inter));wrong+=int(error>12)
        return dict(visible_truth_frames=sum(t['visible'] for t in truth),measured_visible_frames=len(errors),
                    missed_visible_frames=misses,wrong_visible_frames=wrong,
                    centre_error_p95_pixels=float(np.percentile(errors,95)) if errors else None,
                    mean_iou=float(np.mean(ious)) if ious else None)
    report=dict(host='FilmCraft',fixture_kind='synthetic stress cases',cases=[])
    for name in ['scale','lookalike','exit-return']:
        video,truth=fixture(name);box=truth[0]['bbox']
        raw=track_object(str(video),(box[0],box[1]),initial_bbox=box,output_path=str(work/(name+'-raw.json')))
        baseline=accuracy(raw['track_data'],truth)
        case=dict(name=name,baseline=baseline,source=str(video))
        print('BASELINE '+name+' '+json.dumps(baseline),flush=True)
        if args.measure_only:
            report['cases'].append(case);continue
        anchors=[]
        if name=='lookalike':anchors=[dict(frame_idx=66,bbox=geometry(name,66)[0],hide_from_frame=42)]
        elif name=='exit-return':anchors=[dict(frame_idx=60,bbox=geometry(name,60)[0],hide_from_frame=32)]
        track=raw if not anchors else track_object(str(video),(box[0],box[1]),initial_bbox=box,recovery_points=anchors,
                                                   output_path=str(work/(name+'-corrected.json')))
        measured=accuracy(track['track_data'],truth)
        assert measured['missed_visible_frames']==0 and measured['wrong_visible_frames']==0,(name,measured)
        assert measured['centre_error_p95_pixels']<8,(name,measured)
        if anchors:
            anchor=anchors[0]
            assert all(row['confidence']==0 for row in track['track_data'][anchor['hide_from_frame']:anchor['frame_idx']])
        xml=work/(name+'.xml');export_premiere_xml(str(video),[TimeSegment(0,4)],str(xml))
        project=work/(name+'.fcproj');cli('--save-as',project,'import',xml)
        placed=place_asset(str(project),str(work),str(logo),0,4)
        before=Path(placed['output_path']).read_bytes()
        source_id=_clips(active_sequence(json.loads(project.read_text(encoding='utf-8'))))[0]['id']
        result=apply_tracking(placed['output_path'],str(work),track['output_path'],placed['placed_clip'],source_id)
        assert Path(placed['output_path']).read_bytes()==before
        native=out/(name+'-native.mp4')
        cli('--project',result['output_path'],'export',native,'--format','h264','--gpu-rendering','off')
        run([get_ffmpeg_path(),'-v','error','-i',native,'-f','null','-'])
        reader=FrameReader(str(native));errors=[];size_errors=[];hidden=visible=0
        try:
            for i,row in enumerate(track['track_data']):
                ok,frame=reader.read();assert ok,(name,i)
                mask=(frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90)
                count,_,stats,centres=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
                candidates=[j for j in range(1,count) if stats[j,cv2.CC_STAT_AREA]>200]
                if not row['confidence']:assert not candidates,(name,i);hidden+=1;continue
                assert candidates,(name,i)
                ident=max(candidates,key=lambda j:stats[j,cv2.CC_STAT_AREA]);centre=centres[ident]
                errors.append(max(abs(centre[0]-row['x']-row['width']/2),abs(centre[1]-row['y']-row['height']/2)))
                size_errors.append(abs(stats[ident,cv2.CC_STAT_WIDTH]-36*row['width']/box[2]))
                visible+=1
        finally:reader.release()
        assert max(errors)<4 and max(size_errors)<5,(name,max(errors),max(size_errors))
        rendered=annotate_tracked(str(video),track['track_data'],dict(type='image',image_path=str(logo)),output_path=str(out/(name+'-rendered.mp4')))
        reader=FrameReader(rendered);rendered_frames=0
        try:
            for i,row in enumerate(track['track_data']):
                ok,frame=reader.read();assert ok,(name,i,'rendered')
                mask=(frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90)
                count,_,stats,centres=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
                candidates=[j for j in range(1,count) if stats[j,cv2.CC_STAT_AREA]>200]
                if not row['confidence']:assert not candidates,(name,i,'rendered hidden')
                else:
                    assert candidates,(name,i,'rendered visible')
                    ident=max(candidates,key=lambda j:stats[j,cv2.CC_STAT_AREA]);centre=centres[ident]
                    assert max(abs(centre[0]-row['x']-row['width']/2),abs(centre[1]-row['y']-row['height']/2))<2
                rendered_frames+=1
            assert not reader.read()[0],(name,'unexpected extra rendered frame')
        finally:reader.release()
        case.update(status='passed',manual_anchors=anchors,corrected=measured,project=result['output_path'],
                    native_output=str(native),rendered_output=rendered,source_project_unchanged=True,
                    native_frames_verified=visible+hidden,hidden_frames_verified=hidden,
                    rendered_frames_verified=rendered_frames,
                    max_native_centre_error_pixels=max(errors),max_native_width_error_pixels=max(size_errors),
                    source_sha256=hashlib.sha256(video.read_bytes()).hexdigest())
        report['cases'].append(case)
        (out/'Tracking-Stress-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('PASS '+name,flush=True)
    target='Tracking-Stress-Baseline.json' if args.measure_only else 'Tracking-Stress-Results.json'
    (out/target).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
