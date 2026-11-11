"""Write local motion recipes and sentence zoom as editable FilmCraft keys."""
import re
from opencut.core import editing_toolkit as kit
from opencut.core.filmcraft_graphics import _edit_copy,_batch,_clips,active_sequence,TPS


def sentence_keys(words,duration,offset=0,mode='smooth',amount=1.12):
    words=kit.validate_words(words)
    if mode not in {'smooth','cut'}:raise ValueError('Choose smooth or cut zoom')
    amount=kit.number(amount,1.01,1.5,'zoom amount')
    words=[w for w in words if offset<=w['start']<offset+duration]
    if not words:raise ValueError('Transcript does not overlap this source clip')
    boundaries=[0]+[words[i+1]['start']-offset for i,w in enumerate(words[:-1]) if re.search(r'[.!?؟]$',w['text']) or words[i+1]['start']-w['end']>.65]
    keys={0:1.0};old=1.0
    for i,t in enumerate(sorted(set(boundaries))):
        target=1.0 if i%2==0 else amount
        if i:
            keys[max(max(keys),t-1/24)]=old
            next_time=boundaries[i+1] if i+1<len(boundaries) else duration
            keys[max(t,min(t+(.2 if mode=='smooth' else 0),next_time-1/24))]=target
        old=target
    keys[duration]=old
    return [dict(time=t,scale=z,anchor_x=.5,anchor_y=.5,rotation=0) for t,z in sorted(keys.items())]


def apply_motion(filepath,output_dir,preset='push_in',strength='medium',clip_id=None,words=None,mode='smooth',amount=1.12,remove=False):
    if preset not in kit.MOTION_NAMES:raise ValueError('Unknown motion preset')
    def mutate(project,folder,before):
        sequence=active_sequence(before);clips=_clips(sequence)
        if not clips:raise ValueError('The active sequence has no video clips')
        clip=next((c for c in clips if c['id']==clip_id),None) if clip_id is not None else clips[0]
        if not clip:raise ValueError('Clip ID was not found')
        if clip.get('reverse') or clip.get('speed',1)!=1:raise ValueError('Native motion requires a forward clip at 100% speed')
        settings=sequence['settings'];duration=clip['duration']/TPS
        params=next(e for e in clip['effects'] if e['effect']=='motion')['params']
        static={p:params[p]['value'] for p in ['position','scale','rotation']}
        if not remove and any(params[p].get('keyframes') for p in static):raise ValueError('This clip already has Motion animation; remove it explicitly or choose another clip')
        commands=[]
        for param in static:
            commands.extend(('effects.deleteKeyframe',dict(clip=clip['id'],effect='motion',param=param,mediaTime=k['time'])) for k in params[param].get('keyframes',[]))
        base=static['position']['Vec2'];scale=static['scale']['Float'];rotation=static['rotation']['Float']
        def values(f):
            return {'position':[base['x']+(f['anchor_x']-.5)*settings['width'],base['y']+(f['anchor_y']-.5)*settings['height']],
                    'scale':scale*f['scale'],'rotation':rotation+f['rotation']}
        sampled={}
        if remove:
            for param,value in static.items():
                raw=[value['Vec2']['x'],value['Vec2']['y']] if 'Vec2' in value else value['Float']
                commands.append(('effects.setParam',dict(clip=clip['id'],effect='motion',param=param,value=raw,keyframe=False)))
        else:
            frames=kit.motion_keyframes(preset,min(duration,3600),strength) if words is None else sentence_keys(words,duration,clip['source_in']/TPS,mode,amount)
            if len(frames)>1500:raise ValueError('Split this clip into shorter sections')
            sampled={min(round(f['time']*TPS),clip['duration']-1):f for f in frames}
            for t,f in sorted(sampled.items()):
                for param,value in values(f).items():commands.append(('effects.setParam',dict(clip=clip['id'],effect='motion',param=param,value=value,time=clip['start']+t,keyframe=True)))
        _batch(project,folder,commands)
        from opencut.core.filmcraft_project_tools import _load
        actual=next(c for c in _clips(active_sequence(_load(project)[1])) if c['id']==clip['id'])
        actual=next(e for e in actual['effects'] if e['effect']=='motion')['params']
        for param in static:
            keys=actual[param].get('keyframes',[])
            if len(keys)!=len(sampled):raise RuntimeError('Native motion key count did not match')
            for key,(t,f) in zip(keys,sorted(sampled.items())):
                if key['time']!=clip['source_in']+t:raise RuntimeError('Native motion timing did not match')
                wanted=values(f)[param];stored=key['value']
                numbers=[stored['Vec2']['x'],stored['Vec2']['y']] if param=='position' else [stored['Float']]
                if any(abs(a-b)>.001 for a,b in zip(numbers,wanted if isinstance(wanted,list) else [wanted])):raise RuntimeError('Native motion values did not match')
        return dict(clip=clip['id'],preset=preset if words is None else 'sentence_zoom',strength=strength,
                    native_editable_keyframes=True,animation_removed=bool(remove),keyframe_count_per_parameter=len(sampled))
    return _edit_copy(filepath,output_dir,'native_motion',mutate)
