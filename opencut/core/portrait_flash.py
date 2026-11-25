"""Build a short transparent flash from a portrait matte."""
from pathlib import Path

from .editing_toolkit import artifact
from .neural_voice import _ffmpeg
from opencut.utils.media import probe


def render_flash(matte_path, output):
    matte = Path(matte_path).resolve(strict=True)
    info = probe(str(matte))
    if not info.has_real_video or matte.suffix.lower() != ".mov" or info.duration < .5:
        raise ValueError("Use a transparent portrait matte MOV with at least 12 frames.")
    Path(output).mkdir(parents=True, exist_ok=True)
    target = Path(artifact(output, "montava_portrait_flash", "mov"))
    _ffmpeg(["-protocol_whitelist", "file,pipe", "-i", str(matte), "-filter_threads", "1", "-an",
             "-vf", "fps=24,format=gbrap,geq=r=255:g=255:b=255:a='if(lt(mod(N,4),2),alpha(X,Y),0)'",
             "-frames:v", "12", "-c:v", "prores_ks", "-profile:v", "4", "-pix_fmt", "yuva444p10le",
             "-alpha_bits", "16", str(target)])
    return target


def attach_flash_sound(flash, hit, output, size):
    width, height = size
    target = Path(artifact(output, "montava_flash_with_sound", "mov"))
    try:
        _ffmpeg(["-v", "error", "-i", str(flash), "-i", str(hit), "-map", "0:v:0", "-map", "1:a:0",
                 "-vf", f"scale={width}:{height},setsar=1", "-c:v", "prores_ks", "-profile:v", "4",
                 "-pix_fmt", "yuva444p10le", "-alpha_bits", "16",
                 "-c:a", "pcm_s16le", "-af", "apad", "-ar", "48000", "-ac", "2",
                 "-t", "0.5", str(target)])
        _ffmpeg(["-v", "error", "-xerror", "-i", str(target), "-f", "null", "-"])
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target
