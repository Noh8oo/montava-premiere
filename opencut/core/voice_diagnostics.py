"""Measured local voice checks; spectral hints are explicitly not neural diagnosis."""
import math
from pathlib import Path

from opencut.core import editing_toolkit as kit


def analyze_samples(samples, sample_rate=16000):
    import numpy as np
    signal=np.asarray(samples,dtype=np.float64)
    if signal.ndim!=1 or len(signal)<sample_rate//2 or not np.isfinite(signal).all():
        raise ValueError('Provide at least half a second of finite mono audio')
    def db(value): return round(20*math.log10(max(float(value),1e-10)),2)
    rms=float(np.sqrt(np.mean(signal**2)))
    frames=signal[:len(signal)//320*320].reshape(-1,320)
    quiet=float(np.percentile(np.sqrt(np.mean(frames**2,axis=1)),10))
    block=sample_rate
    windows=signal[:len(signal)//block*block].reshape(-1,block)
    if not len(windows): windows=np.pad(signal,(0,block-len(signal)))[None,:]
    spectrum=np.mean(np.abs(np.fft.rfft(windows*np.hanning(block)))**2,axis=0)
    frequencies=np.fft.rfftfreq(block,1/sample_rate)
    total=max(float(spectrum.sum()),1e-20)
    hum={}
    for fundamental in [50,60]:
        mask=np.zeros_like(frequencies,dtype=bool)
        for harmonic in [1,2,3]: mask|=np.abs(frequencies-fundamental*harmonic)<=1
        hum[str(fundamental)]=round(float(spectrum[mask].sum()/total),6)
    dominant=max(hum,key=hum.get)
    clipping=float(np.mean(np.abs(signal)>=.999))*100
    high=float(spectrum[(frequencies>=5000)&(frequencies<=7800)].sum()/total)
    issues=[]
    if clipping>.01: issues.append(dict(id='clipping',severity='warning',message_ar='توجد عينات عند حد التشبع؛ خفض الصوت لاحقًا لا يصلح التشوه السابق.'))
    if hum[dominant]>.15 and rms>1e-4:
        issues.append(dict(id='possible_hum',severity='review',message_ar='طاقة مركزة حول '+dominant+' هرتز وتوافقياته؛ استمع للتحقق من طنين كهربائي محتمل.'))
    if rms<1e-4: issues.append(dict(id='near_silence',severity='review',message_ar='الصوت قريب من الصمت في العينة المفحوصة.'))
    if high>.35 and rms>1e-4:
        issues.append(dict(id='high_frequency_energy',severity='review',message_ar='طاقة عالية في 5–7.8 كيلوهرتز؛ قد تكون صفيرًا أو ضجيجًا أو جزءًا طبيعيًا من الصوت.'))
    return dict(engine='local signal measurements',neural_analysis=False,seconds_analyzed=round(len(signal)/sample_rate,3),
                sample_rate=sample_rate,rms_dbfs=db(rms),peak_dbfs=db(np.max(np.abs(signal))),
                quiet_sections_dbfs=db(quiet),clipped_samples_percent=round(clipping,5),
                hum_band_energy_ratios=hum,high_frequency_energy_ratio=round(high,6),issues=issues,
                not_assessed=['echo','speech intelligibility','speaker identity'],
                warning='Spectral hints need listening review. Quiet-section level is not an estimate of isolated noise.')


def analyze_voice(filepath,output_dir,max_seconds=60):
    import numpy as np
    from opencut.utils.media import probe
    if not probe(filepath).has_audio: raise ValueError('No audio stream is available')
    seconds=kit.number(max_seconds,.5,300,'analysis duration')
    raw=Path(kit.artifact(output_dir,'voice_samples','raw'))
    try:
        kit._ffmpeg(['-i',filepath,'-t',str(seconds),'-vn','-ac','1','-ar','16000',
                     '-c:a','pcm_f32le','-f','f32le',str(raw)])
        result=analyze_samples(np.fromfile(raw,dtype='<f4'))
    finally: raw.unlink(missing_ok=True)
    import json
    output=kit.artifact(output_dir,'voice_diagnosis','json')
    result['output_path']=output
    Path(output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    return result
