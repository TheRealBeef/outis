import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { placeDocDrawer } from './drawer.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import { docEditor } from './editorPort.js';

let _ctx = null;
let _panel = null;
let _escUnreg = null;
let _pendingAnchor = null;
let _threads = [];
let _showResolved = false;

function _when(iso) {
  return fmtDateTime(iso);
}

const _url = (path) => `${_ctx?.apiBase || ''}${path}`;

// ── text index ──────────────────────────────────────────────────
const BLOCK = /^(P|DIV|LI|UL|OL|H[1-6]|TABLE|TR|TD|TH|BLOCKQUOTE|PRE|SECTION|ARTICLE|HEADER|FOOTER|FIGURE|FIGCAPTION|BR|HR)$/;

function _activeSurface() {
  const rich = document.getElementById('doc-email-richbody');
  if (rich && rich.style.display !== 'none' && rich.offsetParent !== null) return { kind: 'rich', el: rich };
  const editor = docEditor();
  if (editor) return { kind: 'text', el: editor };
  return null;
}

function _blockOf(node, root) {
  let n = node.parentNode;
  while (n && n !== root) {
    if (n.nodeType === 1 && BLOCK.test(n.nodeName)) return n;
    n = n.parentNode;
  }
  return root;
}

function _buildIndex(surface) {
  let norm = '';
  const map = [];
  let pendingSpace = false;
  const push = (ch, ref) => {
    if (/\s/.test(ch)) { if (norm.length) pendingSpace = true; return; }
    if (pendingSpace) { norm += ' '; map.push(ref); pendingSpace = false; }
    norm += ch; map.push(ref);
  };
  if (surface.kind === 'text') {
    const v = surface.el.value;
    for (let i = 0; i < v.length; i++) push(v[i], { i });
    return { norm, map };
  }
  const walker = document.createTreeWalker(surface.el, NodeFilter.SHOW_TEXT);
  let prevBlock = null;
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const block = _blockOf(node, surface.el);
    if (prevBlock && block !== prevBlock && norm.length) pendingSpace = true;
    prevBlock = block;
    const t = node.nodeValue;
    for (let i = 0; i < t.length; i++) push(t[i], { node, i });
  }
  return { norm, map };
}

function _normalize(s) { return String(s || '').replace(/\s+/g, ' ').trim(); }

function captureSelection() {
  const surface = _activeSurface();
  if (!surface) return null;
  let quote = '';
  let startRef = null;
  if (surface.kind === 'text') {
    const { selectionStart: s, selectionEnd: e, value } = surface.el;
    if (e > s) { quote = value.slice(s, e); startRef = { i: s }; }
  } else {
    const sel = window.getSelection();
    if (sel && sel.rangeCount && !sel.isCollapsed && surface.el.contains(sel.anchorNode)) {
      quote = sel.toString();
      const r = sel.getRangeAt(0);
      startRef = { node: r.startContainer, i: r.startOffset };
    }
  }
  quote = _normalize(quote).slice(0, 500);
  if (!quote) return null;
  const { norm, map } = _buildIndex(surface);
  let offset = norm.indexOf(quote);
  if (startRef) {
    const idx = map.findIndex((m) => (surface.kind === 'text' ? m.i >= startRef.i : (m.node === startRef.node && m.i >= startRef.i)));
    if (idx >= 0) {
      const near = norm.indexOf(quote, Math.max(0, idx - 2));
      if (near >= 0) offset = near;
    }
  }
  return { quote, offset: offset >= 0 ? offset : null };
}

