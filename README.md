# OmniThread

[![Release](https://img.shields.io/github/v/release/yangdw2024/OmniThread?style=flat-square&color=2563eb&label=Release)](https://github.com/yangdw2024/OmniThread/releases) [![CI](https://img.shields.io/github/actions/workflow/status/yangdw2024/OmniThread/ci.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=CI)](https://github.com/yangdw2024/OmniThread/actions/workflows/ci.yml) [![Website](https://img.shields.io/badge/Website-Live_Portal-2563eb?style=flat-square&logo=githubpages&logoColor=white)](https://yangdw2024.github.io/OmniThread/) [![License](https://img.shields.io/github/license/yangdw2024/OmniThread?style=flat-square)](LICENSE) [![Platform](https://img.shields.io/badge/platform-Windows_%7C_macOS_%7C_Linux-475569?style=flat-square)](https://yangdw2024.github.io/OmniThread/) [![MCP](https://img.shields.io/badge/MCP-Compatible-10b981?style=flat-square)](glama.json)

Local-first **Cross-AI & Multi-Agent Memory Hub & Session Handoff Engine** — unifying local coding Agents, AI web chats, and engineering discussions into one zero-dependency SQLite WAL + FTS5 memory layer with a hardened Web UI, CLI, `local-browser-mcp` web capture bridge, and stdio MCP server.

> **Ecosystem Split**: `OmniThread` focuses on **Human <-> AI / Multi-Agent engineering memory & Session Handoff** (Antigravity, Codex, Claude Code, DSH, ChatGPT/Gemini/Claude/DeepSeek Web, GitHub Issues, Markdown). For human-to-human IM & social relationship intelligence (WeChat, QQ, Douyin, Telegram), pair it with `wbot-lab`.

## Core Capabilities (v0.2.0)
- **Opt-In Local AI Agent Sync (Read-Only)**: Google Antigravity (`conversation_summaries.db`), Codex CLI (`rollout-*.jsonl`), Claude Code (`projects/**/*.jsonl`), DeepSeek Harness / DSH (`sessions/*.jsonl`).
- **One-Click AI Web Chat Capture (`capture-web`)**: Bridges `local-browser-mcp` v0.12.0 to capture active **ChatGPT, Gemini, Claude, DeepSeek** tabs directly into OmniThread (idempotent URL-keyed deduplication).
- **Cross-Agent Session Handoff (`handoff` / `GET /api/handoff` / `omnithread_handoff` MCP tool)**: Generates a compact Handoff Pack (open decisions, bugs, TODOs, file/URL artifacts, and cross-platform timeline) so any new Agent instantly picks up where another left off.
- **17 Adapters Built-In**: AI Web (`chatgpt`, `claude_web`, `gemini`, `deepseek`), Local Agents (`antigravity`, `codex`, `claude_code`, `dsh`), Engineering Docs (`github`, `markdown`), Generic Batch Push (`POST /api/ingest/batch`), plus IM export compatibility (`wechat`, `qq`, `telegram`, `douyin`, `discord`, `slack`).
- **Hardened Local-Only Security**: `127.0.0.1` + `SO_EXCLUSIVEADDRUSE`, Host whitelist (`403`), `Origin` + `X-OmniThread-Token` CSRF (`403`), `Content-Type` (`415`), bounded `safe_int` (`400`), fail-closed SSRF guard, zero-inline-script CSP, `textContent`-only DOM rendering, GB18030 auto-decoding, and `~/` home-path redaction.

## Quickstart
```bash
python -m omnithread --version
python -m omnithread doctor
python -m omnithread sync-agent antigravity --limit 50
python -m omnithread capture-web                # capture active ChatGPT/Gemini/Claude/DeepSeek tab via local-browser-mcp
python -m omnithread handoff --topic 架构决策    # export cross-agent Session Handoff Pack
python -m omnithread serve --port 8765
python -m omnithread mcp                        # 11 stdio JSON-RPC 2.0 MCP tools
```

## License

Licensed under the [MIT License](LICENSE).

---

## Governance & Resources

- **Interactive Website**: [https://yangdw2024.github.io/OmniThread/](https://yangdw2024.github.io/OmniThread/)
- **Trust & Policies**: [Security Policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Code of Conduct](CODE_OF_CONDUCT.md) · [Changelog](CHANGELOG.md)
