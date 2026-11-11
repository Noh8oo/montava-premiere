"""CPU NumPy inference for the pinned AraSpellX BERT and its edit labels.

Attention, window ownership and edit aggregation follow the reviewed MIT
AraSpellX implementation (Mahmoud Al-Refaey, 2026); license is retained in
third_party/licenses/AraSpellX-MIT.txt. No Torch or Transformers is imported.
"""
import json
import math
from pathlib import Path
from bisect import bisect_left

import numpy as np


def _norm(x,weight,bias,epsilon):
    mean=x.mean(axis=-1,keepdims=True);variance=((x-mean)**2).mean(axis=-1,keepdims=True)
    return (x-mean)/np.sqrt(variance+epsilon)*weight+bias


def _diagonals(scores):
    length,width=scores.shape[-2:]
    if length==1:return scores
    flat=scores.reshape(*scores.shape[:-2],length*width)[...,length-1:length-1+length*(width-1)]
    return flat.reshape(*scores.shape[:-2],length,width-1)[...,:length]


class Model:
    def __init__(self,folder):
        from safetensors.numpy import load_file
        self.config=json.loads((Path(folder)/'config.json').read_text(encoding='utf-8'))
        c=self.config
        if c['hidden_size']!=384 or c['num_hidden_layers']!=8 or c['num_attention_heads']!=6 or c['hidden_act']!='gelu':
            raise ValueError('Unexpected pinned AraSpellX architecture')
        self.weights=load_file(str(Path(folder)/'model.safetensors'))
    def __call__(self,ids):
        w=self.weights;c=self.config;length=len(ids);heads=c['num_attention_heads'];size=c['hidden_size']//heads
        def linear(x,prefix):return x@w[prefix+'.weight'].T+w[prefix+'.bias']
        def norm(x,prefix):return _norm(x,w[prefix+'.weight'],w[prefix+'.bias'],c['layer_norm_eps'])
        prefix='bert.embeddings'
        hidden=w[prefix+'.word_embeddings.weight'][ids]+w[prefix+'.token_type_embeddings.weight'][0]
        if c.get('position_embedding_type','absolute')=='absolute':hidden=hidden+w[prefix+'.position_embeddings.weight'][:length]
        hidden=norm(hidden,prefix+'.LayerNorm')
        for i in range(c['num_hidden_layers']):
            prefix=f'bert.encoder.layer.{i}'
            def split(x):return x.reshape(length,heads,size).transpose(1,0,2)
            query,key,value=[split(linear(hidden,prefix+'.attention.self.'+name)) for name in ['query','key','value']]
            scores=query@key.transpose(0,2,1)/np.float32(math.sqrt(size))
            kind=c.get('position_embedding_type','absolute')
            if kind in {'relative_key','relative_key_query'}:
                table=w[prefix+'.attention.self.distance_embedding.weight'][c['max_position_embeddings']-length:c['max_position_embeddings']+length-1]
                relative=_diagonals(query@table[::-1].T)
                if kind=='relative_key_query':relative=relative+_diagonals(key@table.T).swapaxes(-1,-2)
                scores=scores+relative/np.float32(math.sqrt(size))
            attention=np.exp(scores-scores.max(axis=-1,keepdims=True));attention/=attention.sum(axis=-1,keepdims=True)
            context=(attention@value).transpose(1,0,2).reshape(length,c['hidden_size'])
            hidden=norm(linear(context,prefix+'.attention.output.dense')+hidden,prefix+'.attention.output.LayerNorm')
            intermediate=linear(hidden,prefix+'.intermediate.dense')
            erf=np.frompyfunc(math.erf,1,1)(intermediate/np.float32(math.sqrt(2))).astype(np.float32)
            intermediate=intermediate*np.float32(.5)*(np.float32(1)+erf)
            hidden=norm(linear(intermediate,prefix+'.output.dense')+hidden,prefix+'.output.LayerNorm')
        return linear(hidden,'classifier')


def corrections(text,folder):
    from araspellx.text.charset import TOKEN_TO_ID,CLS,SEP,UNK
    from araspellx.text.normalize import normalize
    from araspellx.data.labels import KEEP,LabelVocab,Labels,allowed_label,apply_labels,make_label,parse_label
    from araspellx.eval.metrics import word_regions,regions_in
    from araspellx.eval.categories import categorize
    folder=Path(folder);model=Model(folder);vocab=LabelVocab.load(folder/'labels.json')
    calibration=json.loads((folder/'calibration.json').read_text(encoding='utf-8'))
    threshold=calibration.get('threshold',.9);normalized=normalize(text);source=normalized.text;n=len(source)
    if not n:return []
    starts=[0] if n<=510 else list(range(0,n-510,382))+[n-510]
    best=[(-1.0,KEEP,1.0)]*n;cls=KEEP;cls_prob=1.0
    for start in starts:
        ids=[TOKEN_TO_ID[CLS]]+[TOKEN_TO_ID.get(char,TOKEN_TO_ID[UNK]) for char in source[start:start+510]]+[TOKEN_TO_ID[SEP]]
        logits=model(np.asarray(ids,dtype=np.int64))
        if not np.isfinite(logits).all():raise RuntimeError('Arabic model produced invalid values')
        probs=np.exp(logits-logits.max(axis=-1,keepdims=True));probs/=probs.sum(axis=-1,keepdims=True)
        indices=probs.argmax(axis=-1);maximum=probs[np.arange(len(ids)),indices]
        if start==0:cls=vocab.decode(int(indices[0]));cls_prob=float(maximum[0])
        size=min(510,n-start)
        for k in range(size):
            centrality=min(k,size-1-k)
            if centrality>best[start+k][0]:best[start+k]=(centrality,vocab.decode(int(indices[k+1])),float(maximum[k+1]))
    chars=[allowed_label(source,i,label) if prob>=threshold else KEEP for i,(_,label,prob) in enumerate(best)]
    if cls_prob<threshold or parse_label(cls)[0]!=KEEP:cls=make_label(KEEP)
    labels=Labels(allowed_label(source,-1,cls),chars);output=apply_labels(source,labels)
    regions=word_regions(source);outputs=regions_in(source,output,regions);result=[];i=0
    blocks=calibration.get('typed');punctuation='!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~،؛؟«»…'
    while i<len(regions):
        (a,b),new=regions[i],outputs[i]
        if new==source[a:b]:i+=1;continue
        if source[a:b].rstrip()==new.rstrip() and i+1<len(regions):b,new=regions[i+1][1],new+outputs[i+1];i+=1
        probabilities=[best[k][2] for k in range(a,b) if chars[k]!=KEEP]
        if a==0 and labels.cls!=KEEP:probabilities.append(cls_prob)
        confidence=min(probabilities) if probabilities else 1.0
        if blocks:
            index=bisect_left([block['up_to'] for block in blocks],confidence)
            confidence=blocks[min(index,len(blocks)-1)]['probability']
        word=source[a:b].rstrip();start,end=normalized.to_original(a,a+len(word))
        result.append(dict(start=start,end=end,original=text[start:end],replacement=new.rstrip(),confidence=confidence,
            category=categorize(word.strip(punctuation),new.rstrip().strip(punctuation))))
        i+=1
    return result
