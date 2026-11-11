"""Loopback-only, short-clip STT trial. Keys remain in request memory only."""
import argparse
import json
from pathlib import Path
import secrets
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from opencut.core import cloud_asr


def make_handler(manifest, output, port):
    samples = {s['id']: s for s in json.loads(Path(manifest).read_text(encoding='utf-8'))['samples']}
    nonce = secrets.token_urlsafe(32)
    state = {'status': 'ready'}
    lock = threading.Lock()
    origin = f'http://127.0.0.1:{port}'
    page = '''<!doctype html><html lang="ar" dir="rtl"><meta charset="utf-8">
<title>تجربة التفريغ السحابي</title><style>body{font:18px system-ui;max-width:760px;margin:40px auto;padding:20px;background:#141821;color:#eee}input,select,button{font:inherit;padding:10px;margin:8px;max-width:95%}pre{white-space:pre-wrap;overflow-wrap:anywhere}button{cursor:pointer}</style>
<h1>تجربة التفريغ السحابي</h1><p>المفتاح يُرسل للخدمة المحلية ثم إلى OpenRouter، ولا يُحفظ على القرص. اختر عينة عامة قصيرة. عرض التقدير لا يرفع الصوت.</p>
<label>العينة <select id="sample"></select></label><label>النموذج <select id="model"><option value="turbo">Whisper Large v3 Turbo</option><option value="large">Whisper Large v3</option></select></label>
<p><label>مفتاح OpenRouter <input id="key" type="password" autocomplete="off" spellcheck="false"></label></p>
<button id="preview">عرض التكلفة</button><button id="run" disabled>موافقة ورفع هذه العينة للتجربة</button>
<pre id="result">جاهز. لا تضع المفتاح في المحادثة.</pre>
<script>
const nonce=NONCE, samples=SAMPLES;
const el=id=>document.getElementById(id);let quote=null, polling=false;
for(const s of samples){let o=document.createElement('option');o.value=s;o.textContent=s;el('sample').append(o)}el('sample').value='svq-4000';
function reset(){quote=null;polling=false;el('run').disabled=true}el('sample').onchange=reset;el('model').onchange=reset;
async function post(path,data){let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Trial-Nonce':nonce},body:JSON.stringify(data)});let d=await r.json();if(!r.ok)throw Error(d.error||'فشل الطلب');return d}
function show(d){el('result').textContent=JSON.stringify(d,null,2)}
el('preview').onclick=async()=>{reset();try{quote=await post('/quote',{sample:el('sample').value,model:el('model').value});show(quote);el('run').disabled=false}catch(e){show({error:e.message})}};
el('run').onclick=async()=>{if(!quote)return;el('run').disabled=true;try{let key=el('key').value;el('key').value='';show(await post('/run',{sample:el('sample').value,model:el('model').value,quote_id:quote.quote_id,api_key:key}));key='';quote=null;polling=true}catch(e){show({error:e.message})}};
setInterval(async()=>{if(!polling)return;try{let r=await fetch('/state');let d=await r.json();show(d);if(d.status!=='running')polling=false}catch(e){}},2000);
</script></html>'''.replace('NONCE', json.dumps(nonce)).replace('SAMPLES', json.dumps(list(samples)))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, value, html=False):
            raw = value.encode('utf-8') if html else json.dumps(value, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'text/html; charset=utf-8' if html else 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def valid_host(self):
            return self.headers.get('Host') == f'127.0.0.1:{port}'

        def do_GET(self):
            if not self.valid_host():
                return self.reply(403, {'error': 'Invalid host'})
            if self.path == '/':
                return self.reply(200, page, True)
            if self.path == '/state':
                with lock:
                    snapshot = dict(state)
                return self.reply(200, snapshot)
            self.reply(404, {'error': 'Not found'})

        def do_POST(self):
            if not self.valid_host() or self.headers.get('Origin') != origin or self.headers.get('X-Trial-Nonce') != nonce:
                return self.reply(403, {'error': 'Invalid local request'})
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 4096 or self.headers.get('Content-Type') != 'application/json':
                    raise ValueError('Invalid request body')
                data = json.loads(self.rfile.read(size))
                sample = samples[data['sample']]
                model = cloud_asr.MODELS[data['model']]
                if self.path == '/quote':
                    return self.reply(200, cloud_asr.quote(sample['path'], language='ar', model=model))
                if self.path != '/run':
                    return self.reply(404, {'error': 'Not found'})
                key = data.pop('api_key', '')
                if not isinstance(key, str) or not key or len(key) > 512:
                    raise ValueError('Enter an OpenRouter key in this page')
                quote_id = data['quote_id']
                with lock:
                    if state['status'] == 'running':
                        raise ValueError('A trial is already running')
                    state.clear()
                    state.update(status='running', sample=sample['id'], model=model)

                def work():
                    try:
                        result = cloud_asr.transcribe(sample['path'], str(output), quote_id,
                            api_key=key, model=model, language='ar', upload_confirmed=True)
                        final = dict(status='completed', sample=sample['id'], result=result)
                    except Exception:
                        # Never copy arbitrary exception text from a credential-bearing call.
                        final = dict(status='failed', sample=sample['id'], error='Cloud trial failed. No fallback transcript was substituted. Check key access and provider word-timestamp support.')
                    with lock:
                        state.clear()
                        state.update(final)
                    Path(output).mkdir(parents=True, exist_ok=True)
                    (Path(output) / 'Latest-Trial.json').write_text(json.dumps(final, ensure_ascii=False, indent=2), encoding='utf-8')

                threading.Thread(target=work, daemon=True).start()
                return self.reply(202, {'status': 'running'})
            except Exception:
                return self.reply(400, {'error': 'Cannot start this request. Check sample, model, key and fresh cost preview.'})

    return Handler


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--port', type=int, default=8793)
    args = parser.parse_args()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), make_handler(args.manifest, args.output, args.port))
    print(f'Cloud trial: http://127.0.0.1:{args.port}/', flush=True)
    server.serve_forever()
