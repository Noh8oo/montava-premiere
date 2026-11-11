"""Attach a native element group, or stabilize a source, on one verified copy."""
import json
import math
import hashlib
from pathlib import Path

from opencut.core import editing_toolkit as kit
from opencut.core.filmcraft_graphics import _edit_copy,_batch,_clips,active_sequence,TPS
from opencut.core.filmcraft_project_tools import _load


def _simplify(points,tolerance=1):
    """Preserve both sides of visibility and manual recovery boundaries."""
    keep={0,len(points)-1}
    for i in range(1,len(points)):
        if (points[i]['visible']!=points[i-1]['visible']
                or points[i].get('segment_id',0)!=points[i-1].get('segment_id',0)): keep.update([i-1,i])
    anchors=sorted(keep);stack=list(zip(anchors,anchors[1:]))
    while stack:
        lo,hi=stack.pop()
        if hi-lo<2:continue
        a,b=points[lo],points[hi];span=b['time']-a['time'];best=0;index=None
        for i in range(lo+1,hi):
            p=points[i];t=(p['time']-a['time'])/max(span,1)
            error=max(abs(p['x']-(a['x']+(b['x']-a['x'])*t)),abs(p['y']-(a['y']+(b['y']-a['y'])*t)),
                      abs(p['scale']-(a['scale']+(b['scale']-a['scale'])*t))*2)
            if 'width_scale' in a:
                error=max(error,abs(p['width_scale']-(a['width_scale']+(b['width_scale']-a['width_scale'])*t))*2)
            if error>best: best,index=error,i
        if best>tolerance:
            keep.add(index);stack.extend([(lo,index),(index,hi)])
    return [points[i] for i in sorted(keep)]


def _target_ids(target_clip,target_clips,mode):
    if mode not in {'attach','stabilize'}:raise ValueError('Choose attach or stabilize')
    if mode=='stabilize':
        if target_clips is not None:raise ValueError('Stabilization targets the source clip only')
        return None
    if target_clip is not None and target_clips is not None:raise ValueError('Provide target_clip or target_clips, not both')
    ids=target_clips if target_clips is not None else [target_clip]
    if not isinstance(ids,list) or not 1<=len(ids)<=16:raise ValueError('Select 1–16 target clip IDs')
    if any(type(ident) is not int or ident<0 for ident in ids):raise ValueError('Target clip IDs must be non-negative integers')
    if len(set(ids))!=len(ids):raise ValueError('Target clip IDs must be unique')
    return ids


def preview_targets(filepath,source_clip=None,source_path=None):
    source,data,digest=_load(filepath);sequence=active_sequence(data);clips=_clips(sequence)
    if source_clip is not None and (type(source_clip) is not int or source_clip<0):raise ValueError('Source clip ID must be a non-negative integer')
    if source_clip is not None:original=next((c for c in clips if c['id']==source_clip),None)
    elif source_path:
        wanted=Path(source_path).resolve()
        def matches(clip):
            media=data['project']['items'].get(str(clip.get('item')),{}).get('kind',{}).get('Media',{})
            movie=media.get('media',{}).get('File',{}).get('path')
            return movie and Path(movie).resolve()==wanted
        original=next((c for c in clips if matches(c)),None)
    else:original=clips[0] if clips else None
    if original is None:raise ValueError('Source video clip was not found in the active sequence')
    rows=[]
    for index,track in enumerate(sequence.get('video_tracks',[]),1):
        for clip in track.get('items',[]):
            if 'id' not in clip or clip['id']==original['id']:continue
            if len(rows)>=1000:raise ValueError('The active sequence has over 1000 target elements; use a smaller sequence for selection')
            names={e.get('effect') for e in clip.get('effects',[])}
            reason=''
            if clip.get('reverse') or clip.get('speed',1)!=1:reason='يلزم عنصر أمامي بسرعة 100%'
            elif not {'motion','opacity'}<=names:reason='لا توجد معاملات حركة وشفافية قابلة للتعديل'
            rows.append(dict(id=clip['id'],name=clip.get('name') or f'عنصر على V{index}',track=index,
                             start=clip['start']/TPS,duration=clip['duration']/TPS,available=not reason,reason=reason))
    return dict(source_project=str(source),plan_id=digest,source_clip=original['id'],targets=rows,max_targets=16,requires_review=True)


