"""Render a downloaded After Effects MOGRT as a FilmCraft overlay."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import BadZipFile, ZipFile


MIXKIT_CATALOG = "https://mixkit.co/free-premiere-pro-templates/mogrt/"


def converter_path(app_root):
    configured = os.environ.get("MONTAVA_MOGRT_CONVERTER")
    executable = Path(configured) if configured else app_root / "runtime/MOGRT Converter/mogrt.exe"
    return executable.resolve() if executable.is_file() else None


def saved_playhead(project):
    from opencut.core.filmcraft_graphics import TPS
    from opencut.core.filmcraft_project_tools import _load

    view = _load(str(project))[1]["view"]
    return view.get("playheads", {}).get(str(view.get("active_sequence")), 0) / TPS


def _run(executable, args, timeout, *, extra_env=None):
    try:
        result = subprocess.run([str(executable), *map(str, args)], cwd=executable.parent,
                                stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace",
                                env={**os.environ, "PYTHONUTF8": "1", **(extra_env or {})}, timeout=timeout,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as error:
        raise ValueError("انتهى وقت التحويل. جرّب قالبًا أخف أو مدة أقصر.") from error
    if result.returncode:
        raise ValueError("المحوّل تعذّر عليه قراءة القالب أو رسمه. جرّب قالب Mixkit آخر.")
    return result.stdout


def place_mogrt(executable, source, project, output, *, start, duration, text):
    from opencut.core.filmcraft_graphics import place_asset
    from opencut.core.mogrt_arabic import has_arabic, prepare_text, use_windows_fonts
    from opencut.utils.media import probe

    try:
        with ZipFile(source) as template:
            supported = {"definition.json", "project.aegraphic"}.issubset(template.namelist())
    except BadZipFile as error:
        raise ValueError("ملف MOGRT غير صالح.") from error
    if not supported:
        raise ValueError("FilmCraft يحتاج قالب MOGRT من نوع After Effects حتى نستطيع تحويله.")
    assets = output / "Mixkit"
    assets.mkdir(parents=True, exist_ok=True)
    # Keep the rendered media beside the project because FilmCraft links it by path.
    with tempfile.TemporaryDirectory(prefix="render-", dir=assets) as scratch:
        scratch = Path(scratch)
        cache = scratch / "converter-cache"
        arabic = any(map(has_arabic, text))
        environment = {"MOGRT_CACHE": str(cache)} if arabic else None
        meta = json.loads(_run(executable, ["info", "--json", source], 35, extra_env=environment))
        width, height = int(meta["width"]), int(meta["height"])
        if not 16 <= min(width, height) <= max(width, height) <= 8192 or not 1 <= float(meta["fps"]) <= 120:
            raise ValueError("دقة القالب أو عدد إطاراته خارج النطاق المدعوم.")
        scale = min(1, 960 / max(width, height))
        fields = [control["name"] for control in meta["controls"] if control["type"] == "text"]
        if any(text[len(fields):]):
            raise ValueError("القالب لا يوفّر حقولًا كافية للنص المكتوب. اترك الحقل الزائد فارغًا.")
        if arabic:
            use_windows_fonts(cache, meta["fonts"])
        try:
            values = {field: prepare_text(value) for field, value in zip(fields, text) if value}
        except ImportError as error:
            raise ValueError("دعم النص المختلط يحتاج حزمة Montava 0.19 الكاملة.") from error
        temporary = scratch / "Mixkit.mov"
        overrides = scratch / "text.json"
        overrides.write_text(json.dumps(values, ensure_ascii=False), encoding="utf-8")
        _run(executable, ["render", source, "--values", overrides, "--duration", duration, "--scale", scale,
                          "--no-audio", "--format", "prores4444", "--output", temporary], 600, extra_env=environment)
        if not temporary.is_file() or not probe(str(temporary)).has_real_video:
            raise ValueError("التحويل لم ينتج فيديو صالحًا لـ FilmCraft.")
        asset = assets / f"Mixkit-{scratch.name}.mov"
        temporary.replace(asset)
    try:
        return place_asset(str(project), str(output), str(asset), start=start, duration=duration, fit_video=True)
    except Exception:
        asset.unlink(missing_ok=True)
        raise
