"""Measure transcript errors against a supplied reference; never rewrite the transcript."""
import importlib.metadata
import json
from pathlib import Path
import unicodedata

from opencut.core import editing_toolkit as kit
from opencut.security import validate_filepath


def _text(path):
    source=Path(validate_filepath(path))
    if source.stat().st_size>2_000_000:raise ValueError('Text input exceeds 2 MB')
    raw=source.read_bytes()
    text=raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
    suffix=source.suffix.lower()
    if suffix=='.json':
        data=json.loads(text)
        if not isinstance(data,dict):raise ValueError('Transcript JSON must be an object')
        if isinstance(data.get('text'),str):text=data['text']
        else:
            rows=data.get('segments',data.get('words'))
            if not isinstance(rows,list) or len(rows)>10000:raise ValueError('Transcript JSON needs text, segments or words')
            if any(not isinstance(row,dict) or not isinstance(row.get('text'),str) for row in rows):raise ValueError('Invalid transcript text rows')
            text=' '.join(row['text'] for row in rows)
    elif suffix in {'.srt','.vtt','.ass','.ssa'}:
        import pysubs2
        from opencut.core.subtitle_reader import load_subtitle_text
        subs=load_subtitle_text(text,suffix[1:])
        if len(subs)>5000:raise ValueError('Subtitle input exceeds 5000 cues')
        text=' '.join(event.plaintext for event in subs if not event.is_comment and not event.is_drawing)
    elif suffix!='.txt':raise ValueError('Choose TXT, transcript JSON, SRT, VTT, ASS or SSA')
    if len(text)>50000 or len(text.split())>5000:raise ValueError('Compare at most 5000 words / 50000 characters at a time')
    if any(ord(c)<32 and c not in '\r\n\t' for c in text):raise ValueError('Text contains control characters')
    return text


def normalize(text,arabic=False):
    text=unicodedata.normalize('NFKC',text)
    if arabic:
        text=text.translate(str.maketrans('أإآٱ٠١٢٣٤٥٦٧٨٩','اااا0123456789'))
        text=''.join(' ' if unicodedata.category(c).startswith('P') else c for c in text
                     if c!='ـ' and unicodedata.category(c)!='Mn')
    return ' '.join(text.split())


def _metrics(reference,hypothesis):
    import jiwer
    words=jiwer.process_words(reference,hypothesis);chars=jiwer.process_characters(reference,hypothesis)
    differences=[]
    for chunk in words.alignments[0]:
        if chunk.type=='equal':continue
        differences.append(dict(type=chunk.type,
            reference=' '.join(words.references[0][chunk.ref_start_idx:chunk.ref_end_idx])[:300],
            hypothesis=' '.join(words.hypotheses[0][chunk.hyp_start_idx:chunk.hyp_end_idx])[:300]))
        if len(differences)==50:break
    return dict(wer=words.wer,cer=chars.cer,hits=words.hits,substitutions=words.substitutions,
                deletions=words.deletions,insertions=words.insertions,reference_words=len(reference.split()),
                hypothesis_words=len(hypothesis.split()),empty_reference=not reference,differences=differences)


def compare_transcripts(reference_path,hypothesis_path,output_dir,normalization='strict'):
    if normalization not in {'strict','arabic_basic'}:raise ValueError('Choose strict or arabic_basic normalization')
    try:import jiwer  # noqa: F401
    except ImportError:raise RuntimeError('Install JiWER with scripts/Install-Polish-Tools.ps1') from None
    reference=_text(reference_path);hypothesis=_text(hypothesis_path)
    raw=_metrics(normalize(reference),normalize(hypothesis))
    result=dict(engine='JiWER',engine_version=importlib.metadata.version('jiwer'),normalization=normalization,
                strict=raw,selected=raw if normalization=='strict' else _metrics(normalize(reference,True),normalize(hypothesis,True)),
                normalization_policy='NFKC and whitespace; Arabic basic additionally removes diacritics/tatweel/punctuation, folds alef variants and Arabic-Indic digits',
                reference_path=str(Path(reference_path).resolve()),hypothesis_path=str(Path(hypothesis_path).resolve()),
                measures='text accuracy only, not timestamp or sound quality',original_unchanged=True,
                warning='WER can exceed 100% for insertions; a supplied reference is not automatically verified as correct.')
    output=kit.artifact(output_dir,'transcript_quality','json')
    Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return dict(result,output_path=output)
