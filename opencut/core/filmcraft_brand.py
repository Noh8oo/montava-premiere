"""Insert editable Arabic brand graphics on a verified FilmCraft project copy."""
import re

from .filmcraft_graphics import TPS, _clips, _edit_copy, active_sequence
from .filmcraft_project_tools import _load, _run

FONTS = {"segoe": "Segoe UI", "tahoma": "Tahoma", "arial": "Arial"}
TEMPLATES = {"episode-title", "guest-card", "quote-card"}


def _text(value, limit, required=False):
    if (not isinstance(value, str) or len(value) > limit or (required and not value.strip())
            or re.search(r"[\x00-\x1f\x7f\u2028-\u202e]", value)):
        raise ValueError("راجع طول النص أو الأحرف غير الصالحة في القالب.")
    return value


def _color(value):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("ألوان الهوية غير صالحة.")
    return value + "ff"


def contrast_text(background):
    channels = [int(background[index:index+2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= .04045 else ((value + .055) / 1.055) ** 2.4
              for value in channels]
    luminance = sum(component * weight for component, weight in zip(linear, (.2126, .7152, .0722)))
    return "#000000ff" if luminance >= .179 else "#ffffffff"


def caption_brand_style(brand):
    if not isinstance(brand, dict) or type(brand.get("schemaVersion")) is not int or brand["schemaVersion"] != 1:
        raise ValueError("هوية الكابشن غير صالحة.")
    typography, colors = brand.get("typography"), brand.get("colors")
    font_id = typography.get("fontId") if isinstance(typography, dict) else None
    if not isinstance(font_id, str) or font_id not in FONTS or not isinstance(colors, dict):
        raise ValueError("خط أو لون هوية الكابشن غير صالح.")
    background = _color(colors.get("primary"))
    return {"font": FONTS[font_id], "color": contrast_text(background), "backgroundColor": background}


def insert_brand_graphic(source, output, request):
    if type(request.get("schemaVersion")) is not int or request["schemaVersion"] != 1:
        raise ValueError("إصدار قالب غير مدعوم.")
    template = request.get("templateId")
    aspect = request.get("aspectRatio")
    if not isinstance(template, str) or template not in TEMPLATES or aspect not in ("16:9", "9:16"):
        raise ValueError("القالب أو المقاس غير مدعوم.")
    brand = request.get("brandKit")
    if not isinstance(brand, dict) or type(brand.get("schemaVersion")) is not int or brand["schemaVersion"] != 1:
        raise ValueError("ملف الهوية غير صالح.")
    typography, colors = brand.get("typography"), brand.get("colors")
    if not isinstance(typography, dict) or not isinstance(colors, dict):
        raise ValueError("الخط أو ألوان الهوية غير صالحة.")
    font_id = typography.get("fontId")
    if not isinstance(font_id, str) or font_id not in FONTS:
        raise ValueError("الخط غير مدعوم.")
    font = FONTS[font_id]
    primary, accent = _color(colors.get("primary")), _color(colors.get("accent"))
    channel = _text(brand.get("channelName"), 80, True)
    headline = _text(request.get("primaryText"), 134, True)
    original_headline = _text(request.get("sourcePrimaryText", headline), 134, True)
    if headline.replace("ـ", "") != original_headline.replace("ـ", ""):
        raise ValueError("لا يمكن تغيير الحروف الأصلية عند تطبيق الكشيدة.")
    subline = _text(request.get("secondaryText", ""), 100)
    number = _text(request.get("episodeLabel", ""), 6) if template == "episode-title" else ""
    if number and not re.fullmatch(r"[0-9٠-٩]{1,6}", number):
        raise ValueError("رقم الحلقة غير صالح.")
    if number:
        channel += " · " + number

    def mutate(project, folder, before):
        sequence = active_sequence(before)
        size = sequence["settings"]
        width, height = size["width"], size["height"]
        vertical = aspect == "9:16"
        ratio = 9 / 16 if vertical else 16 / 9
        if abs(width / height - ratio) > .015:
            raise ValueError("اختر المقاس المطابق لتايملاين FilmCraft قبل الإدراج.")
        tracks = sequence["video_tracks"] + sequence["audio_tracks"]
        end = max((item["start"] + item["duration"] for track in tracks for item in track["items"]
                   if "id" in item), default=0)
        duration = min(3, end / TPS)
        if duration < .5:
            raise ValueError("التايملاين يحتاج نصف ثانية على الأقل.")
        host = folder / "host-data"
        track = len(sequence["video_tracks"])
        parts = []
        for text, y, box_height, scale, fill, background_color in (
            (channel, .59 if template == "guest-card" else .22, .11, .041, contrast_text(accent), accent),
            (headline, .71 if template == "guest-card" else .35, .14, .064, contrast_text(primary), primary),
            (subline, .86 if template == "guest-card" else .50, .10, .039, contrast_text(primary), primary),
        ):
            if not text:
                continue
            _run(project, host, "sequence.addTracks", {"video": 1, "audio": 0})
            created = _run(project, host, "graphics.newText", {
                "text": text, "font": font, "fontStyle": "Regular", "size": max(13, round(min(width, height)*scale)),
                "position": [round(width*.09), round(height*y)], "box": [round(width*.82), round(height*box_height)],
                "newClip": True, "track": track, "time": 0, "seconds": duration,
            })
            ident = created["clip"]
            _run(project, host, "graphics.set", {"clip": ident, "props": {
                "align": "right", "font": font, "fill_color": fill, "background": True,
                "background_color": background_color, "background_opacity": 88,
            }})
            parts.append((ident, text))
            track += 1
        after = _load(project)[1]
        clips = {clip["id"]: clip for clip in _clips(active_sequence(after))}
        for ident, text in parts:
            actual = next(effect for effect in clips[ident]["effects"] if effect["effect"] == "graphic_text")
            if actual["params"]["text"]["value"].get("Text") != text:
                raise RuntimeError("FilmCraft لم يحفظ النص العربي كما أُدخل.")
        return {"native_editable_text": True, "title_clips": [ident for ident, _ in parts],
                "aspect_ratio": aspect, "template": template, "logo_placed": False,
                "original_headline": original_headline}

    return _edit_copy(source, output, "montava_brand_graphic", mutate)
