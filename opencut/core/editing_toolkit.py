"""Focused Premiere editing workflows built on OpenCut's existing media engines.

No credentials or media are uploaded by this module. Rendered media, editable
interchange and advisory plans are deliberately reported as different outputs.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import unicodedata
import uuid
import xml.etree.ElementTree as ET

from opencut.helpers import get_ffmpeg_path, get_video_info


def number(value, minimum, maximum, name="value"):
    try:
        parsed = float(value)
    except (ValueError, TypeError):
        raise ValueError(f"{name} must be a number") from None
    if not math.isfinite(parsed) or not minimum <= parsed <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return parsed


def artifact(directory, label, extension):
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    return str(path / f"{label}_{uuid.uuid4().hex[:10]}.{extension}")


def _ffmpeg(args):
    # The verified Windows FFmpeg build's AAC twoloop encoder can stall on
    # silent AAC input. Its explicit fast coder completes the same fixture.
    if '-c:a' in args and args[args.index('-c:a')+1]=='aac':
        args=[*args[:-1],'-aac_coder','fast',args[-1]]
    result = subprocess.run([get_ffmpeg_path(), "-hide_banner", "-y", *args],
                            capture_output=True, timeout=600)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace")[-1800:])
    return result.stderr.decode("utf-8", errors="replace")


MOTION_NAMES = (
    "push_in", "pull_out", "pulse", "double_pulse", "breathing", "snap_in", "snap_out",
    "pan_left", "pan_right", "pan_up", "pan_down", "diagonal_up", "diagonal_down",
    "drift_left", "drift_right", "orbit", "rock", "shake", "bounce_in", "bounce_out",
    "slide_left", "slide_right", "slide_up", "slide_down", "spin_in", "spin_out",
    "tilt_left", "tilt_right",
)


def bezier_progress(t, control=(0.25, 0.1, 0.25, 1.0)):
    """Invert Bezier x before evaluating y; preserves the curve's time domain."""
    if not isinstance(control, (list, tuple)) or len(control) != 4:
        raise ValueError("A curve needs x1, y1, x2, y2")
    x1, y1, x2, y2 = [number(v, -3, 3, "control point") for v in control]
    if not 0 <= x1 <= 1 or not 0 <= x2 <= 1:
        raise ValueError("Curve time controls must be between zero and one")
    t = number(t, 0, 1, "time")
    if t == 0: return 0.0
    if t == 1: return 1.0
    def cubic(u, a, b):
        return 3*(1-u)**2*u*a + 3*(1-u)*u*u*b + u**3
    lo, hi = 0.0, 1.0
    for _ in range(35):
        mid = (lo + hi) / 2
        if cubic(mid, x1, x2) < t:
            lo = mid
        else:
            hi = mid
    return cubic((lo+hi)/2, y1, y2)


