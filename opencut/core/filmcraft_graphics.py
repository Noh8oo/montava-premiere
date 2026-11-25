"""Native editable FilmCraft graphics and curve operations on project copies."""
import json
import hashlib
import math
from pathlib import Path
import shutil
import subprocess

from opencut.core import editing_toolkit as kit
from opencut.core.filmcraft_project_tools import _load,_run,_cli

TPS=254016000000


def active_sequence(data):
    ident=data.get('view',{}).get('active_sequence')
    item=data['project']['items'].get(str(ident),{})
    if 'Sequence' not in item.get('kind',{}): raise ValueError('Open an active sequence in the saved project')
    return item['kind']['Sequence']


def _clips(sequence):
    return [clip for track in sequence.get('video_tracks',[]) for clip in track.get('items',[]) if 'id' in clip]


def _batch(project,folder,commands):
    path=folder/'commands.jsonl'
    path.write_text('\n'.join(json.dumps(dict(id=ident,params=params),ensure_ascii=False) for ident,params in commands),encoding='utf-8')
    result=subprocess.run([_cli(),'--data-dir',str(folder/'host-data'),'--project',str(project),'--save','run',str(path)],
                          capture_output=True,encoding='utf-8',errors='replace',timeout=180)
    if result.returncode: raise RuntimeError((result.stderr or result.stdout)[-1800:])


def _edit_copy(filepath,output_dir,label,mutate,*,audio_replacements=False):
    source,before,digest=_load(filepath)
    folder=Path(kit.artifact(output_dir,label,'work')).resolve();folder.mkdir()
    staging=folder/'working.fcproj';target=folder/(label+'.fcproj')
    receipt=dict(status='running',source_project=str(source),source_sha256=digest,host='FilmCraft')
    receipt_path=folder/'host-receipt.json'
    def save(): receipt_path.write_text(json.dumps(receipt,ensure_ascii=False,indent=2),encoding='utf-8')
    try:
        shutil.copyfile(source,staging);save()
        detail=mutate(staging,folder,before)
        _,after,_=_load(staging)
        # Existing media items and the clip timing never change in these tools.
        for key,item in before['project']['items'].items():
            if 'Sequence' not in item.get('kind',{}) and after['project']['items'].get(key)!=item:
                raise RuntimeError('Host changed an existing media item unexpectedly')
        def all_clips(sequence):
            return [c for track in sequence.get('video_tracks',[])+sequence.get('audio_tracks',[]) for c in track.get('items',[]) if 'id' in c]
        old={c['id']:c for c in all_clips(active_sequence(before))}
        new={c['id']:c for c in all_clips(active_sequence(after))}
        swaps=detail.get('audio_item_swaps',{}) if audio_replacements else {}
        for ident,clip in old.items():
            expected=dict(clip,item=swaps.get(ident,clip.get('item')))
            if ident not in new or any(expected.get(k)!=new[ident].get(k) for k in ['start','duration','source_in','item','speed','reverse']):
                raise RuntimeError('Existing timeline timing changed unexpectedly')
        if _load(source)[2]!=digest: raise ValueError('Source project changed during processing')
        staging.rename(target)
        receipt.update(status='complete',output_path=str(target),source_unchanged=True,
                       existing_clip_timing_unchanged=True,verification_status='verified',undo_project=str(source),**detail)
        save();return dict(receipt,receipt_path=str(receipt_path),requires_host_review=True)
    except Exception as error:
        staging.unlink(missing_ok=True);target.unlink(missing_ok=True)
        receipt.update(status='failed',error=str(error));save();raise


