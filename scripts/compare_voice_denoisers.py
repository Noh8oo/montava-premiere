"""Reproducible CPU review; synthetic noise, real attributed FLEURS speech.

Candidates stay outside the application until their measured benefit is clear.
GTCRN framing follows the official stream example (periodic sqrt-Hann,
centered reflect padding). No Torch or automatic network downloads.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('OPENCUT_HOME', str(ROOT.parent / 'audio-denoise-review/profile'))
os.environ.setdefault('OMP_NUM_THREADS', '1')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
import numpy as np
from scipy.signal import resample_poly, correlate, correlation_lags


def read(path):
    with wave.open(str(path), 'rb') as f:
        assert f.getsampwidth() == 2 and f.getnchannels() == 1
        rate = f.getframerate()
        x = np.frombuffer(f.readframes(f.getnframes()), '<i2').astype(np.float64) / 32768
    if rate != 16000:
        from math import gcd
        divisor = gcd(rate, 16000)
        x = resample_poly(x, 16000 // divisor, rate // divisor)
    return x


def write(path, x, rate=16000):
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        f.writeframes((np.clip(x, -1, 32767 / 32768) * 32768).astype('<i2').tobytes())


def gtcrn(samples, model):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), options, providers=['CPUExecutionProvider'])
    window = np.sqrt(.5 - .5 * np.cos(2 * np.pi * np.arange(512) / 512))
    # Pad to the next hop before centering, so the final partial hop is preserved.
    n = len(samples)
    padded = np.pad(samples, (0, (-n) % 256))
    padded = np.pad(padded, (256, 256), mode='reflect')
    output = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    conv = np.zeros((2, 1, 16, 16, 33), np.float32)
    tra = np.zeros((2, 3, 1, 1, 16), np.float32)
    inter = np.zeros((2, 1, 33, 16), np.float32)
    for offset in range(0, len(padded) - 511, 256):
        spectrum = np.fft.rfft(padded[offset:offset + 512] * window)
        mix = np.stack((spectrum.real, spectrum.imag), -1).astype(np.float32)[None, :, None, :]
        y, conv, tra, inter = session.run(None, dict(mix=mix, conv_cache=conv, tra_cache=tra, inter_cache=inter))
        frame = np.fft.irfft(y[0, :, 0, 0] + 1j * y[0, :, 0, 1], n=512)
        output[offset:offset + 512] += frame * window
        weights[offset:offset + 512] += window ** 2
    return (output / np.maximum(weights, 1e-12))[256:256 + n]


def metrics(clean, enhanced):
    count = min(len(clean), len(enhanced))
    reference, estimate = clean[:count], enhanced[:count]
    scale = np.dot(reference, estimate) / max(np.dot(reference, reference), 1e-20)
    target = scale * reference
    residual = estimate - target
    sisdr = 10 * np.log10(max(np.dot(target, target), 1e-20) / max(np.dot(residual, residual), 1e-20))
    corr = correlate(estimate, reference, mode='full', method='fft')
    lags = correlation_lags(len(estimate), len(reference))
    nearby = np.abs(lags) <= 1600
    lag = int(lags[nearby][np.argmax(corr[nearby])])
    return dict(si_sdr_db=round(float(sisdr), 3), lag_ms=lag / 16,
                duration_delta_ms=(len(enhanced) - len(clean)) / 16,
                peak=float(np.max(np.abs(enhanced))), gain=float(scale))


def main():
    from opencut.core import editing_toolkit as kit
    from opencut.core.neural_voice import binary_status
    review = ROOT.parent / 'audio-denoise-review'
    out = ROOT.parents[1] / 'outputs/Audio-Polish-2026-10-30'
    out.mkdir(parents=True, exist_ok=True)
    source_manifest = json.loads((review / 'sources.json').read_text())
    for entry in source_manifest:
        assert hashlib.sha256(Path(entry['file']).read_bytes()).hexdigest() == entry['sha256']
    deep = binary_status()
    assert deep['verified']
    report = dict(scope='Three Arabic FLEURS read-speech clips; clean and two deterministic synthetic noises; not a perceptual/dialect benchmark',
                  sample_rate=16000, candidates=source_manifest, cases=[])
    for index in range(3):
        clean = read(ROOT.parent / f'arabic-polish-qa/ar-{index}.wav')
        clean = clean * (.4 / max(np.max(np.abs(clean)), 1e-9))
        rng = np.random.default_rng(20261030 + index)
        white = rng.normal(size=len(clean))
        brown = np.cumsum(rng.normal(size=len(clean)))
        brown -= brown.mean()
        t = np.arange(len(clean)) / 16000
        hum = np.sin(2 * np.pi * 50 * t) + .5 * np.sin(2 * np.pi * 100 * t) + .2 * white
        for noise_name, noise in [('clean', None), ('white_5db', white), ('hum_5db', hum)]:
            x = clean.copy()
            if noise is not None:
                noise = noise / np.sqrt(np.mean(noise ** 2)) * np.sqrt(np.mean(clean ** 2)) / 10 ** (.25)
                x += noise
            source = out / f'ar-{index}-{noise_name}.wav'
            write(source, x)
            x = read(source)
            row = dict(clip=index, noise=noise_name, duration=len(clean) / 16000, input=metrics(clean, x), results={})
            for engine in ['gtcrn', 'rnnoise', 'deepfilter']:
                target = out / f'ar-{index}-{noise_name}-{engine}.wav'
                began = time.monotonic()
                if engine == 'gtcrn':
                    write(target, gtcrn(x, review / 'Xiaobin-Rong-gtcrn_simple.onnx'))
                elif engine == 'rnnoise':
                    # A local safe basename avoids FFmpeg filter path escaping.
                    native = review / 'rnnoise-out.wav'
                    proc = subprocess.run([kit.get_ffmpeg_path(), '-hide_banner', '-y', '-i', str(source), '-ar', '48000', '-af',
                        'aresample=48000,apad=pad_dur=0.1,arnndn=m=GregorR-sh.rnnn,atrim=start_sample=480,asetpts=PTS-STARTPTS', '-c:a', 'pcm_s16le', str(native)], cwd=review, capture_output=True, timeout=120)
                    if proc.returncode: raise RuntimeError(proc.stderr.decode(errors='replace')[-1200:])
                    write(target, read(native)[:len(x)])
                else:
                    native_in = review / 'deep-input.wav'
                    kit._ffmpeg(['-i', str(source), '-af', 'apad=pad_dur=0.1', '-ar', '48000', '-c:a', 'pcm_s16le', str(native_in)])
                    native_out = review / 'deep-output'
                    native_out.mkdir(exist_ok=True)
                    proc = subprocess.run([deep['path'], '-D', '-a', '60', '-o', str(native_out), str(native_in)], capture_output=True, timeout=120)
                    if proc.returncode: raise RuntimeError(proc.stderr.decode(errors='replace')[-1200:])
                    write(target, read(native_out / 'deep-input.wav')[:len(x)])
                duration = time.monotonic() - began
                y = read(target)
                result = metrics(clean, y)
                result.update(seconds=round(duration, 3), real_time_factor=round(duration / row['duration'], 4), path=str(target))
                row['results'][engine] = result
                print(index, noise_name, engine, result['si_sdr_db'], duration, flush=True)
            report['cases'].append(row)
            (out / 'Denoiser-Comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__': main()