def _target_plan(target,original,points,fps,scene_point,mode,attachment_mode):
    if target.get('speed',1)!=1 or target.get('reverse'):
        raise ValueError('Native tracking currently requires forward clips at 100% speed')
    motion=next(e for e in target['effects'] if e['effect']=='motion')['params']
    base_position=motion['position']['value']['Vec2'];base_scale=motion['scale']['value']['Float']
    width_scale=motion['scale_width']['value']['Float']
    opacity=next(e for e in target['effects'] if e['effect']=='opacity')['params']['opacity']
    base_opacity=opacity['value']['Float'];reference=None;output=[]
    for p in points:
        timeline=original['start']/TPS+p['seconds']-original['source_in']/TPS
        if not original['start']/TPS<=timeline<(original['start']+original['duration'])/TPS:continue
        if not target['start']/TPS<=timeline<(target['start']+target['duration'])/TPS:continue
        if reference is None:reference=p
        transformed=scene_point(p);origin=scene_point(reference)
        if mode=='stabilize':
            x=base_position['x']-(transformed['x']-origin['x']) if p['visible'] else base_position['x']
            y=base_position['y']-(transformed['y']-origin['y']) if p['visible'] else base_position['y'];scale=base_scale
        else:
            if attachment_mode=='relative':
                x=base_position['x']+transformed['x']-origin['x']
                y=base_position['y']+transformed['y']-origin['y']
            else:x,y=transformed['x'],transformed['y']
            scale=base_scale*p['width']/reference['width']
        output.append(dict(time=round(timeline*TPS),x=x,y=y,scale=scale,
                           width_scale=width_scale*p['width']/reference['width'],visible=p['visible'],segment_id=p.get('segment_id',0)))
    if not output:raise ValueError(f"No tracking points overlap target clip {target['id']}")
    reduced=_simplify(output)
    positions=[(p['time'],[p['x'],p['y']]) for p in reduced]
    after_measurement=min(output[-1]['time']+round(TPS/fps),original['start']+original['duration'])
    reset_position=False
    if mode=='stabilize':
        base=[base_position['x'],base_position['y']]
        if positions[0][0]>target['start']:positions.insert(0,(target['start'],base))
        if after_measurement<target['start']+target['duration']:
            positions.append((after_measurement,base));reset_position=True
    requested={('motion','position'):positions}
    if mode=='attach':
        opacity_keys=[(p['time'],base_opacity if p['visible'] else 0) for p in reduced]
        if output[0]['time']>target['start']:opacity_keys.insert(0,(target['start'],0))
        if after_measurement<target['start']+target['duration']:opacity_keys.append((after_measurement,0))
        requested.update({('motion','scale'):[(p['time'],p['scale']) for p in reduced],('opacity','opacity'):opacity_keys})
        if not motion['uniform_scale']['value']['Bool']:
            requested[('motion','scale_width')]=[(p['time'],p['width_scale']) for p in reduced]
    if any(len(keys)>2000 for keys in requested.values()):raise ValueError('Tracking path is too complex for one host write; split the clip')
    holds={(effect,param,time) for (effect,param),keys in requested.items() for time,_ in keys
           if param=='opacity' or (param=='position' and reset_position and time==output[-1]['time'])}
    # Hold the last value before a reset, including size: source and timeline
    # frame grids may differ, so even a one-source-frame linear jump can drift.
    for previous,current in zip(output,output[1:]):
        if (previous['segment_id']!=current['segment_id']
                or previous['visible']!=current['visible']):
            holds.update((effect,param,previous['time']) for effect,param in requested)
    return dict(target=target,requested=requested,holds=holds,report=dict(target_clip=target['id'],mode=mode,
        attachment_mode=attachment_mode if mode=='attach' else None,measured_frames=len(output),native_position_keyframes=len(positions),
        lost_frames=sum(not p['visible'] for p in output),native_editable_keyframes=True,
        recovery_count=sum(a['segment_id']!=b['segment_id'] for a,b in zip(output,output[1:])),
        recovery_boundaries_use_hold=True,
        attachments_hidden_on_loss=mode=='attach',attachments_hidden_outside_measured_range=mode=='attach',
        source_start_seconds=points[0]['seconds'],untracked_stabilization_uses_original_position=mode=='stabilize',
        relative_position_preserved=mode=='attach' and attachment_mode=='relative',native_key_times_verified=True))


