from __future__ import annotations
import json, socket, sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from . import __version__
from .adapters import PLATFORMS, parse_text, sync_local_agent
from .analytics import generate_handoff_pack, generate_period_report
from .security import generate_token, is_valid_host, is_valid_origin, safe_int, verify_csrf_token
from .storage import OmniStore

WEB_DIR = Path(__file__).resolve().parent / 'web'
MAX_BODY_BYTES = 10 * 1024 * 1024
CSP_HEADER = 'default-src \'self\'; script-src \'self\'; style-src \'self\'; img-src \'self\' data:; connect-src \'self\'; frame-ancestors \'none\''

class LocalThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != 'win32'

    def __init__(self, server_address: tuple[str, int], store: OmniStore, *, csrf_token: str | None = None) -> None:
        self.store = store
        self.csrf_token = csrf_token or generate_token()
        super().__init__(server_address, OmniRequestHandler)

    def server_bind(self) -> None:
        if sys.platform == 'win32' and hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

class OmniRequestHandler(BaseHTTPRequestHandler):
    server: LocalThreadingHTTPServer

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send_security_headers(self) -> None:
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', CSP_HEADER)
        self.send_header('Cache-Control', 'no-store')

    def _send_json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self._send_security_headers()
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(self, status: int, data: bytes, ctype: str) -> None:
        self.send_response(status)
        self._send_security_headers()
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _check_host(self) -> bool:
        if not is_valid_host(self.headers.get('Host'), expected_port=self.server.server_port):
            self._send_json(HTTPStatus.FORBIDDEN, {'error': 'Forbidden host header'})
            return False
        return True

    def do_GET(self) -> None:
        if not self._check_host():
            return
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        q1 = lambda k, d='': (qs.get(k) or [d])[0]
        try:
            if path in ('/', '/index.html'):
                html = (WEB_DIR / 'index.html').read_text(encoding='utf-8').replace('__OMNITHREAD_TOKEN__', self.server.csrf_token)
                self._send_bytes(200, html.encode('utf-8'), 'text/html; charset=utf-8')
                return
            if path == '/style.css':
                self._send_bytes(200, (WEB_DIR / 'style.css').read_bytes(), 'text/css; charset=utf-8')
                return
            if path == '/app.js':
                self._send_bytes(200, (WEB_DIR / 'app.js').read_bytes(), 'application/javascript; charset=utf-8')
                return
            if path == '/api/health':
                self._send_json(200, {'status': 'ok', 'version': __version__})
                return
            if path == '/api/platforms':
                self._send_json(200, {'platforms': PLATFORMS})
                return
            if path == '/api/overview':
                self._send_json(200, self.server.store.overview())
                return
            if path == '/api/search':
                limit = safe_int(q1('limit'), 30, min_val=1, max_val=200)
                offset = safe_int(q1('offset'), 0, min_val=0, max_val=100000)
                res = self.server.store.search(q1('q'), platform=q1('platform'), role=q1('role'), limit=limit, offset=offset)
                self._send_json(200, res)
                return
            if path == '/api/threads':
                limit = safe_int(q1('limit'), 50, min_val=1, max_val=200)
                offset = safe_int(q1('offset'), 0, min_val=0, max_val=100000)
                self._send_json(200, {'threads': self.server.store.list_threads(platform=q1('platform'), limit=limit, offset=offset)})
                return
            if path.startswith('/api/threads/'):
                tid = safe_int(path.split('/')[-1], -1, min_val=1, max_val=10**9)
                limit = safe_int(q1('limit'), 200, min_val=1, max_val=1000)
                offset = safe_int(q1('offset'), 0, min_val=0, max_val=100000)
                data = self.server.store.get_thread(tid, limit=limit, offset=offset)
                if not data:
                    self._send_json(404, {'error': 'Thread not found'})
                    return
                self._send_json(200, data)
                return
            if path == '/api/handoff':
                tid_raw = q1('thread_id')
                tid = safe_int(tid_raw, 0, min_val=1, max_val=10**9) if tid_raw else None
                limit = safe_int(q1('limit'), 12, min_val=1, max_val=100)
                self._send_json(200, generate_handoff_pack(self.server.store, topic=q1('topic'), thread_id=tid, limit=limit))
                return
            if path == '/api/report':
                days = safe_int(q1('days'), 7, min_val=1, max_val=3650)
                self._send_json(200, generate_period_report(self.server.store, days=days, platform=q1('platform')))
                return
            if path == '/api/actions':
                limit = safe_int(q1('limit'), 100, min_val=1, max_val=500)
                self._send_json(200, {'actions': self.server.store.list_actions(status=q1('status'), kind=q1('kind'), platform=q1('platform'), limit=limit)})
                return
            self._send_json(404, {'error': 'Not found'})
        except ValueError as exc:
            self._send_json(400, {'error': str(exc)})
        except Exception as exc:
            self._send_json(500, {'error': f'Internal error: {exc}'})

    def _read_json_body(self) -> dict | None:
        if not is_valid_origin(self.headers.get('Origin'), expected_port=self.server.server_port):
            self._send_json(403, {'error': 'Forbidden origin'})
            return None
        if not verify_csrf_token(self.headers.get('X-OmniThread-Token'), self.server.csrf_token):
            self._send_json(403, {'error': 'Missing or invalid X-OmniThread-Token'})
            return None
        ctype = (self.headers.get('Content-Type') or '').split(';')[0].strip().lower()
        if ctype != 'application/json':
            self._send_json(415, {'error': 'Content-Type must be application/json'})
            return None
        try:
            clen = int(self.headers.get('Content-Length') or '0')
        except ValueError:
            self._send_json(400, {'error': 'Invalid Content-Length'})
            return None
        if clen <= 0 or clen > MAX_BODY_BYTES:
            self._send_json(413 if clen > MAX_BODY_BYTES else 400, {'error': 'Invalid payload size'})
            return None
        raw = self.rfile.read(clen)
        try:
            obj = json.loads(raw.decode('utf-8'))
        except Exception:
            self._send_json(400, {'error': 'Malformed JSON body'})
            return None
        if not isinstance(obj, dict):
            self._send_json(400, {'error': 'JSON body must be an object'})
            return None
        return obj

    def do_POST(self) -> None:
        if not self._check_host():
            return
        body = self._read_json_body()
        if body is None:
            return
        path = urlparse(self.path).path
        try:
            if path == '/api/import':
                text = str(body.get('text') or '')
                if not text.strip():
                    self._send_json(400, {'error': 'Field text is required'})
                    return
                platform = str(body.get('platform') or 'auto')
                title = str(body.get('title') or '')
                recs = parse_text(text, platform=platform, title=title)
                res = self.server.store.ingest_records(recs, source_key=f'web-import:{platform}:{title or len(text)}', source_path='web-ui')
                self._send_json(200, {'parsed': len(recs), **res})
                return
            if path == '/api/ingest/batch':
                records = body.get('records') or body.get('messages')
                if not isinstance(records, list):
                    self._send_json(400, {'error': 'Field records (list) is required'})
                    return
                src = str(body.get('source') or 'browser-push')
                res = self.server.store.ingest_records(records, source_key=f'batch:{src}', source_path=src)
                self._send_json(200, {'received': len(records), **res})
                return
            if path == '/api/sync-agent':
                agent = str(body.get('agent') or '').strip().lower()
                if not agent:
                    self._send_json(400, {'error': 'Field agent is required'})
                    return
                src_path = body.get('source_path') or None
                limit = safe_int(body.get('limit_threads'), 100, min_val=1, max_val=2000)
                target, recs = sync_local_agent(agent, source_path=src_path, limit_threads=limit)
                res = self.server.store.ingest_records(recs, source_key=f'agent:{agent}', source_path=str(target))
                self._send_json(200, {'agent': agent, 'source_path': str(target), 'parsed': len(recs), **res})
                return
            if path.startswith('/api/actions/'):
                aid = safe_int(path.split('/')[-1], -1, min_val=1, max_val=10**9)
                status = str(body.get('status') or '')
                updated = self.server.store.update_action(aid, status=status)
                if not updated:
                    self._send_json(404, {'error': 'Action item not found'})
                    return
                self._send_json(200, {'action': updated})
                return
            self._send_json(404, {'error': 'Not found'})
        except FileNotFoundError as exc:
            self._send_json(404, {'error': str(exc)})
        except ValueError as exc:
            self._send_json(400, {'error': str(exc)})
        except Exception as exc:
            self._send_json(500, {'error': f'Internal error: {exc}'})

def create_server(store: OmniStore, *, host: str = '127.0.0.1', port: int = 8765, csrf_token: str | None = None) -> LocalThreadingHTTPServer:
    if host not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError(f'Refusing to bind non-loopback host: {host}')
    return LocalThreadingHTTPServer((host, port), store, csrf_token=csrf_token)
