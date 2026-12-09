from __future__ import annotations
import json
from pathlib import Path
from .im_adapters import parse_discord, parse_douyin, parse_qq, parse_slack, parse_telegram, parse_wechat
from .ai_web_adapters import parse_ai_web_markdown, parse_chatgpt, parse_claude_web, parse_generic_json, parse_github_issue
from .agent_adapters import default_agent_path, read_antigravity_db, read_codex_sessions, read_jsonl_agent_dir

PLATFORMS = [
    {'id': 'wechat', 'name': 'WeChat (Export)', 'category': 'im', 'formats': ['csv', 'json', 'txt']},
    {'id': 'qq', 'name': 'QQ (Export)', 'category': 'im', 'formats': ['txt', 'json']},
    {'id': 'telegram', 'name': 'Telegram Desktop', 'category': 'im', 'formats': ['json']},
    {'id': 'douyin', 'name': 'Douyin / TikTok', 'category': 'im', 'formats': ['json', 'csv']},
    {'id': 'discord', 'name': 'Discord', 'category': 'im', 'formats': ['json']},
    {'id': 'slack', 'name': 'Slack', 'category': 'im', 'formats': ['json']},
    {'id': 'antigravity', 'name': 'Google Antigravity', 'category': 'local_agent', 'formats': ['sqlite-ro']},
    {'id': 'codex', 'name': 'Codex CLI', 'category': 'local_agent', 'formats': ['jsonl']},
    {'id': 'claude_code', 'name': 'Claude Code', 'category': 'local_agent', 'formats': ['jsonl']},
    {'id': 'dsh', 'name': 'DeepSeek Harness (DSH)', 'category': 'local_agent', 'formats': ['jsonl']},
    {'id': 'chatgpt', 'name': 'ChatGPT Web', 'category': 'ai_web', 'formats': ['json']},
    {'id': 'claude_web', 'name': 'Claude Web', 'category': 'ai_web', 'formats': ['json']},
    {'id': 'gemini', 'name': 'Gemini Web', 'category': 'ai_web', 'formats': ['md', 'json']},
    {'id': 'deepseek', 'name': 'DeepSeek Web', 'category': 'ai_web', 'formats': ['md', 'json']},
    {'id': 'markdown', 'name': 'Markdown / Obsidian', 'category': 'docs', 'formats': ['md', 'txt']},
    {'id': 'github', 'name': 'GitHub Issues / PR', 'category': 'docs', 'formats': ['json']},
    {'id': 'generic', 'name': 'Generic JSON / Browser Push', 'category': 'generic', 'formats': ['json']},
]

def detect_platform(raw_text: str) -> str:
    s = raw_text.lstrip()
    if s.startswith('{') or s.startswith('['):
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            return 'markdown'
        if isinstance(obj, dict):
            if 'mapping' in obj:
                return 'chatgpt'
            if 'chat_messages' in obj:
                return 'claude_web'
            if 'messages' in obj and ('type' in obj and 'name' in obj):
                return 'telegram'
            if 'guild' in obj or ('channel' in obj and 'messages' in obj):
                return 'discord'
            if 'number' in obj and 'body' in obj:
                return 'github'
            if obj.get('platform'):
                return str(obj['platform']).lower()
            return 'generic'
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            first = obj[0]
            if 'mapping' in first:
                return 'chatgpt'
            if 'chat_messages' in first:
                return 'claude_web'
            if 'ts' in first and 'user' in first and 'text' in first:
                return 'slack'
            if 'number' in first and 'body' in first:
                return 'github'
            return 'generic'
    return 'markdown'

def parse_text(raw_text: str, *, platform: str = 'auto', title: str = '') -> list[dict]:
    plat = detect_platform(raw_text) if (not platform or platform == 'auto') else platform.strip().lower()
    dispatch = {
        'telegram': lambda: parse_telegram(raw_text, title=title),
        'qq': lambda: parse_qq(raw_text, title=title or 'QQ Chat'),
        'wechat': lambda: parse_wechat(raw_text, title=title or 'WeChat Chat'),
        'douyin': lambda: parse_douyin(raw_text, title=title or 'Douyin'),
        'discord': lambda: parse_discord(raw_text, title=title),
        'slack': lambda: parse_slack(raw_text, title=title or 'Slack Channel'),
        'chatgpt': lambda: parse_chatgpt(raw_text, title=title),
        'claude_web': lambda: parse_claude_web(raw_text, title=title),
        'gemini': lambda: parse_ai_web_markdown(raw_text, platform='gemini', title=title),
        'deepseek': lambda: parse_ai_web_markdown(raw_text, platform='deepseek', title=title),
        'markdown': lambda: parse_ai_web_markdown(raw_text, platform='markdown', title=title),
        'github': lambda: parse_github_issue(raw_text, title=title),
        'generic': lambda: parse_generic_json(raw_text, default_platform='generic', title=title),
    }
    if plat not in dispatch:
        raise ValueError(f'Unsupported import platform: {plat}')
    return dispatch[plat]()

def sync_local_agent(agent: str, *, source_path: str | Path | None = None, limit_threads: int = 100) -> tuple[Path, list[dict]]:
    a = agent.strip().lower()
    target = Path(source_path).resolve() if source_path else default_agent_path(a)
    if a == 'antigravity':
        return target, read_antigravity_db(target, limit_threads=limit_threads)
    if a == 'codex':
        return target, read_codex_sessions(target, limit_files=limit_threads)
    if a in ('claude_code', 'dsh'):
        return target, read_jsonl_agent_dir(target, platform=a, limit_files=limit_threads)
    raise ValueError(f'Unsupported local agent: {agent}')

__all__ = ['PLATFORMS', 'detect_platform', 'parse_text', 'sync_local_agent', 'default_agent_path']