def _target_commands(plan):
    target=plan['target'];commands=[]
    for (effect,param),keys in plan['requested'].items():
        state=next(e for e in target['effects'] if e['effect']==effect)['params'][param]
        commands.extend(('effects.deleteKeyframe',dict(clip=target['id'],effect=effect,param=param,mediaTime=k['time'])) for k in state.get('keyframes',[]))
        for index,(time,value) in enumerate(keys):
            commands.append(('effects.setParam',dict(clip=target['id'],effect=effect,param=param,value=value,time=time,keyframe=True,merge=True,begin=index==0)))
            if (effect,param,time) in plan['holds']:
                commands.append(('effects.setInterpolation',dict(clip=target['id'],effect=effect,param=param,
                    mediaTime=target['source_in']+time-target['start'],interpolation='hold')))
    return commands


def _verify_target(after,plan):
    target=plan['target']
    for (effect,param),keys in plan['requested'].items():
        actual=next(e for e in after['effects'] if e['effect']==effect)['params'][param].get('keyframes',[])
        if len(actual)!=len(keys):raise RuntimeError('Native tracking key count did not match for '+param)
        for (time,expected),frame in zip(keys,actual):
            value=frame['value'];numbers=[value['Vec2']['x'],value['Vec2']['y']] if param=='position' else [value['Float']]
            wanted=expected if param=='position' else [expected]
            if frame['time']!=target['source_in']+time-target['start'] or any(abs(a-b)>.01 for a,b in zip(numbers,wanted)):
                raise RuntimeError('Native tracking values or source times did not match for '+param)
            if (effect,param,time) in plan['holds'] and frame.get('interp')!='Hold':
                raise RuntimeError('Native tracking boundary must use hold interpolation')


