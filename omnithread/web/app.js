(function () {
  'use strict';
  const tokenMeta = document.querySelector('meta[name=omnithread-token]');
  const CSRF_TOKEN = tokenMeta ? tokenMeta.getAttribute('content') || '' : '';
  const $ = (id) => document.getElementById(id);
  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  async function apiGet(url) {
    const r = await fetch(url, { credentials: 'same-origin' });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
    return data;
  }
  async function apiPost(url, payload) {
    const r = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-OmniThread-Token': CSRF_TOKEN },
      body: JSON.stringify(payload),
    });
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
    return data;
  }
  document.querySelectorAll('.nav-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.nav-btn').forEach((b) => b.classList.remove('active'));
      document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
      btn.classList.add('active');
      const target = $('view-' + btn.dataset.view);
      if (target) target.classList.add('active');
      if (btn.dataset.view === 'overview') loadOverview();
      if (btn.dataset.view === 'search') loadThreads();
      if (btn.dataset.view === 'actions') loadActions();
    });
  });
  async function loadPlatforms() {
    const data = await apiGet('/api/platforms');
    ['search-platform', 'imp-platform', 'rep-platform'].forEach((sid) => {
      const sel = $(sid);
      if (!sel) return;
      data.platforms.forEach((pl) => {
        if (sid === 'imp-platform' && pl.category === 'local_agent') return;
        const opt = el('option', '', pl.name + ' (' + pl.id + ')');
        opt.value = pl.id;
        sel.appendChild(opt);
      });
    });
  }
  async function loadOverview() {
    const data = await apiGet('/api/overview');
    const grid = $('kpi-grid');
    clear(grid);
    [['Threads', data.total_threads], ['Messages', data.total_messages], ['Open Actions', data.open_actions], ['Active Platforms', data.platforms.length]].forEach(([k, v]) => {
      const box = el('div', 'kpi');
      box.appendChild(el('div', 'muted', k));
      box.appendChild(el('div', 'kpi-val', v));
      grid.appendChild(box);
    });
    const plist = $('platform-list');
    clear(plist);
    if (!data.platforms.length) plist.appendChild(el('div', 'muted', 'No indexed messages yet. Use Import or Sync Agent.'));
    data.platforms.forEach((p) => {
      const row = el('div', 'item');
      const head = el('div', 'item-head');
      head.appendChild(el('span', 'pill', p.platform));
      head.appendChild(el('span', '', p.thread_count + ' threads · ' + p.message_count + ' msgs'));
      row.appendChild(head);
      plist.appendChild(row);
    });
    const rlist = $('recent-threads');
    clear(rlist);
    if (!data.recent_threads.length) rlist.appendChild(el('div', 'muted', 'No threads yet.'));
    data.recent_threads.forEach((t) => {
      const row = el('div', 'item');
      const head = el('div', 'item-head');
      head.appendChild(el('span', 'pill', t.platform));
      head.appendChild(el('span', '', t.message_count + ' msgs · ' + (t.last_ts || t.updated_at)));
      row.appendChild(head);
      row.appendChild(el('div', 'item-body', t.title));
      row.addEventListener('click', () => { document.querySelector('[data-view=search]').click(); inspectThread(t.id); });
      rlist.appendChild(row);
    });
  }
  async function loadThreads() {
    const plat = $('search-platform').value;
    const data = await apiGet('/api/threads?platform=' + encodeURIComponent(plat));
    renderResultList(data.threads.map((t) => ({ thread_id: t.id, platform: t.platform, header: t.message_count + ' msgs · ' + (t.last_ts || ''), body: t.title })));
  }
  async function doSearch() {
    const q = $('search-q').value.trim();
    if (!q) { await loadThreads(); return; }
    const plat = $('search-platform').value;
    const data = await apiGet('/api/search?q=' + encodeURIComponent(q) + '&platform=' + encodeURIComponent(plat));
    renderResultList(data.items.map((it) => ({ thread_id: it.thread_id, platform: it.platform, header: it.thread_title + ' · ' + it.sender + ' · ' + it.ts, body: it.content })));
  }
  function renderResultList(rows) {
    const box = $('search-results');
    clear(box);
    if (!rows.length) { box.appendChild(el('div', 'muted', 'No matching threads or messages.')); return; }
    rows.forEach((r) => {
      const row = el('div', 'item');
      const head = el('div', 'item-head');
      head.appendChild(el('span', 'pill', r.platform));
      head.appendChild(el('span', '', r.header));
      row.appendChild(head);
      row.appendChild(el('div', 'item-body', r.body.slice(0, 260)));
      row.addEventListener('click', () => inspectThread(r.thread_id));
      box.appendChild(row);
    });
  }
  async function inspectThread(tid) {
    const data = await apiGet('/api/threads/' + tid);
    const box = $('thread-detail');
    clear(box);
    box.appendChild(el('div', 'item-body', '[' + data.thread.platform + '] ' + data.thread.title));
    data.messages.forEach((m) => {
      const row = el('div', 'item');
      const head = el('div', 'item-head');
      head.appendChild(el('span', 'pill', m.role + ' · ' + m.sender));
      head.appendChild(el('span', '', m.ts || ''));
      row.appendChild(head);
      row.appendChild(el('div', 'item-body', m.content));
      box.appendChild(row);
    });
  }
  async function loadActions() {
    const data = await apiGet('/api/actions?limit=150');
    const grid = $('kanban-grid');
    clear(grid);
    [['open', 'Open'], ['in_progress', 'In Progress'], ['done', 'Done']].forEach(([st, label]) => {
      const col = el('div', 'kanban-col');
      const items = data.actions.filter((a) => a.status === st);
      col.appendChild(el('h2', '', label + ' (' + items.length + ')'));
      items.forEach((a) => {
        const card = el('div', 'item');
        const head = el('div', 'item-head');
        head.appendChild(el('span', 'pill ' + a.kind, '#' + a.id + ' ' + a.kind.toUpperCase()));
        head.appendChild(el('span', '', a.platform));
        card.appendChild(head);
        card.appendChild(el('div', 'item-body', a.summary));
        const btns = el('div', 'action-btns');
        ['open', 'in_progress', 'done'].filter((s) => s !== st).forEach((ns) => {
          const b = el('button', 'mini-btn', '-> ' + ns);
          b.addEventListener('click', async (ev) => { ev.stopPropagation(); await apiPost('/api/actions/' + a.id, { status: ns }); loadActions(); });
          btns.appendChild(b);
        });
        card.appendChild(btns);
        col.appendChild(card);
      });
      grid.appendChild(col);
    });
  }
  $('btn-refresh-overview').addEventListener('click', loadOverview);
  $('btn-search').addEventListener('click', doSearch);
  $('search-q').addEventListener('keydown', (e) => { if (e.key === 'Enter') doSearch(); });
  $('btn-refresh-actions').addEventListener('click', loadActions);
  $('btn-import').addEventListener('click', async () => {
    const st = $('imp-status');
    st.textContent = 'Importing...';
    try {
      const res = await apiPost('/api/import', { platform: $('imp-platform').value, title: $('imp-title').value, text: $('imp-text').value });
      st.textContent = 'Inserted ' + res.inserted + ' (skipped ' + res.skipped + ', actions ' + res.actions_created + ')';
      $('imp-text').value = '';
      loadOverview();
    } catch (err) { st.textContent = 'Error: ' + err.message; }
  });
  $('btn-sync-agent').addEventListener('click', async () => {
    const st = $('sync-status');
    st.textContent = 'Syncing (read-only)...';
    try {
      const res = await apiPost('/api/sync-agent', { agent: $('sync-agent').value, source_path: $('sync-path').value.trim() || null, limit_threads: Number($('sync-limit').value || 50) });
      st.textContent = 'Synced ' + res.inserted + ' new msgs from ' + res.agent + ' (skipped ' + res.skipped + ')';
      loadOverview();
    } catch (err) { st.textContent = 'Error: ' + err.message; }
  });
  $('btn-report').addEventListener('click', async () => {
    const days = $('rep-days').value || 7;
    const plat = $('rep-platform').value;
    const res = await apiGet('/api/report?days=' + encodeURIComponent(days) + '&platform=' + encodeURIComponent(plat));
    $('report-md').textContent = res.markdown;
  });
  (async () => {
    try {
      const h = await apiGet('/api/health');
      $('health-meta').textContent = 'v' + h.version + ' · healthy';
      await loadPlatforms();
      await loadOverview();
    } catch (err) { $('health-meta').textContent = 'Offline: ' + err.message; }
  })();
})();
