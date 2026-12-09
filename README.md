# OmniThread

Local-first universal conversation & AI Agent memory hub — zero third-party runtime dependencies, SQLite WAL + FTS5 CJK search, hardened local Web UI, CLI, and stdio MCP server.

## Supported Sources (17 Adapters)
- **IM & Social**: WeChat (CSV/JSON/TXT), QQ (TXT/JSON), Telegram Desktop (JSON), Douyin (JSON/CSV), Discord (JSON), Slack (JSON)
- **Local AI Agents (Strictly Opt-In Read-Only)**: Google Antigravity (`conversation_summaries.db`), Codex CLI (`rollout-*.jsonl`), Claude Code (`projects/**/*.jsonl`), DeepSeek Harness / DSH (`sessions/*.jsonl`)
- **AI Web Chats & Docs**: ChatGPT (`conversations.json`), Claude Web (`chat_messages` JSON), Gemini / DeepSeek (Markdown/JSON), Markdown/Obsidian, GitHub Issues/PR JSON, Generic JSON Batch (`POST /api/ingest/batch` for browser automation push)

## Security Baseline
- Strictly binds to `127.0.0.1` (`SO_EXCLUSIVEADDRUSE` on Windows)
- Host header whitelist (`403` on DNS rebinding attempts)
- `Origin` + `X-OmniThread-Token` CSRF guard (`403`) & `Content-Type: application/json` check (`415`)
- Strict CSP (`script-src self; frame-ancestors none`) and `textContent`-only DOM rendering (zero `innerHTML`)
- Fail-closed SSRF guard (`check_safe_remote_url`) and zero automatic scanning of host Agent directories on boot

## Quickstart
```bash
python -m omnithread --version
python -m omnithread doctor
python -m omnithread import ./export.json --platform auto
python -m omnithread sync-agent antigravity --limit 50
python -m omnithread search 关键决策
python -m omnithread report --days 7
python -m omnithread serve --port 8765
python -m omnithread mcp
```

## Testing
```bash
python -m pytest -v
```
