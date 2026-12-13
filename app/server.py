"""爆款选题工作台 · 本地服务（不想部署到 Cloudflare 时用）

Monid 的接口不允许网页直接跨域调用，这个小服务在你自己电脑上帮网页转发请求，
接口和 worker.js 完全一样。不需要安装任何依赖：

    python3 server.py

然后浏览器打开 http://127.0.0.1:8765

Key 只在你的浏览器和这台电脑之间传递，再由这里转发给 api.monid.ai，不会写进日志或文件。
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

API = 'https://api.monid.ai'
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('PORT', '8765'))


def forward(method, path, key, body=None, timeout=150):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method=method, headers={
        'Authorization': f'Bearer {key}', 'Content-Type': 'application/json',
        'User-Agent': 'viral-topic-workbench/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def _is_private_host(host):
    h = (host or '').strip().lower().strip('[]')
    if h in ('localhost', '::1', '::') or h.endswith('.local'):
        return True
    parts = h.split('.')
    if len(parts) == 4 and all(p.isdigit() for p in parts):
        a, b = int(parts[0]), int(parts[1])
        return a in (0, 10, 127) or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31) \
            or (a == 169 and b == 254) or (a == 100 and 64 <= b <= 127)
    if ':' in h:  # IPv6：回环 / ULA(fc00::/7) / 链路本地(fe80::/10)
        first = h.split(':')[0]
        return h in ('::1', '::') or first[:1] in ('f', 'F') and (first.lower().startswith(('fc', 'fd', 'fe8', 'fe9', 'fea', 'feb')))
    return False


def _oc_session(raw):
    # OpenCode Go 要求 x-opencode-session（每对话稳定 ID，用于路由/缓存）；未带时兜底生成
    s = ''.join(c for c in (raw or '') if c.isalnum() or c in '-._')[:128]
    return s or str(uuid.uuid4())


def _llm_url_ok(pu):
    # 自定义接口 SSRF：https 拦截内网/私网/回环；http 仅放行本机回环（接本地 Ollama）
    host = pu.hostname or ''
    if pu.scheme == 'https':
        return not _is_private_host(host)
    return pu.scheme == 'http' and host in ('127.0.0.1', 'localhost', '::1')


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=os.path.join(HERE, 'public'), **kw)

    def log_message(self, fmt, *args):  # 不打印请求，避免把参数写进终端
        pass

    def reply(self, code, raw):
        if not isinstance(raw, (bytes, bytearray)):
            raw = json.dumps(raw, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def guard(self, header='X-Monid-Key', maxlen=400, required=True):
        origin = self.headers.get('Origin') or ''
        if origin and urllib.parse.urlparse(origin).hostname not in ('127.0.0.1', 'localhost'):
            self.reply(403, {'error': 'forbidden'})
            return None
        k = (self.headers.get(header) or '').strip()
        if len(k) > maxlen or (required and not k):
            self.reply(400, {'error': '缺少 Key'})
            return None
        return k

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if not p.path.startswith('/api/'):
            return super().do_GET()
        if p.path == '/api/llm-models':
            return self._llm_models(p)
        k = self.guard()
        if not k:
            return
        m = re.fullmatch(r'/api/runs/([A-Za-z0-9_-]{6,64})', p.path)
        if m:
            return self.reply(*forward('GET', f'/v1/runs/{m.group(1)}', k))
        if p.path == '/api/balance':
            return self.reply(*forward('GET', '/v1/wallet/balance', k))
        if p.path == '/api/file':
            u = urllib.parse.parse_qs(p.query).get('u', [''])[0]
            pu = urllib.parse.urlparse(u)
            h = pu.hostname or ''
            if pu.scheme != 'https' or not (h == 'sfs.monid.ai' or (h.startswith('sfs.') and h.endswith('.monid.ai'))):
                return self.reply(403, {'error': 'forbidden'})
            with urllib.request.urlopen(u, timeout=120) as r:
                return self.reply(r.status, r.read())
        return self.reply(404, {'error': 'not found'})

    def do_POST(self):
        if self.path == '/api/llm':
            return self._llm()
        if self.path != '/api/start':
            return self.reply(404, {'error': 'not found'})
        k = self.guard()
        if not k:
            return
        try:
            n = int(self.headers.get('Content-Length') or 0)
            b = json.loads(self.rfile.read(min(n, 500_000)) or b'{}')
            body = {'provider': str(b['provider']), 'endpoint': str(b['endpoint'])}
            if b.get('input'):
                body['input'] = b['input']
        except Exception:
            return self.reply(400, {'error': 'bad request'})
        return self.reply(*forward('POST', '/v1/run', k, body))

    def _llm_models(self, p):
        # 拉取自定义接口的模型列表（GET {baseUrl}/models）；Key 可选（公开列表接口），绝不打印
        k = self.guard('X-LLM-Key', 4000, required=False)
        if k is None:
            return
        base = (urllib.parse.parse_qs(p.query).get('baseUrl', [''])[0] or '').strip()
        if not base:
            return self.reply(400, {'error': 'bad request'})
        target = base.rstrip('/') + '/models'
        if not _llm_url_ok(urllib.parse.urlparse(target)):
            return self.reply(403, {'error': 'forbidden'})
        headers = {'User-Agent': 'viral-topic-workbench/1.0',
                   'x-opencode-session': _oc_session(self.headers.get('X-Opencode-Session'))}
        if k:
            headers['Authorization'] = f'Bearer {k}'
        req = urllib.request.Request(target, method='GET', headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return self.reply(r.status, r.read())
        except urllib.error.HTTPError as e:
            return self.reply(e.code, e.read())
        except Exception:
            return self.reply(502, {'error': 'upstream unreachable'})

    def _llm(self):
        # 自定义 OpenAI 兼容接口：Key 只从请求头读、转发给用户填的 Base URL，绝不打印/落盘
        k = self.guard('X-LLM-Key', 4000)
        if not k:
            return
        try:
            n = int(self.headers.get('Content-Length') or 0)
            b = json.loads(self.rfile.read(min(n, 500_000)) or b'{}')
            base = str(b.get('baseUrl') or '')
            model = str(b.get('model') or '')
            messages = b.get('messages')
            stream = bool(b.get('stream'))
            if not base or not model or not isinstance(messages, list):
                return self.reply(400, {'error': 'bad request'})
        except Exception:
            return self.reply(400, {'error': 'bad request'})
        target = base.rstrip('/') + '/chat/completions'
        if not _llm_url_ok(urllib.parse.urlparse(target)):
            return self.reply(403, {'error': 'forbidden'})
        payload = json.dumps({'model': model, 'messages': messages, 'stream': stream}).encode()
        req = urllib.request.Request(target, data=payload, method='POST', headers={
            'Authorization': f'Bearer {k}', 'Content-Type': 'application/json',
            'x-opencode-session': _oc_session(self.headers.get('X-Opencode-Session')),
            'User-Agent': 'viral-topic-workbench/1.0'})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                status, ctype, src = r.status, r.headers.get('Content-Type') or 'text/event-stream', r
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                try:
                    while True:
                        chunk = src.read(1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
        except urllib.error.HTTPError as e:
            self.send_response(e.code)
            self.send_header('Content-Type', e.headers.get('Content-Type') or 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            try:
                while True:
                    chunk = e.read(1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        except Exception:
            try:
                return self.reply(502, {'error': 'upstream unreachable'})
            except Exception:
                pass


if __name__ == '__main__':
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), Handler)
    print(f'爆款选题工作台已启动：http://127.0.0.1:{PORT}  （Ctrl+C 退出）')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)
