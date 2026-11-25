"""Launch the local Montava caption editor for FilmCraft."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time
import webbrowser

PAGE = Path(__file__).with_suffix(".html")
BRAND_SCRIPT = PAGE.parent / "extension/com.opencut.panel/client/montava-brand-kit.js"
KASHIDA_SCRIPT = BRAND_SCRIPT.with_name("montava-kashida-vendor.js")
SFX_ROOT = PAGE.parent / "assets/montava-sfx"
MAX_BODY = 5_000_000
INVALID_TEXT = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]")
MEDIA_TYPES = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
               ".mp4": "video/mp4", ".mov": "video/quicktime", ".flac": "audio/flac",
               ".webm": "video/webm", ".ogg": "audio/ogg"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
VISUAL_TYPES = {*IMAGE_TYPES, ".mp4", ".mov", ".webm"}

def library_audio(identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r"[a-zA-Z0-9_]{1,50}", identifier):
        raise ValueError("المؤثر غير موجود.")
    sound = SFX_ROOT / (identifier + ".wav")
    if not sound.is_file():
        raise ValueError("المؤثر غير موجود.")
    return sound


def project_output(project):
    parent = project.parent
    while parent.name.endswith(".work"):
        parent = parent.parent
    return parent if parent.name == "Montava" else parent / "Montava"


def save_project(project, payload, output):
    from opencut.core.editing_toolkit import validate_words, write_word_captions
    from opencut.core.open_editing_tools import import_subtitles

    if not project:
        raise ValueError("اختر مشروع FilmCraft أولًا.")
    words = payload.get("words")
    if not isinstance(words, list) or not 1 <= len(words) <= 20_000:
        raise ValueError("اختر ملف كلمات بتوقيت، حتى 20 ألف كلمة.")
    for word in words:
        if not isinstance(word, dict):
            raise ValueError("صف غير صالح في ملف الكلمات.")
        value = word.get("text")
        if (not isinstance(value, str) or len(value) > 300 or INVALID_TEXT.search(value)
                or "-->" in value or any(type(word.get(field)) not in (int, float) for field in ("start", "end"))):
            raise ValueError("راجع النص وأوقات الكلمات؛ في صف غير صالح.")
    words = validate_words(words)
    group_size = payload.get("wordsPerCue", 1)
    if type(group_size) is not int or group_size not in (1, 3, 6):
        raise ValueError("اختر كلمة، ثلاث كلمات أو ست كلمات لكل كابشن.")
    brand_style = None
    if payload.get("captionBrand") is not None:
        from opencut.core.filmcraft_brand import caption_brand_style

        brand_style = caption_brand_style(payload["captionBrand"])
    output.mkdir(exist_ok=True)
    subtitles = write_word_captions(words, str(output), max_words=group_size)
    saved = import_subtitles(str(project), str(output), subtitles["output_path"], language="ar", brand_style=brand_style)
    if saved["verification_status"] != "verified":
        raise RuntimeError("FilmCraft did not verify the imported captions.")
    return saved


def pick_file(media=False, visual=False, template=False):
    if template:
        types, label = {".zip", ".mogrt"}, "Mixkit templates"
    else:
        types = VISUAL_TYPES if visual else MEDIA_TYPES if media else {".fcproj"}
        label = "Images and video" if visual else "Audio and video" if media else "FilmCraft projects"
    script = """
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object Windows.Forms.OpenFileDialog
$dialog.Filter = 'FILTER'
$dialog.CheckFileExists = $true
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
try {
    if ($dialog.ShowDialog() -eq [Windows.Forms.DialogResult]::OK) {
        [Console]::Write($dialog.FileName)
    }
} finally { $dialog.Dispose() }
""".replace("FILTER", label + "|" + ";".join("*" + ext for ext in sorted(types)))
    result = subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-Command", script],
                            capture_output=True, encoding="utf-8", timeout=300,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        raise RuntimeError("تعذّر فتح نافذة اختيار الملف.")
    if not result.stdout:
        return None
    chosen = Path(result.stdout).resolve(strict=True)
    if not chosen.is_file() or chosen.suffix.lower() not in types:
        raise ValueError("نوع الملف غير مدعوم.")
    return chosen


def tool_state(server):
    from opencut.core import person_matte, voice_preview, whisper_cpp_light
    from opencut.core.filmcraft_mogrt import converter_path

    return {"project": server.project.name if server.project else None,
            "audio": server.audio.name if server.audio else None,
            "audio_id": server.audio_id,
            "visual": server.visual.name if server.visual else None,
            "mogrt_ready": converter_path(PAGE.parent) is not None,
            "visual_video": bool(server.visual and server.visual.suffix.lower() not in IMAGE_TYPES),
            "matte_ready": person_matte.status()["available"]
            and all(find_spec(module) is not None for module in ("numpy", "cv2", "onnxruntime")),
            "voice": voice_preview.status(), "transcription": whisper_cpp_light.status()["available"]}


def project_size(project):
    from opencut.core.filmcraft_graphics import active_sequence
    from opencut.core.filmcraft_project_tools import _load

    settings = active_sequence(_load(str(project))[1])["settings"]
    return {"width": settings["width"], "height": settings["height"]}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, data, mime="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
                         "connect-src 'self'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        return self.headers.get("Host") == self.server.address

    def do_GET(self):
        if not self.local() or not self.path.startswith(self.server.prefix + "/"):
            return self.reply(404, {"error": "Not found"})
        route = self.path.removeprefix(self.server.prefix + "/")
        if not route:
            return self.reply(200, PAGE.read_bytes(), "text/html; charset=utf-8")
        if route == "montava-brand-kit.js":
            return self.reply(200, BRAND_SCRIPT.read_bytes(), "application/javascript; charset=utf-8")
        if route == "montava-kashida-vendor.js":
            return self.reply(200, KASHIDA_SCRIPT.read_bytes(), "application/javascript; charset=utf-8")
        if route == "sfx-catalog":
            return self.reply(200, (SFX_ROOT / "catalog.json").read_bytes())
        if route == ("source-" + self.server.audio_id) and self.server.audio:
            source = self.server.audio
        elif route.startswith("sfx-"):
            try:
                source = library_audio(route.removeprefix("sfx-"))
            except ValueError:
                return self.reply(404, {"error": "Not found"})
        else:
            source = self.server.previews.get(route) or self.server.visual_preview.get(route)
        if not source or not source.is_file():
            return self.reply(404, {"error": "Not found"})
        with source.open("rb") as stream:
            length = os.fstat(stream.fileno()).st_size
            partial = self.headers.get("Range")
            offset, end = 0, length - 1
            if partial:
                requested = re.fullmatch(r"bytes=(\d{1,16})-(\d{0,16})", partial)
                if not requested:
                    return self.reply(416, {"error": "Unsupported byte range"})
                offset = int(requested[1])
                end = min(end, int(requested[2])) if requested[2] else end
                if offset > end:
                    return self.reply(416, {"error": "Invalid byte range"})
            remaining = end - offset + 1
            self.send_response(206 if partial else 200)
            mime_types = MEDIA_TYPES | IMAGE_TYPES
            self.send_header("Content-Type", mime_types[source.suffix.lower()])
            self.send_header("Content-Length", str(remaining))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            if partial:
                self.send_header("Content-Range", f"bytes {offset}-{end}/{length}")
            self.end_headers()
            stream.seek(offset)
            try:
                while remaining and (chunk := stream.read(min(remaining, 65536))):
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
                pass

    def do_POST(self):
        if (not self.local() or not self.path.startswith(self.server.prefix + "/")
                or self.headers.get("Origin") != "http://" + self.server.address
                or self.headers.get("Content-Type") != "application/json"):
            return self.reply(403, {"error": "Local editor requests only"})
        if not self.server.action.acquire(blocking=False):
            return self.reply(409, {"error": "في عملية شغّالة؛ جرّب بعد ما تخلص."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= MAX_BODY:
                return self.reply(413, {"error": "الملف كبير أو الطلب فارغ."})
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("الطلب غير صالح.")
            action = self.path.removeprefix(self.server.prefix + "/")
            if action == "state":
                return self.reply(200, tool_state(self.server))
            if action == "project":
                selected = pick_file()
                if selected:
                    self.server.project = selected
                    self.server.output = project_output(selected)
                    self.server.saved = None
                return self.reply(200, {"project": self.server.project.name if self.server.project else None})
            if action == "audio":
                selected = pick_file(media=True)
                if selected:
                    self.server.audio, self.server.audio_id = selected, secrets.token_hex(8)
                    self.server.previews = {}
                return self.reply(200, tool_state(self.server))
            if action == "visual":
                selected = pick_file(visual=True)
                if selected:
                    self.server.visual = selected
                    self.server.cutout = None
                    self.server.visual_preview = {}
                return self.reply(200, {**tool_state(self.server), "visual_changed": bool(selected)})
            if action in {"project-size", "render-kashida", "place-cutout", "person-flash"}:
                if not self.server.project:
                    raise ValueError("اختر مشروع FilmCraft أولًا.")
            if action == "project-size":
                return self.reply(200, project_size(self.server.project))
            if action in {"isolate-person", "person-flash", "place-cutout", "render-kashida"}:
                from opencut.core.editing_toolkit import number
                from opencut.core.filmcraft_graphics import place_asset

                project = self.server.project
                if not project and not self.server.visual:
                    raise ValueError("اختر صورة أو فيديو أولًا.")
                output = self.server.output if project else self.server.visual.parent / "Montava"
                if action in {"isolate-person", "person-flash"}:
                    from opencut.core.filmcraft_visual import isolate, place_flash

                    state = tool_state(self.server)
                    if not state["visual"] or not state["matte_ready"]:
                        raise ValueError("اختر مصدرًا وتأكد من جاهزية محرك العزل.")
                    start = number(payload.get("sourceStart"), 0, 86400, "source start") if state["visual_video"] else 0
                    if action == "isolate-person":
                        duration = number(payload.get("duration"), .1, 10, "matte duration") if state["visual_video"] else 1
                        result = isolate(self.server.visual, output, start, duration)
                        self.server.cutout = result
                        ticket = "visual-" + secrets.token_hex(12)
                        self.server.visual_preview = {ticket: Path(result["poster_path"])}
                        return self.reply(200, {"asset": result["output_path"], "poster": ticket,
                                                "video": state["visual_video"]})
                    if not state["visual_video"]:
                        raise ValueError("الفلاش المتتبّع يحتاج فيديو.")
                    timeline_start = number(payload.get("timelineStart"), 0, 86400, "timeline start")
                    result = place_flash(project, output, self.server.visual, library_audio("impactPunch_medium_001"),
                                         source_start=start, timeline_start=timeline_start)
                    self.server.saved = Path(result["output_path"])
                    return self.reply(200, {"path": str(self.server.saved), "start": result["first_frame_seconds"],
                                            "asset": result["flash_asset"]})
                timeline_start = number(payload.get("timelineStart"), 0, 86400, "timeline start")
                if action == "place-cutout":
                    cutout = self.server.cutout
                    if not cutout:
                        raise ValueError("اعزل الشخص أولًا.")
                    asset = cutout["output_path"]
                    duration = cutout["duration"] or 3
                else:
                    from opencut.core.transparent_title import render_title

                    size = project_size(project)
                    asset = str(render_title(payload.get("frames"), (size["width"], size["height"]), output))
                    duration = 1
                result = place_asset(str(project), str(output), asset, start=timeline_start, duration=duration)
                self.server.saved = Path(result["output_path"])
                return self.reply(200, {"path": str(self.server.saved), "start": result["start"], "asset": asset})
            if action == "apply-voice":
                from opencut.core.filmcraft_voice import apply_voice

                if not self.server.project or not self.server.audio:
                    raise ValueError("اختر المشروع والتسجيل الأصلي المستخدم في التايملاين.")
                result = apply_voice(self.server.project, self.server.audio, self.server.output)
                self.server.saved = Path(result["output_path"])
                return self.reply(200, {"path": str(self.server.saved), "count": result["clip_count"]})
            if action == "insert-brand":
                from opencut.core.filmcraft_brand import insert_brand_graphic

                if not self.server.project:
                    raise ValueError("اختر مشروع FilmCraft أولًا.")
                output = self.server.output
                output.mkdir(exist_ok=True)
                result = insert_brand_graphic(str(self.server.project), str(output), payload)
                self.server.saved = Path(result["output_path"])
                return self.reply(200, {"path": str(self.server.saved), "clips": result["title_clips"]})
            if action == "split-cameras":
                from opencut.core.filmcraft_split import split_cameras

                if not self.server.project:
                    raise ValueError("اختر مشروع FilmCraft أولًا.")
                output = self.server.output
                result = split_cameras(self.server.project, output, divider=payload.get("divider"))
                self.server.saved = Path(result["output_path"])
                return self.reply(200, {"path": str(self.server.saved), "divider": result["divider"]})
            if action == "use-saved" and self.server.saved:
                self.server.project, self.server.saved = self.server.saved, None
                return self.reply(200, {"project": self.server.project.name})
            if action in {"mixkit-watch", "mixkit-local"}:
                from opencut.core.editing_toolkit import number
                from opencut.core.filmcraft_mogrt import MIXKIT_CATALOG, converter_path, place_mogrt, saved_playhead
                from opencut.core.montava_templates import template_from_zip, wait_for_mixkit, windows_downloads

                if not self.server.project:
                    raise ValueError("اختر مشروع FilmCraft أولًا.")
                converter = converter_path(PAGE.parent)
                if not converter:
                    raise ValueError("جهّز محوّل MOGRT الاختياري أولًا.")
                start = payload.get("start")
                start = saved_playhead(self.server.project) if start is None else number(start, 0, 86400, "placement time")
                duration = number(payload.get("duration"), 1, 10, "template duration")
                text = [payload.get("title", ""), payload.get("subtitle", "")]
                if any(not isinstance(value, str) or len(value) > 120 or INVALID_TEXT.search(value) for value in text):
                    raise ValueError("اكتب حتى 120 حرفًا في كل سطر.")
                with tempfile.TemporaryDirectory(dir=self.server.scratch) as scratch:
                    if action == "mixkit-watch":
                        since = time.time()
                        if not webbrowser.open(MIXKIT_CATALOG):
                            raise ValueError("تعذّر فتح موقع Mixkit. افتحه من الرابط ثم استخدم استيراد ملف.")
                        source = Path(wait_for_mixkit(windows_downloads(), scratch, since)["output_path"])
                    else:
                        source = pick_file(template=True)
                        if not source:
                            return self.reply(200, {"cancelled": True})
                        if source.suffix.lower() == ".zip":
                            archive = template_from_zip(source, scratch)
                            if archive.get("choices"):
                                raise ValueError("هذه حزمة فيها أكثر من قالب. اختر ملف MOGRT المطلوب منها.")
                            source = Path(archive["output_path"])
                    result = place_mogrt(converter, source, self.server.project, self.server.output,
                                         start=start, duration=duration, text=text)
                self.server.saved = Path(result["output_path"])
                try:
                    os.startfile(self.server.saved)
                except OSError:
                    return self.reply(200, {"path": str(self.server.saved), "start": result["start"], "opened": False})
                return self.reply(200, {"path": str(self.server.saved), "start": result["start"], "opened": True})
            if action == "insert-sfx":
                from opencut.core.filmcraft_graphics import place_asset
                from opencut.utils.media import probe

                if not self.server.project:
                    raise ValueError("اختر مشروع FilmCraft أولًا.")
                sound = library_audio(payload.get("id"))
                start = payload.get("start")
                if type(start) not in (float, int) or not 0 <= start <= 86400:
                    raise ValueError("اكتب وقت الإدراج بالثواني.")
                result = place_asset(str(self.server.project), str(self.server.output),
                                     str(sound), start=start, duration=probe(str(sound)).duration)
                self.server.saved = Path(result["output_path"])
                return self.reply(200, {"path": str(self.server.saved), "start": result["start"]})
            if action in ("voice", "transcribe"):
                if not self.server.audio:
                    raise ValueError("اختر تسجيلًا للعمل عليه أولًا.")
                if action == "voice":
                    from opencut.core import voice_preview

                    available = voice_preview.status()
                    engine = payload.get("engine")
                    if engine == "auto":
                        engine = "deepfilter" if available["deepfilter"] else "gtcrn"
                    if not isinstance(engine, str) or not available.get(engine):
                        raise ValueError("محرك التنظيف المختار غير جاهز.")
                    self.server.previews = {}
                    folder = Path(tempfile.mkdtemp(dir=self.server.scratch))
                    before = folder / "original.wav"
                    voice_preview.prepare(self.server.audio, before)
                    after = voice_preview.enhance(before, folder / "filtered", engine)
                    ticket = secrets.token_hex(8)
                    self.server.previews = {ticket + "-before": before, ticket + "-after": after}
                    return self.reply(200, {"before": ticket + "-before", "after": ticket + "-after",
                                            "engine": engine})
                from opencut.core import whisper_cpp_light

                result = whisper_cpp_light.transcribe(str(self.server.audio), self.server.scratch, language="ar")
                words = result["words"]
                if not words or len(words) > 20_000:
                    raise ValueError("لم يرجع المحرك كلمات قابلة للمراجعة ضمن حد المحرر.")
                return self.reply(200, {"words": words})
            if action == "save":
                result = save_project(self.server.project, payload, self.server.output)
                self.server.saved = Path(result["output_path"])
                return self.reply(200, {"path": str(self.server.saved), "count": result["caption_count"],
                                        "timing_error": result["max_timing_error_seconds"]})
            if action == "open" and self.server.saved:
                os.startfile(self.server.saved)
                return self.reply(200, {"opened": True})
            self.reply(404, {"error": "Not found"})
        except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
            self.reply(400, {"error": str(error)})
        finally:
            self.server.action.release()


def main():
    from threading import Lock

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--audio", type=Path)
    parser.add_argument("--visual", type=Path)
    args = parser.parse_args()
    project = args.project.resolve(strict=True) if args.project else None
    if project and (not project.is_file() or project.suffix.lower() != ".fcproj"):
        parser.error("Choose a saved .fcproj file")
    audio = args.audio.resolve(strict=True) if args.audio else None
    if audio and (not audio.is_file() or audio.suffix.lower() not in MEDIA_TYPES):
        parser.error("Choose a supported recording")
    visual = args.visual.resolve(strict=True) if args.visual else None
    if visual and (not visual.is_file() or visual.suffix.lower() not in VISUAL_TYPES):
        parser.error("Choose a supported image or video")
    os.environ.setdefault("OPENCUT_WHISPER_CPP_DIR", str(PAGE.parent / "runtime/whisper-cpp-small-q5"))
    with tempfile.TemporaryDirectory(prefix="Montava-Preview-") as scratch, ThreadingHTTPServer(
        ("127.0.0.1", 0), Handler
    ) as server:
        server.address = f"127.0.0.1:{server.server_port}"
        server.prefix = "/" + secrets.token_urlsafe(24)
        server.action = Lock()
        server.project = project
        server.output = project_output(project) if project else None
        server.saved = None
        server.audio = audio
        server.audio_id = secrets.token_hex(8)
        server.previews = {}
        server.visual = visual
        server.cutout = None
        server.visual_preview = {}
        server.scratch = scratch
        url = "http://" + server.address + server.prefix + "/"
        print(url, flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
