from __future__ import annotations
import http.client, json, sqlite3, threading
from pathlib import Path
import pytest
from omnithread.adapters import detect_platform, parse_text, sync_local_agent
from omnithread.analytics import generate_period_report
from omnithread.cli import main as cli_main
from omnithread.mcp_server import MCP_TOOLS, handle_jsonrpc
from omnithread.security import check_safe_remote_url, is_valid_host, is_valid_origin, safe_int, verify_csrf_token
from omnithread.server import create_server
from omnithread.storage import OmniStore

def test_im_adapters_and_dedup(tmp_path: Path) -> None:
    store = OmniStore(tmp_path / 'ot.db')
    tg_json = json.dumps({'name': 'Dev Group', 'type': 'private_group', 'id': 42, 'messages': [{'id': 1, 'from': 'Alice', 'date': '2026-12-08T10:00:00', 'text': 'TODO: 检查量子化学脚本 /workspace/demo.py https://example.com/spec'}, {'id': 2, 'from': 'Bob', 'date': '2026-12-08T10:05:00', 'text': '决定采用 SQLite WAL + FTS5 架构'}]}, ensure_ascii=False)
    assert detect_platform(tg_json) == 'telegram'
    r1 = store.ingest_records(parse_text(tg_json, platform='auto'))
    assert r1['inserted'] == 2 and r1['actions_created'] == 2
    r2 = store.ingest_records(parse_text(tg_json, platform='telegram'))
    assert r2['inserted'] == 0 and r2['skipped'] == 2
    qq_txt = '2026-12-08 11:00:00 小明(12345)\n报错：连接超时异常，需要修复\n'
    assert store.ingest_records(parse_text(qq_txt, platform='qq', title='QQ研发群'))['inserted'] == 1
    wx_csv = 'sender,timestamp,content\n张三,2026-12-08 12:00:00,微信导出测试消息\n'
    assert store.ingest_records(parse_text(wx_csv, platform='wechat', title='微信群'))['inserted'] == 1
    dy_json = json.dumps([{'author': 'dy_user', 'time': '2026-12-08 13:00:00', 'comment': '抖音私信测试'}], ensure_ascii=False)
    assert store.ingest_records(parse_text(dy_json, platform='douyin', title='抖音互动'))['inserted'] == 1
    res_cjk = store.search('量子化学')
    assert res_cjk['total'] == 1 and res_cjk['items'][0]['platform'] == 'telegram'
    assert any('example.com/spec' in a for a in res_cjk['items'][0]['artifacts'])
    store.close()

def test_ai_web_and_local_agent_adapters(tmp_path: Path) -> None:
    store = OmniStore(tmp_path / 'ot.db')
    cgpt = json.dumps([{'id': 'c1', 'title': 'Arch Chat', 'mapping': {'n1': {'message': {'id': 'm1', 'create_time': 1700000000, 'author': {'role': 'user'}, 'content': {'parts': ['How to design OmniThread?']}}}, 'n2': {'message': {'id': 'm2', 'create_time': 1700000010, 'author': {'role': 'assistant'}, 'content': {'parts': ['Decision: use SQLite FTS5.']}}}}}])
    assert detect_platform(cgpt) == 'chatgpt'
    assert store.ingest_records(parse_text(cgpt, platform='auto'))['inserted'] == 2
    claude = json.dumps({'uuid': 'cl1', 'name': 'Review', 'chat_messages': [{'uuid': 'u1', 'sender': 'human', 'text': 'Check bug in parser', 'created_at': '2026-12-08T10:00:00Z'}, {'uuid': 'u2', 'sender': 'assistant', 'text': 'Fixed!', 'created_at': '2026-12-08T10:01:00Z'}]})
    assert detect_platform(claude) == 'claude_web'
    assert store.ingest_records(parse_text(claude, platform='auto'))['inserted'] == 2
    md = 'User: 帮我规划全平台记忆中枢\nGemini: 确认采用本地优先 SQLite 方案\n'
    assert store.ingest_records(parse_text(md, platform='gemini', title='Gemini规划'))['inserted'] == 2
    ag_db = tmp_path / 'conversation_summaries.db'
    con = sqlite3.connect(str(ag_db))
    con.execute('CREATE TABLE conversation_summaries(conversation_id TEXT, title TEXT, last_modified_time TEXT, workspace_uris TEXT)')
    con.execute('CREATE TABLE conversations_fts(conversation_id TEXT, chunk_index INT, user_body TEXT, agent_body TEXT)')
    con.execute('INSERT INTO conversation_summaries VALUES (\'cid1\', \'AG Session\', \'2026-12-08T14:00:00Z\', \'/workspace/omnithread\')')
    con.execute('INSERT INTO conversations_fts VALUES (\'cid1\', 0, \'Run E2E QA\', \'All 34 tests passed\')')
    con.commit()
    con.close()
    _, ag_recs = sync_local_agent('antigravity', source_path=ag_db)
    assert store.ingest_records(ag_recs, source_key='agent:antigravity', source_path=str(ag_db))['inserted'] == 2
    codex_dir = tmp_path / 'codex_sessions'
    codex_dir.mkdir()
    (codex_dir / 'rollout-1.jsonl').write_text(json.dumps({'timestamp': '2026-12-08T15:00:00Z', 'type': 'message', 'payload': {'role': 'user', 'content': [{'text': 'Codex rollout test'}]}})+'\n', encoding='utf-8')
    _, cx_recs = sync_local_agent('codex', source_path=codex_dir)
    assert store.ingest_records(cx_recs, source_key='agent:codex', source_path=str(codex_dir))['inserted'] == 1
    rep = generate_period_report(store, days=30)
    assert rep['message_count'] >= 9 and 'OmniThread Period Briefing' in rep['markdown']
    store.close()