def create_title(filepath,output_dir,text,preset='clean_fade_in',duration=2,start=0):
    catalog={p['id']:p for p in kit.title_catalog()}
    if preset not in catalog: raise ValueError('Unknown title preset')
    if not isinstance(text,str) or not text.strip() or len(text)>250: raise ValueError('Enter a title of 1–250 characters')
    duration=kit.number(duration,.5,30,'title duration');start=kit.number(start,0,86400,'title start')
    recipe=catalog[preset]
    def mutate(project,folder,before):
        sequence=active_sequence(before);settings=sequence['settings'];w,h=settings['width'],settings['height']
        created=_run(project,folder/'host-data','graphics.newText',dict(text=text,font='Arial',fontStyle='Regular',size=max(18,h/8),
                      box=[w*.84,h*.5],position=[w*.08,h*.22],newClip=True,seconds=duration,time=round(start*TPS)))
        ident=created['clip'];style=kit.TITLE_STYLES[recipe['style']]
        commands=[('graphics.set',dict(clip=ident,props=dict(font='Arial',font_style='Regular',align='center',
                       fill_color=style['color'],background=True,background_color=style['background_color'],background_opacity=85)))]
        motion=recipe['motion']
        for t in [0,.1,.2,.35,.5,.75,1]:
            progress=kit.bezier_progress(min(1,t*3))
            time=round((start+min(duration-1/24,duration*t))*TPS)
            if motion=='fade_in': effect,param,value='opacity','opacity',100*progress
            elif motion=='slide_up': effect,param,value='motion','position',[w/2,h/2+(1-progress)*h*.2]
            elif motion=='slide_left': effect,param,value='motion','position',[w/2+(1-progress)*w*.25,h/2]
            elif motion=='scale_pop': effect,param,value='motion','scale',60+40*progress+8*math.sin(progress*math.pi)
            else: effect,param,value='opacity','opacity',min(100,int(progress*5)*25)
            commands.append(('effects.setParam',dict(clip=ident,effect=effect,param=param,value=value,time=time,keyframe=True)))
        _batch(project,folder,commands)
        _,data,_=_load(project);clip=next(c for c in _clips(active_sequence(data)) if c['id']==ident)
        native=next(e for e in clip['effects'] if e['effect']=='graphic_text')
        if native['params']['text']['value'].get('Text')!=text: raise RuntimeError('Native editable title text could not be verified')
        if not any(p.get('keyframes') for e in clip['effects'] for p in e['params'].values()):
            raise RuntimeError('Native animation keyframes were not preserved')
        return dict(clip=ident,text=text,preset=preset,native_editable_text=True,native_keyframes=True)
    return _edit_copy(filepath,output_dir,'editable_title',mutate)


def add_captions(filepath,output_dir,words,max_words=3,max_duration=2.5,font_pixels=28,language=None):
    words=kit.validate_words(words);font_pixels=kit.number(font_pixels,10,150,'caption font pixels')
    from opencut.core.semantic_editing import LANGUAGES
    language=language or ('ar' if any('\u0600'<=c<='\u06ff' for w in words for c in w['text']) else 'en')
    if language not in LANGUAGES: raise ValueError('Unsupported caption language')
    def mutate(project,folder,before):
        sequence=active_sequence(before);settings=sequence['settings']
        end=max((c['start']+c['duration'] for c in _clips(sequence)),default=0)/TPS
        if words[-1]['end']>end+.05: raise ValueError('Caption timings exceed the sequence duration')
        srt=kit.write_word_captions(words,str(folder),max_words,max_duration)
        imported=_run(project,folder/'host-data','captions.import',dict(path=srt['output_path'],name='OpenCut Word Captions'))
        track=imported['track']
        _batch(project,folder,[('captions.setStyle',dict(track=track,font='Segoe UI',size=font_pixels*1080/settings['height'],
                        color='#ffffffff',background=True,backgroundColor='#000000bf',align='center',anchor='bottom',margin=.08)),
                              ('captions.setTrack',dict(track=track,language=language))])
        _,data,_=_load(project)
        native=next(t for t in active_sequence(data)['caption_tracks'] if t['id']==track)
        captions=native['captions']
        if len(captions)!=len(srt['captions']): raise RuntimeError('Caption count mismatch')
        errors=[]
        for actual,expected in zip(captions,srt['captions']):
            if actual['text']!=expected['text']: raise RuntimeError('Caption text mismatch')
            errors.extend([abs(actual['start']/TPS-expected['start']),abs((actual['start']+actual['duration'])/TPS-expected['end'])])
        rate=settings['frame_rate'];frame_seconds=rate['den']/rate['num']
        if max(errors,default=0)>frame_seconds+.002: raise RuntimeError('Caption timing changed by more than one frame')
        return dict(caption_track=track,caption_count=len(captions),srt_path=srt['output_path'],
                    native_editable_captions=True,max_timing_error_seconds=max(errors,default=0),font='Segoe UI')
    return _edit_copy(filepath,output_dir,'editable_captions',mutate)


