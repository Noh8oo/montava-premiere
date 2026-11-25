"""Fetch verified MOGRT files from Montava's curated public catalog."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import re
import stat
import tempfile
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import BadZipFile, ZipFile


CATALOG = {
    "adobe-cep-sample": {
        "url": "https://raw.githubusercontent.com/Adobe-CEP/Samples/master/PProPanel/payloads/from_ae.mogrt",
        "sha256": "5d154bbd80b2bd18d8800f314deaff7bc05a6776f46f29f2fa8a1c248672f3ad",
        "size": 8847,
    },
}

ZIP_LIMIT = 512 * 1024 * 1024
TEMPLATE_LIMIT = 64 * 1024 * 1024


def _mixkit_library():
    from opencut.helpers import OPENCUT_DIR

    return Path(OPENCUT_DIR) / "montava-mixkit-library"


def _library_template_path(identifier):
    if not isinstance(identifier, str) or not re.fullmatch(r"[0-9a-f]{64}", identifier):
        raise ValueError("معرّف قالب غير صالح.")
    return _mixkit_library() / (identifier + ".mogrt")


def remember_mixkit_template(source, title):
    with Path(source).open("rb") as stream:
        payload = stream.read(TEMPLATE_LIMIT + 1)
    if not 0 < len(payload) <= TEMPLATE_LIMIT:
        raise ValueError("حجم قالب MOGRT غير مدعوم.")
    identifier = sha256(payload).hexdigest()
    path = _library_template_path(identifier)
    label = re.sub(r"^mixkit[-_ ]+", "", title, flags=re.IGNORECASE)
    label = re.sub(r"[-_]+", " ", label)
    label = "".join(c for c in label if c.isprintable()).strip()[:100] or "قالب Mixkit"
    if label.isdecimal():
        label = "قالب Mixkit " + label
    meta = path.with_suffix(".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and meta.is_file() and path.stat().st_size == len(payload) and path.read_bytes() == payload:
        return identifier
    with tempfile.TemporaryDirectory(prefix="save-", dir=path.parent) as scratch:
        tmp = Path(scratch) / path.name
        tmp.write_bytes(payload)
        tmp.replace(path)
        tmp = Path(scratch) / meta.name
        tmp.write_text(json.dumps({"name": label}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(meta)
    return identifier


def list_mixkit_library():
    result = []
    for note in _mixkit_library().glob("*.json"):
        try:
            asset = _library_template_path(note.stem)
            if not asset.is_file() or note.stat().st_size > 2048:
                continue
            data = json.loads(note.read_text(encoding="utf-8"))
            name = data.get("name") if isinstance(data, dict) else None
        except (ValueError, OSError):
            continue
        if isinstance(name, str) and name.strip():
            result.append({"id": note.stem, "name": name})
    return sorted(result, key=lambda item: (item["name"].casefold(), item["id"]))


def place_mixkit_library_template(identifier, folder):
    template = _library_template_path(identifier)
    if not template.is_file():
        raise ValueError("القالب غير موجود في مكتبة Mixkit المحلية.")
    with template.open("rb") as stream:
        data = stream.read(TEMPLATE_LIMIT + 1)
    if sha256(data).hexdigest() != identifier:
        raise ValueError("تغيّر ملف القالب المحفوظ. أضف نسخة سليمة من التنزيلات.")
    return _publish_local_template(data, folder)


def windows_downloads():
    import os
    import winreg

    try:
        key_name = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
            path, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
        return Path(os.path.expandvars(path))
    except OSError:
        return Path.home() / "Downloads"


def _mixkit_urls(path):
    try:
        with open(str(path) + ":Zone.Identifier", "r", encoding="utf-8", errors="replace") as marker:
            lines = marker.read(8192).splitlines()
    except OSError:
        return
    for line in lines:
        key, _, address = line.partition("=")
        if key not in ("HostUrl", "ReferrerUrl"):
            continue
        try:
            url = urlsplit(address)
            host = url.hostname or ""
        except ValueError:
            continue
        if url.scheme == "https" and (host == "mixkit.co" or host.endswith(".mixkit.co")):
            yield url


def _from_mixkit(path):
    return any(_mixkit_urls(path))


def mixkit_download_title(path):
    for url in _mixkit_urls(path):
        match = re.fullmatch(r"/free-premiere-pro-templates/([a-z0-9-]+)-[0-9]+/?", url.path, re.IGNORECASE)
        if match:
            return match[1].replace("-", " ").capitalize()
    return path.stem


def _mixkit_downloads(downloads, since=0):
    if not downloads.is_dir():
        raise ValueError("تعذّر العثور على مجلد التنزيلات في ويندوز.")
    for path in downloads.iterdir():
        if path.suffix.lower() not in (".zip", ".mogrt"):
            continue
        try:
            details = path.stat(follow_symlinks=False)
        except FileNotFoundError:
            continue
        created = getattr(details, "st_birthtime", details.st_ctime)
        if stat.S_ISREG(details.st_mode) and created >= since and _from_mixkit(path):
            yield path, details


def _prepare_mixkit_download(path, folder):
    if path.suffix.lower() == ".zip":
        result = template_from_zip(path, folder)
        if result.get("choices"):
            return result
        output = Path(result["output_path"])
    else:
        with path.open("rb") as stream:
            output = _publish_local_template(stream.read(TEMPLATE_LIMIT + 1), folder)
    remember_mixkit_template(output, mixkit_download_title(path))
    return {"output_path": str(output)}


def collect_mixkit_library(downloads):
    from opencut.core.neural_voice import _check_cancelled

    library = _mixkit_library()
    library.mkdir(parents=True, exist_ok=True)
    skipped = 0
    for path, _ in _mixkit_downloads(downloads):
        _check_cancelled()
        try:
            with tempfile.TemporaryDirectory(prefix="scan-", dir=library) as scratch:
                result = _prepare_mixkit_download(path, scratch)
                skipped += bool(result.get("choices"))
        except (OSError, ValueError):
            skipped += 1
    return {"items": list_mixkit_library(), "skipped": skipped}


def wait_for_mixkit(downloads, folder, since, *, timeout=180):
    from opencut.core.neural_voice import _check_cancelled

    deadline = time.monotonic() + timeout
    observed = {}
    while time.monotonic() < deadline:
        _check_cancelled()
        eligible = {}
        for path, details in _mixkit_downloads(downloads, since):
            fingerprint = (details.st_size, details.st_mtime_ns)
            eligible[path] = fingerprint
        stable = [path for path in eligible if observed.get(path) == eligible[path]]
        if len(stable) > 1:
            raise ValueError("وصل أكثر من تنزيل من Mixkit. استخدم الاستيراد اليدوي لاختيار القالب.")
        if len(stable) == 1:
            result = _prepare_mixkit_download(stable[0], folder)
            if result.get("choices"):
                raise ValueError("حزمة Mixkit تحتوي عدة قوالب. اختر القالب من الاستيراد اليدوي.")
            return result
        observed = eligible
        time.sleep(.5)
    raise ValueError("لم يظهر تنزيل من Mixkit في مجلد تنزيلات ويندوز. استورد الملف من الزر المحلي إذا غيّر المتصفح مجلد الحفظ.")


def template_from_zip(source, folder, *, member=None, archive_sha=None):
    path = Path(source)
    if path.suffix.lower() != ".zip" or path.stat().st_size > ZIP_LIMIT:
        raise ValueError("اختر ملف ZIP بحجم لا يزيد عن 512 ميغابايت.")
    try:
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
            stream.seek(0)
            if member is not None and (type(member) is not int or archive_sha != digest):
                raise ValueError("تغيّر ملف ZIP بعد فتحه. اختر الملف من جديد.")
            with ZipFile(stream) as archive:
                entries = {}
                for index, info in enumerate(archive.infolist()):
                    name = info.filename.replace("\\", "/")
                    if (not info.is_dir() and name.lower().endswith(".mogrt")
                            and not name.startswith("__MACOSX/") and not name.rsplit("/", 1)[-1].startswith("._")):
                        entries[index] = (info, name)
                if not entries:
                    raise ValueError("ملف ZIP لا يحتوي على قالب MOGRT.")
                if len(entries) > 100:
                    raise ValueError("اختر حزمة فيها 100 قالب أو أقل.")
                if member is None and len(entries) > 1:
                    return {"archive_sha": digest,
                            "choices": [{"id": index, "name": name} for index, (_, name) in entries.items()]}
                selection = next(iter(entries)) if member is None else member
                if selection not in entries:
                    raise ValueError("القالب المحدّد غير موجود في ملف ZIP.")
                info = entries[selection][0]
                if (not 0 < info.file_size <= TEMPLATE_LIMIT or info.flag_bits & 1
                        or stat.S_ISLNK(info.external_attr >> 16)):
                    raise ValueError("القالب مشفّر أو غير مدعوم. الحد للقالب 64 ميغابايت.")
                with archive.open(info) as extracted:
                    payload = extracted.read(TEMPLATE_LIMIT + 1)
                if not payload or len(payload) > TEMPLATE_LIMIT:
                    raise ValueError("حجم القالب غير مدعوم.")
    except (BadZipFile, RuntimeError, NotImplementedError, OSError) as error:
        raise ValueError("تعذّرت قراءة ملف ZIP أو قالب MOGRT بداخله.") from error
    return {"output_path": str(_publish_local_template(payload, folder))}


def _publish_local_template(payload, folder):
    if not 0 < len(payload) <= TEMPLATE_LIMIT:
        raise ValueError("حجم قالب MOGRT غير مدعوم.")
    try:
        with ZipFile(BytesIO(payload)) as template:
            if not template.infolist():
                raise BadZipFile("empty template")
    except BadZipFile as error:
        raise ValueError("تعذّرت قراءة ملف MOGRT.") from error
    directory = Path(folder) / "Templates"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"template-{sha256(payload).hexdigest()[:24]}.mogrt"
    with tempfile.TemporaryDirectory(prefix="mogrt-", dir=directory) as scratch:
        staging = Path(scratch) / target.name
        staging.write_bytes(payload)
        staging.replace(target)
    return target


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _validate(payload, template):
    if len(payload) != template["size"] or sha256(payload).hexdigest() != template["sha256"]:
        raise ValueError("تغيّر ملف القالب في المصدر الخارجي. حدّث قائمة القوالب قبل إدراجه.")


def download_template(identifier, folder):
    if not isinstance(identifier, str) or identifier not in CATALOG:
        raise ValueError("القالب غير موجود في قائمة Montava.")
    entry = CATALOG[identifier]
    directory = Path(folder) / "Templates"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{identifier}-{entry['sha256'][:12]}.mogrt"
    if target.is_file() and target.stat().st_size == entry["size"]:
        if sha256(target.read_bytes()).hexdigest() == entry["sha256"]:
            return target
    try:
        request = Request(entry["url"], headers={"User-Agent": "Montava Template Importer"})
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            payload = response.read(entry["size"] + 1)
    except (URLError, OSError) as error:
        raise RuntimeError("تعذّر تنزيل القالب من المصدر الخارجي. جرّب مرة ثانية.") from error
    _validate(payload, entry)
    with tempfile.TemporaryDirectory(prefix="mogrt-", dir=directory) as scratch:
        staging = Path(scratch) / target.name
        staging.write_bytes(payload)
        try:
            with ZipFile(staging) as archive:
                entries = set(archive.namelist())
                if not {"definition.json", "project.aegraphic"}.issubset(entries):
                    raise ValueError("ملف القالب غير صالح.")
        except BadZipFile as error:
            raise ValueError("ملف القالب غير صالح.") from error
        staging.replace(target)
    return target