function revealQuote(quote, anchorStart) {
  const surface = _activeSurface();
  if (!surface || !quote) return false;
  const q = _normalize(quote);
  const { norm, map } = _buildIndex(surface);
  let best = -1;
  for (let at = norm.indexOf(q); at !== -1; at = norm.indexOf(q, at + 1)) {
    if (best === -1 || Math.abs(at - (anchorStart ?? 0)) < Math.abs(best - (anchorStart ?? 0))) best = at;
  }
  if (best === -1) return false;
  const a = map[best];
  const b = map[best + q.length - 1];
  if (surface.kind === 'text') {
    surface.el.focus();
    surface.el.setSelectionRange(a.i, b.i + 1);
    surface.el.reveal(a.i);
  } else {
    const range = document.createRange();
    range.setStart(a.node, a.i);
    range.setEnd(b.node, b.i + 1);
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
    (a.node.parentElement || surface.el).scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
  return true;
}

// ── panel ───────────────────────────────────────────────────────
function _ensurePanel() {
  if (_panel && document.body.contains(_panel)) return _panel;
  _panel = document.createElement('div');
  _panel.id = 'doc-comments-panel';
  _panel.className = 'doc-version-panel doc-comments-panel hidden';
  _panel.setAttribute('role', 'complementary');
  _panel.setAttribute('aria-label', 'Comments');
  _panel.innerHTML = `
    <div class="doc-version-header">
      <span>Comments</span>
      <span class="doc-comments-head-actions">
        <button type="button" class="doc-action-icon-btn" data-act="share" title="Share">
          ${icon('share-2', { size: 14 })}
        </button>
        <button type="button" class="doc-action-icon-btn" data-act="close" title="Close">
          ${icon('x', { size: 14 })}
        </button>
      </span>
    </div>
    <div class="doc-comments-new">
      <div class="doc-comments-quote" data-role="quote" hidden></div>
      <textarea data-role="body" rows="3" maxlength="4000" placeholder="Add a comment (select text in the document first to anchor it)"></textarea>
      <div class="doc-comments-row">
        <button type="button" class="doc-comments-link" data-act="use-selection">Use selection</button>
        <button type="button" class="confirm-btn confirm-btn-primary" data-act="add">Comment</button>
      </div>
    </div>
    <div class="doc-version-list doc-comments-list" data-role="list"></div>`;
  document.body.appendChild(_panel);
  _panel.addEventListener('click', _onPanelClick);
  _panel.addEventListener('keydown', (ev) => {
    const input = ev.target.closest?.('input[data-role="reply"]');
    if (!input || ev.key !== 'Enter' || ev.shiftKey || ev.isComposing) return;
    ev.preventDefault();
    const btn = _panel.querySelector(`[data-act="reply"][data-id="${CSS.escape(input.dataset.id || '')}"]`);
    btn?.click();
  });
  return _panel;
}

function _setPendingAnchor(anchor) {
  _pendingAnchor = anchor;
  const box = _panel?.querySelector('[data-role="quote"]');
  if (!box) return;
  if (anchor) {
    box.hidden = false;
    box.innerHTML = `<span>${esc(anchor.quote)}</span><button type="button" class="doc-comments-link" data-act="clear-quote" aria-label="Remove quote">${CLOSE_ICON}</button>`;
  } else {
    box.hidden = true;
    box.textContent = '';
  }
}

function _threadHtml(t) {
  const kind = t.author_kind === 'guest' ? '<span class="doc-comments-badge">guest</span>'
    : t.author_kind === 'agent' ? '<span class="doc-comments-badge">assistant</span>' : '';
  const quote = t.quote
    ? `<button type="button" class="doc-comments-quote doc-comments-quote-btn" data-act="reveal" data-id="${esc(t.id)}" title="${t.orphaned ? 'This text is no longer in the document' : 'Show in document'}">${esc(t.quote)}</button>` : '';
  const replies = (t.replies || []).map((r) => `
      <div class="doc-comments-reply">
        <div class="doc-comments-meta"><strong>${esc(r.author || 'You')}</strong>${r.author_kind === 'guest' ? '<span class="doc-comments-badge">guest</span>' : r.author_kind === 'agent' ? '<span class="doc-comments-badge">assistant</span>' : ''}<span>${esc(_when(r.created_at))}</span>
          <button type="button" class="doc-comments-link" data-act="delete" data-id="${esc(r.id)}">Delete</button></div>
        <div class="doc-comments-body">${esc(r.body)}</div>
      </div>`).join('');
  const resolved = t.status === 'resolved';
  return `
    <div class="doc-version-item doc-comments-thread${resolved ? ' is-resolved' : ''}" data-thread="${esc(t.id)}">
      ${quote}
      <div class="doc-comments-meta"><strong>${esc(t.author || 'You')}</strong>${kind}<span>${esc(_when(t.created_at))}</span></div>
      <div class="doc-comments-body">${esc(t.body)}</div>
      ${replies}
      <div class="doc-comments-row">
        <input type="text" data-role="reply" data-id="${esc(t.id)}" maxlength="4000" placeholder="Reply">
        <button type="button" class="doc-comments-link" data-act="reply" data-id="${esc(t.id)}">Reply</button>
      </div>
      <div class="doc-comments-row doc-comments-actions">
        <button type="button" class="doc-comments-link" data-act="${resolved ? 'reopen' : 'resolve'}" data-id="${esc(t.id)}">${resolved ? 'Reopen' : 'Resolve'}</button>
        <button type="button" class="doc-comments-link" data-act="delete" data-id="${esc(t.id)}">Delete</button>
      </div>
    </div>`;
}

function _render() {
  const list = _panel?.querySelector('[data-role="list"]');
  if (!list) return;
  const open = _threads.filter((t) => t.status === 'open' && !t.orphaned);
  const orphaned = _threads.filter((t) => t.status === 'open' && t.orphaned);
  const resolved = _threads.filter((t) => t.status === 'resolved');
  let out = open.map(_threadHtml).join('') || emptyHtml({ text: 'No open comments.', compact: true });
  if (orphaned.length) {
    out += `<div class="doc-comments-section">Detached (text changed)</div>${orphaned.map(_threadHtml).join('')}`;
  }
  if (resolved.length) {
    out += `<button type="button" class="doc-comments-link doc-comments-section" data-act="toggle-resolved">${_showResolved ? 'Hide' : 'Show'} resolved (${resolved.length})</button>`;
    if (_showResolved) out += resolved.map(_threadHtml).join('');
  }
  list.innerHTML = out;
}

let _refreshSeq = 0;

async function refresh() {
  const docId = _ctx?.getDocId();
  const seq = ++_refreshSeq;
  if (!docId) { _threads = []; _render(); _updateCount(0); return; }
  let threads = [];
  let openCount = 0;
  try {
    const j = await apiJson(_url(`/api/document/${encodeURIComponent(docId)}/comments`));
    threads = j.threads || [];
    openCount = j.open || 0;
  } catch (err) {
    threads = [];
  }
  if (seq !== _refreshSeq || _ctx?.getDocId() !== docId) return;
  _threads = threads;
  _updateCount(openCount);
  _render();
}

function _updateCount(n) {
  const badge = document.getElementById('doc-footer-comments-count');
  if (badge) { badge.textContent = n ? String(n) : ''; badge.hidden = !n; }
}

async function _onPanelClick(ev) {
  const btn = ev.target.closest('[data-act]');
  if (!btn || !_panel.contains(btn)) return;
  const act = btn.dataset.act;
  const id = btn.dataset.id;
  const docId = _ctx?.getDocId();
  const base = docId ? `/api/document/${encodeURIComponent(docId)}/comments` : '';
  const ui = _ctx?.ui;
  try {
    if (act === 'close') return close();
    if (act === 'share') return openShareDialog();
    if (act === 'use-selection') {
      const a = captureSelection();
      if (!a) { ui?.showToast?.('Select some text in the document first'); return; }
      return _setPendingAnchor(a);
    }
    if (act === 'clear-quote') return _setPendingAnchor(null);
    if (act === 'toggle-resolved') { _showResolved = !_showResolved; return _render(); }
    if (act === 'reveal') {
      const t = _threads.find((x) => x.id === id);
      if (t && !revealQuote(t.quote, t.anchor_start)) ui?.showToast?.('That text is no longer in the document');
      return;
    }
    if (!docId) return;
    if (act === 'add') {
      const ta = _panel.querySelector('[data-role="body"]');
      const body = ta.value.trim();
      if (!body) return;
      if (_pendingAnchor) await _ctx.saveDocument?.({ silent: true });
      await apiJson(_url(base), { method: 'POST', body: { body, quote: _pendingAnchor?.quote || '', offset: _pendingAnchor?.offset ?? null } });
      ta.value = '';
      _setPendingAnchor(null);
    } else if (act === 'reply') {
      const input = _panel.querySelector(`input[data-role="reply"][data-id="${CSS.escape(id)}"]`);
      const body = (input?.value || '').trim();
      if (!body) return;
      await apiJson(_url(base), { method: 'POST', body: { body, parent_id: id } });
    } else if (act === 'resolve' || act === 'reopen') {
      await apiJson(_url(`${base}/${encodeURIComponent(id)}`), { method: 'PATCH', body: { status: act === 'resolve' ? 'resolved' : 'open' } });
    } else if (act === 'delete') {
      const ok = ui?.styledConfirm ? await ui.styledConfirm('Delete this comment?', { confirmText: 'Delete', danger: true, title: 'Delete comment' }) : true;
      if (!ok) return;
      await apiJson(_url(`${base}/${encodeURIComponent(id)}`), { method: 'DELETE' });
    } else {
      return;
    }
    await refresh();
  } catch (err) {
    ui?.showError?.(`Comment action failed: ${err.message || err}`);
  }
}

function _syncEsc() {
  if (_escUnreg) return;
  _escUnreg = registerEscapeLayer(() => { _escUnreg = null; close(); }, () => isOpen());
}

export function isOpen() { return !!_panel && !_panel.classList.contains('hidden'); }

export async function open({ withSelection = true } = {}) {
  const sel = withSelection ? captureSelection() : null;
  const panel = _ensurePanel();
  placeDocDrawer(panel);
  panel.style.zIndex = String(topPortalZ());
  panel.classList.remove('hidden');
  _setPendingAnchor(sel);
  _syncEsc();
  await refresh();
  panel.querySelector('[data-role="body"]')?.focus();
}

export function close() {
  if (_panel) _panel.classList.add('hidden');
  if (_escUnreg) { const u = _escUnreg; _escUnreg = null; u(); }
}

export function toggle() { return isOpen() ? close() : open(); }

// ── share dialog ────────────────────────────────────────────────
export async function openShareDialog() {
  const docId = _ctx?.getDocId();
  if (!docId) return;
  const dlg = styledDialog({
    id: 'doc-share-overlay', title: 'Share read-only', titleId: 'doc-share-title', portal: true,
    classes: { overlay: 'modal doc-conflict-overlay', box: 'modal-content doc-share-dialog', body: 'doc-share-body' },
    body: `
        <p class="doc-share-hint">Anyone with a link can read this document (no sign-in). Comment links also let them add comments with a name. Links can be revoked at any time.</p>
        <div class="doc-comments-row">
          <select data-role="mode" aria-label="Access"><option value="view">Can view</option><option value="comment">Can comment</option></select>
          <select data-role="expiry" aria-label="Expires"><option value="">Never expires</option><option value="1">1 day</option><option value="7">7 days</option><option value="30">30 days</option><option value="365">1 year</option></select>
          <button type="button" class="confirm-btn confirm-btn-primary" data-act="create">Create link</button>
        </div>
        <div class="doc-share-new" data-role="new" hidden></div>
        <div class="doc-share-list" data-role="links"></div>`,
    buttons: [{ label: 'Close', className: 'doc-share-close', attrs: { 'data-act': 'close' } }],
    focus: '[data-act="create"]',
  });
  const root = dlg.box;
  const base = `/api/document/${encodeURIComponent(docId)}/share-links`;
  const linksBox = root.querySelector('[data-role="links"]');
  const loadLinks = async () => {
    try {
      const { links = [] } = await apiJson(_url(base));
      linksBox.innerHTML = links.length ? links.map((l) => {
        const state = l.revoked ? 'revoked' : l.expired ? 'expired' : 'active';
        return `<div class="doc-share-item" data-state="${state}">
          <span>${l.mode === 'comment' ? 'Can comment' : 'Can view'} · ${state}${l.expires_at ? ` · until ${esc(_when(l.expires_at))}` : ''}${l.last_used_at ? ` · last opened ${esc(_when(l.last_used_at))}` : ''}</span>
          ${state === 'active' ? `<button type="button" class="doc-comments-link" data-act="revoke" data-id="${esc(l.id)}">Revoke</button>` : ''}
        </div>`;
      }).join('') : emptyHtml({ text: 'No links yet.', compact: true });
    } catch (err) {
      linksBox.innerHTML = errorHtml({ text: friendlyError(err, "Couldn't load the links."), compact: true });
    }
  };
  root.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('[data-act]');
    if (!btn) return;
    const act = btn.dataset.act;
    try {
      if (act === 'create') {
        const mode = root.querySelector('[data-role="mode"]').value;
        const exp = root.querySelector('[data-role="expiry"]').value;
        const j = await apiJson(_url(base), { method: 'POST', body: { mode, expires_days: exp ? Number(exp) : null } });
        const url = new URL(j.path, window.location.origin).toString();
        const box = root.querySelector('[data-role="new"]');
        box.hidden = false;
        box.innerHTML = `<div class="doc-share-hint">Copy this link now; it is shown only once.</div>
          <div class="doc-comments-row"><input type="text" readonly data-role="url" aria-label="Share link"><button type="button" class="confirm-btn" data-act="copy">Copy</button></div>`;
        box.querySelector('[data-role="url"]').value = url;
        await loadLinks();
      } else if (act === 'copy') {
        const input = root.querySelector('[data-role="url"]');
        try { await copyText(input.value); _ctx?.ui?.showToast?.('Link copied'); }
        catch { input.select(); _ctx?.ui?.showToast?.('Copy failed: select the link and copy it'); }
      } else if (act === 'revoke') {
        await apiJson(_url(`${base}/${encodeURIComponent(btn.dataset.id)}`), { method: 'DELETE' });
        await loadLinks();
      }
    } catch (err) {
      _ctx?.ui?.showError?.(`Share failed: ${err.message || err}`);
    }
  });
  await loadLinks();
}

// ── wiring ──────────────────────────────────────────────────────
export function init(ctx) {
  _ctx = ctx;
}

export function onDocChanged() {
  if (isOpen()) refresh();
  else if (_ctx?.getDocId()) {
    const docId = _ctx.getDocId();
    apiJson(_url(`/api/document/${encodeURIComponent(docId)}/comments`))
      .then((j) => { if (_ctx.getDocId() === docId) _updateCount(j.open || 0); })
      .catch(() => _updateCount(0));
  } else {
    _updateCount(0);
  }
}

export default { init, open, close, toggle, isOpen, refresh, onDocChanged, openShareDialog, captureSelection, revealQuote };
