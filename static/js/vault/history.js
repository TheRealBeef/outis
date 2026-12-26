import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import { emptyHtml, errorHtml, loadingHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson, detailText } from '../ui/boot/http.js';

const API = '/api/vault';

export const HISTORY_ICON = icon('file-clock', { size: 15 });

const AUTHOR = { user: 'You', agent: 'Agent', external: 'Outside', system: 'System', improve: 'Improve' };
const OP = {
  create: 'created', write: 'edited', move: 'moved', delete: 'deleted', restore: 'restored',
  undo: 'undone', external: 'edited outside', baseline: 'earlier text',
  checked: 'checked (trusted)', unchecked: 'unchecked',
};

function _error(msg) { try { (window.uiModule?.showError || window.uiModule?.showToast)?.(msg); } catch (_) { /* no toast */ } }

function _when(ts) {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts || '';
  return fmtDateTime(d);
}

function _body(text) {
  const m = /^---\r?\n[\s\S]*?\r?\n---\r?\n?/.exec(String(text || ''));
  return m ? text.slice(m[0].length) : String(text || '');
}

const _get = (path) => apiJson(API + path);

async function _restore(id, v, hash) {
  try {
    return await apiJson(API + '/restore', { method: 'POST', body: { id, v, hash }, fallback: 'Restore failed' });
  } catch (e) {
    if (e.status === 409) e.message = detailText(e.data, 'The page changed meanwhile; reload it first.');
    throw e;
  }
}

/** Wire History button. `flush()` saves; `reopen(path)` reloads after restore. `host`: the History tab
 * body (pageTabs.js; the button then hides, `onClose` leaves the tab). Returns {open, close} or null. */
