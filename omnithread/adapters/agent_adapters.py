"""Opt-in local AI Agent adapters: Antigravity, Codex CLI, Claude Code, DSH."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path


def default_agent_path(agent: str) -> Path:
    h = Path.home()
    mapping = {
        "antigravity": h / ".gemini" / "antigravity" / "conversation_summaries.db",
        "codex": h / ".codex" / "sessions",
        "claude_code": h / ".claude" / "projects",
        "dsh": h / ".dsh" / "sessions",
    }
    if agent not in mapping:
        raise ValueError(f"Unsupported local agent: {agent}")
    return mapping[agent]


def read_antigravity_db(db_path: str | Path, *, limit_threads: int = 100) -> list[dict]:
    p = Path(db_path).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Antigravity DB not found: {p}")
    uri = p.as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=10.0)
    con.row_factory = sqlite3.Row
    out: list[dict] = []
    try:
        summaries = con.execute("SELECT conversation_id, title, last_modified_time, workspace_uris FROM conversation_summaries ORDER BY last_modified_time DESC LIMIT ?", (limit_threads,)).fetchall()
        for s in summaries:
            cid = s["conversation_id"]
            title = str(s["title"] or f"Antigravity {cid[:8]}").strip()
            ts = str(s["last_modified_time"] or "").replace("T", " ")[:19]
            ws = str(s["workspace_uris"] or "")
            chunks = con.execute("SELECT chunk_index, user_body, agent_body FROM conversations_fts WHERE conversation_id=? ORDER BY chunk_index ASC", (cid,)).fetchall()
            for ch in chunks:
                ub = str(ch["user_body"] or "").strip()
                ab = str(ch["agent_body"] or "").strip()
                if ub:
                    out.append({"platform": "antigravity", "thread_uid": f"antigravity:{cid}", "thread_title": title, "workspace_path": ws, "role": "user", "sender": "user", "ts": ts, "content": ub, "meta": {"chunk": ch["chunk_index"]}})
                if ab:
                    out.append({"platform": "antigravity", "thread_uid": f"antigravity:{cid}", "thread_title": title, "workspace_path": ws, "role": "assistant", "sender": "Antigravity", "ts": ts, "content": ab, "meta": {"chunk": ch["chunk_index"]}})
    finally:
        con.close()
    return out


def _extract_text_blocks(val) -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, list):
        parts = []
        for item in val:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                t = item.get("text") or item.get("content") or item.get("output") or ""
                if isinstance(t, str) and t.strip():
                    parts.append(t)
        return "\n".join(parts)
    if isinstance(val, dict):
        return _extract_text_blocks(val.get("text") or val.get("content") or val.get("message") or "")
    return ""


def read_codex_sessions(path: str | Path, *, limit_files: int = 50) -> list[dict]:
    p = Path(path).resolve()
    files = [p] if p.is_file() else sorted(p.rglob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit_files]
    out: list[dict] = []
    for jf in files:
        t_uid = f"codex:{jf.stem}"
        t_title = f"Codex {jf.stem[:32]}"
        for ln in jf.read_text(encoding="utf-8", errors="replace").splitlines():
            if not ln.strip():
                continue
            try:
                obj = json.loads(ln)
            except json.JSONDecodeError:
                continue
            payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
            role = str(payload.get("role") or obj.get("role") or ("assistant" if obj.get("type") == "response_item" else "user")).lower()
            txt = _extract_text_blocks(payload.get("content") or payload.get("text") or payload.get("message") or "").strip()
            if txt:
                ts = str(obj.get("timestamp") or "").replace("T", " ")[:19]
                out.append({"platform": "codex", "thread_uid": t_uid, "thread_title": t_title, "role": role if role in ("user", "assistant", "tool", "system") else "assistant", "sender": "user" if role == "user" else "Codex", "ts": ts, "content": txt})
    return out


def read_jsonl_agent_dir(path: str | Path, *, platform: str, limit_files: int = 50) -> list[dict]:
    p = Path(path).resolve()
    if not p.exists():
        raise FileNotFoundError(f"{platform} path not found: {p}")
    files = [p] if p.is_file() else sorted([f for f in p.rglob("*") if f.suffix in (".jsonl", ".json")], key=lambda x: x.stat().st_mtime, reverse=True)[:limit_files]
    out: list[dict] = []
    for fp in files:
        t_uid = f"{platform}:{fp.stem}"
        t_title = f"{platform.upper()} {fp.stem[:32]}"
        raw = fp.read_text(encoding="utf-8", errors="replace").strip()
        if not raw:
            continue
        rows = []
        if fp.suffix == ".jsonl":
            for ln in raw.splitlines():
                try:
                    rows.append(json.loads(ln))
                except json.JSONDecodeError:
                    pass
        else:
            try:
                data = json.loads(raw)
                rows = data.get("messages", data) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            except json.JSONDecodeError:
                rows = []
        for obj in rows:
            if not isinstance(obj, dict):
                continue
            msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
            role = str(msg.get("role") or obj.get("type") or "assistant").lower()
            if role not in ("user", "assistant", "tool", "system"):
                role = "assistant"
            txt = _extract_text_blocks(msg.get("content") or obj.get("content") or obj.get("text") or "").strip()
            if txt:
                ts = str(obj.get("timestamp") or obj.get("created_at") or "").replace("T", " ")[:19]
                out.append({"platform": platform, "thread_uid": t_uid, "thread_title": t_title, "role": role, "sender": "user" if role == "user" else platform, "ts": ts, "content": txt})
    return out
