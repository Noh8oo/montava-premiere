"""Expiring, single-use cost previews for the two paid editing planners.

Public provider prices are fetched without a key. Quotes bind to input data,
cap provider token prices and bound the submitted UTF-8 input conservatively.
They are estimates of model inference only, not a billing guarantee.
"""
import hashlib
import json
import math
import threading
import time
import uuid
from dataclasses import replace
from urllib.parse import quote
from urllib.request import Request,urlopen

_quotes={}
_lock=threading.Lock()


def fingerprint(task,content,model):
    return hashlib.sha256(json.dumps([task,content,model],sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def _price(value):
    value=float(value)
    if not math.isfinite(value) or value<0 or value>100: raise ValueError('Invalid model price')
    return value


def provider_prices(model):
    from opencut.core.llm import validate_openrouter_model, OPENROUTER_DEFAULT_MODEL, OPENROUTER_QWEN_PRICE_CAPS
    validate_openrouter_model(model)
    url='https://openrouter.ai/api/v1/models/'+quote(model,safe='/')+'/endpoints'
    with urlopen(Request(url,headers={'Accept':'application/json'}),timeout=20) as response:
        raw=response.read(2_000_001)
    if len(raw)>2_000_000: raise ValueError('Provider pricing response too large')
    endpoints=json.loads(raw).get('data',{}).get('endpoints',[])
    prices=[]
    for endpoint in endpoints:
        row=endpoint.get('pricing',{})
        if row.get('prompt') is None or row.get('completion') is None:continue
        if _price(row.get('request',0))!=0:continue
        limits = OPENROUTER_QWEN_PRICE_CAPS if model == OPENROUTER_DEFAULT_MODEL else (
            {'prompt':0,'completion':0} if model.endswith(':free') else None)
        if limits is not None and any(_price(row[k])*1_000_000>limits[k]+1e-9 for k in ['prompt','completion']):continue
        prices.append((_price(row['prompt']),_price(row['completion'])))
    if not prices: raise ValueError('No token-priced provider is available; no paid request was sent')
    return dict(prompt=max(p[0] for p in prices),completion=max(p[1] for p in prices))


def create_quote(task,content,config):
    from opencut.core.llm import validate_openrouter_model
    if task not in {'semantic','gallery'}: raise ValueError('Unknown paid editing task')
    if config.provider!='openrouter':raise ValueError('Select OpenRouter / Qwen3.8 Flash')
    validate_openrouter_model(config.model)
    # Input serialisation is duplicated as headroom for segment+word views.
    # A separate check at the HTTP boundary refuses an oversized real prompt.
    budget=4*len(json.dumps(content,ensure_ascii=False).encode('utf-8'))+16384
    if budget>2_000_000:raise ValueError('Split this input into smaller sections')
    maximum=5000 if task=='semantic' else 1500
    prices=provider_prices(config.model)
    ident=uuid.uuid4().hex;now=time.time()
    record=dict(fingerprint=fingerprint(task,content,config.model),expires=now+600,
                input_token_bound=budget,max_tokens=maximum,
                price_caps={**{k:v*1_000_000 for k,v in prices.items()},'request':0})
    with _lock:
        for key in list(_quotes):
            if _quotes[key]['expires']<now:del _quotes[key]
        if len(_quotes)>100:_quotes.clear()
        _quotes[ident]=record
    return dict(quote_id=ident,model=config.model,currency='USD',expires_seconds=600,
                input_token_bound=budget,max_output_tokens=maximum,
                inference_estimate_usd=budget*prices['prompt']+maximum*prices['completion'],
                price_caps_per_million=record['price_caps'],
                estimate_only=True,excludes='account fees, taxes and currency conversion',
                no_paid_request_sent=True)


def accept_quote(ident,task,content,config):
    with _lock:record=_quotes.pop(ident,None) if isinstance(ident,str) else None
    if not record or record['expires']<time.time():raise ValueError('Preview the cost again; this quote expired or was already used')
    if record['fingerprint']!=fingerprint(task,content,config.model):raise ValueError('Input or model changed; preview the cost again')
    return replace(config,price_caps=record['price_caps'],input_token_bound=record['input_token_bound'],max_tokens=record['max_tokens'])
