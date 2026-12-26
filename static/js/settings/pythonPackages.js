// Python packages card body ("python.packages"): per-scope sandbox venvs, PyPI browser. PyPI text untrusted:
// sanitized server-side, links open new tab.

import { fmtDateTime, fmtDateLong } from '../ui/widgets/fmtTime.js';
import { el } from './kit.js';
import { btn } from '../ui/widgets/dom.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { apiJson } from '../ui/boot/http.js';

const API = '/api/shell/python-packages';

function _sessionId() {
  try { return window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; }
}

function _q() {
  const sid = _sessionId();
  return sid ? `?session_id=${encodeURIComponent(sid)}` : '';
}

/** The card's list read (field search primes it in one batch, lazy.js). */
export function packagesListUrl() {
  return API + _q();
}

function _scopeLabel(key) {
  if (key === 'shared') return 'Shared (this deployment)';
  if (key.startsWith('chat:')) return 'This chat';
  if (key.startsWith('project:')) return 'This project';
  return key;
}

function _specs(text) {
  return String(text || '').split(/[\s,]+/).map(s => s.trim()).filter(Boolean);
}

function _shown(node, on) {
  node.hidden = !on;
  node.style.display = on ? '' : 'none';
}

function _when(ts) {
  if (!ts) return '';
  return fmtDateTime(ts * 1000);
}

