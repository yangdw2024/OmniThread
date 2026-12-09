"""IM and Social platform adapters: Telegram, QQ, WeChat, Douyin, Discord, Slack."""
from __future__ import annotations
import csv, io, json, re
from datetime import datetime

def _epoch_ts(val) -> str:
    try:
        return datetime.fromtimestamp(float(val)).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""

def _flatten_tg_text(raw) -> str:
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        return "".join(x if isinstance(x, str) else (f"{x.get('text','')} ({x.get('href','')})" if isinstance(x, dict) and x.get("href") else str(x.get("text","") if isinstance(x, dict) else x)) for x in raw)
    return str(raw or "")

def parse_telegram(raw_text: str, *, title: str = "") -> list[dict]:
    obj = json.loads(raw_text)
    t_title = title or str(obj.get("name") or "Telegram Chat")
    t_uid = f"telegram:{obj.get('id', t_title)}"
    out = []
    for m in obj.get("messages", []):
        if isinstance(m, dict):
            txt = _flatten_tg_text(m.get("text", "")).strip()
            if txt:
                ts = str(m.get("date") or "").replace("T", " ")[:19] or _epoch_ts(m.get("date_unixtime"))
                out.append({"platform": "telegram", "thread_uid": t_uid, "thread_title": t_title, "role": "peer", "sender": str(m.get("from") or m.get("actor") or "unknown"), "ts": ts, "content": txt, "meta": {"tg_id": m.get("id")}})
    return out

_QQ_RE = re.compile(r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})\s+(.+?)(?:\(([^)]+)\))?\s*$")

def parse_qq(raw_text: str, *, title: str = "QQ Chat") -> list[dict]:
    s = raw_text.lstrip()
    if s.startswith("{") or s.startswith("["):
        data = json.loads(s)
        items = data.get("messages", data) if isinstance(data, dict) else data
        t_title = title or (data.get("title") if isinstance(data, dict) else "") or "QQ Chat"
        return [{"platform": "qq", "thread_title": t_title, "role": "peer", "sender": str(m.get("sender") or m.get("nickname") or "QQUser"), "ts": str(m.get("ts") or m.get("time") or "")[:19], "content": str(m.get("content") or m.get("text")).strip()} for m in items if isinstance(m, dict) and str(m.get("content") or m.get("text") or "").strip()]
    out, cur, buf = [], None, []
    for line in raw_text.splitlines():
        m = _QQ_RE.match(line.strip())
        if m:
            if cur and buf:
                cur["content"] = "\n".join(buf).strip()
                if cur["content"]: out.append(cur)
            cur = {"platform": "qq", "thread_title": title or "QQ Chat", "role": "peer", "sender": m.group(2).strip(), "ts": m.group(1), "meta": {"qq_id": m.group(3) or ""}}
            buf = []
        elif cur is not None:
            buf.append(line)
    if cur and buf:
        cur["content"] = "\n".join(buf).strip()
        if cur["content"]: out.append(cur)
    return out

def parse_wechat(raw_text: str, *, title: str = "WeChat Export") -> list[dict]:
    s = raw_text.lstrip()
    if s.startswith("{") or s.startswith("["):
        data = json.loads(s)
        items = data.get("messages", data) if isinstance(data, dict) else data
        return [{"platform": "wechat", "thread_title": str(m.get("group") or title or "WeChat Export"), "role": "peer", "sender": str(m.get("sender") or m.get("user") or "unknown"), "ts": str(m.get("ts") or m.get("time") or "")[:19], "content": str(m.get("content") or m.get("message")).strip()} for m in items if isinstance(m, dict) and str(m.get("content") or m.get("message") or "").strip()]
    reader = csv.DictReader(io.StringIO(raw_text))
    if reader.fieldnames and any(k in [f.lower() for f in reader.fieldnames] for k in ("content", "message", "text", "内容")):
        out = []
        for row in reader:
            n = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
            txt = n.get("content") or n.get("message") or n.get("text") or n.get("内容") or ""
            if txt:
                out.append({"platform": "wechat", "thread_title": n.get("group") or n.get("chat") or title or "WeChat Export", "role": "peer", "sender": n.get("sender") or n.get("user") or n.get("发送人") or "unknown", "ts": (n.get("ts") or n.get("time") or n.get("时间") or "")[:19], "content": txt})
        return out
    return [{"platform": "wechat", "thread_title": title or "WeChat Export", "role": "peer", "sender": "export", "ts": "", "content": ln.strip()} for ln in raw_text.splitlines() if ln.strip()]

def parse_douyin(raw_text: str, *, title: str = "Douyin Feed") -> list[dict]:
    s = raw_text.lstrip()
    if s.startswith("{") or s.startswith("["):
        data = json.loads(s)
        items = (data.get("comments") or data.get("messages") or data.get("items") or []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
        t_title = title or (data.get("title") if isinstance(data, dict) else "") or "Douyin Feed"
        out = []
        for m in items:
            if isinstance(m, dict):
                txt = str(m.get("text") or m.get("content") or m.get("desc") or m.get("comment") or "").strip()
                if txt:
                    u = m.get("user") if isinstance(m.get("user"), dict) else {}
                    ts = str(m.get("ts") or m.get("create_time_str") or m.get("time") or "")[:19] or _epoch_ts(m.get("create_time"))
                    out.append({"platform": "douyin", "thread_title": t_title, "role": "peer", "sender": str(m.get("sender") or m.get("nickname") or u.get("nickname") or m.get("author") or "DouyinUser"), "ts": ts, "content": txt, "meta": {"aweme_id": m.get("aweme_id", "")}})
        return out
    out = []
    for row in csv.DictReader(io.StringIO(raw_text)):
        n = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        txt = n.get("text") or n.get("content") or n.get("comment") or n.get("评论内容") or ""
        if txt:
            out.append({"platform": "douyin", "thread_title": n.get("video") or title or "Douyin Feed", "role": "peer", "sender": n.get("nickname") or n.get("user") or n.get("昵称") or "DouyinUser", "ts": (n.get("ts") or n.get("time") or n.get("时间") or "")[:19], "content": txt})
    return out

def parse_discord(raw_text: str, *, title: str = "Discord Channel") -> list[dict]:
    obj = json.loads(raw_text)
    t_title = title or str((obj.get("channel") or {}).get("name") if isinstance(obj, dict) else "") or "Discord Channel"
    items = obj.get("messages", obj) if isinstance(obj, dict) else obj
    return [{"platform": "discord", "thread_title": t_title, "role": "peer", "sender": str((m.get("author") or {}).get("nickname") or (m.get("author") or {}).get("name") or m.get("sender") or "DiscordUser"), "ts": str(m.get("timestamp") or m.get("ts") or "").replace("T", " ")[:19], "content": str(m.get("content")).strip()} for m in items if isinstance(m, dict) and str(m.get("content") or "").strip()]

def parse_slack(raw_text: str, *, title: str = "Slack Channel") -> list[dict]:
    items = json.loads(raw_text)
    if isinstance(items, dict): items = items.get("messages", [])
    return [{"platform": "slack", "thread_title": title or "Slack Channel", "role": "peer", "sender": str((m.get("user_profile") or {}).get("display_name") or m.get("user") or "SlackUser"), "ts": _epoch_ts(m.get("ts")), "content": str(m.get("text")).strip()} for m in items if isinstance(m, dict) and str(m.get("text") or "").strip()]