def test_security_primitives() -> None:
    assert is_valid_host('127.0.0.1:8765', expected_port=8765)
    assert is_valid_host('localhost:8765', expected_port=8765)
    assert not is_valid_host('evil.com:8765', expected_port=8765)
    assert not is_valid_host('127.0.0.1:9999', expected_port=8765)
    assert is_valid_origin(None, expected_port=8765)
    assert is_valid_origin('http://127.0.0.1:8765', expected_port=8765)
    assert not is_valid_origin('https://evil.com', expected_port=8765)
    assert verify_csrf_token('abc', 'abc') and not verify_csrf_token('abc', 'xyz')
    assert safe_int('42', 10, min_val=1, max_val=100) == 42
    with pytest.raises(ValueError):
        safe_int('notanint', 10)
    with pytest.raises(ValueError):
        safe_int('999', 10, min_val=1, max_val=100)
    for bad in ('http://127.0.0.1/admin', 'http://localhost:8080', 'http://169.254.169.254/latest', 'file:///etc/passwd', 'http://nonexistent.invalid.localtest/'):
        ok, _ = check_safe_remote_url(bad)
        assert not ok

def test_hardened_http_server_and_api(tmp_path: Path) -> None:
    store = OmniStore(tmp_path / 'srv.db')
    srv = create_server(store, host='127.0.0.1', port=0, csrf_token='test-secret-token')
    port = srv.server_port
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        def req(method: str, path: str, body: bytes | None = None, headers: dict | None = None):
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            conn.request(method, path, body=body, headers=headers or {})
            r = conn.getresponse()
            data = r.read()
            hdrs = dict(r.getheaders())
            conn.close()
            return r.status, hdrs, data
        st, hdrs, html = req('GET', '/', headers={'Host': f'127.0.0.1:{port}'})
        assert st == 200 and b'test-secret-token' in html and b'<script>' not in html
        assert 'frame-ancestors' in hdrs.get('Content-Security-Policy', '')
        st, _, _ = req('GET', '/api/health', headers={'Host': f'evil.com:{port}'})
        assert st == 403
        st, _, _ = req('GET', '/api/search?q=x&limit=bad', headers={'Host': f'127.0.0.1:{port}'})
        assert st == 400
        payload = json.dumps({'records': [{'platform': 'generic', 'thread_title': 'Browser Push', 'role': 'user', 'sender': 'me', 'content': 'TODO: sync browser chat'}]}).encode('utf-8')
        st, _, _ = req('POST', '/api/ingest/batch', body=payload, headers={'Host': f'127.0.0.1:{port}', 'Content-Type': 'application/json'})
        assert st == 403
        st, _, _ = req('POST', '/api/ingest/batch', body=payload, headers={'Host': f'127.0.0.1:{port}', 'Origin': 'https://evil.com', 'X-OmniThread-Token': 'test-secret-token', 'Content-Type': 'application/json'})
        assert st == 403
        st, _, _ = req('POST', '/api/ingest/batch', body=payload, headers={'Host': f'127.0.0.1:{port}', 'X-OmniThread-Token': 'test-secret-token', 'Content-Type': 'text/plain'})
        assert st == 415
        st, _, raw = req('POST', '/api/ingest/batch', body=payload, headers={'Host': f'127.0.0.1:{port}', 'Origin': f'http://127.0.0.1:{port}', 'X-OmniThread-Token': 'test-secret-token', 'Content-Type': 'application/json'})
        assert st == 200 and json.loads(raw)['inserted'] == 1
        st, _, raw = req('GET', '/api/actions', headers={'Host': f'127.0.0.1:{port}'})
        acts = json.loads(raw)['actions']
        assert st == 200 and len(acts) == 1
        aid = acts[0]['id']
        st, _, raw = req('POST', f'/api/actions/{aid}', body=json.dumps({'status': 'done'}).encode('utf-8'), headers={'Host': f'127.0.0.1:{port}', 'X-OmniThread-Token': 'test-secret-token', 'Content-Type': 'application/json'})
        assert st == 200 and json.loads(raw)['action']['status'] == 'done'
    finally:
        srv.shutdown()
        srv.server_close()
        store.close()

