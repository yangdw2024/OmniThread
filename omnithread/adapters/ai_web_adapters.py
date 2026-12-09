from __future__ import annotations
import json, re
from datetime import datetime

def _epoch_ts(val) -> str:
    try:
        return datetime.fromtimestamp(float(val)).strftime('%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError, OSError):
        return ''

def parse_chatgpt(raw_text: str, *, title: str = '') -> list[dict]:
    data = json.loads(raw_text)
    convs = data if isinstance(data, list) else [data]
    out: list[dict] = []
    for idx, conv in enumerate(convs):
        if not isinstance(conv, dict):
            continue
        c_id = str(conv.get('id') or conv.get('conversation_id') or f'cgpt_{idx}')
        c_title = title or str(conv.get('title') or f'ChatGPT {c_id[:8]}')
        mapping = conv.get('mapping') or {}
        if isinstance(mapping, dict) and mapping:
            nodes: list[tuple[float, dict]] = []
            for node in mapping.values():
                if isinstance(node, dict) and isinstance(node.get('message'), dict):
                    msg = node['message']
                    try:
                        order = float(msg.get('create_time') or 0)
                    except (TypeError, ValueError):
                        order = 0.0
                    nodes.append((order, msg))
            nodes.sort(key=lambda x: x[0])
            for order, msg in nodes:
                author = msg.get('author') or {}
                r = str(author.get('role') or 'peer').lower()
                role = r if r in ('user', 'assistant', 'system', 'tool') else 'peer'
                co = msg.get('content') or {}
                parts = co.get('parts') if isinstance(co, dict) else [co]
                txt = '\n'.join(str(pt) for pt in (parts or []) if isinstance(pt, str) and pt.strip()).strip()
                if txt:
                    out.append({'platform': 'chatgpt', 'thread_uid': f'chatgpt:{c_id}', 'thread_title': c_title, 'role': role, 'sender': role, 'ts': _epoch_ts(order) if order else '', 'content': txt, 'meta': {'msg_id': msg.get('id')}})
        elif isinstance(conv.get('messages'), list):
            for m in conv['messages']:
                if isinstance(m, dict) and str(m.get('content') or '').strip():
                    role = str(m.get('role') or 'peer').lower()
                    out.append({'platform': 'chatgpt', 'thread_uid': f'chatgpt:{c_id}', 'thread_title': c_title, 'role': role, 'sender': str(m.get('sender') or role), 'ts': str(m.get('ts') or ''), 'content': str(m['content']).strip(), 'meta': {}})
    return out

def parse_claude_web(raw_text: str, *, title: str = '') -> list[dict]:
    data = json.loads(raw_text)
    convs = data if isinstance(data, list) else [data]
    out: list[dict] = []
    for idx, conv in enumerate(convs):
        if not isinstance(conv, dict):
            continue
        cid = str(conv.get('uuid') or conv.get('id') or f'claude_{idx}')
        ctitle = title or str(conv.get('name') or conv.get('title') or f'Claude {cid[:8]}')
        for m in (conv.get('chat_messages') or conv.get('messages') or []):
            if not isinstance(m, dict):
                continue
            txt = str(m.get('text') or m.get('content') or '').strip()
            if not txt and isinstance(m.get('content'), list):
                txt = '\n'.join(str(b.get('text') or '') for b in m['content'] if isinstance(b, dict) and b.get('text')).strip()
            if not txt:
                continue
            sr = str(m.get('sender') or m.get('role') or 'peer').lower()
            role = 'user' if sr in ('human', 'user') else ('assistant' if sr in ('assistant', 'claude') else 'peer')
            ts = str(m.get('created_at') or m.get('ts') or '').replace('T', ' ')[:19]
            out.append({'platform': 'claude_web', 'thread_uid': f'claude_web:{cid}', 'thread_title': ctitle, 'role': role, 'sender': role, 'ts': ts, 'content': txt, 'meta': {'uuid': m.get('uuid')}})
    return out

_MD_SPEAKER_RE = re.compile(r'^(?:#{1,4}\s*)?(?:\*\*)?(User|Assistant|Human|AI|Gemini|DeepSeek|Claude|ChatGPT|System|用户|助手)(?:\*\*)?\s*[:：]\s*(.*)$', re.IGNORECASE)

def parse_ai_web_markdown(raw_text: str, *, platform: str = 'gemini', title: str = '') -> list[dict]:
    s = raw_text.lstrip()
    if s.startswith('{') or s.startswith('['):
        return parse_generic_json(raw_text, default_platform=platform, title=title)
    t_title = title or f'{platform.title()} Transcript'
    t_uid = f'{platform}:{t_title}'
    out: list[dict] = []
    cur_role, cur_sender, buf = 'user', 'user', []
    def flush() -> None:
        txt = '\n'.join(buf).strip()
        if txt:
            out.append({'platform': platform, 'thread_uid': t_uid, 'thread_title': t_title, 'role': cur_role, 'sender': cur_sender, 'ts': '', 'content': txt, 'meta': {}})
        buf.clear()
    for line in raw_text.splitlines():
        m = _MD_SPEAKER_RE.match(line.strip())
        if m:
            flush()
            who = m.group(1).strip()
            lw = who.lower()
            cur_role = 'user' if lw in ('user', 'human', '用户') else ('system' if lw == 'system' else 'assistant')
            cur_sender = who
            if m.group(2).strip():
                buf.append(m.group(2).strip())
        else:
            buf.append(line)
    flush()
    return out

def parse_github_issue(raw_text: str, *, title: str = '') -> list[dict]:
    data = json.loads(raw_text)
    items = data if isinstance(data, list) else [data]
    out: list[dict] = []
    for idx, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        num = it.get('number') or it.get('id') or idx
        t_title = title or str(it.get('title') or f'GitHub #{num}')
        t_uid = f'github:{num}'
        body = str(it.get('body') or '').strip()
        if body:
            u = it.get('user') or {}
            sender = str(u.get('login') if isinstance(u, dict) else u or 'author')
            ts = str(it.get('created_at') or '').replace('T', ' ')[:19]
            out.append({'platform': 'github', 'thread_uid': t_uid, 'thread_title': t_title, 'role': 'peer', 'sender': sender, 'ts': ts, 'content': body, 'meta': {'url': it.get('html_url', '')}})
        for cm in it.get('comments_list') or (it.get('comments') if isinstance(it.get('comments'), list) else []):
            if isinstance(cm, dict) and str(cm.get('body') or '').strip():
                cu = cm.get('user') or {}
                csender = str(cu.get('login') if isinstance(cu, dict) else cu or 'commenter')
                cts = str(cm.get('created_at') or '').replace('T', ' ')[:19]
                out.append({'platform': 'github', 'thread_uid': t_uid, 'thread_title': t_title, 'role': 'peer', 'sender': csender, 'ts': cts, 'content': str(cm['body']).strip(), 'meta': {'url': cm.get('html_url', '')}})
    return out

def parse_generic_json(raw_text: str, *, default_platform: str = 'generic', title: str = '') -> list[dict]:
    data = json.loads(raw_text)
    t_title_default = title or (str(data.get('title') or '') if isinstance(data, dict) else '') or f'{default_platform} Thread'
    plat_default = (str(data.get('platform') or '') if isinstance(data, dict) else '') or default_platform
    t_uid_default = (str(data.get('thread_uid') or '') if isinstance(data, dict) else '') or f'{plat_default}:{t_title_default}'
    items = data.get('messages', data) if isinstance(data, dict) else data
    if not isinstance(items, list):
        items = [items]
    out: list[dict] = []
    for m in items:
        if not isinstance(m, dict):
            continue
        txt = str(m.get('content') or m.get('text') or m.get('body') or '').strip()
        if not txt:
            continue
        plat = str(m.get('platform') or plat_default).lower()
        tt = str(m.get('thread_title') or t_title_default)
        tu = str(m.get('thread_uid') or t_uid_default)
        role = str(m.get('role') or 'peer').lower()
        sender = str(m.get('sender') or m.get('author') or role)
        ts = str(m.get('ts') or m.get('timestamp') or m.get('created_at') or '').replace('T', ' ')[:19]
        out.append({'platform': plat, 'thread_uid': tu, 'thread_title': tt, 'workspace_path': str(m.get('workspace_path') or ''), 'role': role, 'sender': sender, 'ts': ts, 'content': txt, 'meta': m.get('meta') if isinstance(m.get('meta'), dict) else {}})
    return out
