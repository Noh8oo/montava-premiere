"""Local DeepSeek key and fixed Arabic text trial."""

import argparse
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def deepseek(key, generate):
    payload = None
    path = "/models"
    if generate:
        path = "/chat/completions"
        payload = json.dumps({
            "model": "deepseek-flash",
            "thinking": {"type": "disabled"},
            "max_tokens": 64,
            "messages": [{"role": "user", "content": "صحح الإملاء فقط وأعد الجملة وحدها: هاذا مقطع قصير لاختبار الكابشن العربي."}],
        }).encode()
    request = Request("https://api.deepseek.com" + path, data=payload, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json", "Accept": "application/json",
    })
    with build_opener(NoRedirect()).open(request, timeout=35) as response:
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError("Response too large")
    data = json.loads(raw)
    if generate:
        answer = data["choices"][0]["message"]["content"]
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Empty response")
        return {"message": "نجح اختبار النص", "text": answer.replace(key, "[محجوب]")[:600]}
    listed = {item["id"] for item in data["data"]}
    models = [name for name in ("deepseek-flash", "deepseek-v4-pro") if name in listed]
    return {"message": "نجح اتصال المفتاح بخدمة DeepSeek", "models": models}


def handler(port):
    host = f"127.0.0.1:{port}"
    origin = "http://" + host
    nonce = secrets.token_urlsafe(32)
    page = """<!doctype html>
<html lang="ar" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>اختبار مفتاح DeepSeek</title>
<style>
body{margin:0;background:#101620;color:#eef3fc;font:17px system-ui}
main{max-width:620px;margin:8vh auto;padding:24px}
section{background:#1a2433;border:1px solid #34445a;border-radius:16px;padding:24px}
h1{margin-top:0}label{display:block;margin-block:18px}
input,button{font:inherit;padding:11px;border-radius:8px} input{box-sizing:border-box;width:100%;margin-top:6px}
button{margin:3px;cursor:pointer}button:disabled{cursor:wait}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;color:#c9e3ff}
</style>
<main><section><h1>اختبار مفتاح DeepSeek</h1>
<p>ضع المفتاح الصادر من منصة DeepSeek. تستخدمه الصفحة للاتصال بخدمة DeepSeek مباشرة، وتفرّغ الخانة بعد كل طلب.</p>
<label>مفتاح DeepSeek <input id="key" type="password" dir="ltr" autocomplete="off" spellcheck="false" maxlength="512"></label>
<button type="button" data-path="/check">تحقق من المفتاح</button>
<button type="button" data-path="/sample">جرّب تصحيح عينة عربية</button>
<p>زر التحقق يعرض النماذج المتاحة. زر العينة يرسل جملة عامة قصيرة وقد يستهلك جزءًا من رصيدك.</p>
<pre id="result" role="status">جاهز لإدخال المفتاح</pre>
</section></main>
<script nonce="NONCE">
const field = document.getElementById("key");
const result = document.getElementById("result");
const buttons = [...document.querySelectorAll("button")];
for (const button of buttons) button.addEventListener("click", async () => {
  const key = field.value.trim();
  if (!key) { result.textContent = "أدخل مفتاح DeepSeek أولًا."; field.focus(); return; }
  field.value = "";
  buttons.forEach(b => b.disabled = true);
  result.textContent = "جارٍ الاتصال…";
  try {
    const response = await fetch(button.dataset.path, {method:"POST",
      headers:{"Content-Type":"application/json","X-DeepSeek-Trial":"NONCE"}, body:JSON.stringify({key})});
    const data = await response.json();
    result.textContent = [data.message, data.models?.join(" · "), data.text].filter(Boolean).join("\\n");
  } catch { result.textContent = "تعذر الاتصال بخدمة الاختبار المحلية."; }
  finally { buttons.forEach(b => b.disabled = false); }
});
</script></html>""".replace("NONCE", nonce)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, payload, html=False):
            body = (payload if html else json.dumps(payload, ensure_ascii=False)).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/" and self.headers.get("Host") == host:
                self.reply(200, page, html=True)
            else:
                self.reply(404, {"message": "الصفحة غير متاحة"})

        def do_POST(self):
            if (self.headers.get("Host") != host or self.headers.get("Origin") != origin
                    or self.headers.get("X-DeepSeek-Trial") != nonce):
                self.reply(403, {"message": "افتح صفحة الاختبار المحلية من عنوانها مباشرة"})
                return
            if self.path not in {"/check", "/sample"}:
                self.reply(404, {"message": "الطلب غير متاح"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 2048:
                    raise ValueError("Invalid length")
                data = json.loads(self.rfile.read(length))
                key = data.get("key") if isinstance(data, dict) else None
                if not isinstance(key, str) or not 1 <= len(key) <= 512 or any(not 33 <= ord(c) <= 126 for c in key):
                    raise ValueError("Invalid key")
            except (TypeError, ValueError):
                self.reply(400, {"message": "تحقق من صيغة المفتاح وأعد إدخاله"})
                return
            try:
                result = deepseek(key, self.path == "/sample")
            except HTTPError as error:
                hints = {401: "تحقق من المفتاح", 402: "تحقق من رصيد DeepSeek", 429: "أعد المحاولة بعد فترة"}
                self.reply(502, {"message": f"ردّ DeepSeek بالرمز {error.code}. {hints.get(error.code, 'تعذر إكمال الطلب')}"})
            except (URLError, OSError, ValueError, KeyError, IndexError, TypeError):
                self.reply(502, {"message": "تعذر الحصول على رد صالح من DeepSeek"})
            else:
                self.reply(200, result)

    return Handler


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8794)
    port = parser.parse_args().port
    with ThreadingHTTPServer(("127.0.0.1", port), handler(port)) as server:
        print(f"http://127.0.0.1:{port}/", flush=True)
        server.serve_forever()
