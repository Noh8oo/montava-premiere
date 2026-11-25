"""Prepare Arabic title fields for MOGRT Converter's single-direction renderer."""
import json
import os
from pathlib import Path
import unicodedata


def has_arabic(text):
    return any(char.isalpha() and unicodedata.name(char, "").startswith("ARABIC ") for char in text)


def prepare_text(text):
    if not has_arabic(text) or not any(unicodedata.bidirectional(char) in {"L", "EN", "AN"} for char in text):
        return text
    from arabic_reshaper import ArabicReshaper
    from bidi import get_display

    reshaper = ArabicReshaper(configuration={"delete_harakat": False, "shift_harakat_position": True})
    visual = get_display(reshaper.reshape(text))
    # The Arabic Letter Mark selects HarfBuzz's RTL run without printing a glyph.
    # Send the visual clusters back in reverse so the renderer's RTL pass displays them as intended.
    clusters = []
    for char in visual:
        if clusters and unicodedata.category(char).startswith("M"):
            clusters[-1] += char
        else:
            clusters.append(char)
    return "\u061c" + "".join(reversed(clusters))


def use_windows_fonts(cache, fonts):
    """Replace font lookups in this job's private v0.8 converter index."""
    if not fonts:
        return
    index = cache / "fontindex.json"
    root = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    regular, bold = root / "tahoma.ttf", root / "tahomabd.ttf"
    if not regular.is_file() or not index.is_file():
        raise ValueError("دعم العربي يحتاج خط Tahoma ومحوّل MOGRT إصدار 0.8.0.")
    data = json.loads(index.read_text(encoding="utf-8"))
    for font in fonts:
        name = font["name"]
        heavy = any(weight in name.lower() for weight in ("bold", "black", "heavy"))
        data["fonts"][name] = [str(bold if heavy and bold.is_file() else regular), 0]
    index.write_text(json.dumps(data, ensure_ascii=True), encoding="ascii")