def motion_keyframes(preset, duration, strength="medium", curve=None, samples=61):
    if preset not in MOTION_NAMES:
        raise ValueError("Unknown motion preset")
    duration = number(duration, 0.1, 3600, "duration")
    amounts = {"gentle": 0.5, "medium": 1.0, "strong": 1.5}
    if strength not in amounts:
        raise ValueError("Unknown motion strength")
    a = amounts[strength]
    frames = []
    for index in range(samples):
        t = index/(samples-1)
        p = bezier_progress(t, curve) if curve is not None else t*t*(3-2*t)
        z, x, y, rotation = 1.0, 0.5, 0.5, 0.0
        if preset == "push_in": z += .18*a*p
        elif preset == "pull_out": z += .18*a*(1-p)
        elif preset in {"pulse", "double_pulse", "breathing"}:
            cycles = {"pulse": 1, "double_pulse": 2, "breathing": .5}[preset]
            z += .16*a*math.sin(math.pi*t*cycles)**2
        elif preset in {"snap_in", "snap_out"}:
            q = min(1, t*8)
            z += .2*a*(q if preset == "snap_in" else 1-q)
        elif preset.startswith(("pan_", "drift_", "diagonal_")):
            drift = preset.startswith('drift_')
            z += (.12 if drift else .25)*a
            shift = (.025 if drift else .065)*a*(2*(t if drift else p)-1)
            if preset.endswith("left"): x -= shift
            elif preset.endswith("right"): x += shift
            elif preset.endswith("up"): y -= shift
            elif preset.endswith("down"): y += shift
            if preset.startswith("diagonal_"): x += shift
        elif preset == "orbit":
            z += .3*a; x += .05*a*math.sin(2*math.pi*t); y += .05*a*math.cos(2*math.pi*t)
        elif preset in {"rock", "shake"}:
            z += .12*a
            rotation = a*math.sin(t*math.pi*(4 if preset == "rock" else 24))*(2 if preset == "rock" else .8)
            if preset == "shake": x += .008*a*math.sin(t*math.pi*38)
        elif preset in {"bounce_in", "bounce_out"}:
            q = t if preset == "bounce_in" else 1-t
            z += .2*a*(1-math.exp(-6*q)*math.cos(3*math.pi*q))
        elif preset.startswith("slide_"):
            shift = .45*a*(1-p)
            if preset.endswith("left"): x -= shift
            if preset.endswith("right"): x += shift
            if preset.endswith("up"): y -= shift
            if preset.endswith("down"): y += shift
        elif preset.startswith("spin_"):
            rotation = 30*a*((1-p) if preset == "spin_in" else p); z += .15*a
        elif preset.startswith("tilt_"):
            rotation = 5*a*p*(-1 if preset == "tilt_left" else 1); z += .12*a
        frames.append(dict(time=round(t*duration, 6), scale=round(z, 6),
                           anchor_x=round(x, 6), anchor_y=round(y, 6), rotation=round(rotation, 6)))
    return frames


def write_motion_xml(filepath, keyframes, output):
    """FCP7 Basic Motion parameters remain keyframes rather than rendered pixels."""
    from opencut.core.silence import TimeSegment
    from opencut.export.premiere import export_premiere_xml
    info = get_video_info(filepath)
    export_premiere_xml(filepath, [TimeSegment(0, info['duration'])], output)
    root = ET.parse(output)
    for clip in root.findall('.//video/track/clipitem'):
        effect = ET.SubElement(ET.SubElement(clip, 'filter'), 'effect')
        for name, value in [('name', 'Basic Motion'), ('effectid', 'basic'),
                            ('effectcategory', 'motion'), ('effecttype', 'motion'), ('mediatype', 'video')]:
            ET.SubElement(effect, name).text = value
        for param_id, field, factor in [('scale', 'scale', 100), ('rotation', 'rotation', 1),
                                        ('center', None, 1)]:
            param = ET.SubElement(effect, 'parameter')
            ET.SubElement(param, 'parameterid').text = param_id
            ET.SubElement(param, 'name').text = param_id
            def value_node(parent, k):
                node = ET.SubElement(parent, 'value')
                if field:
                    node.text = str(k[field]*factor)
                else:
                    ET.SubElement(node, 'horiz').text = str(k['anchor_x']-.5)
                    ET.SubElement(node, 'vert').text = str(k['anchor_y']-.5)
            value_node(param, keyframes[0])
            seen = set()
            for k in keyframes:
                frame = min(max(0, round(k['time']*info['fps'])), max(0, round(info['duration']*info['fps'])-1))
                if frame in seen: continue
                seen.add(frame)
                keyframe = ET.SubElement(param, 'keyframe')
                ET.SubElement(keyframe, 'when').text = str(frame)
                value_node(keyframe, k)
    root.write(output, encoding='utf-8', xml_declaration=True)
    return output


