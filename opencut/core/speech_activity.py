"""Reviewed speech-based cuts, using the installed Silero ONNX pair without Torch Hub."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import wave

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath


def _digest(path):
    with open(path,'rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


def _model_identity():
    root=Path(__file__).resolve().parents[2]
    data=json.loads((root/'third_party/polish-tools-sources.json').read_text(encoding='utf-8'))['silero']
    spec=importlib.util.find_spec('faster_whisper')
    if not spec:raise RuntimeError('The speech-cut tool needs the existing Faster-Whisper runtime')
    assets=Path(spec.origin).parent/'assets'
    for row in data['files']:
        path=assets/row['filename']
        if not path.is_file() or _digest(path)!=row['sha256']:raise RuntimeError('Silero ONNX assets differ from the tested version; verify the optional tools installation')
    return data


def _activity(audio,threshold,min_silence,padding):
    from faster_whisper.vad import get_speech_timestamps,VadOptions
    options=VadOptions(threshold=threshold,min_speech_duration_ms=100,
                       min_silence_duration_ms=round(min_silence*1000),speech_pad_ms=round(padding*1000))
    return get_speech_timestamps(audio,vad_options=options,sampling_rate=16000)


def _review_ranges(ranges,words,duration,fps,keep_pause):
    """Keep supplied words whole, retain missed words and merge short pauses."""
    from opencut.core.editing_pipeline import protect_ranges
    original=[list(row) for row in ranges]
    if words is not None:
        if not isinstance(words,list) or len(words)>5000:raise ValueError('Protect at most 5000 timestamped words')
        if any(not isinstance(w,dict) or isinstance(w.get('start'),bool) or isinstance(w.get('end'),bool) for w in words):
            raise ValueError('Invalid word timestamps')
        words=kit.validate_words(words)
        if any(w['end']>duration+1e-6 or len(w['text'])>500 for w in words):raise ValueError('Word timestamps exceed the source or word text is too long')
        anchors=[[max(0,w['start']-.08),min(duration,w['end']+.08)] for w in words]
    else:words=[];anchors=[]
    covered=sum(any(a<=w['start'] and b>=w['end'] for a,b in original) for w in words)
    combined=[]
    for start,end in sorted(original+anchors):
        if combined and start-combined[-1][1]<=keep_pause+1e-6:combined[-1][1]=max(combined[-1][1],end)
        else:combined.append([start,end])
    final=protect_ranges(combined,words,duration,fps)
    protected=sum(any(a<=w['start']+1e-6 and b>=w['end']-1e-6 for a,b in final) for w in words)
    if protected!=len(words):raise RuntimeError('A supplied word would be cut; no plan was published')
    return final,words,dict(enabled=bool(words),word_count=len(words),fully_kept_before=covered,
        fully_kept_after=protected,restored_or_completed=len(words)-covered,
        scope='Supplied timestamp coverage only; transcript accuracy and alignment are not independently verified')


def preview_speech_cut(filepath,output_dir,threshold=.5,min_silence=.5,padding=.15,on_progress=None,*,words=None,keep_pause=.35):
    from opencut.utils.media import probe
    import numpy as np
    source=validate_filepath(filepath);info=probe(source)
    if not info.has_real_video or not info.has_audio:raise ValueError('Choose a video with an audio stream')
    duration=kit.number(info.duration,.2,1800,'speech-cut source seconds')
    for value in [threshold,min_silence,padding,keep_pause]:
        if isinstance(value,bool):raise ValueError('Speech-cut parameters must be numeric')
    threshold=kit.number(threshold,.1,.95,'speech threshold')
    min_silence=kit.number(min_silence,.1,5,'minimum silence seconds');padding=kit.number(padding,.02,1,'speech padding seconds')
    keep_pause=kit.number(keep_pause,0,2,'short pause to keep')
    identity=_model_identity();digest=_digest(source)
    Path(output_dir).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='speech_activity_',dir=output_dir) as scratch:
        audio_file=Path(scratch)/'speech.wav'
        if on_progress:on_progress(5,'Decoding speech with verified FFmpeg')
        kit._ffmpeg(['-i',source,'-vn','-ac','1','-ar','16000','-c:a','pcm_s16le',str(audio_file)])
        with wave.open(str(audio_file)) as handle:
            if handle.getframerate()!=16000 or handle.getnchannels()!=1 or handle.getsampwidth()!=2:raise RuntimeError('Unexpected VAD audio format')
            audio=np.frombuffer(handle.readframes(handle.getnframes()),dtype='<i2').astype(np.float32)/32768
        if abs(len(audio)/16000-duration)>.15:raise RuntimeError('Audio decode duration differs from source')
        if on_progress:on_progress(35,'Detecting speech locally with Silero ONNX')
        speech=_activity(audio,threshold,min_silence,padding)
    if not speech:raise ValueError('No speech detected; no cut plan was published. Check the source and threshold.')
    if len(speech)>200:raise ValueError('More than 200 speech ranges; use a shorter source or increase minimum silence')
    ranges=[]
    for row in speech:
        if type(row.get('start')) is not int or type(row.get('end')) is not int:raise RuntimeError('Invalid VAD sample indices')
        start,end=row['start']/16000,min(duration,row['end']/16000)
        if start<0 or end<=start or end>duration or (ranges and start<ranges[-1][1]):raise RuntimeError('Invalid or overlapping speech ranges')
        ranges.append([start,end])
    fps=kit.number(info.video.fps,1,240,'source frame rate')
    ranges,protected_words,protection=_review_ranges(ranges,words,duration,fps,keep_pause)
    if _digest(source)!=digest:raise ValueError('Source changed during speech analysis')
    kept=sum(b-a for a,b in ranges)
    plan=dict(version=2,engine='Silero VAD ONNX',source=str(Path(source).resolve()),source_sha256=digest,
              model_identity=identity,ranges=ranges,source_seconds=duration,kept_seconds=kept,
              words=protected_words,word_protection=protection,
              removed_seconds=max(0,duration-kept),parameters=dict(threshold=threshold,min_silence=min_silence,padding=padding,keep_pause=keep_pause),
              warning='Review quiet words, background voices and meaningful pauses. Word protection relies on the supplied transcript matching this exact source; coverage is not recognition accuracy.')
    payload=json.dumps(plan,ensure_ascii=False,indent=2).encode('utf-8')
    if len(payload)>1_000_000:raise ValueError('Speech-cut plan exceeds 1 MB; use a shorter transcript')
    path=Path(kit.artifact(output_dir,'speech_cut_plan','json'));path.write_bytes(payload)
    if on_progress:on_progress(100,'Speech ranges ready for review')
    return dict(plan,plan_path=str(path),output_path=str(path),plan_id=hashlib.sha256(payload).hexdigest(),requires_review=True)


def apply_speech_cut(plan_path,plan_id,output_dir,on_progress=None,cancelled=None):
    from opencut.core.editing_pipeline import execute_pipeline,normalize_plan
    from opencut.utils.media import probe
    path=Path(validate_filepath(plan_path))
    if path.stat().st_size>1_000_000:raise ValueError('Speech-cut plan is too large')
    payload=path.read_bytes()
    if not isinstance(plan_id,str) or hashlib.sha256(payload).hexdigest()!=plan_id:raise ValueError('Speech-cut plan changed; review it again')
    plan=json.loads(payload.decode('utf-8'))
    if plan.get('engine')!='Silero VAD ONNX':raise ValueError('Choose a plan produced by speech-cut preview')
    source=validate_filepath(plan.get('source',''))
    if _digest(source)!=plan.get('source_sha256'):raise ValueError('Source video changed after review')
    steps=normalize_plan([dict(type='assembly',params=dict(ranges=plan.get('ranges'),audio_fade_ms=5))])
    duration=probe(source).duration
    if any(b>duration+.001 for a,b in steps[0]['params']['ranges']):raise ValueError('Speech-cut range exceeds source')
    return execute_pipeline(source,steps,output_dir,words=plan.get('words') or None,on_progress=on_progress,cancelled=cancelled)
