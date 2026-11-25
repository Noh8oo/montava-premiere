"""Local, time-matched speech previews using optional CPU engines."""
import hashlib
import importlib.util
from pathlib import Path
import wave

from opencut.core.neural_voice import _ffmpeg, _run, binary_status

ROOT = Path(__file__).resolve().parents[2]
GTCRN_PATH = ROOT / "runtime/gtcrn/gtcrn_simple.onnx"
GTCRN_SHA256 = "b4718df6228e7bdf1a8a435cf98f838636eb2fd331acabf86ba87c5192ebcb87"
RATE = 48000


def status():
    return {
        "deepfilter": binary_status()["verified"],
        "gtcrn": GTCRN_PATH.is_file() and importlib.util.find_spec("onnxruntime") is not None
        and importlib.util.find_spec("numpy") is not None,
    }


def gtcrn(samples, model=GTCRN_PATH):
    import numpy as np
    import onnxruntime as ort

    if hashlib.sha256(model.read_bytes()).hexdigest() != GTCRN_SHA256:
        raise RuntimeError("GTCRN weights checksum mismatch")
    options = ort.SessionOptions()
    options.intra_op_num_threads = options.inter_op_num_threads = 1
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    count = len(samples)
    padded = np.pad(np.pad(samples, (0, (-count) % 256)), (256, 256), mode="reflect")
    output, weights = np.zeros_like(padded), np.zeros_like(padded)
    window = np.sqrt(.5 - .5 * np.cos(2 * np.pi * np.arange(512) / 512))
    conv = np.zeros((2, 1, 16, 16, 33), np.float32)
    attention = np.zeros((2, 3, 1, 1, 16), np.float32)
    recurrent = np.zeros((2, 1, 33, 16), np.float32)
    for offset in range(0, len(padded) - 511, 256):
        frame = slice(offset, offset + 512)
        spectrum = np.fft.rfft(padded[frame] * window)
        mixture = np.stack((spectrum.real, spectrum.imag), axis=-1).astype(np.float32)[None, :, None, :]
        estimated, conv, attention, recurrent = session.run(None, {
            "mix": mixture, "conv_cache": conv, "tra_cache": attention, "inter_cache": recurrent,
        })
        output[frame] += np.fft.irfft(estimated[0, :, 0, 0] + 1j * estimated[0, :, 0, 1], n=512) * window
        weights[frame] += window ** 2
    return (output / np.maximum(weights, 1e-12))[256:256 + count]


def prepare(source, target):
    _ffmpeg(["-protocol_whitelist", "file,pipe", "-i", str(source), "-vn", "-t", "30", "-ac", "1", "-ar", str(RATE),
             "-c:a", "pcm_s16le", str(target)])
    with wave.open(str(target), "rb") as stream:
        if not RATE // 10 <= stream.getnframes() <= RATE * 30:
            raise ValueError("اختر تسجيلًا صوتيًا لا يقل عن عُشر ثانية.")


def enhance(source, folder, engine, model=GTCRN_PATH):
    folder.mkdir()
    with wave.open(str(source), "rb") as stream:
        count = stream.getnframes()
        if stream.getframerate() != RATE or stream.getnchannels() != 1 or stream.getsampwidth() != 2:
            raise ValueError("Expected a 48 kHz mono PCM preview")
    if not RATE // 10 <= count <= RATE * 30:
        raise ValueError("Preview length is outside the supported range")
    output = folder / "enhanced.wav"
    if engine == "deepfilter":
        info = binary_status()
        if not info["verified"]:
            raise RuntimeError("محرك DeepFilterNet غير متوفر.")
        padded = folder / "padded.wav"
        _ffmpeg(["-i", str(source), "-af", "apad=pad_dur=0.1", str(padded)])
        native = folder / "model-output"
        native.mkdir()
        _run([info["path"], "-D", "-a", "60", "-o", str(native), str(padded)], timeout=120)
        raw = native / padded.name
        if not raw.exists():
            raise RuntimeError("DeepFilterNet did not produce a preview")
    elif engine == "gtcrn":
        import numpy as np

        down = folder / "input16.wav"
        _ffmpeg(["-i", str(source), "-ar", "16000", str(down)])
        with wave.open(str(down), "rb") as stream:
            samples = np.frombuffer(stream.readframes(stream.getnframes()), "<i2").astype(np.float64) / 32768
        cleaned = gtcrn(samples, model)
        if not np.isfinite(cleaned).all():
            raise RuntimeError("GTCRN returned invalid audio")
        raw = folder / "native.wav"
        with wave.open(str(raw), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(np.clip(cleaned * 32768, -32768, 32767).astype("<i2").tobytes())
    else:
        raise ValueError("اختر محرك تنظيف مدعومًا.")
    _ffmpeg(["-i", str(raw), "-af", f"aresample={RATE},apad=pad_len=16,atrim=end_sample={count}",
             "-ar", str(RATE), "-c:a", "pcm_s16le", str(output)])
    with wave.open(str(output), "rb") as stream:
        if stream.getnframes() != count:
            raise RuntimeError("Audio length changed during preview")
    return output
