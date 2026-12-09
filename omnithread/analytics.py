from __future__ import annotations
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from .storage import OmniStore

def generate_period_report(store: OmniStore, *, days: int = 7, platform: str = '') -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%d %H:%M:%S')
    where = ['(ts = \'\' OR ts >= ? OR created_at >= ?)']
    params: list = [cutoff, cutoff]
    if platform:
        where.append('platform = ?')
        params.append(platform.strip().lower())
    clause = ' AND '.join(where)
    msgs = store.con.execute(f'SELECT id, thread_id, platform, role, sender, ts, content, artifacts_json FROM messages WHERE {clause} ORDER BY id DESC LIMIT 5000', params).fetchall()
    plat_counter: Counter[str] = Counter()
    role_counter: Counter[str] = Counter()
    sender_counter: Counter[str] = Counter()
    thread_counter: Counter[int] = Counter()
    artifact_counter: Counter[str] = Counter()
    for m in msgs:
        plat_counter[m['platform']] += 1
        role_counter[m['role']] += 1
        sender_counter[m['sender']] += 1
        thread_counter[int(m['thread_id'])] += 1
        for art in json.loads(m['artifacts_json'] or '[]'):
            artifact_counter[art] += 1
    top_threads = []
    for tid, cnt in thread_counter.most_common(10):
        t = store.con.execute('SELECT id, platform, title, last_ts FROM threads WHERE id=?', (tid,)).fetchone()
        if t:
            top_threads.append({'id': t['id'], 'platform': t['platform'], 'title': t['title'], 'last_ts': t['last_ts'], 'messages_in_period': cnt})
    actions = store.list_actions(platform=platform, limit=30)
    open_actions = [a for a in actions if a['status'] in ('open', 'in_progress')]
    lines = [f'# OmniThread Period Briefing (Last {days} Days)', '']
    lines.append(f'- Messages analyzed: {len(msgs)}')
    lines.append(f'- Active threads: {len(thread_counter)}')
    lines.append(f'- Open action items: {len(open_actions)}')
    if plat_counter:
        lines.append('')
        lines.append('## Platform Distribution')
        for pl, c in plat_counter.most_common():
            lines.append(f'- **{pl}**: {c} messages')
    if top_threads:
        lines.append('')
        lines.append('## Most Active Threads')
        for tt in top_threads:
            lines.append(f'- [{tt["platform"]}] {tt["title"]} ({tt["messages_in_period"]} msgs)')
    if open_actions:
        lines.append('')
        lines.append('## Open Bugs / TODOs / Decisions')
        for a in open_actions[:15]:
            lines.append(f'- [#{a["id"]}] ({a["kind"].upper()} | {a["platform"]}) {a["summary"]}')
    if artifact_counter:
        lines.append('')
        lines.append('## Key Referenced URLs & Paths')
        for art, c in artifact_counter.most_common(10):
            lines.append(f'- `{art}` ({c}x)')
    return {
        'days': days,
        'platform': platform or 'all',
        'cutoff_utc': cutoff,
        'message_count': len(msgs),
        'thread_count': len(thread_counter),
        'by_platform': [{'platform': k, 'count': v} for k, v in plat_counter.most_common()],
        'by_role': [{'role': k, 'count': v} for k, v in role_counter.most_common()],
        'top_senders': [{'sender': k, 'count': v} for k, v in sender_counter.most_common(10)],
        'top_threads': top_threads,
        'open_actions': open_actions[:20],
        'top_artifacts': [{'artifact': k, 'count': v} for k, v in artifact_counter.most_common(10)],
        'markdown': '\n'.join(lines),
    }