def _curve_value(raw,param):
    if not isinstance(raw,dict):raise ValueError('Unsupported curve value')
    if param=='position':
        vector=raw.get('Vec2')
        if not isinstance(vector,dict) or not {'x','y'}<=vector.keys():raise ValueError('Position needs two coordinates')
        return [kit.number(vector[axis],-1e7,1e7,'position '+axis) for axis in ['x','y']]
    return kit.number(raw.get('Float'),0 if param in {'scale','opacity'} else -1e7,
                      100 if param=='opacity' else 1e7,param)


def _curve_lerp(first,last,progress,param):
    if param=='position':return [a+(b-a)*progress for a,b in zip(first,last)]
    value=first+(last-first)*progress
    # Opacity cannot overshoot its physical range, even with a bouncing curve.
    return max(0,min(100,value)) if param=='opacity' else value


def curve_preview(filepath,clip_id=None,param='scale'):
    source,data,digest=_load(filepath);sequence=active_sequence(data)
    if param not in {'scale','rotation','position','opacity'}: raise ValueError('Choose scale, rotation, position or opacity')
    clips=_clips(sequence)
    if not clips: raise ValueError('No video clip found in the active sequence')
    clip=next((c for c in clips if c['id']==clip_id),None) if clip_id is not None else clips[0]
    if clip is None: raise ValueError('Choose an existing video clip ID')
    if clip.get('reverse') or clip.get('speed',1)!=1: raise ValueError('Curve editing currently requires a forward clip at 100% speed')
    effect='opacity' if param=='opacity' else 'motion'
    motion=next((e for e in clip.get('effects',[]) if e['effect']==effect),None)
    if not motion or param not in motion['params']: raise ValueError('No editable '+param+' parameter found')
    value=motion['params'][param]
    keys=value.get('keyframes',[])
    if len(keys)>2000: raise ValueError('Curve exceeds 2000 keys')
    points=[dict(time=k['time'],value=_curve_value(k['value'],param)) for k in keys]
    if any(a['time']>=b['time'] for a,b in zip(points,points[1:])):raise ValueError('Curve keys must have increasing times')
    rate=sequence['settings']['frame_rate'];frame_ticks=round(TPS*rate['den']/rate['num'])
    return dict(source_project=str(source),plan_id=digest,clip=clip['id'],param=param,effect=effect,
                points=points,static_value=_curve_value(value['value'],param),source_in=clip['source_in'],start=clip['start'],
                duration=clip['duration'],frame_ticks=frame_ticks,requires_review=True)


