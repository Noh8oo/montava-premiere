"""Reviewed, word-preserving Arabic spelling suggestions from isolated AraSpellX."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unicodedata

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath

ROOT=Path(__file__).resolve().parents[2]
_INFERENCE_LOCK=threading.BoundedSemaphore(1)


def _digest(path):
    with open(path,'rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


def _worker(text,scratch):
    with _INFERENCE_LOCK:
        return _run_worker(text,scratch)


def _run_worker(text,scratch):
    from opencut.jobs import get_current_job_id,_register_job_process,_unregister_job_process,_is_cancelled
    python=ROOT/'.premiere-runtime/arabic-tools'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    if not python.is_file():raise RuntimeError('المراجع الإملائي الاختياري غير مثبت؛ يمكنك متابعة المراجعة اليدوية أو استخدام قاموس المصطلحات.')
    request=Path(scratch)/'request.json';result=Path(scratch)/'result.json'
    request.write_text(json.dumps(dict(text=text),ensure_ascii=False),encoding='utf-8')
    job=get_current_job_id()
    if job and _is_cancelled(job):raise RuntimeError('Arabic proofreading cancelled')
    with (Path(scratch)/'worker.log').open('w',encoding='utf-8') as log:
        process=subprocess.Popen([str(python),str(ROOT/'opencut/tools/arabic_proofreader_worker.py'),str(request),str(result)],
            stdout=log,stderr=log,env={**os.environ,'PYTHONUTF8':'1'},creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if job:_register_job_process(job,process)
        try:
            try:code=process.wait(timeout=180)
            except subprocess.TimeoutExpired:
                process.kill();process.wait(timeout=10);raise RuntimeError('Arabic proofreader timed out; no result published') from None
        finally:
            if process.poll() is None:process.kill();process.wait(timeout=10)
            if job:_unregister_job_process(job)
    data=json.loads(result.read_text(encoding='utf-8')) if result.is_file() else {}
    if code or data.get('error'):
        detail=(Path(scratch)/'worker.log').read_text(encoding='utf-8',errors='replace')[-1800:]
        raise RuntimeError(data.get('error') or f'Arabic proofreader failed ({code}): '+detail)
    if not isinstance(data.get('corrections'),list):raise RuntimeError('Arabic proofreader returned invalid suggestions')
    return data


def _load(path):
    path=Path(validate_filepath(path))
    if path.suffix.lower()!='.json' or path.stat().st_size>2_000_000:raise ValueError('Choose a word-timed JSON transcript smaller than 2 MB')
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data,dict):raise ValueError('Transcript must be an object')
    words=data.get('words')
    if words is None:
        segments=data.get('segments')
        if not isinstance(segments,list) or any(not isinstance(s,dict) or not isinstance(s.get('words'),list) for s in segments):
            raise ValueError('Transcript needs words or segments containing words')
        words=[w for s in segments for w in s['words']]
    if not isinstance(words,list) or len(words)>2000:raise ValueError('Review at most 2000 timestamped words')
    if any(not isinstance(w,dict) or isinstance(w.get('start'),bool) or isinstance(w.get('end'),bool) for w in words):raise ValueError('Invalid word timestamps')
    words=kit.validate_words(words)
    if any(len(w['text'])>500 or any(unicodedata.category(c).startswith('C') for c in w['text']) for w in words):raise ValueError('Invalid transcript word text')
    if sum(len(w['text'])+1 for w in words)>12000:raise ValueError('Review at most 12000 characters at a time')
    return path,words


def _protected(words,terms):
    if not isinstance(terms,list) or len(terms)>100 or any(not isinstance(t,str) or not t.strip() or len(t)>120 for t in terms):
        raise ValueError('Provide at most 100 protected names or terms')
    protected=set();tokens=[kit._search_text(w['text']).strip('.,!?،؛؟«»()') for w in words]
    for term in terms:
        pattern=[kit._search_text(t).strip('.,!?،؛؟«»()') for t in term.split()]
        for i in range(len(tokens)-len(pattern)+1):
            if tokens[i:i+len(pattern)]==pattern:protected.update(range(i,i+len(pattern)))
    return protected


def _fixed_characters(text):
    return ''.join(c for c in text if not ('ARABIC LETTER' in unicodedata.name(c,'') or unicodedata.category(c)=='Mn'))


def _filter(words,raw,terms,minimum):
    protected=_protected(words,terms);text=' '.join(w['text'] for w in words);bounds={};offset=0
    for i,word in enumerate(words):bounds[(offset,offset+len(word['text']))]=i;offset+=len(word['text'])+1
    suggestions=[];suppressed=[];seen=set()
    if not isinstance(raw,list) or len(raw)>4000:raise RuntimeError('Too many proofreader suggestions')
    for row in raw:
        if not isinstance(row,dict):raise RuntimeError('Invalid correction')
        a,b=row.get('start'),row.get('end');before=row.get('original');after=row.get('replacement');confidence=row.get('confidence')
        if type(a) is not int or type(b) is not int or not isinstance(before,str) or not isinstance(after,str):raise RuntimeError('Invalid correction span')
        if isinstance(confidence,bool) or not isinstance(confidence,(int,float)) or not math.isfinite(confidence) or not 0<=confidence<=1:
            raise RuntimeError('Invalid correction confidence')
        if not 0<=a<b<=len(text) or text[a:b]!=before:raise RuntimeError('Correction does not match original text')
        ident=bounds.get((a,b));reason=None
        if ident is None:reason='word_split_or_merge'
        elif ident in protected:reason='protected_term'
        elif any(unicodedata.category(c)=='Mn' for c in before):reason='diacritized_word'
        elif any(unicodedata.category(c)=='Mn' for c in after):reason='diacritized_word'
        elif any(c.isdigit() for c in before):reason='number'
        elif not after or len(after)>500 or any(c.isspace() or unicodedata.category(c).startswith('C') for c in after):reason='word_split_or_control'
        elif _fixed_characters(before)!=_fixed_characters(after):reason='punctuation_number_or_latin_change'
        elif confidence<minimum:reason='low_confidence'
        elif before==after:reason='unchanged'
        elif ident in seen:raise RuntimeError('Duplicate correction for one word')
        if reason:suppressed.append(dict(original=before,replacement=after,reason=reason));continue
        seen.add(ident);suggestions.append(dict(id=len(suggestions),word=ident,original=before,replacement=after,
            confidence=confidence,category=str(row.get('category','spelling'))[:50],start=words[ident]['start'],end=words[ident]['end']))
    return suggestions,suppressed


def preview_proofreading(transcript_path,output_dir,protected_terms=None,minimum=.9):
    if isinstance(minimum,bool):raise ValueError('Confidence must be numeric')
    minimum=kit.number(minimum,.9,.999,'minimum correction confidence')
    path,words=_load(transcript_path);digest=_digest(path);terms=protected_terms if protected_terms is not None else []
    _protected(words,terms)
    Path(output_dir).mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='arabic_proofread_',dir=output_dir) as scratch:
        result=_worker(' '.join(w['text'] for w in words),scratch)
    suggestions,suppressed=_filter(words,result['corrections'],terms,minimum)
    if _digest(path)!=digest:raise ValueError('Transcript changed during proofreading; review again')
    plan=dict(version=1,engine='AraSpellX',source=str(path.resolve()),source_sha256=digest,words=words,
        suggestions=suggestions,suppressed=suppressed,protected_terms=terms,minimum=minimum,
        source_revision=result.get('source_revision'),model_revision=result.get('model_revision'),
        runtime_backend=result.get('backend'),
        warning='Spelling suggestions for standard Arabic; not a dialect, grammar or speech-recognition fix. Review each word and protect names.')
    payload=json.dumps(plan,ensure_ascii=False,indent=2).encode('utf-8')
    if len(payload)>1_000_000:raise ValueError('Proofreading plan is too large')
    output=Path(kit.artifact(output_dir,'arabic_spelling_plan','json'));output.write_bytes(payload)
    return dict(plan,plan_path=str(output),output_path=str(output),plan_id=hashlib.sha256(payload).hexdigest(),requires_review=True)


def apply_proofreading(plan_path,plan_id,selected,output_dir):
    path=Path(validate_filepath(plan_path))
    if path.stat().st_size>1_000_000:raise ValueError('Proofreading plan is too large')
    payload=path.read_bytes()
    if not isinstance(plan_id,str) or hashlib.sha256(payload).hexdigest()!=plan_id:raise ValueError('Proofreading plan changed; review again')
    plan=json.loads(payload.decode('utf-8'))
    if plan.get('engine')!='AraSpellX' or plan.get('version')!=1:raise ValueError('Invalid proofreading plan')
    source=validate_filepath(plan['source'])
    if _digest(source)!=plan['source_sha256']:raise ValueError('Transcript changed after review')
    if not isinstance(selected,list) or not selected or len(selected)>2000 or any(type(i) is not int for i in selected) or len(set(selected))!=len(selected):
        raise ValueError('Select unique reviewed correction IDs')
    suggestions={s['id']:s for s in plan['suggestions']}
    if any(i not in suggestions for i in selected):raise ValueError('Unknown correction ID')
    words=kit.validate_words(plan['words']);before=copy.deepcopy(words)
    for ident in selected:
        row=suggestions[ident];word=words[row['word']]
        replacement=row['replacement']
        if not isinstance(replacement,str) or not replacement or len(replacement)>500 or any(c.isspace() or unicodedata.category(c).startswith('C') for c in replacement):
            raise ValueError('Correction must remain one word')
        if word['text']!=row['original'] or _fixed_characters(word['text'])!=_fixed_characters(row['replacement']):raise ValueError('Correction no longer matches the word')
        word['text']=row['replacement']
    kit.validate_words(words)
    if [(w['start'],w['end']) for w in words]!=[(w['start'],w['end']) for w in before]:raise RuntimeError('Proofreading changed timestamps')
    output=Path(kit.artifact(output_dir,'reviewed_arabic_transcript','json'))
    output.write_text(json.dumps(dict(words=words,source_transcript=str(Path(source).resolve()),source_sha256=plan['source_sha256'],
        engine='AraSpellX',selected_corrections=[suggestions[i] for i in selected],timing_preserved=True),ensure_ascii=False,indent=2),encoding='utf-8')
    return dict(output_path=str(output),correction_count=len(selected),timing_preserved=True,original_unchanged=True,requires_review=True)