def render_motion(filepath, output_dir, preset='push_in', strength='medium', curve=None, keyframes=None):
    import cv2
    info = get_video_info(filepath)
    keys = keyframes if keyframes is not None else motion_keyframes(preset, info['duration'], strength, curve)
    output = artifact(output_dir, 'motion', 'mp4')
    xml = artifact(output_dir, 'editable_motion', 'xml')
    import numpy as np
    from opencut.core.verified_video_frames import FrameReader, FrameWriter
    cap = FrameReader(filepath, info)
    intermediate = artifact(output_dir, 'motion_silent', 'mp4')
    try: writer = FrameWriter(intermediate, info)
    except Exception:
        cap.release(); raise
    times = [k['time'] for k in keys]
    index = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok: break
            time = index/info['fps']
            values = {field: float(np.interp(time, times, [k[field] for k in keys]))
                      for field in ['scale','anchor_x','anchor_y','rotation']}
            matrix = cv2.getRotationMatrix2D((info['width']/2,info['height']/2),
                                             values['rotation'],values['scale'])
            matrix[0,2] += (values['anchor_x']-.5)*info['width']
            matrix[1,2] += (values['anchor_y']-.5)*info['height']
            writer.write(cv2.warpAffine(frame,matrix,(info['width'],info['height']),
                                        borderMode=cv2.BORDER_REFLECT_101))
            index += 1
    finally:
        cap.release(); writer.release()
    try:
        if not index: raise ValueError('The source contains no decodable video frames')
        _ffmpeg(['-threads','1','-i',intermediate,'-threads','1','-i',filepath,'-map','0:v','-map','1:a?',
                 '-c:v','copy','-c:a','aac','-shortest',output])
    finally:
        Path(intermediate).unlink(missing_ok=True)
    write_motion_xml(filepath, keys, xml)
    return dict(output_path=output, xml_path=xml, keyframes=keys,requires_host_review=True,
                warning='Interchange keyframes and rendered preview require host fidelity checks.')


TITLE_STYLES = {
    'clean': dict(color='#FFFFFF',background_color='#14202C'),
    'gold': dict(color='#FFD166',background_color='#17130C'),
    'mint': dict(color='#5CE0B4',background_color='#10201C'),
    'bold': dict(color='#FFFFFF',background_color='#293AC3',outline_color='#111111',outline_width=2),
    'warm': dict(color='#FFF0D2',background_color='#742D24'),
}
TITLE_MOTIONS = ('fade_in','slide_up','slide_left','scale_pop','cascade')


def title_catalog():
    return [dict(id=f'{style}_{motion}',style=style,motion=motion)
            for style in TITLE_STYLES for motion in TITLE_MOTIONS]


def speech_zoom(filepath,words,output_dir,mode='smooth',amount=1.12):
    words=validate_words(words)
    if mode not in {'smooth','cut'}: raise ValueError('Choose smooth or cut zoom')
    amount=number(amount,1.01,1.5,'zoom amount')
    info=get_video_info(filepath)
    boundaries=[0.0]
    for i,word in enumerate(words[:-1]):
        if re.search(r'[.!?؟]$',word['text']) or words[i+1]['start']-word['end']>.65:
            boundaries.append(words[i+1]['start'])
    boundaries=sorted(set(t for t in boundaries if t<info['duration']))
    keys=[]; old=1.0
    def key(t,z): return dict(time=t,scale=z,anchor_x=.5,anchor_y=.5,rotation=0)
    for i,t in enumerate(boundaries):
        target=1.0 if i%2==0 else amount
        if not keys: keys.append(key(0,target))
        else:
            lead=max(keys[-1]['time'],t-1/info['fps'])
            keys.append(key(lead,old))
            following=boundaries[i+1] if i+1<len(boundaries) else info['duration']
            keys.append(key(min(t+(.2 if mode=='smooth' else 0),following-1/info['fps']),target))
        old=target
    keys.append(key(info['duration'],old))
    result=render_motion(filepath,output_dir,keyframes=keys)
    result.update(sentence_boundaries=boundaries,mode=mode)
    return result


