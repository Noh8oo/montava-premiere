"""Apply full-length speech cleanup to matching audio clips in a project copy."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess

from opencut.core.filmcraft_graphics import TPS, _edit_copy, active_sequence
from opencut.core.filmcraft_project_tools import _cli, _load, _run
from opencut.core.neural_voice import enhance_voice


def media_path(item):
    value = item.get("kind", {}).get("Media", {}).get("media", {}).get("File", {}).get("path")
    return Path(value).resolve() if value else None


def audio_clips(sequence):
    return (clip for track in sequence["audio_tracks"] for clip in track["items"] if "id" in clip)


def apply_voice(project, source, output):
    source = Path(source).resolve(strict=True)

    def mutate(staging, folder, before):
        sequence = active_sequence(before)
        items = before["project"]["items"]
        matching = [clip for clip in audio_clips(sequence)
                    if media_path(items.get(str(clip["item"]), {})) == source]
        if not matching:
            raise ValueError("التسجيل المختار غير مستخدم على مسارات الصوت في التايملاين النشط.")
        if any(clip.get("speed", 1) != 1 or clip.get("reverse") for clip in matching):
            raise ValueError("التطبيق يدعم مقاطع الصوت بالسرعة الأصلية حاليًا.")
        result = enhance_voice(str(source), str(folder))
        wav = Path(result["output_path"]).with_name("normalized.wav")
        if any(clip["source_in"] + clip["duration"] > result["audio_duration"] * TPS + 1
               for clip in matching):
            raise ValueError("الصوت المنظّف أقصر من نطاق أحد المقاطع؛ لم يُعدّل المشروع.")
        _run(staging, folder / "host-data", "file.import", {"paths": [str(wav)]})
        data = _load(staging)[1]
        imported = [int(key) for key, item in data["project"]["items"].items() if media_path(item) == wav]
        if len(imported) != 1 or imported[0] in {int(key) for key in items}:
            raise RuntimeError("FilmCraft did not import a new cleaned audio item.")
        swaps = {clip["id"]: imported[0] for clip in matching}
        expected = deepcopy(sequence)
        for clip in audio_clips(expected):
            if clip["id"] in swaps:
                clip["item"] = swaps[clip["id"]]
        updated = active_sequence(data)
        for clip in audio_clips(updated):
            if clip["id"] in swaps:
                clip["item"] = swaps[clip["id"]]
        if updated != expected:
            raise RuntimeError("FilmCraft changed unrelated sequence data.")
        staging.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        inspected = subprocess.run([_cli(), "--data-dir", str(folder / "host-data"), "--project",
                                    str(staging), "inspect", "sequence"],
                                   capture_output=True, check=True, timeout=60)
        native = json.loads(inspected.stdout)
        audio = {clip["clip"]: clip for track in native["audio"] for clip in track["items"] if "clip" in clip}
        if (active_sequence(_load(staging)[1]) != expected
                or any(audio.get(ident, {}).get("item") != item for ident, item in swaps.items())):
            raise RuntimeError("FilmCraft read-back changed the sequence.")
        return {"audio_item_swaps": swaps, "clip_count": len(swaps), "cleaned_audio": str(wav)}

    Path(output).mkdir(parents=True, exist_ok=True)
    return _edit_copy(str(project), str(output), "montava_clean_voice", mutate, audio_replacements=True)
