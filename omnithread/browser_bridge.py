from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, urllib.request
from pathlib import Path
from urllib.parse import urlparse
from .adapters.ai_web_adapters import parse_ai_web_markdown
from .storage import utc_now_iso

SITE_PATTERNS = [
    ('chatgpt', ('chatgpt.com', 'chat.openai.com')),
    ('gemini', ('gemini.google.com', 'aistudio.google.com')),
    ('claude_web', ('claude.ai',)),
    ('deepseek', ('chat.deepseek.com',)),
    ('github', ('github.com',)),
]

DEFAULT_BROWSER_CLIS = [
    r'E:\YDW\DSH_Project\007\dist\cli.js',
]

def detect_ai_site(url: str) -> str:
    host = (urlparse(url or '').hostname or '').lower()
    for plat, domains in SITE_PATTERNS:
        if any(host == d or host.endswith('.' + d) for d in domains):
            return plat
    return 'generic'

def canonical_thread_uid(platform: str, url: str, title: str) -> str:
    parsed = urlparse(url or '')
    clean_path = (parsed.netloc + parsed.path).strip('/')
    if clean_path:
        digest = hashlib.sha256(clean_path.encode('utf-8')).hexdigest()[:16]
        return f'{platform}:web:{digest}'
    return f'{platform}:web:{title[:60]}'

def parse_browser_capture(url: str, title: str, page_text: str, *, platform: str = 'auto') -> list[dict]:
    plat = detect_ai_site(url) if (not platform or platform == 'auto') else platform.strip().lower()
    clean_title = (title or '').strip() or f'{plat} Web Session'
    t_uid = canonical_thread_uid(plat, url, clean_title)
    ts = utc_now_iso()
    parsed = parse_ai_web_markdown(page_text or '', platform=plat, title=clean_title)
    if len(parsed) >= 2:
        for rec in parsed:
            rec['thread_uid'] = t_uid
            rec['thread_title'] = clean_title
            rec['ts'] = rec.get('ts') or ts
            rec.setdefault('meta', {})['source_url'] = url
        return parsed
    chunks = [c.strip() for c in re.split(r'\n{2,}', (page_text or '').strip()) if len(c.strip()) >= 4]
    out: list[dict] = []
    for idx, ch in enumerate(chunks[:200]):
        out.append({
            'platform': plat,
            'thread_uid': t_uid,
            'thread_title': clean_title,
            'role': 'user' if idx % 2 == 0 else 'assistant',
            'sender': f'{plat}-web',
            'ts': ts,
            'content': ch,
            'meta': {'source_url': url, 'chunk_index': idx},
        })
    return out

def resolve_browser_cmd(browser_cli: str | None = None) -> list[str]:
    if browser_cli:
        p = Path(browser_cli)
        return ['node', str(p)] if p.suffix.lower() in ('.js', '.mjs') else [str(p)]
    env_cli = os.environ.get('LOCAL_BROWSER_MCP_CLI', '').strip()
    if env_cli:
        p = Path(env_cli)
        return ['node', str(p)] if p.suffix.lower() in ('.js', '.mjs') else [str(p)]
    which = shutil.which('local-browser-mcp')
    if which:
        return [which]
    for cand in DEFAULT_BROWSER_CLIS:
        if Path(cand).is_file():
            return ['node', cand]
    raise FileNotFoundError('local-browser-mcp CLI not found; pass --browser-cli or set LOCAL_BROWSER_MCP_CLI')

def capture_active_tab(*, browser_cli: str | None = None, url: str | None = None, timeout: int = 25) -> dict:
    base = resolve_browser_cmd(browser_cli)
    if url:
        r_open = subprocess.run([*base, 'open', url, '--json'], capture_output=True, text=True, encoding='utf-8', timeout=timeout)
        if r_open.returncode != 0:
            raise RuntimeError(f'local-browser-mcp open failed: {r_open.stderr.strip() or r_open.stdout[:200]}')
    r = subprocess.run([*base, 'read', '--json'], capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f'local-browser-mcp read failed: {r.stderr.strip() or r.stdout[:200]}')
    data = json.loads(r.stdout.strip() or '{}')
    return {
        'url': str(data.get('url') or url or ''),
        'title': str(data.get('title') or ''),
        'text': str(data.get('text') or data.get('content') or data.get('markdown') or ''),
    }

def push_records_http(server_url: str, token: str, records: list[dict], *, source: str = 'local-browser-mcp') -> dict:
    parsed = urlparse(server_url.strip())
    if parsed.scheme != 'http' or (parsed.hostname or '').lower() not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError(f'Refusing to push to non-loopback server_url: {server_url}')
    endpoint = server_url.rstrip('/') + '/api/ingest/batch'
    payload = json.dumps({'source': source, 'records': records}, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(endpoint, data=payload, method='POST', headers={'Content-Type': 'application/json', 'X-OmniThread-Token': token})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode('utf-8'))