def multicam_audio(sources,output_dir,min_cut_duration=.8):
    """Choose the loudest isolated camera/mic per window; sources start aligned.

    This cannot infer identity when every camera carries the same mixed audio.
    """
    import numpy as np
    from opencut.core.audio import extract_audio_pcm
    from opencut.core.multicam_xml import generate_multicam_xml
    if not isinstance(sources,list) or not 2<=len(sources)<=8:
        raise ValueError('Provide two to eight aligned camera files')
    window=.1; sr=16000
    min_cut_duration=number(min_cut_duration,.2,30,'minimum cut duration')
    energies=[]; durations=[]
    for source in sources:
        raw,_=extract_audio_pcm(source,sample_rate=sr)
        samples=np.frombuffer(raw,dtype='<i2').astype(np.float32)/32768
        durations.append(len(samples)/sr)
        count=len(samples)//int(sr*window)
        if not count: raise ValueError('Camera has no usable audio')
        chunks=samples[:count*int(sr*window)].reshape(count,-1)
        energies.append(np.sqrt(np.mean(chunks**2,axis=1)))
    count=min(len(e) for e in energies)
    energy=np.stack([e[:count] for e in energies])
    current=int(np.argmax(energy[:,0])); start=0; cuts=[]
    for i in range(1,count):
        candidate=int(np.argmax(energy[:,i]))
        if candidate!=current and (i-start)*window>=min_cut_duration and energy[candidate,i]>energy[current,i]*1.5+1e-4:
            cuts.append(dict(start=round(start*window,4),end=round(i*window,4),speaker=str(current),track=current+1))
            current=candidate; start=i
    cuts.append(dict(start=round(start*window,4),end=round(min(durations),4),speaker=str(current),track=current+1))
    info=get_video_info(sources[0])
    out=artifact(output_dir,'multicam_audio','xml')
    generate_multicam_xml(cuts=cuts,source_files={str(i):s for i,s in enumerate(sources)},
                          output_path=out,fps=info['fps'],width=info['width'],height=info['height'],
                          sequence_name='OpenCut audio camera switch')
    return dict(xml_path=out,cuts=cuts,requires_host_review=True,
                method='loudest isolated camera audio; pre-aligned sources',
                warning='Mixed/identical audio does not identify the speaker. Review the switching plan.')


def shape_title_text(text):
    rtl=any(unicodedata.bidirectional(c) in {'R','AL'} for c in text)
    if rtl:
        from PIL import features
        if not features.check('raqm'):
            import arabic_reshaper
            from bidi.algorithm import get_display
            return get_display(arabic_reshaper.reshape(text))
    return text


