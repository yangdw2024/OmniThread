from __future__ import annotations
import argparse, json, platform, sqlite3, sys
from pathlib import Path
from . import __version__
from .adapters import PLATFORMS, default_agent_path, parse_text, sync_local_agent
from .analytics import generate_handoff_pack, generate_period_report
from .browser_bridge import capture_active_tab, parse_browser_capture, push_records_http
from .mcp_server import serve_stdio_mcp
from .server import create_server
from .storage import OmniStore

def default_data_dir() -> Path:
    return Path.home() / '.omnithread'

def _open_store(data_dir: str | None) -> OmniStore:
    base = Path(data_dir).resolve() if data_dir else default_data_dir()
    return OmniStore(base / 'omnithread.db')

def _read_text_auto(fp: Path) -> str:
    raw = fp.read_bytes()
    for enc in ('utf-8-sig', 'gb18030'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')

def _redact_home(p: Path) -> str:
    home = str(Path.home())
    s = str(p)
    if s.lower().startswith(home.lower()):
        return '~' + s[len(home):].replace('\\', '/')
    return s

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog='omnithread', description='OmniThread: Local-first universal conversation & AI Agent memory hub.')
    p.add_argument('-v', '--version', action='version', version=f'omnithread {__version__}')
    p.add_argument('--data-dir', default=None, help='Directory storing omnithread.db (default: ~/.omnithread)')
    sub = p.add_subparsers(dest='command')
    sp = sub.add_parser('serve', help='Start hardened local Web UI & REST API server')
    sp.add_argument('--host', default='127.0.0.1')
    sp.add_argument('--port', type=int, default=8765)
    ip = sub.add_parser('import', help='Import a chat/transcript file')
    ip.add_argument('file', help='Path to export file (JSON/CSV/TXT/MD)')
    ip.add_argument('--platform', default='auto')
    ip.add_argument('--title', default='')
    ap = sub.add_parser('sync-agent', help='Opt-in read-only sync from a local AI Agent')
    ap.add_argument('agent', choices=['antigravity', 'codex', 'claude_code', 'dsh'])
    ap.add_argument('--source-path', default=None)
    ap.add_argument('--limit', type=int, default=100)
    qp = sub.add_parser('search', help='Full-text search across all indexed threads')
    qp.add_argument('query')
    qp.add_argument('--platform', default='')
    qp.add_argument('--limit', type=int, default=20)
    rp = sub.add_parser('report', help='Generate a period briefing')
    rp.add_argument('--days', type=int, default=7)
    rp.add_argument('--platform', default='')
    rp.add_argument('--format', choices=['markdown', 'json'], default='markdown')
    hp = sub.add_parser('handoff', help='Build a cross-agent Session Handoff Pack (Markdown/JSON)')
    hp.add_argument('--topic', default='')
    hp.add_argument('--thread-id', type=int, default=None)
    hp.add_argument('--limit', type=int, default=12)
    hp.add_argument('--format', choices=['markdown', 'json'], default='markdown')
    cp = sub.add_parser('capture-web', help='Capture active AI web chat tab via local-browser-mcp (ChatGPT/Gemini/Claude/DeepSeek)')
    cp.add_argument('--url', default=None, help='Optional URL to open before capturing')
    cp.add_argument('--platform', default='auto')
    cp.add_argument('--browser-cli', default=None, help='Path to local-browser-mcp CLI or dist/cli.js')
    cp.add_argument('--server-url', default=None, help='Optional running OmniThread loopback URL to push via HTTP')
    cp.add_argument('--token', default='', help='X-OmniThread-Token when using --server-url')
    sub.add_parser('mcp', help='Start stdio JSON-RPC 2.0 MCP server')
    sub.add_parser('doctor', help='Verify environment, SQLite FTS5, and opt-in agent paths')
    sub.add_parser('diagnostics', help='Output JSON diagnostics snapshot')
    return p

def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 0
    store = _open_store(args.data_dir)
    try:
        if args.command == 'serve':
            srv = create_server(store, host=args.host, port=args.port)
            print(f'OmniThread v{__version__} listening on http://{args.host}:{srv.server_port}/ (db: {_redact_home(store.db_path)})', flush=True)
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                srv.server_close()
            return 0
        if args.command == 'import':
            fp = Path(args.file).resolve()
            if not fp.is_file():
                print(f'Error: file not found: {fp.name}', file=sys.stderr)
                return 2
            raw = _read_text_auto(fp)
            recs = parse_text(raw, platform=args.platform, title=args.title or fp.stem)
            res = store.ingest_records(recs, source_key=f'file:{fp.name}', source_path=_redact_home(fp))
            print(json.dumps({'file': _redact_home(fp), 'parsed': len(recs), **res}, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'sync-agent':
            target, recs = sync_local_agent(args.agent, source_path=args.source_path, limit_threads=args.limit)
            res = store.ingest_records(recs, source_key=f'agent:{args.agent}', source_path=_redact_home(target))
            print(json.dumps({'agent': args.agent, 'source_path': _redact_home(target), 'parsed': len(recs), **res}, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'search':
            res = store.search(args.query, platform=args.platform, limit=args.limit)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'report':
            rep = generate_period_report(store, days=args.days, platform=args.platform)
            print(rep['markdown'] if args.format == 'markdown' else json.dumps(rep, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'handoff':
            pack = generate_handoff_pack(store, topic=args.topic, thread_id=args.thread_id, limit=args.limit)
            print(pack['markdown'] if args.format == 'markdown' else json.dumps(pack, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'capture-web':
            cap = capture_active_tab(browser_cli=args.browser_cli, url=args.url)
            recs = parse_browser_capture(cap['url'], cap['title'], cap['text'], platform=args.platform)
            if args.server_url:
                res = push_records_http(args.server_url, args.token, recs)
            else:
                res = store.ingest_records(recs, source_key=f'browser:{cap["url"][:80]}', source_path=cap['url'])
            print(json.dumps({'url': cap['url'], 'title': cap['title'], 'parsed': len(recs), **res}, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'mcp':
            serve_stdio_mcp(store)
            return 0
        if args.command in ('doctor', 'diagnostics'):
            agents = {a: {'default_path': _redact_home(default_agent_path(a)), 'exists': default_agent_path(a).exists()} for a in ('antigravity', 'codex', 'claude_code', 'dsh')}
            info = {'version': __version__, 'python': sys.version.split()[0], 'platform': platform.platform(), 'sqlite': sqlite3.sqlite_version, 'db_path': _redact_home(store.db_path), 'supported_platforms': len(PLATFORMS), 'overview': store.overview(), 'opt_in_agents': agents}
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
    except (FileNotFoundError, ValueError, json.JSONDecodeError, OSError) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 2
    finally:
        store.close()
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