/** Card body ({custom} row of 'python.packages'). */
export async function renderPythonPackages(ctx) {
  const root = el('div', { class: 'settings-col pypkg', 'data-pypkg': '' });
  const note = el('div', { class: 'admin-toggle-sub', 'data-pypkg-note': '' });
  const warn = el('div', { class: 'admin-toggle-sub sp-error', role: 'note', 'data-pypkg-warn': '' });
  const msg = el('div', { class: 'admin-toggle-sub', role: 'status', 'aria-live': 'polite', 'data-pypkg-msg': '' });
  const scopeSel = el('select', { class: 'settings-select', 'aria-label': 'Venv', 'data-pypkg-scope': '' });
  const inUse = el('span', { class: 'admin-toggle-sub', 'data-pypkg-inuse': '' });
  const ownWrap = el('div', { class: 'settings-row', hidden: true });
  const own = el('input', { type: 'checkbox', 'data-pypkg-own': '' });
  const inherit = el('input', { type: 'checkbox', 'data-pypkg-inherit': '' });
  ownWrap.append(el('label', { class: 'admin-toggle-sub pypkg-check' }, own, ' Own venv'),
    el('label', { class: 'admin-toggle-sub pypkg-check' }, inherit, ' Inherit shared packages'));
  const list = el('div', { 'data-pypkg-list': '' });
  const addInput = el('input', { type: 'text', class: 'settings-select pypkg-grow', placeholder: 'pandas, requests>=2, numpy==2.1.0',
    'aria-label': 'Packages to install', 'data-pypkg-add': '' });
  const addBtn = btn('Install', 'admin-btn-sm', null, { attrs: { 'data-pypkg-install': '' } });
  const reinstallBtn = btn('Reinstall', 'admin-btn-sm', null, { attrs: { 'data-pypkg-reinstall': '', title: 'Recreate the venv and install the whole list' } });
  const refreshBtn = btn('Refresh', 'admin-btn-sm', null, { attrs: { 'data-pypkg-refresh': '', title: 'Read the installed versions again' } });
  const resetBtn = el('button', { type: 'button', class: 'admin-btn-delete', 'data-pypkg-reset': '',
    title: 'Delete the venv and make it again on the image baseline' }, 'Reset to default');
  const lastRun = el('details', { class: 'pypkg-log', 'data-pypkg-last': '' });
  const history = el('details', { class: 'pypkg-log', 'data-pypkg-history': '' });

  const searchInput = el('input', { type: 'search', class: 'settings-select pypkg-grow', placeholder: 'Search PyPI',
    'aria-label': 'Search PyPI', 'data-pypi-q': '' });
  const searchBtn = btn('Search', 'admin-btn-sm', null, { attrs: { 'data-pypi-search': '' } });
  const results = el('div', { class: 'pypkg-results', 'data-pypi-results': '' });
  const infoPanel = el('div', { class: 'pypkg-info', 'data-pypi-info': '', hidden: true });
  _shown(ownWrap, false);
  _shown(infoPanel, false);

  root.append(
    note, warn,
    el('div', { class: 'settings-row' }, el('label', { class: 'admin-toggle-sub' }, 'Venv '), scopeSel, inUse),
    ownWrap,
    list,
    el('div', { class: 'settings-row' }, addInput, addBtn),
    el('div', { class: 'settings-row' }, reinstallBtn, refreshBtn, resetBtn),
    msg, lastRun, history,
    el('div', { class: 'set-drawer-section-title' }, 'Browse PyPI'),
    el('div', { class: 'settings-row' }, searchInput, searchBtn),
    results, infoPanel,
  );

  let data = null;
  let current = 'shared';
  let poll = null;
  const say = (text, bad = false) => { msg.textContent = text || ''; msg.classList.toggle('sp-error', !!bad); };

  const scopeOf = () => (data?.scopes || []).find(s => s.key === current) || { key: current, packages: [], status: {} };

  function render() {
    if (!data) return;
    note.textContent = (data.sandbox ? '' : 'No sandbox shell (OUTIS_SHELL_SSH_TARGET is not set): packages cannot be installed. ')
      + (data.preinstalled || '');
    warn.textContent = data.installer_warning || '';
    _shown(warn, !!data.installer_warning);
    const keys = (data.scopes || []).map(s => s.key)
      .filter(k => k === 'shared' || k === `chat:${data.chat_id}` || k === `project:${data.project_id}`);
    if (!keys.includes(current)) current = keys.includes(data.active) ? data.active : 'shared';
    scopeSel.replaceChildren(...keys.map(k => el('option', { value: k, selected: k === current || null }, _scopeLabel(k))));
    const sc = scopeOf();
    inUse.textContent = data.chat_id ? `In use in this chat: ${_scopeLabel(data.active).toLowerCase()}`
      + (current !== 'shared' && sc.own && !sc.ready && !sc.running ? ' (own venv not ready yet)' : '') : '';
    _shown(ownWrap, current !== 'shared');
    own.checked = !!sc.own;
    inherit.checked = !!sc.inherit_shared;
    const busy = !!sc.running;
    for (const b of [addBtn, reinstallBtn, refreshBtn, resetBtn]) b.disabled = busy || !data.sandbox || !!ctx.readonly;
    const rows = (sc.packages || []).map(spec => {
      const name = spec.split(/[[<>=!~ ]/)[0].toLowerCase().replace(/[-_.]+/g, '-');
      const st = (sc.status || {})[name] || {};
      const rm = btn('Remove', 'admin-btn-sm', null, { attrs: { 'data-pypkg-remove': spec, disabled: busy || !data.sandbox || null } });
      rm.addEventListener('click', () => go('remove', [spec]));
      return el('tr', { 'data-pypkg-row': name },
        el('td', {}, el('code', {}, spec)),
        el('td', {}, st.version || (busy ? '…' : '–')),
        el('td', { class: st.error ? 'sp-error' : '' }, st.error || (st.version ? 'installed' : '')),
        el('td', {}, rm));
    });
    if (!rows.length) {
      list.replaceChildren(el('div', { class: 'admin-toggle-sub' }, 'No extra packages in this venv.'));
    } else {
      const table = el('table', { class: 'set-table', 'aria-label': 'Packages' },
        el('thead', {}, el('tr', {}, ...['Package', 'Installed', 'Status', ''].map(h => el('th', { scope: 'col' }, h)))),
        el('tbody', {}, ...rows));
      list.replaceChildren(table);
    }
    const lr = sc.last_run;
    lastRun.replaceChildren(el('summary', {}, busy ? `Running: ${sc.running}…`
      : lr ? `Last run: ${lr.action}, ${_when(lr.finished)}${lr.rc ? `, exit ${lr.rc}` : ''}${lr.error ? `, ${lr.error}` : ''}` : 'No run yet'));
    if (lr && lr.log) lastRun.append(el('pre', { class: 'sp-pre pypkg-pre', 'data-pypkg-logtext': '' }, lr.log));
    const hist = (data.history || []).filter(h => h.scope === current).slice(0, 10);
    _shown(history, hist.length > 0);
    history.replaceChildren(el('summary', {}, 'History'),
      ...hist.map(h => el('div', { class: 'admin-toggle-sub' },
        `${_when(h.at)} ${h.action} ${(h.packages || []).join(' ')} by ${h.by || '?'} (${h.origin})${h.rc ? ` exit ${h.rc}` : ''}`)));
    if (busy) schedule(); else stopPoll();
  }

  function stopPoll() { if (poll) { clearTimeout(poll); poll = null; } }
  function schedule() { stopPoll(); poll = setTimeout(() => load().catch(() => {}), 2000); }

  async function load() {
    if (!root.isConnected && data) { stopPoll(); return; }
    data = await apiJson(packagesListUrl());
    render();
  }

  async function go(action, packages = [], extra = {}) {
    say('');
    try {
      data = await apiJson(`${API}/run${_q()}`, {
        method: 'POST',
        body: { action, scope: current, packages, ...extra }
      });
      if (data.started === false) say(data.message || 'A run is already going for this venv.', true);
      else say(action === 'install' ? `Installing ${packages.join(', ')}…` : `${action}…`);
      render();
      schedule();
    } catch (e) { say(errorText(e, 'Not started.'), true); }
  }

  scopeSel.addEventListener('change', () => { current = scopeSel.value; render(); });
  addBtn.addEventListener('click', () => {
    const specs = _specs(addInput.value);
    if (!specs.length) { say('Type a package name.', true); return; }
    go(scopeOf().own || current === 'shared' ? 'install' : 'create', specs).then(() => { addInput.value = ''; });
  });
  addInput.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); addBtn.click(); } });
  reinstallBtn.addEventListener('click', () => go('reinstall'));
  refreshBtn.addEventListener('click', () => go('status'));
  resetBtn.addEventListener('click', async () => {
    const dlg = window.styledDialog?.({
      title: 'Reset to default',
      body: `Delete the ${_scopeLabel(current).toLowerCase()} venv and make it again on the image baseline? Packages installed in it are gone.`,
      buttons: [{ label: 'Cancel', value: null }, { label: 'Clear venv', value: 'keep', kind: 'danger' },
        { label: 'Clear venv and list', value: 'clear', kind: 'danger' }],
    });
    const choice = dlg ? await dlg.done : null;
    if (choice) go('reset', [], { keep_list: choice === 'keep' });
  });
  async function setScope(patch) {
    try {
      data = await apiJson(`${API}/scope${_q()}`, {
        method: 'POST', body: { scope: current, ...patch }
      });
      if (data.started) say('Making the venv…');
      else if (data.message) say(data.message, true);
      render();
      if (data.started) schedule();
    } catch (e) { say(errorText(e, 'Not saved.'), true); }
  }
  own.addEventListener('change', () => setScope({ own: own.checked }));
  inherit.addEventListener('change', () => setScope({ inherit_shared: inherit.checked }));

  async function search() {
    const q = searchInput.value.trim();
    if (!q) return;
    results.replaceChildren(el('div', { class: 'admin-toggle-sub', role: 'status' }, 'Searching…'));
    try {
      const r = await apiJson(`${API}/pypi/search?q=${encodeURIComponent(q)}`);
      if (!r.results.length) {
        results.replaceChildren(el('div', { class: 'admin-toggle-sub' }, r.index ? 'No package matches.' : 'No exact match (the PyPI index list is unavailable).'));
        return;
      }
      results.replaceChildren(...r.results.map(item => {
        const b = el('button', { type: 'button', class: 'pypkg-result', 'data-pypi-result': item.name },
          el('strong', {}, item.name), item.version ? ` ${item.version}` : '', item.summary ? el('span', { class: 'admin-toggle-sub' }, ` ${item.summary}`) : '');
        b.addEventListener('click', () => showInfo(item.name));
        return b;
      }));
    } catch (e) { results.replaceChildren(el('div', { class: 'admin-toggle-sub sp-error' }, errorText(e, 'PyPI search failed.'))); }
  }
  searchBtn.addEventListener('click', search);
  searchInput.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); search(); } });

  let infoSeq = 0;
  async function showInfo(name, version = '') {
    const seq = ++infoSeq;
    _shown(infoPanel, true);
    infoPanel.replaceChildren(el('div', { class: 'admin-toggle-sub', role: 'status' }, 'Loading…'));
    let d;
    try {
      d = await apiJson(`${API}/pypi/info?name=${encodeURIComponent(name)}${version ? `&version=${encodeURIComponent(version)}` : ''}`);
    } catch (e) {
      if (seq !== infoSeq) return;
      infoPanel.replaceChildren(el('div', { class: 'admin-toggle-sub sp-error' }, errorText(e, 'No PyPI data.')));
      return;
    }
    if (seq !== infoSeq) return;
    const verSel = el('select', { class: 'settings-select', 'aria-label': 'Version', 'data-pypi-version': '' },
      el('option', { value: '' }, `Latest (${d.versions[0] || d.version})`),
      ...d.versions.map(v => el('option', { value: v, selected: v === version || null }, v)));
    verSel.addEventListener('change', () => showInfo(d.name, verSel.value));
    const install = btn('Install', 'admin-btn-sm', null, { attrs: { 'data-pypi-install': '', disabled: !data?.sandbox || null } });
    install.addEventListener('click', () => {
      const spec = verSel.value ? `${d.name}==${verSel.value}` : d.name;
      go(scopeOf().own || current === 'shared' ? 'install' : 'create', [spec]);
    });
    const links = (d.links || []).map(l => el('a', { href: l.url, target: '_blank', rel: 'noopener noreferrer nofollow' }, l.label));
    const facts = [
      ['Version', `${d.version}${d.upload_time ? ` (${fmtDateLong(d.upload_time)})` : ''}${d.yanked ? ', yanked' : ''}`],
      ['Author', d.author], ['License', d.license], ['Requires Python', d.requires_python],
    ].filter(([, v]) => v);
    const desc = el('div', { class: 'pypkg-desc', 'data-pypi-desc': '' });
    desc.innerHTML = d.description_html || '';
    desc.querySelectorAll('a').forEach(a => { a.target = '_blank'; a.rel = 'noopener noreferrer nofollow'; });
    infoPanel.replaceChildren(
      el('div', { class: 'settings-row' }, el('strong', { 'data-pypi-name': '' }, d.name), verSel, install),
      d.summary ? el('div', {}, d.summary) : '',
      ...facts.map(([k, v]) => el('div', { class: 'admin-toggle-sub' }, `${k}: ${v}`)),
      links.length ? el('div', { class: 'pypkg-links' }, ...links.flatMap((a, i) => (i ? [' · ', a] : [a]))) : '',
      (d.requires_dist || []).length ? el('details', {}, el('summary', {}, `Dependencies (${d.requires_dist.length})`),
        ...d.requires_dist.map(r => el('div', { class: 'admin-toggle-sub' }, el('code', {}, r)))) : '',
      el('div', { class: 'admin-toggle-sub' }, `Source: ${d.source || 'PyPI (Internet, untrusted)'}`),
      desc,
    );
  }

  try { await load(); } catch (e) { say(errorText(e, 'Python packages could not be loaded.'), true); }
  return root;
}
