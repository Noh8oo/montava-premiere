"""Cold single-clip process-tree RSS sampling, no downloads or model installs."""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT.parent / 'audio-denoise-review'
OUT = ROOT.parents[1] / 'outputs/Audio-Polish-2026-10-30'


def worker(engine):
    import compare_voice_denoisers as review
    from opencut.core import editing_toolkit as kit
    from opencut.core.neural_voice import binary_status
    source = OUT / 'ar-0-white_5db.wav'
    target = REVIEW / ('resource-' + engine + '.wav')
    x = review.read(source)
    if engine == 'gtcrn':
        review.write(target, review.gtcrn(x, REVIEW / 'Xiaobin-Rong-gtcrn_simple.onnx'))
    elif engine == 'rnnoise':
        proc = subprocess.run([kit.get_ffmpeg_path(), '-hide_banner', '-y', '-i', str(source), '-af',
            'aresample=48000,apad=pad_dur=0.1,arnndn=m=GregorR-sh.rnnn,atrim=start_sample=480,asetpts=PTS-STARTPTS',
            '-c:a', 'pcm_s16le', str(target)], cwd=REVIEW, capture_output=True, timeout=120)
        assert proc.returncode == 0, proc.stderr[-1000:]
    else:
        native = REVIEW / 'resource-input.wav'
        folder = REVIEW / 'resource-deepfilter'
        folder.mkdir(exist_ok=True)
        kit._ffmpeg(['-i', str(source), '-af', 'apad=pad_dur=0.1', '-ar', '48000', '-c:a', 'pcm_s16le', str(native)])
        binary = binary_status()
        assert binary['verified']
        proc = subprocess.run([binary['path'], '-D', '-a', '60', '-o', str(folder), str(native)], capture_output=True, timeout=120)
        assert proc.returncode == 0, proc.stderr[-1000:]
        review.write(target, review.read(folder / native.name)[:len(x)])


def main():
    import psutil
    rows = []
    for engine in ['gtcrn', 'rnnoise', 'deepfilter']:
        peak = 0
        began = time.monotonic()
        process = subprocess.Popen([sys.executable, __file__, 'worker', engine], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        while process.poll() is None:
            try:
                parent = psutil.Process(process.pid)
                rss = 0
                for child in [parent, *parent.children(recursive=True)]:
                    try: rss += child.memory_info().rss
                    except (psutil.NoSuchProcess, psutil.AccessDenied): pass
                peak = max(peak, rss)
            except psutil.NoSuchProcess: pass
            time.sleep(.05)
        error = process.communicate()[1]
        if process.returncode: raise RuntimeError(error.decode(errors='replace')[-1800:])
        rows.append(dict(engine=engine, cold_seconds=round(time.monotonic() - began, 3), sampled_peak_tree_rss_mib=round(peak / 2**20, 2)))
        print(rows[-1], flush=True)
    (OUT / 'Denoiser-Resources.json').write_text(json.dumps(dict(
        scope='One 8.16-second Arabic noisy clip, fresh Python process per engine, one ORT thread; peak sum of tree RSS sampled every 50 ms. Includes Python/NumPy/SciPy/FFmpeg; shared pages may be counted more than once. Not an allocator peak or general benchmark.',
        results=rows), indent=2), encoding='utf-8')


if __name__ == '__main__':
    if len(sys.argv) > 1: worker(sys.argv[2])
    else: main()