def apply_tracking(filepath,output_dir,track_path,target_clip=None,source_clip=None,mode='attach',*,target_clips=None,attachment_mode='center',plan_id=None):
    ids=_target_ids(target_clip,target_clips,mode)
    if attachment_mode not in {'center','relative'}:raise ValueError('Choose center or relative attachment mode')
    if source_clip is not None and (type(source_clip) is not int or source_clip<0):raise ValueError('Source clip ID must be a non-negative integer')
    from opencut.security import validate_filepath
    source=Path(validate_filepath(track_path))
    if source.stat().st_size>30_000_000: raise ValueError('Tracking data file is too large')
    payload=json.loads(source.read_text(encoding='utf-8'))
    if not isinstance(payload,dict):raise ValueError('Tracking data must be an object')
    raw=payload.get('points')
    if not isinstance(raw,list) or not 1<=len(raw)<=100000: raise ValueError('Provide 1–100000 measured tracking points')
    width=kit.number(payload.get('video_width'),2,16384,'tracking width')
    height=kit.number(payload.get('video_height'),2,16384,'tracking height')
    fps=kit.number(payload.get('fps'),.01,1000,'tracking fps')
    if payload.get('timestamp_origin','source')!='source':raise ValueError('Tracking times must be relative to the source video')
    previous=-1;previous_segment=0;points=[]
    for row in raw:
        if not isinstance(row,dict): raise ValueError('Invalid tracking point')
        time=kit.number(row.get('timestamp'),0,86400,'tracking time')
        if time<=previous: raise ValueError('Tracking times must increase')
        previous=time
        w=kit.number(row.get('width'),2,width*2,'tracked width');h=kit.number(row.get('height'),2,height*2,'tracked height')
        x=kit.number(row.get('x'),-width*2,width*3,'tracked x');y=kit.number(row.get('y'),-height*2,height*3,'tracked y')
        visible=kit.number(row.get('confidence',0),0,1,'tracker success flag')>.3
        segment=row.get('segment_id',0)
        if type(segment) is not int or not previous_segment<=segment<=min(previous_segment+1,32):
            raise ValueError('Tracking segment IDs must increase one at a time within 0–32')
        if segment!=previous_segment and not visible:raise ValueError('A manual recovery must start with a visible measurement')
        previous_segment=segment
        points.append(dict(seconds=time,x=x+w/2,y=y+h/2,width=w,visible=visible,segment_id=segment))
    def mutate(project,folder,before):
        if plan_id is not None and _load(project)[2]!=plan_id:raise ValueError('Project changed after selecting tracking targets; read the list again')
        sequence=active_sequence(before);clips=_clips(sequence)
        if not clips:raise ValueError('No video clips in the active sequence')
        original=next((c for c in clips if c['id']==source_clip),None) if source_clip is not None else clips[0]
        if not original: raise ValueError('Source clip ID was not found')
        media=before['project']['items'][str(original['item'])].get('kind',{}).get('Media',{})
        movie=media.get('media',{}).get('File',{}).get('path')
        if not movie or not payload.get('source_sha256'): raise ValueError('Run tracking again and choose its original source movie clip')
        movie=validate_filepath(movie)
        with open(movie,'rb') as handle: digest=hashlib.file_digest(handle,'sha256').hexdigest()
        if digest!=payload['source_sha256']: raise ValueError('Tracking data belongs to another source video')
        by_id={c['id']:c for c in clips}
        selected=[original['id']] if mode=='stabilize' else ids
        if any(ident not in by_id for ident in selected):raise ValueError('A target clip ID was not found in the active sequence')
        if mode=='attach' and original['id'] in selected:raise ValueError('Choose separate title/sticker targets, or use stabilize mode')
        if original.get('reverse') or original.get('speed',1)!=1:
            raise ValueError('Native tracking currently requires forward clips at 100% speed')
        actor=next(e for e in original['effects'] if e['effect']=='motion')['params']
        if original.get('scale_to_frame_size') or any(p.get('keyframes') for p in actor.values()):
            raise ValueError('Track a source with static Motion and scale-to-frame disabled, or render its transformed version first')
        anchor=actor['anchor']['value']['Vec2'];position=actor['position']['value']['Vec2']
        sy=actor['scale']['value']['Float']/100
        sx=sy if actor['uniform_scale']['value']['Bool'] else actor['scale_width']['value']['Float']/100
        angle=math.radians(actor['rotation']['value']['Float'])
        def scene_point(point):
            x=(point['x']-anchor['x'])*sx;y=(point['y']-anchor['y'])*sy
            return dict(x=position['x']+x*math.cos(angle)-y*math.sin(angle),
                        y=position['y']+x*math.sin(angle)+y*math.cos(angle))
        # Every target is planned before a single host command is sent. The
        # staging project is published only after ALL target read-backs pass.
        plans=[_target_plan(by_id[ident],original,points,fps,scene_point,mode,attachment_mode) for ident in selected]
        commands=[command for plan in plans for command in _target_commands(plan)]
        if len(commands)>20000:raise ValueError('Tracking group exceeds 20000 host commands; split the selection')
        _batch(project,folder,commands)
        after={c['id']:c for c in _clips(active_sequence(_load(project)[1]))}
        for plan in plans:_verify_target(after[plan['target']['id']],plan)
        if any(after.get(ident)!=clip for ident,clip in by_id.items() if ident not in selected):
            raise RuntimeError('Host changed a clip outside the tracking selection')
        reports=[p['report'] for p in plans]
        detail=dict(mode=mode,target_clips=selected,target_count=len(selected),targets=reports,attachment_mode=attachment_mode if mode=='attach' else None,
            tracking_points=len(points),applied_measurements=sum(r['measured_frames'] for r in reports),
            native_editable_keyframes=True,all_targets_verified=True,native_key_times_verified=True,non_target_clips_unchanged=True,
            simplification_position_tolerance_pixels=1,attachments_hidden_on_loss=mode=='attach',attachments_hidden_outside_measured_range=mode=='attach')
        if len(reports)==1:detail.update(reports[0])
        return detail
    return _edit_copy(filepath,output_dir,'native_tracking',mutate)