def test_mcp_and_cli(tmp_path: Path, capsys) -> None:
    store = OmniStore(tmp_path / 'mcp.db')
    r_init = handle_jsonrpc(store, {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize'})
    assert r_init['result']['serverInfo']['name'] == 'omnithread'
    r_list = handle_jsonrpc(store, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})
    assert len(r_list['result']['tools']) == len(MCP_TOOLS) == 11
    r_imp = handle_jsonrpc(store, {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'omnithread_import_text', 'arguments': {'platform': 'markdown', 'title': 'MCP Note', 'text': 'User: 决定使用 MCP 协议\nAssistant: 收到'}}})
    assert not r_imp['result']['isError'] and json.loads(r_imp['result']['content'][0]['text'])['inserted'] == 2
    r_s = handle_jsonrpc(store, {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'omnithread_search', 'arguments': {'query': '协议'}}})
    assert json.loads(r_s['result']['content'][0]['text'])['total'] == 1
    r_bad = handle_jsonrpc(store, {'jsonrpc': '2.0', 'id': 5, 'method': 'nope'})
    assert r_bad['error']['code'] == -32601
    store.close()
    rc = cli_main(['--data-dir', str(tmp_path / 'cli_data'), 'doctor'])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out['supported_platforms'] == 17

def test_cli_gbk_import_error_handling_and_privacy(tmp_path: Path, capsys) -> None:
    import getpass
    data_dir = tmp_path / '测试 沙箱'
    gbk_file = tmp_path / 'qq_gbk.txt'
    gbk_file.write_bytes('2026-12-08 10:00:00 测试员(10001)\n这是一条GBK编码测试记录\n'.encode('gbk'))
    assert cli_main(['--data-dir', str(data_dir), 'import', str(gbk_file), '--platform', 'qq']) == 0
    capsys.readouterr()
    assert cli_main(['--data-dir', str(data_dir), 'search', '编码']) == 0
    res = json.loads(capsys.readouterr().out)
    assert res['total'] == 1 and chr(0xfffd) not in res['items'][0]['content']
    bad = tmp_path / 'bad.json'
    bad.write_text('{bad', encoding='utf-8')
    assert cli_main(['--data-dir', str(data_dir), 'import', str(bad), '--platform', 'telegram']) == 2
    assert cli_main(['--data-dir', str(data_dir), 'import', str(tmp_path / 'missing.json')]) == 2
    capsys.readouterr()
    assert cli_main(['--data-dir', str(data_dir), 'diagnostics']) == 0
    diag = capsys.readouterr().out
    dobj = json.loads(diag)
    assert all(v['default_path'].startswith('~/') for v in dobj['opt_in_agents'].values())
    assert str(Path.home()) not in dobj['db_path']
    if data_dir.resolve().is_relative_to(Path.home().resolve()):
        assert dobj['db_path'].startswith('~/')

def test_browser_bridge_and_handoff(tmp_path: Path, capsys) -> None:
    from omnithread.analytics import generate_handoff_pack
    from omnithread.browser_bridge import detect_ai_site, parse_browser_capture, push_records_http
    assert detect_ai_site('https://chatgpt.com/c/abc') == 'chatgpt'
    assert detect_ai_site('https://gemini.google.com/app/123') == 'gemini'
    assert detect_ai_site('https://claude.ai/chat/xyz') == 'claude_web'
    assert detect_ai_site('https://chat.deepseek.com/a/chat/s/1') == 'deepseek'
    recs = parse_browser_capture('https://gemini.google.com/app/123', 'Route A Plan', 'User: 决定按路线A推进 OmniThread\nGemini: 已记录核心文件路径 /workspace/omnithread/cli.py')
    assert len(recs) == 2 and recs[0]['platform'] == 'gemini'
    with pytest.raises(ValueError):
        push_records_http('https://evil.example.com', 'tok', recs)
    store = OmniStore(tmp_path / 'h.db')
    assert store.ingest_records(recs)['inserted'] == 2
    pack = generate_handoff_pack(store, topic='路线A')
    assert 'OmniThread Handoff Pack' in pack['markdown'] and 'gemini' in pack['platforms']
    r_mc = handle_jsonrpc(store, {'jsonrpc': '2.0', 'id': 9, 'method': 'tools/call', 'params': {'name': 'omnithread_handoff', 'arguments': {'topic': '路线A'}}})
    assert not r_mc['result']['isError'] and 'Handoff Pack' in r_mc['result']['content'][0]['text']
    store.close()
    rc = cli_main(['--data-dir', str(tmp_path / 'h_cli'), 'handoff', '--format', 'json'])
    assert rc == 0 and 'markdown' in json.loads(capsys.readouterr().out)
