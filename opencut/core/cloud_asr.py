"""Reviewed short-clip OpenRouter STT trial. No model download or silent fallback."""
import base64
import hashlib
import json
import math
from pathlib import Path
import tempfile
import threading
import time
import unicodedata
import uuid
import wave
from urllib.error import HTTPError,URLError
from urllib.request import Request,urlopen,HTTPRedirectHandler,build_opener

from opencut.core import editing_toolkit as kit
from opencut.core.workflow_review import digest
from opencut.core.neural_voice import _ffmpeg,_check_cancelled
from opencut.security import validate_filepath

MODELS={'turbo':'openai/whisper-large-v3-turbo','large':'openai/whisper-large-v3'}
MAX_SECONDS=60
_quotes={}
_guard=threading.Lock()
_busy=threading.BoundedSemaphore(1)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None


def _json(url,body=None,key=None):
    from opencut.config import require_network_allowed
    require_network_allowed('OpenRouter speech transcription','local Whisper')
    headers={'Accept':'application/json'}
    if body is not None:headers['Content-Type']='application/json'
    if key:headers['Authorization']='Bearer '+key
    request=Request(url,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    try:
        opener=build_opener(_NoRedirect()).open if body is not None else urlopen
        with opener(request,timeout=55) as response:raw=response.read(4_000_001)
    except HTTPError as error:
        # Never include provider bodies, request headers or the key in errors.
        raise RuntimeError(f'OpenRouter STT returned HTTP {error.code}; no automatic retry was sent') from None
    except (URLError,TimeoutError,OSError):
        raise RuntimeError('OpenRouter STT connection failed or timed out; no automatic retry was sent') from None
    if len(raw)>4_000_000:raise RuntimeError('OpenRouter STT response exceeded its bound')
    try:return json.loads(raw)
    except (ValueError,UnicodeError):raise RuntimeError('OpenRouter STT returned invalid JSON') from None


def prices(model):
    if model not in MODELS.values():raise ValueError('Select an approved speech model')
    data=_json('https://openrouter.ai/api/v1/models/'+model+'/endpoints').get('data',{})
    if data.get('id')!=model:raise ValueError('Speech price identity mismatch')
    endpoints=data.get('endpoints',[])
    if not endpoints:raise ValueError('No speech provider is currently listed')
    rates=[]
    for endpoint in endpoints:
        row=endpoint.get('pricing',{})
        try:
            rate=float(row['prompt']);completion=float(row.get('completion',0));fee=float(row.get('request',0))
        except (KeyError,ValueError,TypeError):raise ValueError('Speech pricing cannot be estimated') from None
        if not math.isfinite(rate) or not 0<rate<=.00005 or completion!=0 or fee!=0:
            raise ValueError('Speech provider pricing exceeds the trial policy; no audio sent')
        rates.append(rate)
    return dict(model=model,maximum_usd_per_second=max(rates),provider_count=len(rates))


def _input(filepath,language,model):
    from opencut.utils.media import probe
    if language not in {'ar','en','auto'}:raise ValueError('Trial supports ar, en or auto')
    if model not in MODELS.values():raise ValueError('Select an approved speech model')
    source=validate_filepath(filepath);info=probe(source)
    if not info.has_audio or not .1<=info.duration<=MAX_SECONDS:
        raise ValueError('The current cloud trial accepts audio/video clips from 0.1 to 60 seconds')
    return dict(source=source,source_sha256=digest(source),duration=info.duration,language=language,model=model)


def quote(filepath,language='ar',model=MODELS['turbo']):
    source=_input(filepath,language,model);pricing=prices(model)
    # A ten-second minimum plus one-second rounding headroom and 20% estimate
    # reserve. This is not a provider-side billing guarantee.
    estimate=max(10,math.ceil(source['duration'])+1)*pricing['maximum_usd_per_second']*1.2
    if estimate>.01:raise ValueError('Cloud trial estimate exceeds one cent per clip')
    record=dict(source,pricing=pricing,estimate_usd=estimate,expires=time.time()+600)
    ident=uuid.uuid4().hex
    with _guard:
        for old in list(_quotes):
            if _quotes[old]['expires']<time.time():del _quotes[old]
        if len(_quotes)>=100:raise RuntimeError('Too many pending speech estimates')
        _quotes[ident]=record
    return dict(quote_id=ident,model=model,duration=source['duration'],language=language,
        estimate_usd=estimate,currency='USD',expires_seconds=600,no_audio_sent=True,
        estimate_only=True,upload_destination='OpenRouter and its serving speech provider',
        warning_ar='تقدير لاستهلاك التفريغ، لا يشمل رسوم الحساب والضرائب. سيُرفع صوت المقطع بعد الموافقة. حد التجربة دقيقة واحدة.')


def _visible(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',text).casefold() if unicodedata.category(c)[0] in 'LNM')


def parse_response(response,duration):
    if not isinstance(response,dict) or not isinstance(response.get('text'),str):raise ValueError('Invalid cloud transcript')
    text=response['text'].strip();raw=response.get('words')
    if not text and not raw:return dict(text='',words=[],segments=[],silent=True)
    if not isinstance(raw,list) or not 1<=len(raw)<=3000:raise ValueError('The provider did not return word timestamps; no estimated times substituted')
    words=[];previous=0.
    for row in raw:
        if not isinstance(row,dict):raise ValueError('Invalid cloud word')
        word=row.get('word',row.get('text'))
        if not isinstance(word,str) or not word.strip() or len(word)>300 or any(ord(c)<32 for c in word):raise ValueError('Invalid cloud word text')
        if any(isinstance(row.get(k),bool) for k in ['start','end']):raise ValueError('Invalid cloud word time')
        start=kit.number(row.get('start'),0,duration+.05,'cloud word start')
        end=kit.number(row.get('end'),0,duration+.05,'cloud word end')
        original_start=start;start=max(previous,start);end=min(duration,end)
        if original_start<previous-.0001 or end<=start:raise ValueError('Overlapping or empty cloud word timestamps; review/alignment required')
        words.append(dict(text=word.strip(),start=start,end=end));previous=end
    if _visible(' '.join(w['text'] for w in words))!=_visible(text):
        raise ValueError('Cloud word timestamps do not cover the returned text; no partial transcript published')
    groups=kit.caption_groups(words,max_words=12,max_duration=8)
    segments=[dict(g,words=[w for w in words if w['start']>=g['start'] and w['end']<=g['end']]) for g in groups]
    return dict(text=text,words=words,segments=segments,silent=False)


def transcribe(filepath,output_dir,quote_id,*,api_key='',language='ar',model=MODELS['turbo'],upload_confirmed=False):
    if upload_confirmed is not True:raise ValueError('Review and confirm the audio upload first')
    if not isinstance(api_key,str) or not api_key.strip() or api_key.startswith('***'):
        raise ValueError('Enter your OpenRouter key in the local test page or app settings')
    if any(ord(c)<33 for c in api_key) or len(api_key)>512:raise ValueError('Invalid OpenRouter key format')
    checked=_input(filepath,language,model)
    with _guard:record=_quotes.pop(quote_id,None) if isinstance(quote_id,str) else None
    if not record or record['expires']<time.time():raise ValueError('Speech estimate expired or was used; preview again')
    if any(record[k]!=checked[k] for k in checked):raise ValueError('Speech input or options changed; preview again')
    current=prices(model)
    if current['maximum_usd_per_second']>record['pricing']['maximum_usd_per_second']+1e-12:
        raise ValueError('Speech pricing increased; preview again')
    if not _busy.acquire(blocking=False):raise RuntimeError('Another speech trial is running')
    began=time.monotonic()
    try:
        Path(output_dir).mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='cloud_asr_',dir=output_dir) as temporary:
            folder=Path(temporary);audio=folder/'upload.wav'
            _ffmpeg(['-v','error','-i',checked['source'],'-vn','-af',
                f"aresample=16000:async=1:first_pts=0,apad,atrim=end={checked['duration']:.9f}",
                '-ac','1','-c:a','pcm_s16le',str(audio)])
            with wave.open(str(audio)) as handle:
                if handle.getnchannels()!=1 or handle.getframerate()!=16000 or abs(handle.getnframes()/16000-checked['duration'])>.002:
                    raise RuntimeError('Speech upload preparation changed the timeline')
            if audio.stat().st_size>2_000_000:raise ValueError('Speech trial audio exceeds its bound')
            if digest(checked['source'])!=checked['source_sha256']:raise ValueError('Source changed before upload')
            _check_cancelled()
            payload=dict(model=model,input_audio=dict(data=base64.b64encode(audio.read_bytes()).decode('ascii'),format='wav'),
                response_format='verbose_json',timestamp_granularities=['word','segment'],temperature=0)
            if language!='auto':payload['language']=language
            raw=_json('https://openrouter.ai/api/v1/audio/transcriptions',payload,api_key.strip())
            _check_cancelled()
            parsed=parse_response(raw,checked['duration'])
            usage=raw.get('usage',{})
            actual=usage.get('cost') if isinstance(usage,dict) else None
            if isinstance(actual,bool):raise ValueError('Invalid reported speech cost')
            if actual is not None:actual=kit.number(actual,0,10,'reported speech cost')
            if digest(checked['source'])!=checked['source_sha256']:raise ValueError('Source changed during speech trial')
            result=dict(parsed,model=model,engine='OpenRouter STT',requested_language=language,
                language=raw.get('language',language),duration=checked['duration'],source_sha256=checked['source_sha256'],
                estimate_usd=record['estimate_usd'],reported_cost_usd=actual,
                cost_exceeded_estimate=actual is not None and actual>record['estimate_usd'],
                seconds=round(time.monotonic()-began,3),neural_transcription=True,cloud_used=True,
                timestamp_source='speech provider',human_review_required=True,source_unchanged=True)
            staged=folder/'publish';staged.mkdir()
            (staged/'transcript.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            srt=None
            if parsed['words']:
                generated=kit.write_word_captions(parsed['words'],str(folder),max_words=3)
                srt=staged/'captions.srt';srt.write_bytes(Path(generated['output_path']).read_bytes())
            _check_cancelled()
            target=Path(kit.artifact(output_dir,'cloud_transcript','work'))
            staged.rename(target)
            return dict(result,output_path=str(target/'transcript.json'),srt_path=str(target/'captions.srt') if srt else None)
    finally:_busy.release()
