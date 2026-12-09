from __future__ import annotations
import hashlib, json, re, sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CJK_RE = re.compile(r'[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]+')
_URL_RE = re.compile(r'https?://[^\s<>\x22\x27\)\]]+')
_PATH_RE = re.compile(r'(?:[A-Za-z]:\\[^\s<>\x22\x27\)\]]+|(?:/[A-Za-z0-9._-]+){2,})')
_ACTION_PATTERNS = [
    ('bug', re.compile(r'(?i)(?:\b(?:bug|fixme|error|crash|exception)\b|(?:报错|崩溃|故障|异常|缺陷))')),
    ('todo', re.compile(r'(?i)(?:\b(?:todo|next step|action item|follow[- ]?up)\b|(?:待办|下一步|记得|需要修复|准备做))')),
    ('decision', re.compile(r'(?i)(?:\b(?:decided|decision|confirmed|conclusion|adopted)\b|(?:决定|敲定|确认采用|结论|立项))')),
]
VALID_ACTION_STATUSES = frozenset({'open', 'in_progress', 'done', 'dismissed'})

def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')

def cjk_tokenize(text: str) -> str:
    if not text:
        return ''
    bigrams: list[str] = []
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            bigrams.append(run)
        else:
            for i in range(len(run) - 1):
                bigrams.append(run[i : i + 2])
    return (text + ' ' + ' '.join(bigrams)) if bigrams else text

def extract_artifacts(text: str) -> list[str]:
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for pat in (_URL_RE, _PATH_RE):
        for m in pat.findall(text):
            val = m.rstrip('.,;:!?')
            if len(val) >= 6 and val not in seen:
                seen.add(val)
                found.append(val)
    return found[:12]

def detect_action_kind(text: str) -> str | None:
    if not text or len(text.strip()) < 4:
        return None
    for kind, pat in _ACTION_PATTERNS:
        if pat.search(text):
            return kind
    return None

def make_msg_uid(platform: str, thread_uid: str, sender: str, ts: str, content: str) -> str:
    raw = f'{platform}|{thread_uid}|{sender}|{ts}|{content.strip()}'
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:32]

def _build_fts_query(query: str) -> str:
    toks: list[str] = []
    for piece in re.split(r'\s+', query.strip()):
        if not piece:
            continue
        if _CJK_RE.search(piece):
            for run in _CJK_RE.findall(piece):
                if len(run) == 1:
                    toks.append(run)
                else:
                    for i in range(len(run) - 1):
                        toks.append(run[i : i + 2])
            ascii_part = _CJK_RE.sub(' ', piece).strip()
            for a in re.findall(r'[A-Za-z0-9_]+', ascii_part):
                toks.append(a)
        else:
            for a in re.findall(r'[A-Za-z0-9_]+', piece):
                toks.append(a)
    dedup: list[str] = []
    for t in toks:
        if t and t not in dedup:
            dedup.append(t)
    if not dedup:
        return ''
    q = chr(34)
    return ' AND '.join(f'{q}{t}{q}' for t in dedup[:12])

