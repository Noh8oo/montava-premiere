"""Produce local cutouts and align flash picture/sound on a FilmCraft copy."""
from pathlib import Path

from .filmcraft_graphics import _edit_copy, _place_asset
from .filmcraft_project_tools import _load
from .person_matte import matte
from .portrait_flash import render_flash
from opencut.utils.media import probe


def isolate(source, output, start, duration):
    return matte(str(source), str(output), start=start, duration=duration, cleanup="off", temporal="motion")


def place_flash(source_project, output, portrait, hit, *, source_start, timeline_start):
    info = probe(str(portrait))
    if not info.has_real_video or source_start + .5 > info.duration + .001:
        raise ValueError("اختر بداية يتبقّى بعدها نصف ثانية على الأقل في الفيديو.")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)

    def mutate(staging, folder, before):
        cutout = isolate(portrait, output, source_start, .5)
        flash = render_flash(cutout["output_path"], folder)
        video = _place_asset(staging, folder, before, str(flash), timeline_start, .5)
        audio = _place_asset(staging, folder, _load(staging)[1], str(hit), video["start"], probe(str(hit)).duration)
        if video["start"] != audio["start"]:
            raise RuntimeError("صوت الفلاش لم يبدأ مع أول فريم على التايملاين.")
        return {"first_frame_seconds": video["start"], "flash_clip": video["placed_clip"],
                "sound_clip": audio["placed_clip"], "flash_asset": str(flash)}

    return _edit_copy(str(source_project), str(output), "montava_person_flash", mutate)
