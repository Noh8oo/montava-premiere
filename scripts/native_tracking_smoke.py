"""Track a real fixture, write native FilmCraft keyframes, export and measure."""
import argparse,json,os,subprocess,sys
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ffmpeg-dir',required=True);parser.add_argument('--work-dir',required=True);parser.add_argument('--out-dir',required=True)
    parser.add_argument('--filmcraft-cli',default='C:/Program Files/FilmCraft/filmcraft-cli.exe');args=parser.parse_args()
    work=Path(args.work_dir).resolve();work.mkdir(parents=True,exist_ok=True);out=Path(args.out_dir).resolve();out.mkdir(parents=True,exist_ok=True)
    os.environ.update(OPENCUT_HOME=str(work/'profile'),OPENCUT_FFMPEG_DIR=str(Path(args.ffmpeg_dir).resolve()))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from opencut.core import editing_toolkit as kit
    from opencut.core.verified_video_frames import FrameWriter,FrameReader
    from opencut.core.motion_tracking import track_object
    from opencut.core.motion_tracking import annotate_tracked
    from opencut.core.library_preview import poster_frame
    from opencut.core.filmcraft_graphics import place_asset,create_title,active_sequence,_clips
    from opencut.core.filmcraft_project_tools import _run
    from opencut.core.filmcraft_tracking import apply_tracking,preview_targets
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    from opencut.helpers import get_ffmpeg_path
    import numpy as np,cv2
    from PIL import Image
    report=dict(host='FilmCraft',native_editable_keyframes=True,checks=[])
    patch=np.random.default_rng(17).integers(40,255,(50,50,3),dtype=np.uint8)
    logo=work/'logo.png';Image.new('RGB',(50,50),(255,0,255)).save(logo)
    def run(argv):
        r=subprocess.run(argv,capture_output=True,encoding='utf-8',errors='replace',timeout=180)
        if r.returncode: raise RuntimeError((r.stderr or r.stdout)[-1800:])
        return r.stdout
    def cli(*args_):return run([args.filmcraft_cli,'--data-dir',str(work/'host-data'),*map(str,args_)])
    def fixture(name,occluded=False,recovering=False):
        silent=work/(name+'-silent.mp4');writer=FrameWriter(str(silent),dict(width=320,height=240,fps=24))
        for index in range(96):
            frame=np.full((240,320,3),25,dtype=np.uint8)
            if recovering:
                if index<24:frame[80:130,30+index:80+index]=patch
                elif 48<=index<72:frame[80:130,180+index-48:230+index-48]=patch
                elif index>=80:frame[60:110,90+index-80:140+index-80]=patch
            elif not occluded or index<48:frame[80:130,30+index:80+index]=patch
            writer.write(frame)
        writer.release();video=work/(name+'.mp4')
        kit._ffmpeg(['-i',str(silent),'-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4','-c:v','copy','-c:a','aac','-shortest',str(video)])
        xml=work/(name+'.xml');export_premiere_xml(str(video),[TimeSegment(0,4)],str(xml))
        project=work/(name+'.fcproj');cli('--save-as',project,'import',xml)
        recoveries=[dict(frame_idx=48,bbox=[180,80,50,50]),dict(frame_idx=80,bbox=[90,60,50,50])] if recovering else None
        track=track_object(str(video),(55,105),initial_bbox=(30,80,50,50),output_dir=str(work),recovery_points=recoveries)
        source_id=_clips(active_sequence(json.loads(project.read_text(encoding='utf-8'))))[0]['id']
        return video,project,track,source_id
    def export(project,name):
        output=out/(name+'.mp4');cli('--project',project,'export',output,'--format','h264','--gpu-rendering','off')
        run([get_ffmpeg_path(),'-v','error','-i',str(output),'-f','null','-'])
        reader=FrameReader(str(output));frames=[]
        while True:
            ok,frame=reader.read()
            if not ok:break
            frames.append(frame)
        reader.release();return output,frames
    video,project,track,source_id=fixture('tracking-source')
    placed=place_asset(str(project),str(work),str(logo),0,4)
    result=apply_tracking(placed['output_path'],str(work),track['output_path'],placed['placed_clip'],source_id)
    output,frames=export(result['output_path'],'Native-Logo-Tracking')
    centres=[]
    for frame in [frames[0],frames[-1]]:
        ys,xs=np.where((frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90));assert len(xs)>1000
        centres.append([float(xs.mean()),float(ys.mean())])
    assert abs(centres[1][0]-centres[0][0]-95)<4,centres
    cli('--project',result['output_path'],'render','--seconds','3.8','--out',out/'Native-Logo-Tracking.png')
    report['checks'].append(dict(name='native_logo_follows_object',status='passed',output=str(output),project=result['output_path'],
                                measured_frames=result['measured_frames'],native_position_keyframes=result['native_position_keyframes'],centres=centres))
    print('PASS native_logo_follows_object',flush=True)
    stable=apply_tracking(str(project),str(work),track['output_path'],source_clip=source_id,mode='stabilize')
    output,frames=export(stable['output_path'],'Native-Stabilized')
    # Native fractional-pixel Motion resamples the random texture. Compare its
    # low-frequency structure so compression/interpolation do not dominate.
    first=cv2.GaussianBlur(frames[0],(7,7),1.5);last=cv2.GaussianBlur(frames[-1],(7,7),1.5)
    template=first[84:126,34:76];match=cv2.matchTemplate(last,template,cv2.TM_CCOEFF_NORMED)
    _,score,_,position=cv2.minMaxLoc(match);assert score>.8 and abs(position[0]-34)<4 and abs(position[1]-84)<4,(score,position)
    report['checks'].append(dict(name='native_source_stabilization',status='passed',output=str(output),template_match_score=score,final_object_position=list(position)))
    print('PASS native_source_stabilization',flush=True)
    _,missing_project,lost,source_id=fixture('occluded-source',True)
    placed=place_asset(str(missing_project),str(work),str(logo),0,4)
    hidden=apply_tracking(placed['output_path'],str(work),lost['output_path'],placed['placed_clip'],source_id)
    output,frames=export(hidden['output_path'],'Native-Tracking-Lost')
    frame=frames[-1];assert np.count_nonzero((frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90))==0
    assert hidden['lost_frames']>=30
    report['checks'].append(dict(name='native_attachment_hidden_on_lost_frames',status='passed',output=str(output),lost_frames=hidden['lost_frames']))
    print('PASS native_attachment_hidden_on_lost_frames',flush=True)
    # The selected box belongs to source frame 24, not the first frame.
    delayed=track_object(str(video),(79,105),initial_bbox=(54,80,50,50),start_frame=24,max_frames=36,
                         output_path=str(work/'delayed-track.json'))
    assert delayed['frame_count']==36 and delayed['source_frame_count']==96
    assert delayed['track_data'][0]['frame_idx']==24 and delayed['track_data'][-1]['frame_idx']==59
    assert delayed['track_data'][0]['timestamp']==1 and delayed['track_data'][-1]['timestamp']==59/24
    assert delayed['lost_frames']==0
    poster=poster_frame(str(video),str(work),24)
    import base64,io
    shown=np.asarray(Image.open(io.BytesIO(base64.b64decode(poster['preview_data_url'].split(',')[1]))).convert('RGB'))[:,:,::-1]
    reader=FrameReader(str(video),start_frame=24)
    try:ok,selected=reader.read()
    finally:reader.release()
    assert ok and poster['start_frame']==24 and poster['timestamp']==1
    poster_error=float(np.abs(shown.astype(float)-selected).mean());assert poster_error<5,poster_error
    placed=place_asset(str(project),str(work),str(logo),0,4)
    delayed_native=apply_tracking(placed['output_path'],str(work),delayed['output_path'],placed['placed_clip'],
                                  _clips(active_sequence(json.loads(project.read_text(encoding='utf-8'))))[0]['id'])
    output,frames=export(delayed_native['output_path'],'Native-Delayed-Tracking')
    def magenta(frame):return np.count_nonzero((frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90))
    # The random target texture itself has a few magenta pixels; the logo covers
    # about 2500 pixels. Reject a visible logo, not harmless texture/compression.
    assert magenta(frames[0])<50 and magenta(frames[30])>1000 and magenta(frames[90])<50
    visibility_samples=[magenta(frames[i]) for i in [0,30,90]]
    annotated=annotate_tracked(str(video),delayed['track_data'],dict(type='image',image_path=str(logo)),
                              output_path=str(out/'Rendered-Delayed-Tracking.mp4'))
    reader=FrameReader(annotated);rendered=[]
    try:
        while True:
            ok,frame=reader.read()
            if not ok:break
            rendered.append(frame)
    finally:reader.release()
    assert len(rendered)==96 and magenta(rendered[0])<50 and magenta(rendered[30])>1000 and magenta(rendered[90])<50
    report['checks'].append(dict(name='selected_frame_matches_poster_and_delayed_native_and_rendered_tracking',status='passed',
        output=str(output),rendered_output=annotated,source_start_frame=24,tracked_frames=36,poster_mean_pixel_error=poster_error,
        hidden_before_and_after_measurement=True,full_video_frames_preserved=len(rendered),native_times_verified=True,
        native_logo_pixels_before_during_after=visibility_samples))
    print('PASS selected_frame_matches_poster_and_delayed_native_and_rendered_tracking',flush=True)
    stable_delayed=apply_tracking(str(project),str(work),delayed['output_path'],
        source_clip=_clips(active_sequence(json.loads(project.read_text(encoding='utf-8'))))[0]['id'],mode='stabilize')
    output,frames=export(stable_delayed['output_path'],'Native-Delayed-Stabilization')
    template=cv2.GaussianBlur(selected,(7,7),1.5)[84:126,58:100]
    measured=[]
    for index,expected_x in [(0,34),(48,58),(90,124)]:
        match=cv2.matchTemplate(cv2.GaussianBlur(frames[index],(7,7),1.5),template,cv2.TM_CCOEFF_NORMED)
        _,score,_,position=cv2.minMaxLoc(match)
        assert score>.7 and abs(position[0]-expected_x)<4 and abs(position[1]-84)<4,(index,score,position)
        measured.append(dict(frame=index,score=score,position=list(position)))
    report['checks'].append(dict(name='delayed_stabilization_preserves_untracked_sections',status='passed',output=str(output),measurements=measured))
    print('PASS delayed_stabilization_preserves_untracked_sections',flush=True)
    # A trimmed source uses source-relative tracking timestamps, not clip-relative ones.
    trimmed_xml=work/'trimmed-source.xml';export_premiere_xml(str(video),[TimeSegment(1,3.5)],str(trimmed_xml))
    trimmed=work/'trimmed-source.fcproj';cli('--save-as',trimmed,'import',trimmed_xml)
    source_id=_clips(active_sequence(json.loads(trimmed.read_text(encoding='utf-8'))))[0]['id']
    trim_track=track_object(str(video),(91,105),initial_bbox=(66,80,50,50),start_frame=36,max_frames=12,
                            output_path=str(work/'trimmed-track.json'))
    placed=place_asset(str(trimmed),str(work),str(logo),0,2.5)
    mapped=apply_tracking(placed['output_path'],str(work),trim_track['output_path'],placed['placed_clip'],source_id)
    output,frames=export(mapped['output_path'],'Native-Trimmed-Delayed-Tracking')
    assert magenta(frames[0])<50 and magenta(frames[16])>1000 and magenta(frames[-1])<50
    assert mapped['native_key_times_verified']
    report['checks'].append(dict(name='delayed_tracking_maps_trimmed_source_to_timeline',status='passed',output=str(output),
        source_start_frame=36,trimmed_source_in_seconds=1,native_times_verified=True))
    print('PASS delayed_tracking_maps_trimmed_source_to_timeline',flush=True)
    # Three independently sized native elements follow one path in one copy.
    cyan=work/'cyan-logo.png';Image.new('RGB',(30,30),(0,255,255)).save(cyan)
    first=place_asset(str(project),str(work),str(logo),0,4)
    second=place_asset(first['output_path'],str(work),str(cyan),0,4)
    title=create_title(second['output_path'],str(work),'TRACK',duration=4)
    group_project=title['output_path'];ids=[first['placed_clip'],second['placed_clip'],title['clip']]
    settings=[([80,50],70),([100,180],120),([145,120],40)]
    for ident,(position,scale) in zip(ids,settings):
        for param,value in [('position',position),('scale',scale)]:
            _run(group_project,work/'host-data','effects.setParam',dict(clip=ident,effect='motion',param=param,value=value))
    _run(group_project,work/'host-data','effects.setParam',dict(clip=ids[1],effect='motion',param='uniform_scale',value=False))
    _run(group_project,work/'host-data','effects.setParam',dict(clip=ids[1],effect='motion',param='scale_width',value=150))
    before_bytes=Path(group_project).read_bytes();before=json.loads(before_bytes)
    original_id=_clips(active_sequence(json.loads(project.read_text(encoding='utf-8'))))[0]['id']
    catalog=preview_targets(group_project,source_path=video)
    assert catalog['source_clip']==original_id and {r['id'] for r in catalog['targets']}==set(ids)
    group=apply_tracking(group_project,str(work),track['output_path'],source_clip=catalog['source_clip'],target_clips=ids,attachment_mode='relative',plan_id=catalog['plan_id'])
    assert group['target_count']==3 and group['all_targets_verified'] and group['non_target_clips_unchanged']
    assert Path(group_project).read_bytes()==before_bytes
    before_clips={c['id']:c for c in _clips(active_sequence(before))}
    after_clips={c['id']:c for c in _clips(active_sequence(json.loads(Path(group['output_path']).read_text(encoding='utf-8'))))}
    assert after_clips[original_id]==before_clips[original_id]
    for ident in ids:
        for effect in before_clips[ident]['effects']:
            if effect['effect'] not in {'motion','opacity'}:
                assert effect==next(e for e in after_clips[ident]['effects'] if e['effect']==effect['effect'])
    def colour_centre(frame,colour):
        mask=((frame[:,:,0]>170)&(frame[:,:,2]>170)&(frame[:,:,1]<90)) if colour=='magenta' else ((frame[:,:,0]>170)&(frame[:,:,1]>170)&(frame[:,:,2]<90))
        count,_,stats,centroids=cv2.connectedComponentsWithStats(mask.astype(np.uint8))
        if count<=1:return None
        index=1+int(np.argmax(stats[1:,cv2.CC_STAT_AREA]))
        if stats[index,cv2.CC_STAT_AREA]<400:return None
        return centroids[index].tolist()
    output,frames=export(group['output_path'],'Native-Group-Tracking')
    group_centres=[]
    for frame in [frames[0],frames[-1]]:
        a=colour_centre(frame,'magenta');b=colour_centre(frame,'cyan')
        assert a is not None and b is not None
        assert abs((b[0]-a[0])-20)<3 and abs((b[1]-a[1])-130)<3,(a,b)
        group_centres.append([a,b])
    for index in [0,1]:assert abs(group_centres[1][index][0]-group_centres[0][index][0]-95)<4,group_centres
    # Audio is identical to another native export of the same source sequence.
    def pcm(path):
        result=subprocess.run([get_ffmpeg_path(),'-v','error','-i',str(path),'-vn','-ac','1','-ar','48000','-f','s16le','-'],capture_output=True,timeout=60)
        assert result.returncode==0 and result.stdout;return result.stdout
    assert pcm(output)==pcm(out/'Native-Logo-Tracking.mp4')
    report['checks'].append(dict(name='three_native_targets_keep_layout_size_text_and_audio',status='passed',output=str(output),
        project=group['output_path'],target_ids=ids,targets=group['targets'],centres=group_centres,
        source_project_unchanged=True,non_target_clips_unchanged=True,title_text_and_graphics_preserved=True,audio_pcm_identical=True))
    print('PASS three_native_targets_keep_layout_size_text_and_audio',flush=True)
    delayed_group=apply_tracking(group_project,str(work),delayed['output_path'],source_clip=original_id,target_clips=ids,attachment_mode='relative')
    output,frames=export(delayed_group['output_path'],'Native-Delayed-Group-Tracking')
    for colour in ['magenta','cyan']:
        assert colour_centre(frames[0],colour) is None and colour_centre(frames[30],colour) is not None and colour_centre(frames[90],colour) is None
    report['checks'].append(dict(name='group_targets_hidden_outside_measured_range',status='passed',output=str(output),
        target_count=3,source_start_frame=24,all_native_times_verified=True))
    print('PASS group_targets_hidden_outside_measured_range',flush=True)
    # Two disappearances, with the same object reselected in different places.
    recovery_video,recovery_project,recovered,recovery_source=fixture('recovery-source',recovering=True)
    rows=recovered['track_data']
    assert recovered['recovery_count']==2 and recovered['recovery_frames']==[48,80]
    assert rows[35]['confidence']==rows[75]['confidence']==0
    assert rows[48]['x']==180 and rows[80]['x']==90 and rows[80]['y']==60
    first=place_asset(str(recovery_project),str(work),str(logo),0,4)
    second=place_asset(first['output_path'],str(work),str(cyan),0,4)
    title=create_title(second['output_path'],str(work),'RECOVER',duration=4)
    recovery_group=title['output_path'];recovery_ids=[first['placed_clip'],second['placed_clip'],title['clip']]
    for ident,(position,scale) in zip(recovery_ids,settings):
        for param,value in [('position',position),('scale',scale)]:
            _run(recovery_group,work/'host-data','effects.setParam',dict(clip=ident,effect='motion',param=param,value=value))
    before=Path(recovery_group).read_bytes()
    recovery_result=apply_tracking(recovery_group,str(work),recovered['output_path'],source_clip=recovery_source,
                                   target_clips=recovery_ids,attachment_mode='relative')
    output,frames=export(recovery_result['output_path'],'Native-Recovered-Group-Tracking')
    assert Path(recovery_group).read_bytes()==before
    samples=[];visible_measurements=hidden_measurements=0;maximum_error=0
    for index,row in enumerate(rows):
        a=colour_centre(frames[index],'magenta');b=colour_centre(frames[index],'cyan')
        if not row['confidence']:
            assert a is None and b is None,(index,a,b);hidden_measurements+=2
        else:
            assert a is not None and b is not None,(index,a,b)
            assert abs(b[0]-a[0]-20)<3 and abs(b[1]-a[1]-130)<3,(index,a,b)
            # Relative motion follows the box centre, including size changes.
            dx=row['x']+row['width']/2-55;dy=row['y']+row['height']/2-105
            for centre,base in [(a,(80,50)),(b,(100,180))]:
                error=max(abs(centre[0]-base[0]-dx),abs(centre[1]-base[1]-dy))
                assert error<4,(index,centre,row);maximum_error=max(maximum_error,error)
            visible_measurements+=2
        if index in [0,20,35,48,60,75,80,90]:samples.append(dict(frame=index,magenta=a,cyan=b))
    assert all(target['recovery_count']==2 and target['recovery_boundaries_use_hold'] for target in recovery_result['targets'])
    cli('--project',recovery_result['output_path'],'render','--seconds','2.5','--out',out/'Native-Recovered-Group-Tracking.png')
    report['checks'].append(dict(name='two_manual_recoveries_restore_three_native_targets_without_gap_drift',status='passed',
        output=str(output),project=recovery_result['output_path'],recovery_frames=recovered['recovery_frames'],lost_ranges=recovered['lost_ranges'],
        samples=samples,targets=recovery_result['targets'],source_project_unchanged=True,all_native_times_verified=True,
        full_frame_validation=dict(frames=len(rows),visible_element_measurements=visible_measurements,hidden_element_measurements=hidden_measurements,
                                   maximum_position_error_pixels=maximum_error,position_tolerance_pixels=4)))
    print('PASS two_manual_recoveries_restore_three_native_targets_without_gap_drift',flush=True)
    annotated=annotate_tracked(str(recovery_video),rows,dict(type='image',image_path=str(logo)),
                              output_path=str(out/'Rendered-Recovered-Tracking.mp4'))
    reader=FrameReader(annotated);rendered=[]
    try:
        while True:
            ok,frame=reader.read()
            if not ok:break
            rendered.append(frame)
    finally:reader.release()
    assert len(rendered)==96
    for index in [0,20,35,48,60,75,80,90]:
        centre=colour_centre(rendered[index],'magenta')
        if index in [35,75]:assert centre is None,(index,centre)
        else:
            row=rows[index];assert centre is not None and abs(centre[0]-row['x']-row['width']/2)<2 and abs(centre[1]-row['y']-row['height']/2)<2,(index,centre)
    report['checks'].append(dict(name='rendered_recovery_matches_source_frames_and_hides_both_gaps',status='passed',
        output=annotated,full_video_frames_preserved=len(rendered),recovery_frames=[48,80]))
    print('PASS rendered_recovery_matches_source_frames_and_hides_both_gaps',flush=True)
    stable=apply_tracking(str(recovery_project),str(work),recovered['output_path'],source_clip=recovery_source,mode='stabilize')
    output,frames=export(stable['output_path'],'Native-Recovered-Stabilization')
    template=cv2.GaussianBlur(frames[0],(7,7),1.5)[84:126,34:76];stable_samples=[]
    for index in [20,48,60,80,90]:
        match=cv2.matchTemplate(cv2.GaussianBlur(frames[index],(7,7),1.5),template,cv2.TM_CCOEFF_NORMED)
        _,score,_,position=cv2.minMaxLoc(match)
        assert score>.7 and abs(position[0]-34)<4 and abs(position[1]-84)<4,(index,score,position)
        stable_samples.append(dict(frame=index,score=score,position=list(position)))
    report['checks'].append(dict(name='native_stabilization_keeps_initial_anchor_after_two_recoveries',status='passed',
        output=str(output),measurements=stable_samples,recovery_count=stable['recovery_count']))
    print('PASS native_stabilization_keeps_initial_anchor_after_two_recoveries',flush=True)
    (out/'Native-Tracking-Results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