export function mountHistory(el, ctl, { flush, reopen, host = null, onClose = null }) {
  const btn = el.querySelector('.vault-ed-history-toggle');
  const main = el.querySelector('.vault-ed-main');
  if (!btn || !main) return null;
  if (ctl.readOnly || !ctl.page?.id) { btn.hidden = true; return null; }
  if (host) btn.hidden = true;
  const panel = document.createElement('aside');
  panel.className = 'vault-ed-history hidden';
  panel.setAttribute('aria-label', 'Page history');
  (host || main).appendChild(panel);
  let versions = [];
  let selected = null;

  const close = () => {
    if (host && onClose) { onClose(); return; }
    panel.classList.add('hidden');
    el.classList.remove('vault-history-open');
    btn.setAttribute('aria-pressed', 'false');
  };
  const open = async () => {
    if (!host) el.classList.toggle('vault-history-overlay', el.getBoundingClientRect().width < 620);
    panel.classList.remove('hidden');
    if (!host) el.classList.add('vault-history-open');
    btn.setAttribute('aria-pressed', 'true');
    await load();
  };
  btn.setAttribute('aria-pressed', 'false');
  btn.addEventListener('click', () => (panel.classList.contains('hidden') ? open() : close()));

  async function load() {
    selected = null;
    panel.innerHTML = '<div class="vault-hist-head"><h5>History</h5>'
      + '<button type="button" class="vault-hist-close doc-action-icon-btn" aria-label="Close history" title="Close">' + CLOSE_ICON + '</button></div>'
      + `<ul class="vault-hist-list"><li class="lib-empty-row">${loadingHtml()}</li></ul><div class="vault-hist-detail"></div>`;
    const list = panel.querySelector('.vault-hist-list');
    try {
      if (flush) await flush();
      const data = await _get('/history?' + new URLSearchParams({ id: ctl.page.id }));
      versions = data.versions || [];
    } catch (err) {
      list.innerHTML = `<li class="lib-empty-row">${errorHtml({ text: friendlyError(err, "Couldn't load the history."), compact: true })}</li>`;
      return;
    }
    if (!versions.length) {
      list.innerHTML = emptyHtml({ text: 'No earlier versions yet. Every change from now on is kept.', compact: true, li: true });
      return;
    }
    const now = versions.find(v => v.current);
    const reason = (v) => {
      const m = /^restored version (\d+)$/.exec(v.reason || '');
      const from = m && versions.find(x => x.v === Number(m[1]));
      return m ? (from ? `the version from ${_when(from.ts)}` : 'an older version') : (v.reason || '');
    };
    const counts = (v) => {
      if (v.added == null && v.removed == null) return '';
      const a = Number(v.added) || 0;
      const r = Number(v.removed) || 0;
      if (!a && !r) return '';
      return `<span class="vault-hist-count" title="${a} line${a === 1 ? '' : 's'} added, ${r} removed">${a ? `<span class="sp-diff-stat-add">+${a}</span>` : ''}${r ? `<span class="sp-diff-stat-del">−${r}</span>` : ''}</span>`;
    };
    list.innerHTML = versions.map(v => {
      const sub = `${_when(v.ts)}${v.prev_path ? ` · from ${v.prev_path}` : ''}${reason(v) ? ` · ${reason(v)}` : ''}`;
      return `<li class="vault-hist-item${v === now ? ' vault-hist-current' : ''}" data-v="${v.v}" tabindex="0" role="button">
        <span class="vault-hist-line"><span class="vault-hist-badge vault-hist-${_esc(v.author)}">${_esc(AUTHOR[v.author] || v.author)}</span>
        <span class="vault-hist-op">${_esc(OP[v.op] || v.op)}</span>${counts(v)}${v === now ? '<span class="vault-hist-now">current</span>' : ''}</span>
        <span class="vault-hist-sub" title="${_esc(sub)}"><time datetime="${_esc(v.ts)}">${_esc(_when(v.ts))}</time>${v.prev_path ? ` · from ${_esc(v.prev_path)}` : ''}${reason(v) ? ` · ${_esc(reason(v))}` : ''}</span>
      </li>`;
    }).join('');
  }

  async function show(v) {
    selected = v;
    panel.querySelectorAll('.vault-hist-item').forEach(li => li.classList.toggle('active', Number(li.dataset.v) === v));
    const detail = panel.querySelector('.vault-hist-detail');
    detail.innerHTML = loadingHtml();
    let ver;
    try { ver = await _get('/version?' + new URLSearchParams({ id: ctl.page.id, v })); } catch (err) {
      detail.innerHTML = errorHtml({ text: friendlyError(err, "Couldn't load this version."), compact: true });
      return;
    }
    if (selected !== v) return;
    const current = ctl.view ? ctl.view.state.doc.toString() : '';
    const meta = versions.find(x => x.v === v) || {};
    if (meta.current) {
      detail.innerHTML = '<div class="vault-hist-detail-head"><span>This is the current text.</span></div>';
      return;
    }
    detail.innerHTML = `<div class="vault-hist-detail-head"><span>Restoring this version changes the text like this:</span>
      <button type="button" class="confirm-btn confirm-btn-primary vault-hist-restore">Restore</button></div>`;
    detail.appendChild(renderLineDiff(current, _body(ver.text), { label: 'Changes if this version is restored' }));
  }

  async function restore(v) {
    const button = panel.querySelector('.vault-hist-restore');
    const label = button?.textContent;
    if (button) { button.disabled = true; button.textContent = 'Restoring…'; }
    const meta = versions.find(x => x.v === v) || {};
    const before = versions.find(x => x.current);
    try {
      if (flush) await flush();
      const data = await _restore(ctl.page.id, v, ctl.hash);
      const next = await _reopenWithHistory(data.path);
      if (!before || before.v === v) {
        window.uiModule?.showToast?.(`Restored the version from ${_when(meta.ts)}. The text before it is kept as a version too.`);
        return;
      }
      window.uiModule?.undoToastFor?.(`Restored the version from ${_when(meta.ts)}. The text before it is kept as a version too.`, async () => {
          try {
            const back = await _restore(data.id || ctl.page.id, before.v, next?.hash || data.hash);
            await _reopenWithHistory(back.path);
            window.uiModule?.showToast?.('Restore undone');
          } catch (err) { _error(err.message || 'Undo failed'); }
        });
    } catch (err) {
      _error(err.message || 'Restore failed');
    } finally {
      if (button?.isConnected) { button.disabled = false; button.textContent = label; }
    }
  }

  async function _reopenWithHistory(path) {
    const next = await reopen(path);
    if (next?.showTab) { next.showTab('history'); return next; }
    const toggle = next?.el?.querySelector('.vault-ed-history-toggle');
    if (toggle && !toggle.hidden && toggle.getAttribute('aria-pressed') !== 'true') toggle.click();
    return next;
  }

  panel.addEventListener('click', (e) => {
    if (e.target.closest('.vault-hist-close')) { close(); return; }
    if (e.target.closest('.vault-hist-restore')) { if (selected != null) restore(selected); return; }
    const li = e.target.closest('.vault-hist-item');
    if (li) show(Number(li.dataset.v));
  });
  panel.addEventListener('keydown', (e) => {
    const li = e.target.closest('.vault-hist-item');
    if (li && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); show(Number(li.dataset.v)); }
  });
  return { open, close: () => { panel.classList.add('hidden'); btn.setAttribute('aria-pressed', 'false'); } };
}

export default { mountHistory, HISTORY_ICON };
