"""Encode a short Arabic title animation from bounded browser-rendered PNGs."""
import base64
import binascii
from pathlib import Path
import struct
import tempfile

from .editing_toolkit import artifact
from .neural_voice import _ffmpeg


def render_title(frames, size, output, *, card=False):
    width, height = size
    if (type(width) is not int or type(height) is not int or min(size) < 64
            or max(size) > 1920 or width * height > 1920 * 1080):
        raise ValueError("التصدير الشفاف يدعم تايملاين حتى 1080p، أفقيًا أو عموديًا.")
    if not isinstance(frames, list) or len(frames) != (1 if card else 5):
        raise ValueError("عدد إطارات القالب غير صالح.")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    target = Path(artifact(output, "montava_brand_card" if card else "montava_kashida", "mov"))
    source_frames = []
    for frame in frames:
        if not isinstance(frame, str) or not 1 <= len(frame) <= 820_000:
            raise ValueError("حجم إطار المعاينة غير مدعوم.")
        try:
            value = base64.b64decode(frame, validate=True)
        except (binascii.Error, ValueError) as error:
            raise ValueError("إطار PNG غير صالح.") from error
        if (len(value) < 33 or value[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                or struct.unpack(">II", value[16:24]) != (width, height) or value[24:26] != b"\x08\x06"):
            raise ValueError("إطارات القالب يجب أن تكون PNG شفافة بحجم التايملاين.")
        source_frames.append(value)
    with tempfile.TemporaryDirectory(prefix="title-frames-", dir=output) as directory:
        scratch = Path(directory)
        if card:
            image = scratch / "card.png"
            image.write_bytes(source_frames[0])
            input_args = ["-loop", "1", "-framerate", "24", "-i", str(image), "-frames:v", "72"]
        else:
            timeline = [0] * 2 + [1] * 3 + [2] * 3 + [3] * 3 + [4] * 4 + [3] * 3 + [2] * 3 + [1] * 2 + [0]
            for index, step in enumerate(timeline):
                (scratch / f"{index:04d}.png").write_bytes(source_frames[step])
            input_args = ["-framerate", "24", "-i", str(scratch / "%04d.png")]
        try:
            _ffmpeg(["-v", "error", *input_args, "-an",
                     "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le",
                     "-alpha_bits", "16", str(target)])
            _ffmpeg(["-v", "error", "-xerror", "-i", str(target), "-f", "null", "-"])
        except Exception:
            target.unlink(missing_ok=True)
            raise
    return target