def render_title(text, preset, output_dir, duration=2, width=640, height=360):
    from opencut.core.kinetic_typography import render_kinetic_text
    choices = {p['id']: p for p in title_catalog()}
    if preset not in choices: raise ValueError('Unknown title preset')
    if not isinstance(text,str) or not 0 < len(text.strip()) <= 250:
        raise ValueError('Enter a title of at most 250 characters')
    duration = number(duration,.5,30,'duration')
    choice = choices[preset]
    out = artifact(output_dir,'title','mp4')
    # Keep Arabic shaping and mixed-direction phrases in one shaping run.
    rtl=any(unicodedata.bidirectional(c) in {'R','AL'} for c in text)
    display_text=shape_title_text(text)
    result = render_kinetic_text(text=display_text,preset=choice['motion'],mode='line' if rtl else 'word',duration=duration,
                                fps=24,resolution=(width,height),font_size=max(18,height//9),
                                output_path=out,output_dir=output_dir,**TITLE_STYLES[choice['style']])
    return dict(output_path=result.output_path,text=text,preset=preset,requires_host_review=True,
                editable_text=False,warning='Rendered title; native Essential Graphics text is not verified.')


def voice_analysis(filepath):
    from opencut.core.audio_suite import measure_loudness
    measured = measure_loudness(filepath)
    return dict(integrated_lufs=measured.input_i,true_peak_db=measured.input_tp,
                loudness_range=measured.input_lra,
                method='FFmpeg EBU R128; noise, echo and sibilance are not inferred from loudness.',
                advice='خفض الذروة' if measured.input_tp > -1 else 'اختر مستوى المنصة ثم استمع للمقارنة')


def studio_voice(filepath, output_dir, platform='youtube'):
    from opencut.core.audio_suite import denoise_audio,normalize_loudness
    from opencut.core.loudness_standards import get_loudness_preset
    get_loudness_preset(platform)
    before = voice_analysis(filepath)
    cleaned = artifact(output_dir,'voice_clean','wav')
    output = artifact(output_dir,'studio_voice','wav')
    try:
        denoise_audio(filepath,cleaned,method='afftdn',strength=.45)
        _ffmpeg(['-i',cleaned,'-af','highpass=f=75,equalizer=f=3000:t=q:w=1:g=1.5,alimiter=limit=0.95',
                 '-c:v','copy',output])
        normalized = artifact(output_dir,'studio_normalized','wav')
        normalize_loudness(output,normalized,preset=platform)
        Path(output).unlink(missing_ok=True)
        output = normalized
        info=get_video_info(filepath)
        if info.get('width'):
            muxed=artifact(output_dir,'studio_video','mp4')
            _ffmpeg(['-i',filepath,'-i',output,'-map','0:v','-map','1:a',
                     '-c:v','copy','-c:a','aac','-shortest',muxed])
            output=muxed
    finally:
        Path(cleaned).unlink(missing_ok=True)
    return dict(output_path=output,before=before,after=voice_analysis(output),requires_host_review=True,
                engine='local DSP',neural_enhancement=False,original_preserved=True)


def validate_words(words):
    if not isinstance(words,list) or not words or len(words)>100000:
        raise ValueError('Provide timestamped words')
    output=[]; previous=0.0
    for word in words:
        if not isinstance(word,dict): raise ValueError('Invalid word')
        start=number(word.get('start'),0,86400,'word start')
        end=number(word.get('end'),0,86400,'word end')
        text=str(word.get('text',word.get('word',''))).strip()
        if end<=start or start<previous-1e-6 or not text:
            raise ValueError('Words must have increasing, non-overlapping positive times and text')
        previous=end; output.append(dict(start=start,end=end,text=text))
    return output


def caption_groups(words, max_words=3, max_duration=2.5):
    words=validate_words(words)
    max_words=int(number(max_words,1,30,'words per caption'))
    max_duration=number(max_duration,.1,30,'caption duration')
    groups=[]; current=[]
    for word in words:
        if current and (len(current)>=max_words or word['end']-current[0]['start']>max_duration
                        or word['start']-current[-1]['end']>.65
                        or current[-1]['text'].endswith(('.', '!', '?', '؟', '…'))):
            groups.append(dict(start=current[0]['start'],end=current[-1]['end'],text=' '.join(w['text'] for w in current)))
            current=[]
        current.append(word)
    if current: groups.append(dict(start=current[0]['start'],end=current[-1]['end'],text=' '.join(w['text'] for w in current)))
    return groups


def write_word_captions(words,output_dir,max_words=3,max_duration=2.5):
    from opencut.export.srt import _format_srt_time
    entries=caption_groups(words,max_words,max_duration)
    out=artifact(output_dir,'word_captions','srt')
    Path(out).write_text('\n\n'.join(f"{i}\n{_format_srt_time(e['start'])} --> {_format_srt_time(e['end'])}\n{e['text']}"
                                     for i,e in enumerate(entries,1))+'\n',encoding='utf-8')
    return dict(output_path=out,captions=entries,requires_host_review=True,word_timing_source='provided word timestamps')


def render_word_captions(filepath,words,output_dir,max_words=1,max_duration=2.5):
    from opencut.core.caption_burnin import burnin_subtitles
    result=write_word_captions(words,output_dir,max_words,max_duration)
    srt=result['output_path']
    output=artifact(output_dir,'word_captions_video','mp4')
    burnin_subtitles(filepath,srt,output_path=output,force_style='FontName=Arial,FontSize=22,Outline=1,MarginV=18')
    result.update(output_path=output,srt_path=srt,burned_into_video=True,
                   warning='The video captions are rendered pixels. The separate SRT remains editable.')
    return result


def _search_text(text):
    text=unicodedata.normalize('NFKC',text).casefold()
    text=''.join(c for c in text if unicodedata.category(c)!='Mn' and c!='ـ')
    return text.translate(str.maketrans('أإآى','اااي'))


def transcript_search(words,query):
    words=validate_words(words)
    query=_search_text(str(query)).split()
    if not query: raise ValueError('Enter a search phrase')
    tokens=[_search_text(w['text']).strip('.,!?،؛؟') for w in words]
    matches=[]
    for i in range(len(words)-len(query)+1):
        if tokens[i:i+len(query)]==query:
            matches.append(dict(time=words[i]['start'],end=words[i+len(query)-1]['end'],
                                text=' '.join(w['text'] for w in words[i:i+len(query)])))
    return dict(matches=matches,markers=[dict(time=m['time'],name=m['text']) for m in matches])


MEDIA_TYPES={'.mp4':'video','.mov':'video','.mkv':'video','.webm':'video','.avi':'video','.mxf':'video','.ogv':'video',
             '.wav':'audio','.mp3':'audio','.m4a':'audio','.aac':'audio','.flac':'audio',
             '.png':'image','.jpg':'image','.jpeg':'image','.webp':'image','.tiff':'image','.bmp':'image','.srt':'captions',
             '.xml':'timeline','.cube':'lut'}


def library_scan(directory,query='',limit=500):
    root=Path(directory).resolve()
    if not root.is_dir(): raise ValueError('Library folder does not exist')
    entries=[]; truncated=False
    for path in sorted(root.rglob('*')):
        if path.is_symlink() or not path.is_file(): continue
        try: path.resolve().relative_to(root)
        except ValueError: continue
        kind=MEDIA_TYPES.get(path.suffix.lower())
        if not kind or _search_text(query) not in _search_text(path.stem): continue
        if len(entries)>=limit: truncated=True; break
        entries.append(dict(path=str(path.resolve()),name=path.name,type=kind,bytes=path.stat().st_size))
    return dict(items=entries,truncated=truncated,root=str(root),files_moved=False,
                bins={kind:[e['path'] for e in entries if e['type']==kind] for kind in sorted({e['type'] for e in entries})})


def semantic_sfx_plan(words):
    """Small offline vocabulary; explicitly distinct from a generative audio model."""
    vocab={'impact':('hit','crash','ضربة','انفجار'), 'whoosh':('fly','fast','سريع','طيران'),
           'nature':('rain','wind','مطر','رياح'),'mechanical':('car','engine','سيارة','محرك'),
           'musical_hit':('win','success','نجاح','فوز'),'glitch':('error','خطأ')}
    result=[]
    for word in validate_words(words):
        text=_search_text(word['text']).strip('.,!?،؛؟')
        for category,terms in vocab.items():
            if text in [_search_text(term) for term in terms]:
                result.append(dict(time=word['start'],category=category,word=word['text']))
                break
    return dict(events=result,method='offline transcript vocabulary',generative_audio=False)


def render_sfx(category,output_dir,duration=.5):
    from opencut.core.sound_design_ai import SFX_CATEGORIES,synthesize_sfx
    if category not in SFX_CATEGORIES: raise ValueError('Unknown sound category')
    path=synthesize_sfx(category,duration=number(duration,.05,10,'sound duration'),
                        output_dir=output_dir,seed=42)
    return dict(output_path=path,engine='local PCM synthesis',generative_audio=False,requires_host_review=True)


def render_sfx_track(words,output_dir,duration):
    from opencut.core.sound_design_ai import SFXEvent,_mix_sfx_to_timeline
    plan=semantic_sfx_plan(words)
    duration=number(duration,.1,3600,'timeline duration')
    events=[]
    for event in plan['events']:
        if event['time']>=duration: continue
        length=min(.4,duration-event['time'])
        if length<.05: continue
        events.append(SFXEvent(event['time'],length,event['category'],.35))
    if not events: raise ValueError('No supported sound cues found in the transcript')
    temp=_mix_sfx_to_timeline(events,duration,output_dir,seed=42)
    out=artifact(output_dir,'automatic_sfx','wav')
    shutil.copyfile(temp,out)
    Path(temp).unlink(missing_ok=True)
    return dict(output_path=out,requires_host_review=True,**plan)