SCHEMA_SQL = (
    'PRAGMA journal_mode=WAL;\n'
    'PRAGMA synchronous=NORMAL;\n'
    'PRAGMA foreign_keys=ON;\n'
    'CREATE TABLE IF NOT EXISTS threads ('
    'id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, thread_uid TEXT NOT NULL UNIQUE, '
    'title TEXT NOT NULL, workspace_path TEXT NOT NULL DEFAULT \'\', message_count INTEGER NOT NULL DEFAULT 0, '
    'first_ts TEXT NOT NULL DEFAULT \'\', last_ts TEXT NOT NULL DEFAULT \'\', updated_at TEXT NOT NULL);\n'
    'CREATE TABLE IF NOT EXISTS messages ('
    'id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE, '
    'msg_uid TEXT NOT NULL UNIQUE, platform TEXT NOT NULL, role TEXT NOT NULL DEFAULT \'peer\', '
    'sender TEXT NOT NULL DEFAULT \'unknown\', ts TEXT NOT NULL DEFAULT \'\', content TEXT NOT NULL, '
    'fts_tokens TEXT NOT NULL DEFAULT \'\', artifacts_json TEXT NOT NULL DEFAULT \'[]\', '
    'meta_json TEXT NOT NULL DEFAULT \'{}\', created_at TEXT NOT NULL);\n'
    'CREATE INDEX IF NOT EXISTS idx_messages_thread_ts ON messages(thread_id, ts);\n'
    'CREATE INDEX IF NOT EXISTS idx_messages_platform_ts ON messages(platform, ts);\n'
    'CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5('
    'content, fts_tokens, sender, platform, content=\'messages\', content_rowid=\'id\', tokenize=\'unicode61\');\n'
    'CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN '
    'INSERT INTO messages_fts(rowid, content, fts_tokens, sender, platform) VALUES (new.id, new.content, new.fts_tokens, new.sender, new.platform); END;\n'
    'CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN '
    'INSERT INTO messages_fts(messages_fts, rowid, content, fts_tokens, sender, platform) VALUES (\'delete\', old.id, old.content, old.fts_tokens, old.sender, old.platform); END;\n'
    'CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE ON messages BEGIN '
    'INSERT INTO messages_fts(messages_fts, rowid, content, fts_tokens, sender, platform) VALUES (\'delete\', old.id, old.content, old.fts_tokens, old.sender, old.platform); '
    'INSERT INTO messages_fts(rowid, content, fts_tokens, sender, platform) VALUES (new.id, new.content, new.fts_tokens, new.sender, new.platform); END;\n'
    'CREATE TABLE IF NOT EXISTS action_items ('
    'id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE, '
    'message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE, kind TEXT NOT NULL, summary TEXT NOT NULL, '
    'status TEXT NOT NULL DEFAULT \'open\', platform TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(message_id, kind));\n'
    'CREATE TABLE IF NOT EXISTS sync_sources ('
    'id INTEGER PRIMARY KEY AUTOINCREMENT, source_key TEXT NOT NULL UNIQUE, platform TEXT NOT NULL, '
    'source_path TEXT NOT NULL, last_synced_at TEXT NOT NULL, imported_count INTEGER NOT NULL DEFAULT 0);\n'
)

class OmniStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(self.db_path), timeout=15.0, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.init_db()

    def init_db(self) -> None:
        self.con.executescript(SCHEMA_SQL)
        self.con.commit()

    def close(self) -> None:
        try:
            self.con.close()
        except Exception:
            pass

    def ingest_records(self, records: list[dict], *, source_key: str = '', source_path: str = '') -> dict:
        now = utc_now_iso()
        inserted, skipped, actions_created = 0, 0, 0
        touched_threads: set[int] = set()
        cur = self.con.cursor()
        for rec in records:
            content = str(rec.get('content') or '').strip()
            if not content:
                skipped += 1
                continue
            platform = str(rec.get('platform') or 'generic').strip().lower()
            t_title = str(rec.get('thread_title') or f'{platform} thread').strip()[:200]
            t_uid = str(rec.get('thread_uid') or f'{platform}:{t_title}').strip()[:240]
            ws = str(rec.get('workspace_path') or '').strip()[:300]
            role = str(rec.get('role') or 'peer').strip().lower()
            sender = str(rec.get('sender') or role).strip()[:120]
            ts = str(rec.get('ts') or '').strip()[:32]
            meta = rec.get('meta') if isinstance(rec.get('meta'), dict) else {}
            row = cur.execute('SELECT id FROM threads WHERE thread_uid=?', (t_uid,)).fetchone()
            if row:
                tid = int(row['id'])
                if ws:
                    cur.execute('UPDATE threads SET workspace_path=?, updated_at=? WHERE id=?', (ws, now, tid))
            else:
                cur.execute('INSERT INTO threads(platform, thread_uid, title, workspace_path, updated_at) VALUES (?,?,?,?,?)', (platform, t_uid, t_title, ws, now))
                tid = int(cur.lastrowid)
            uid = make_msg_uid(platform, t_uid, sender, ts, content)
            artifacts = extract_artifacts(content)
            fts_tok = cjk_tokenize(content)
            try:
                cur.execute('INSERT INTO messages(thread_id, msg_uid, platform, role, sender, ts, content, fts_tokens, artifacts_json, meta_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)', (tid, uid, platform, role, sender, ts, content, fts_tok, json.dumps(artifacts, ensure_ascii=False), json.dumps(meta, ensure_ascii=False), now))
                mid = int(cur.lastrowid)
                inserted += 1
                touched_threads.add(tid)
                kind = detect_action_kind(content)
                if kind:
                    summary = content.splitlines()[0].strip()[:180]
                    cur.execute('INSERT OR IGNORE INTO action_items(thread_id, message_id, kind, summary, status, platform, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)', (tid, mid, kind, summary, 'open', platform, now, now))
                    if cur.rowcount:
                        actions_created += 1
            except sqlite3.IntegrityError:
                skipped += 1
        for tid in touched_threads:
            cur.execute('UPDATE threads SET message_count=(SELECT COUNT(*) FROM messages WHERE thread_id=?), first_ts=COALESCE((SELECT MIN(ts) FROM messages WHERE thread_id=? AND ts != \'\'), \'\'), last_ts=COALESCE((SELECT MAX(ts) FROM messages WHERE thread_id=? AND ts != \'\'), \'\'), updated_at=? WHERE id=?', (tid, tid, tid, now, tid))
        if source_key:
            plat_s = str(records[0].get('platform', 'generic')) if records else source_key.split(':')[0]
            cur.execute('INSERT INTO sync_sources(source_key, platform, source_path, last_synced_at, imported_count) VALUES (?,?,?,?,?) ON CONFLICT(source_key) DO UPDATE SET last_synced_at=excluded.last_synced_at, imported_count=sync_sources.imported_count + excluded.imported_count, source_path=excluded.source_path', (source_key, plat_s, source_path, now, inserted))
        self.con.commit()
        return {'inserted': inserted, 'skipped': skipped, 'threads_touched': len(touched_threads), 'actions_created': actions_created}

    def search(self, query: str, *, platform: str = '', role: str = '', limit: int = 30, offset: int = 0) -> dict:
        q_clean = (query or '').strip()
        if not q_clean:
            return {'query': '', 'total': 0, 'items': []}
        fts_q = _build_fts_query(q_clean)
        where, params = [], []
        if platform:
            where.append('m.platform = ?')
            params.append(platform.strip().lower())
        if role:
            where.append('m.role = ?')
            params.append(role.strip().lower())
        extra = (' AND ' + ' AND '.join(where)) if where else ''
        rows = []
        total = 0
        if fts_q:
            try:
                total = int(self.con.execute(f'SELECT COUNT(*) FROM messages_fts f JOIN messages m ON m.id=f.rowid WHERE messages_fts MATCH ?{extra}', [fts_q, *params]).fetchone()[0])
                rows = self.con.execute(f'SELECT m.id, m.thread_id, t.title AS thread_title, m.platform, m.role, m.sender, m.ts, m.content, m.artifacts_json FROM messages_fts f JOIN messages m ON m.id=f.rowid JOIN threads t ON t.id=m.thread_id WHERE messages_fts MATCH ?{extra} ORDER BY bm25(messages_fts), m.id DESC LIMIT ? OFFSET ?', [fts_q, *params, limit, offset]).fetchall()
            except sqlite3.OperationalError:
                rows = []
        if not rows:
            like = f'%{q_clean}%'
            total = int(self.con.execute(f'SELECT COUNT(*) FROM messages m WHERE m.content LIKE ?{extra}', [like, *params]).fetchone()[0])
            rows = self.con.execute(f'SELECT m.id, m.thread_id, t.title AS thread_title, m.platform, m.role, m.sender, m.ts, m.content, m.artifacts_json FROM messages m JOIN threads t ON t.id=m.thread_id WHERE m.content LIKE ?{extra} ORDER BY m.id DESC LIMIT ? OFFSET ?', [like, *params, limit, offset]).fetchall()
        items = []
        for r in rows:
            items.append({'id': r['id'], 'thread_id': r['thread_id'], 'thread_title': r['thread_title'], 'platform': r['platform'], 'role': r['role'], 'sender': r['sender'], 'ts': r['ts'], 'content': r['content'], 'artifacts': json.loads(r['artifacts_json'] or '[]')})
        return {'query': q_clean, 'total': total, 'items': items}

    def list_threads(self, *, platform: str = '', limit: int = 50, offset: int = 0) -> list[dict]:
        if platform:
            rows = self.con.execute('SELECT * FROM threads WHERE platform=? ORDER BY last_ts DESC, id DESC LIMIT ? OFFSET ?', (platform.strip().lower(), limit, offset)).fetchall()
        else:
            rows = self.con.execute('SELECT * FROM threads ORDER BY last_ts DESC, id DESC LIMIT ? OFFSET ?', (limit, offset)).fetchall()
        return [dict(r) for r in rows]

    def get_thread(self, thread_id: int, *, limit: int = 200, offset: int = 0) -> dict | None:
        t = self.con.execute('SELECT * FROM threads WHERE id=?', (thread_id,)).fetchone()
        if not t:
            return None
        msgs = self.con.execute('SELECT id, platform, role, sender, ts, content, artifacts_json, meta_json FROM messages WHERE thread_id=? ORDER BY ts ASC, id ASC LIMIT ? OFFSET ?', (thread_id, limit, offset)).fetchall()
        acts = self.con.execute('SELECT id, message_id, kind, summary, status, created_at FROM action_items WHERE thread_id=? ORDER BY id DESC', (thread_id,)).fetchall()
        return {
            'thread': dict(t),
            'messages': [{'id': m['id'], 'platform': m['platform'], 'role': m['role'], 'sender': m['sender'], 'ts': m['ts'], 'content': m['content'], 'artifacts': json.loads(m['artifacts_json'] or '[]'), 'meta': json.loads(m['meta_json'] or '{}')} for m in msgs],
            'actions': [dict(a) for a in acts],
        }

    def list_actions(self, *, status: str = '', kind: str = '', platform: str = '', limit: int = 100) -> list[dict]:
        where, params = [], []
        if status:
            where.append('a.status=?')
            params.append(status.strip().lower())
        if kind:
            where.append('a.kind=?')
            params.append(kind.strip().lower())
        if platform:
            where.append('a.platform=?')
            params.append(platform.strip().lower())
        clause = (' WHERE ' + ' AND '.join(where)) if where else ''
        rows = self.con.execute(f'SELECT a.*, t.title AS thread_title FROM action_items a JOIN threads t ON t.id=a.thread_id{clause} ORDER BY a.id DESC LIMIT ?', [*params, limit]).fetchall()
        return [dict(r) for r in rows]

    def update_action(self, action_id: int, *, status: str) -> dict | None:
        st = status.strip().lower()
        if st not in VALID_ACTION_STATUSES:
            raise ValueError(f'Invalid status: {status}')
        now = utc_now_iso()
        cur = self.con.execute('UPDATE action_items SET status=?, updated_at=? WHERE id=?', (st, now, action_id))
        self.con.commit()
        if cur.rowcount == 0:
            return None
        row = self.con.execute('SELECT * FROM action_items WHERE id=?', (action_id,)).fetchone()
        return dict(row) if row else None

    def overview(self) -> dict:
        total_threads = int(self.con.execute('SELECT COUNT(*) FROM threads').fetchone()[0])
        total_messages = int(self.con.execute('SELECT COUNT(*) FROM messages').fetchone()[0])
        open_actions = int(self.con.execute('SELECT COUNT(*) FROM action_items WHERE status IN (\'open\', \'in_progress\')').fetchone()[0])
        by_plat = [dict(r) for r in self.con.execute('SELECT platform, COUNT(*) AS message_count, COUNT(DISTINCT thread_id) AS thread_count FROM messages GROUP BY platform ORDER BY message_count DESC').fetchall()]
        by_kind = [dict(r) for r in self.con.execute('SELECT kind, COUNT(*) AS count FROM action_items WHERE status IN (\'open\', \'in_progress\') GROUP BY kind ORDER BY count DESC').fetchall()]
        syncs = [dict(r) for r in self.con.execute('SELECT source_key, platform, source_path, last_synced_at, imported_count FROM sync_sources ORDER BY last_synced_at DESC LIMIT 20').fetchall()]
        recent = self.list_threads(limit=10)
        return {'total_threads': total_threads, 'total_messages': total_messages, 'open_actions': open_actions, 'platforms': by_plat, 'open_actions_by_kind': by_kind, 'sync_sources': syncs, 'recent_threads': recent}