def apply_curve(filepath,output_dir,plan_id,clip_id,param='scale',control=None,end_value=None,remove=False):
    preview=curve_preview(filepath,clip_id,param)
    if preview['plan_id']!=plan_id: raise ValueError('Project changed after curve preview')
    control=control or [.25,.1,.25,1];kit.bezier_progress(.5,control)
    points=preview['points']
    if remove:
        points=points or [dict(time=preview['source_in'],value=preview['static_value'])]
    elif len(points)<2:
        first=points[0]['value'] if points else preview['static_value']
        if param=='position':
            end=first if end_value is None else end_value
            if not isinstance(end,(list,tuple)) or len(end)!=2:raise ValueError('Position end needs [x, y] coordinates')
            end=[kit.number(v,-1e6,1e6,'position end') for v in end]
        else:
            low,high,default={'scale':(0,400,115),'rotation':(-360,360,5),'opacity':(0,100,0)}[param]
            end=kit.number(end_value if end_value is not None else default,low,high,'curve end')
        if preview['duration']<=preview['frame_ticks']:raise ValueError('Creating a curve needs a clip longer than one frame')
        points=[dict(time=preview['source_in'],value=first),
                dict(time=preview['source_in']+preview['duration']-preview['frame_ticks'],value=end)]
    sampled=[]
    for first,last in zip(points,points[1:]):
        for index in range(4):
            t=index/4;progress=kit.bezier_progress(t,control)
            sampled.append(dict(time=round(first['time']+(last['time']-first['time'])*t),value=_curve_lerp(first['value'],last['value'],progress,param)))
    sampled.append(points[-1]);sampled={p['time']:p['value'] for p in sampled}
    if not remove and len(sampled)>2000:raise ValueError('Curve would exceed 2000 keys; edit a shorter section')
    def mutate(project,folder,before):
        effect=preview['effect'];ident=preview['clip']
        commands=[('effects.deleteKeyframe',dict(clip=ident,effect=effect,param=param,mediaTime=p['time'])) for p in preview['points']]
        if remove:
            commands.append(('effects.setParam',dict(clip=ident,effect=effect,param=param,value=points[0]['value'],keyframe=False)))
        else:
            for time,value in sampled.items():
                commands.append(('effects.setParam',dict(clip=ident,effect=effect,param=param,value=value,
                    time=preview['start']+time-preview['source_in'],keyframe=True)))
        _batch(project,folder,commands)
        actual=curve_preview(project,ident,param)
        if remove:
            if actual['points'] or actual['static_value']!=points[0]['value']: raise RuntimeError('Native curve animation was not removed as requested')
        else:
            values={p['time']:p['value'] for p in actual['points']}
            def equal(a,b):return all(abs(x-y)<=.002 for x,y in zip(a,b)) if param=='position' else abs(a-b)<=.002
            if set(values)!=set(sampled) or any(not equal(values[t],v) for t,v in sampled.items()):
                raise RuntimeError('Native curve read-back did not match the requested values')
        return dict(clip=ident,param=param,effect=effect,native_keyframes=not remove,animation_removed=bool(remove),
                    keyframe_count=len(actual['points']),control=control)
    return _edit_copy(filepath,output_dir,'edited_curve',mutate)


def _place_asset(project, folder, before, asset_path, start, duration, *, fit_video=False):
    from opencut.security import validate_filepath
    from opencut.utils.media import probe

    asset = Path(validate_filepath(asset_path)).resolve()
    info = probe(str(asset))
    if not info.has_real_video and not info.has_audio:
        raise ValueError("Choose a decodable video, image or sound")
    start = kit.number(start, 0, 86400, "placement time")
    duration = kit.number(duration, .1, 60, "placement duration")
    if info.duration > 0:
        duration = min(duration, info.duration)
    sequence = active_sequence(before)
    host_data = folder / "host-data"

    def find_item(data):
        for key, row in data["project"]["items"].items():
            path = row.get("kind", {}).get("Media", {}).get("media", {}).get("File", {}).get("path")
            if path and Path(path).resolve() == asset:
                return row.get("id", int(key))
        return None

    ident = find_item(before)
    if ident is None:
        _run(project, host_data, "file.import", {"paths": [str(asset)]})
        ident = find_item(_load(project)[1])
    if ident is None:
        raise RuntimeError("Imported library item could not be verified")
    track_type = "video" if info.has_real_video else "audio"
    track_key = track_type + "_tracks"
    track = "new"
    if not info.has_real_video:
        _run(project, host_data, "sequence.addTracks", {"video": 0, "audio": 1})
        track = "A" + str(len(sequence.get(track_key, [])) + 1)
    _run(project, host_data, "timeline.place", {"item": ident, "seconds": start, "duration": round(duration * TPS),
         "insert": False, "video": bool(info.has_real_video), "audio": not info.has_real_video, "track": track})
    tracks = active_sequence(_load(project)[1])[track_key]
    original_ids = {clip["id"] for lane in sequence[track_key] for clip in lane["items"] if "id" in clip}
    added = [clip for lane in tracks for clip in lane["items"] if clip.get("item") == ident and clip["id"] not in original_ids]
    if len(added) != 1 or abs(added[0]["start"] / TPS - start) > .05:
        raise RuntimeError("Library placement read-back failed")
    if fit_video and info.has_real_video:
        settings = sequence["settings"]
        scale = 100 * min(settings["width"] / info.video.width, settings["height"] / info.video.height)
        _run(project, host_data, "effects.setParam", {"clip": added[0]["id"], "effect": "motion",
                                                      "param": "scale", "value": scale})
        clip = next(row for row in _clips(active_sequence(_load(project)[1])) if row["id"] == added[0]["id"])
        motion = next(effect for effect in clip["effects"] if effect["effect"] == "motion")
        actual = motion["params"]["scale"]["value"].get("Float")
        if actual is None or not math.isclose(actual, scale, rel_tol=1e-5):
            raise RuntimeError("FilmCraft did not fit the overlay to the sequence")
    return {"asset_path": str(asset), "placed_clip": added[0]["id"], "start": added[0]["start"] / TPS,
            "media_files_moved": False, "placement_track": f"new {track_type} track"}


