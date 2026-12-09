# OmniThread Architecture

## Data Model (SQLite WAL + FTS5)
- `threads`: unified thread metadata (`platform`, `thread_uid`, `title`, `workspace_path`, `message_count`, `first_ts`, `last_ts`)
- `messages`: normalized messages (`msg_uid` SHA-256 idempotency key, `role` in `user/assistant/tool/peer/system`, `sender`, `ts`, `content`, `fts_tokens` CJK bigrams, `artifacts_json`, `meta_json`)
- `messages_fts`: external-content FTS5 virtual table synced via SQLite triggers
- `action_items`: auto-extracted `bug` / `todo` / `decision` items linked to `(thread_id, message_id)`
- `sync_sources`: audit log of explicit imports and opt-in local Agent syncs

## Interfaces
1. **CLI (`omnithread/cli.py`)**: `serve`, `import`, `sync-agent`, `search`, `report`, `mcp`, `doctor`, `diagnostics`
2. **Hardened HTTP Server (`omnithread/server.py`)**: Localhost REST API + dark minimalist SPA (`omnithread/web/`)
3. **MCP Server (`omnithread/mcp_server.py`)**: Stdio JSON-RPC 2.0 exposing 10 tools (`omnithread_*`)
