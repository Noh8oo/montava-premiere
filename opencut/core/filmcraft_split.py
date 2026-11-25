"""Editable two-camera split for matching, aligned FilmCraft clips."""
from pathlib import Path

from .filmcraft_graphics import _batch, _clips, _edit_copy, active_sequence
from .filmcraft_project_tools import _load

MASK = "Montava Split Pane"


def split_cameras(source, output, *, divider=.5):
    if type(divider) not in (int, float) or not .3 <= divider <= .7:
        raise ValueError("الفاصل بين 30% و70%.")
    Path(output).mkdir(parents=True, exist_ok=True)

    def mutate(project, folder, before):
        from opencut.utils.media import probe

        sequence = active_sequence(before)
        clips = _clips(sequence)
        if (len(clips) != 2 or len([track for track in sequence["video_tracks"] if track["items"]]) != 2
                or clips[0]["start"] != clips[1]["start"] or clips[0]["duration"] != clips[1]["duration"]):
            raise ValueError("ضع مقطعي الكاميرتين على مسارين، بنفس بداية ومدة التايملاين، قبل التقسيم.")
        width, height = sequence["settings"]["width"], sequence["settings"]["height"]
        middle = round(width * divider)
        commands = []
        for clip, cell_left, cell_width in zip(clips, (0, middle), (middle, width-middle)):
            item = before["project"]["items"].get(str(clip["item"]), {})
            media = item.get("kind", {}).get("Media", {}).get("media", {}).get("File", {}).get("path")
            if not media or not Path(media).is_file() or not clip.get("enabled", True):
                raise ValueError("المقطعين يحتاجوا ملفات فيديو متاحة ومفعّلة.")
            media_probe = probe(media)
            if (not media_probe.has_real_video or (media_probe.video.width, media_probe.video.height) != (width, height)
                    or any(fx.get("effect") not in ("motion", "opacity", "time_remap")
                           for fx in clip["effects"])):
                raise ValueError("النموذج الحالي يحتاج كاميرتين بدقة التايملاين ومقاطع بلا تأثيرات أو أقنعة.")
            motion = next((fx for fx in clip["effects"] if fx["effect"] == "motion"), None)
            opacity = next((fx for fx in clip["effects"] if fx["effect"] == "opacity"), None)
            if not motion or not opacity or any(p.get("keyframes") for fx in (motion, opacity) for p in fx["params"].values()):
                raise ValueError("اختَر مقطعين بلا حركات مسبقة.")
            params = motion["params"]
            masks = opacity.get("masks", [])
            editable = len(masks) == 1 and masks[0].get("name") == MASK
            if (masks and not editable) or any(fx.get("masks") for fx in clip["effects"] if fx != opacity):
                raise ValueError("في أقنعة أخرى على المقطع؛ لن نستبدلها.")
            if ((not editable and params["position"]["value"].get("Vec2") != {"x": width/2, "y": height/2})
                    or params["scale"]["value"].get("Float") != 100
                    or params["rotation"]["value"].get("Float") != 0):
                raise ValueError("أعد التحويلات الأصلية للمقطعين قبل التقسيم.")
            ident = clip["id"]
            if editable:
                commands.append(("masks.remove", dict(clip=ident, effect="opacity", mask=0)))
            commands += [
                ("effects.setParam", dict(clip=ident, effect="motion", param="position",
                                          value=[cell_left+cell_width/2, height/2])),
                ("masks.add", dict(clip=ident, effect="opacity", shape="rectangle",
                                   center=[width/2, height/2], size=[cell_width, height])),
                ("masks.set", dict(clip=ident, effect="opacity", mask=0, name=MASK, feather=0)),
            ]
        _batch(project, folder, commands)
        result = active_sequence(_load(project)[1])
        if result["audio_tracks"] != sequence["audio_tracks"] or result["caption_tracks"] != sequence["caption_tracks"]:
            raise RuntimeError("تغيرت مسارات الصوت أو الكابشن أثناء التقسيم.")
        for old, new in zip(clips, _clips(result)):
            if old["id"] != new["id"] or not any(mask.get("name") == MASK
                 for fx in new["effects"] for mask in fx.get("masks", [])):
                raise RuntimeError("لم يحفظ FilmCraft القناع على المقطع الأصلي.")
        return {"camera_clips": [c["id"] for c in clips], "divider": middle, "native_masks": True}

    return _edit_copy(source, output, "montava_split_cameras", mutate)