def place_asset(filepath, output_dir, asset_path, start=0, duration=3, *, fit_video=False):
    def mutate(project, folder, before):
        return _place_asset(project, folder, before, asset_path, start, duration, fit_video=fit_video)

    return _edit_copy(filepath, output_dir, "library_placement", mutate)


def source_markers(filepath,output_dir,markers,clip_id=None,seek=False,*,source_sha256=None):
    if not isinstance(markers,list) or not 1<=len(markers)<=500:raise ValueError('Provide 1–500 reviewed marker times')
    rows=[]
    for row in markers:
        if not isinstance(row,dict) or set(row)-{'time','name'}:raise ValueError('Invalid marker fields')
        name=row.get('name','Marker')
        if not isinstance(name,str) or len(name)>200:raise ValueError('Marker name is too long')
        rows.append(dict(time=kit.number(row.get('time'),0,86400,'source marker time'),name=name))
    if seek and len(rows)!=1:raise ValueError('Seek to one reviewed word at a time')
    def mutate(project,folder,before):
        sequence=active_sequence(before)
        clips=[c for track in sequence['video_tracks']+sequence['audio_tracks'] for c in track['items'] if 'id' in c]
        clip=next((c for c in clips if c['id']==clip_id),None) if clip_id is not None else (clips[0] if clips else None)
        if not clip or clip.get('reverse') or clip.get('speed',1)!=1:raise ValueError('Choose a forward source clip at 100% speed')
        if source_sha256 is not None:
            from opencut.security import validate_filepath
            media=before['project']['items'].get(str(clip.get('item')),{}).get('kind',{}).get('Media',{})
            movie=validate_filepath(media.get('media',{}).get('File',{}).get('path',''))
            with open(movie,'rb') as handle:digest=hashlib.file_digest(handle,'sha256').hexdigest()
            if digest!=source_sha256:raise ValueError('Scene analysis belongs to a different source movie; analyze this clip again')
        mapped=[]
        for row in rows:
            relative=row['time']*TPS-clip['source_in']
            if not 0<=relative<clip['duration']:continue
            mapped.append(dict(time=round(clip['start']+relative),name=row['name']))
        if not mapped:raise ValueError('No marker times overlap the selected source clip')
        commands=[('playhead.set',dict(time=mapped[0]['time']))] if seek else [('markers.add',dict(target='program',**row)) for row in mapped]
        _batch(project,folder,commands)
        after=_load(project)[1]
        # FilmCraft quantizes marker/playhead times to a sequence display frame.
        rate=sequence['settings']['frame_rate'];tolerance=TPS*rate['den']/rate['num']+1
        if seek:
            actual=after.get('view',{}).get('playheads',{}).get(str(before['view']['active_sequence']))
            if actual is None or abs(actual-mapped[0]['time'])>tolerance:raise RuntimeError('Saved native playhead did not match')
        else:
            actual=active_sequence(after).get('markers',[])
            for row in mapped:
                if not any(m.get('name')==row['name'] and abs(m.get('start',-TPS)-row['time'])<=tolerance for m in actual):raise RuntimeError('Native marker read-back failed')
        return dict(clip=clip['id'],marker_count=0 if seek else len(mapped),seek_to_seconds=mapped[0]['time']/TPS if seek else None,
                    saved_playhead_verified=bool(seek),source_times_mapped_to_clip=True)
    return _edit_copy(filepath,output_dir,'word_seek' if seek else 'native_markers',mutate)
