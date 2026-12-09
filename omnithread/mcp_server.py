from __future__ import annotations
import json, sys
from typing import Any
from . import __version__
from .adapters import PLATFORMS, parse_text, sync_local_agent
from .analytics import generate_handoff_pack, generate_period_report
from .security import safe_int
from .storage import OmniStore

MCP_TOOLS = [
    {'name': 'omnithread_overview', 'description': 'Return total threads, messages, open actions, and platform breakdown.', 'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'omnithread_search', 'description': 'Full-text CJK+ASCII search across all imported chats and AI Agent sessions.', 'inputSchema': {'type': 'object', 'properties': {'query': {'type': 'string'}, 'platform': {'type': 'string'}, 'role': {'type': 'string'}, 'limit': {'type': 'integer'}}, 'required': ['query']}},
    {'name': 'omnithread_list_threads', 'description': 'List conversation threads ordered by recent activity.', 'inputSchema': {'type': 'object', 'properties': {'platform': {'type': 'string'}, 'limit': {'type': 'integer'}, 'offset': {'type': 'integer'}}}},
    {'name': 'omnithread_get_thread', 'description': 'Get full messages and extracted action items for a specific thread_id.', 'inputSchema': {'type': 'object', 'properties': {'thread_id': {'type': 'integer'}, 'limit': {'type': 'integer'}}, 'required': ['thread_id']}},
    {'name': 'omnithread_period_report', 'description': 'Generate a cross-platform period briefing (Markdown + structured stats).', 'inputSchema': {'type': 'object', 'properties': {'days': {'type': 'integer'}, 'platform': {'type': 'string'}}}},
    {'name': 'omnithread_list_actions', 'description': 'List auto-extracted bugs, TODOs, and decisions linked to source messages.', 'inputSchema': {'type': 'object', 'properties': {'status': {'type': 'string'}, 'kind': {'type': 'string'}, 'platform': {'type': 'string'}, 'limit': {'type': 'integer'}}}},
    {'name': 'omnithread_update_action', 'description': 'Update an action item status (open, in_progress, done, dismissed).', 'inputSchema': {'type': 'object', 'properties': {'action_id': {'type': 'integer'}, 'status': {'type': 'string'}}, 'required': ['action_id', 'status']}},
    {'name': 'omnithread_import_text', 'description': 'Parse and ingest raw chat/transcript text from any supported platform.', 'inputSchema': {'type': 'object', 'properties': {'text': {'type': 'string'}, 'platform': {'type': 'string'}, 'title': {'type': 'string'}}, 'required': ['text']}},
    {'name': 'omnithread_sync_agent', 'description': 'Opt-in read-only sync from a local AI Agent (antigravity, codex, claude_code, dsh).', 'inputSchema': {'type': 'object', 'properties': {'agent': {'type': 'string'}, 'source_path': {'type': 'string'}, 'limit_threads': {'type': 'integer'}}, 'required': ['agent']}},
    {'name': 'omnithread_list_platforms', 'description': 'List all supported IM, local AI Agent, AI web, and document adapters.', 'inputSchema': {'type': 'object', 'properties': {}}},
    {'name': 'omnithread_handoff', 'description': 'Generate a cross-agent Session Handoff Pack (decisions, TODOs, bugs, artifacts, timeline) for a topic or thread.', 'inputSchema': {'type': 'object', 'properties': {'topic': {'type': 'string'}, 'thread_id': {'type': 'integer'}, 'limit': {'type': 'integer'}}}},
]

def call_mcp_tool(store: OmniStore, name: str, args: dict[str, Any]) -> dict:
    if name == 'omnithread_overview':
        return store.overview()
    if name == 'omnithread_search':
        return store.search(str(args.get('query') or ''), platform=str(args.get('platform') or ''), role=str(args.get('role') or ''), limit=safe_int(args.get('limit'), 30, min_val=1, max_val=200))
    if name == 'omnithread_list_threads':
        return {'threads': store.list_threads(platform=str(args.get('platform') or ''), limit=safe_int(args.get('limit'), 50, min_val=1, max_val=200), offset=safe_int(args.get('offset'), 0, min_val=0, max_val=100000))}
    if name == 'omnithread_get_thread':
        tid = safe_int(args.get('thread_id'), -1, min_val=1, max_val=10**9)
        res = store.get_thread(tid, limit=safe_int(args.get('limit'), 200, min_val=1, max_val=1000))
        if not res:
            raise ValueError(f'Thread not found: {tid}')
        return res
    if name == 'omnithread_period_report':
        return generate_period_report(store, days=safe_int(args.get('days'), 7, min_val=1, max_val=3650), platform=str(args.get('platform') or ''))
    if name == 'omnithread_list_actions':
        return {'actions': store.list_actions(status=str(args.get('status') or ''), kind=str(args.get('kind') or ''), platform=str(args.get('platform') or ''), limit=safe_int(args.get('limit'), 100, min_val=1, max_val=500))}
    if name == 'omnithread_update_action':
        aid = safe_int(args.get('action_id'), -1, min_val=1, max_val=10**9)
        updated = store.update_action(aid, status=str(args.get('status') or ''))
        if not updated:
            raise ValueError(f'Action not found: {aid}')
        return {'action': updated}
    if name == 'omnithread_import_text':
        plat = str(args.get('platform') or 'auto')
        title = str(args.get('title') or '')
        recs = parse_text(str(args.get('text') or ''), platform=plat, title=title)
        return {'parsed': len(recs), **store.ingest_records(recs, source_key=f'mcp-import:{plat}', source_path='mcp')}
    if name == 'omnithread_sync_agent':
        agent = str(args.get('agent') or '').strip().lower()
        target, recs = sync_local_agent(agent, source_path=args.get('source_path') or None, limit_threads=safe_int(args.get('limit_threads'), 100, min_val=1, max_val=2000))
        return {'agent': agent, 'source_path': str(target), 'parsed': len(recs), **store.ingest_records(recs, source_key=f'agent:{agent}', source_path=str(target))}
    if name == 'omnithread_handoff':
        tid = safe_int(args.get('thread_id'), 0, min_val=0, max_val=10**9) if args.get('thread_id') is not None else None
        return generate_handoff_pack(store, topic=str(args.get('topic') or ''), thread_id=(tid or None), limit=safe_int(args.get('limit'), 12, min_val=1, max_val=100))
    if name == 'omnithread_list_platforms':
        return {'platforms': PLATFORMS}
    raise ValueError(f'Unknown tool: {name}')

def handle_jsonrpc(store: OmniStore, req: dict[str, Any]) -> dict[str, Any] | None:
    method = req.get('method')
    rid = req.get('id')
    if method == 'notifications/initialized':
        return None
    if method == 'initialize':
        return {'jsonrpc': '2.0', 'id': rid, 'result': {'protocolVersion': '2024-11-05', 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'omnithread', 'version': __version__}}}
    if method == 'tools/list':
        return {'jsonrpc': '2.0', 'id': rid, 'result': {'tools': MCP_TOOLS}}
    if method == 'tools/call':
        params = req.get('params') or {}
        try:
            data = call_mcp_tool(store, str(params.get('name') or ''), params.get('arguments') or {})
            return {'jsonrpc': '2.0', 'id': rid, 'result': {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}], 'isError': False}}
        except Exception as exc:
            return {'jsonrpc': '2.0', 'id': rid, 'result': {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}}
    return {'jsonrpc': '2.0', 'id': rid, 'error': {'code': -32601, 'message': f'Method not found: {method}'}}

def serve_stdio_mcp(store: OmniStore) -> None:
    for line in sys.stdin:
        s = line.strip()
        if not s:
            continue
        try:
            req = json.loads(s)
        except json.JSONDecodeError:
            resp = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        else:
            resp = handle_jsonrpc(store, req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + '\n')
            sys.stdout.flush()
