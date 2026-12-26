import { mdToHtml, renderMermaid } from '../ui/widgets/markdown.js';
import { appendBeforeTail } from './tail.js';
import { fmtDateTime, fmtWhen } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { copyText } from '../ui/widgets/clipboard.js';
import { clamp } from '../ui/widgets/placement.js';

const API = '/api/session/';

function _sid() {
  return window.sessionModule?.getCurrentSessionId?.() || '';
}

/** Summary text minus model-facing header/framing. */
export function summaryBody(text) {
  let t = String(text || '').trim();
  if (t.startsWith('[Conversation summary')) t = t.includes('\n') ? t.slice(t.indexOf('\n') + 1) : '';
  t = t.trim();
  if (t.startsWith('REFERENCE ONLY:')) t = t.includes('\n') ? t.slice(t.indexOf('\n') + 1) : '';
  return t.trim().replace(/^(?:#{1,3}\s*)?Conversation Summary\s*/i, '').trim();
}

function _button(label, cls, onClick) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'confirm-btn ' + (cls || 'confirm-btn-secondary');
  b.textContent = label;
  b.addEventListener('click', (e) => { e.stopPropagation(); onClick(b); });
  return b;
}

function _render(el, text) {
  el.innerHTML = mdToHtml(text || '');
  renderMermaid(el);
}

/** Inline textarea editor; resolves saved text or null. */
function _editInline(host, view, text, save) {
  const wrap = document.createElement('div');
  wrap.className = 'summary-edit';
  const area = document.createElement('textarea');
  area.className = 'styled-prompt-input summary-edit-area';
  area.value = text;
  area.rows = clamp(text.split('\n').length + 1, 8, 24);
  const row = document.createElement('div');
  row.className = 'summary-actions';
  const done = () => { wrap.remove(); view.hidden = false; };
  row.append(
    _button('Save', 'confirm-btn-primary', async (b) => {
      b.disabled = true;
      try {
        const saved = await save(area.value);
        done();
        _render(view, saved);
      } catch (err) {
        window.uiModule?.showToast?.(err.message);
        b.disabled = false;
      }
    }),
    _button('Cancel', 'confirm-btn-secondary', done),
  );
  wrap.append(area, row);
  view.hidden = true;
  host.insertBefore(wrap, view.nextSibling);
  area.focus();
}

// ── the pinned recap card ───────────────────────────────────────

function _cardHost() {
  return document.getElementById('chat-history');
}

export function clearRecapCard() {
  document.getElementById('recap-card')?.remove();
}

function _recapTitle(text) {
  const m = String(text || '').match(/^#{1,3}\s*Recap:\s*(.+)$/m);
  return m ? m[1].trim() : 'Recap';
}

function _drawCard(draft, { busy = false } = {}) {
  clearRecapCard();
  const box = _cardHost();
  if (!box) return null;
  const card = document.createElement('section');
  card.id = 'recap-card';
  card.className = 'recap-card';
  card.setAttribute('aria-label', 'Recap of this chat');
  const head = document.createElement('div');
  head.className = 'recap-head';
  const label = document.createElement('span');
  label.className = 'recap-label';
  label.textContent = 'Recap';
  const title = document.createElement('span');
  title.className = 'recap-title';
  title.textContent = busy ? 'Writing a recap of this chat…' : _recapTitle(draft.content);
  head.append(label, title);
  card.appendChild(head);
  if (busy) {
    box.parentNode.insertBefore(card, box);
    return card;
  }
  const body = document.createElement('div');
  body.className = 'recap-body markdown-body';
  _render(body, draft.content.replace(/^#{1,3}\s*Recap:.*\n?/m, ''));
  const actions = document.createElement('div');
  actions.className = 'summary-actions';
  const toggle = _button('Collapse', 'confirm-btn-secondary', (b) => {
    card.classList.toggle('collapsed');
    b.textContent = card.classList.contains('collapsed') ? 'Expand' : 'Collapse';
  });
  actions.append(
    _button('Use as context', 'confirm-btn-primary', async (b) => {
      b.disabled = true;
      try {
        const sid = draft.session_id;
        const out = await apiJson(`${API}${encodeURIComponent(sid)}/summaries/${encodeURIComponent(draft.id)}/use`, { method: 'POST' });
        clearRecapCard();
        window.uiModule?.showToast?.(`Recap in use: ${out.summarized} earlier messages archived`);
        if (window.sessionModule?.selectSession) await window.sessionModule.selectSession(sid);
      } catch (err) {
        window.uiModule?.showToast?.(err.message);
        b.disabled = false;
      }
    }),
    _button('Edit', 'confirm-btn-secondary', () => {
      _editInline(card, body, draft.content, async (text) => {
        const out = await apiJson(`${API}${encodeURIComponent(draft.session_id)}/summaries/${encodeURIComponent(draft.id)}`, { method: 'PUT', body: { content: text } });
        draft.content = out.summary.content;
        title.textContent = _recapTitle(draft.content);
        return draft.content.replace(/^#{1,3}\s*Recap:.*\n?/m, '');
      });
    }),
    toggle,
    _button('Dismiss', 'confirm-btn-secondary', async () => {
      try {
        await apiJson(`${API}${encodeURIComponent(draft.session_id)}/summaries/${encodeURIComponent(draft.id)}/dismiss`, { method: 'POST' });
      } catch (_) { /* already gone */ }
      clearRecapCard();
    }),
  );
  card.append(body, actions);
  box.parentNode.insertBefore(card, box);
  return card;
}

/** Show chat's open recap card, if any. */
export async function refreshRecapCard(sid = _sid()) {
  clearRecapCard();
  if (!sid) return;
  try {
    const data = await apiJson(`${API}${encodeURIComponent(sid)}/summaries`);
    if (data.draft && _sid() === sid) _drawCard(data.draft);
  } catch (_) { /* no card */ }
}

/** /recap [focus]: write recap card for current chat. */
export async function runRecap(sid, focus = '') {
  _drawCard({}, { busy: true });
  try {
    const out = await apiJson(`${API}${encodeURIComponent(sid)}/recap`, { body: { focus } });
    if (_sid() === sid) _drawCard(out.draft);
    return true;
  } catch (err) {
    clearRecapCard();
    throw err;
  }
}

// ── the in-chat marker for compacted turns ──────────────────────

const _MODE_TEXT = { recap: 'Recap in use', manual: 'Context compacted', auto: 'Context summarized' };
const _KIND_TEXT = { auto: 'Auto', manual: 'Manual', recap: 'Recap' };


/** 98123 -> "98.1k", 950 -> "950". */
export function formatTokens(n) {
  const v = Math.max(0, Number(n) || 0);
  if (v >= 1e6) return `${(v / 1e6).toFixed(v >= 1e7 ? 0 : 1)}M`;
  if (v >= 1000) return `${(v / 1000).toFixed(v >= 1e5 ? 0 : 1)}k`;
  return String(Math.round(v));
}

function _pct(tokens, window) {
  return window ? Math.round((Number(tokens) || 0) * 100 / window) : null;
}

/** Compaction time: today's time, else date and time. */
export function formatWhen(iso, now = new Date()) {
  return fmtWhen(iso, { now });
}

/** Marker row label parts (pure). */
export function compactionLabel(stats = {}, now = new Date()) {
  const s = stats || {};
  const kind = _KIND_TEXT[s.kind] || 'Auto';
  const before = Number(s.tokens_before || 0), after = Number(s.tokens_after || 0);
  const pb = _pct(before, s.window), pa = _pct(after, s.window);
  const folded = Number(s.folded || 0);
  return {
    title: s.kind === 'recap' ? 'Recap used as context' : 'Context compacted',
    kind,
    when: formatWhen(s.at, now),
    folded: folded ? `${folded} message${folded === 1 ? '' : 's'} folded` : '',
    tokens: before || after ? `${formatTokens(before)} → ${formatTokens(after)} tokens`
      + (pb !== null ? ` (${pb}% → ${pa}%)` : '') : '',
  };
}

/** Expanded figures, one per line (pure). */
export function compactionDetails(stats = {}) {
  const s = stats || {};
  const lines = [];
  const at = new Date(s.at || '');
  const kind = _KIND_TEXT[s.kind] || 'Auto';
  lines.push(`${kind} compaction` + (Number.isNaN(at.getTime()) ? '' : ` · ${fmtDateTime(at, { weekday: 'short' })}`));
  if (s.messages_before || s.folded) {
    lines.push(`Messages: ${s.messages_before || 0} → ${s.messages_after || 0} (${s.folded || 0} folded into the summary)`);
  }
  if (s.tokens_before || s.tokens_after) {
    const pb = _pct(s.tokens_before, s.window), pa = _pct(s.tokens_after, s.window);
    lines.push(`Tokens: ${formatTokens(s.tokens_before)} → ${formatTokens(s.tokens_after)}`
      + (s.window ? ` of a ${formatTokens(s.window)} window (${pb}% → ${pa}%)` : ''));
  }
  if (s.history_file) lines.push(`Compacted from the saved history ${s.history_file} (the summary model failed on the chat itself)`);
  if (s.model) lines.push(`Written by ${s.model}`);
  return lines;
}

function _statsBlock(stats) {
  const box = document.createElement('div');
  box.className = 'compaction-stats';
  for (const line of compactionDetails(stats)) {
    const row = document.createElement('div');
    row.textContent = line;
    box.appendChild(row);
  }
  return box;
}

const _COPY_SVG = icon('copy', { size: 12 });
const _FOLD_SVG = icon('minimize-2', { size: 12, cls: 'compaction-icon' });
const _CHEVRON_SVG = icon('chevron-down', { size: 10, cls: 'compaction-chevron' });

function _copyButton(getText) {
  const b = _button('Copy', 'confirm-btn-secondary', async () => {
    try {
      if (window.uiModule?.copyToClipboard) await window.uiModule.copyToClipboard(getText());
      else await copyText(getText());
      window.uiModule?.showToast?.('Handoff copied');
    } catch (_) { window.uiModule?.showToast?.('Could not copy'); }
  });
  b.classList.add('compaction-copy');
  b.innerHTML = `${_COPY_SVG}<span>Copy</span>`;
  b.setAttribute('aria-label', 'Copy the handoff document');
  return b;
}

/** Archived turns a summary replaced, read-only. */
function _foldedButton(originals, summaryId, sid) {
  const show = 'Show folded messages', hide = 'Hide folded messages';
  return _button(show, 'confirm-btn-secondary', async (b) => {
    if (!originals.hidden) { originals.hidden = true; b.textContent = show; return; }
    try {
      const out = await apiJson(`${API}${encodeURIComponent(_sid() || sid)}/summaries/${encodeURIComponent(summaryId)}/originals`);
      originals.replaceChildren();
      for (const m of out.messages || []) {
        const row = document.createElement('div');
        row.className = 'summary-original summary-original-' + (m.role === 'user' ? 'user' : 'ai');
        const role = document.createElement('div');
        role.className = 'summary-original-role';
        role.textContent = (m.role === 'user' ? 'You' : m.compacted ? 'Earlier summary' : 'Assistant')
          + (m.tools?.length ? ` · tools: ${m.tools.join(', ')}` : '');
        const content = document.createElement('div');
        content.className = 'markdown-body';
        _render(content, m.compacted ? summaryBody(m.content) : m.content);
        row.append(role, content);
        originals.appendChild(row);
      }
      if (!out.messages?.length) originals.textContent = 'No archived messages for this summary.';
      originals.hidden = false;
      b.textContent = hide;
    } catch (err) {
      window.uiModule?.showToast?.(err.message);
    }
  });
}

let _panelSeq = 0;

/** Wire head button to panel: click/Enter/Space, aria-expanded. */
function _toggle(wrap, head, panel) {
  panel.id = panel.id || `compaction-panel-${++_panelSeq}`;
  head.setAttribute('aria-controls', panel.id);
  head.setAttribute('aria-expanded', 'false');
  head.addEventListener('click', () => {
    panel.hidden = !panel.hidden;
    head.setAttribute('aria-expanded', String(!panel.hidden));
    wrap.classList.toggle('open', !panel.hidden);
  });
}

/** Collapsed marker for compaction summary message; summary editable. */
export function buildSummaryMarker(text, metadata = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-summary';
  const meta = metadata || {};
  const sid = _sid();
  const summaryId = meta.summary_id || '';
  const count = Number(meta.summarized_count || 0);
  if (meta._db_id) wrap.dataset.dbId = String(meta._db_id);
  const head = document.createElement('button');
  head.type = 'button';
  head.className = 'summary-marker';
  head.textContent = `${_MODE_TEXT[meta.summary_mode] || 'Context summarized'}`
    + (count ? ` · ${count} earlier message${count === 1 ? '' : 's'}` : '')
    + (meta.summary_edited ? ' · edited' : '');
  const panel = document.createElement('div');
  panel.className = 'summary-panel';
  panel.hidden = true;
  const note = document.createElement('div');
  note.className = 'summary-note';
  note.textContent = 'The model reads this summary instead of the earlier messages. They are archived, not deleted.';
  const view = document.createElement('div');
  view.className = 'summary-view compaction-doc markdown-body';
  let body = summaryBody(text);
  _render(view, body);
  const originals = document.createElement('div');
  originals.className = 'summary-originals';
  originals.hidden = true;
  const actions = document.createElement('div');
  actions.className = 'summary-actions';
  actions.append(_copyButton(() => body));
  if (summaryId) {
    actions.append(
      _button('Edit', 'confirm-btn-secondary', () => {
        _editInline(panel, view, body, async (newText) => {
          const out = await apiJson(`${API}${encodeURIComponent(_sid() || sid)}/summaries/${encodeURIComponent(summaryId)}`, { method: 'PUT', body: { content: newText } });
          body = out.summary.content;
          if (!head.textContent.endsWith(' · edited')) head.textContent += ' · edited';
          return body;
        });
      }),
      _foldedButton(originals, summaryId, sid),
    );
  }
  panel.append(note);
  if (meta.compaction) panel.append(_statsBlock(meta.compaction));
  panel.append(view, actions, originals);
  _toggle(wrap, head, panel);
  wrap.append(head, panel);
  return wrap;
}

/** Divider row where compaction happened. */
export function buildCompactionMarker(text, metadata = {}) {
  const meta = metadata || {};
  const stats = meta.compaction || {};
  const sid = _sid();
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-compaction';
  if (meta._db_id) wrap.dataset.dbId = String(meta._db_id);
  if (stats.summary_id) wrap.dataset.summaryId = String(stats.summary_id);
  const head = document.createElement('button');
  head.type = 'button';
  head.className = 'compaction-toggle';
  const label = compactionLabel(stats);
  const parts = [
    ['compaction-title', label.title], ['compaction-kind', label.kind], ['compaction-when', label.when],
    ['compaction-folded', label.folded], ['compaction-tokens', label.tokens],
  ];
  head.innerHTML = _FOLD_SVG;
  for (const [cls, value] of parts) {
    if (!value) continue;
    const span = document.createElement('span');
    span.className = cls;
    span.textContent = value;
    head.appendChild(span);
  }
  head.insertAdjacentHTML('beforeend', _CHEVRON_SVG);
  head.title = 'Show the handoff document';
  const panel = document.createElement('div');
  panel.className = 'summary-panel compaction-panel';
  panel.hidden = true;
  panel.setAttribute('role', 'region');
  panel.setAttribute('aria-label', 'Compaction handoff');
  const note = document.createElement('div');
  note.className = 'summary-note';
  note.textContent = 'Handoff document: what the model got in place of the folded messages.';
  const body = String(text || '');
  const view = document.createElement('div');
  view.className = 'summary-view compaction-doc markdown-body';
  _render(view, body);
  const originals = document.createElement('div');
  originals.className = 'summary-originals';
  originals.hidden = true;
  const actions = document.createElement('div');
  actions.className = 'summary-actions';
  actions.append(_copyButton(() => body));
  if (stats.summary_id) actions.append(_foldedButton(originals, stats.summary_id, sid));
  panel.append(_statsBlock(stats), note, view, actions, originals);
  _toggle(wrap, head, panel);
  wrap.append(head, panel);
  return wrap;
}

/** Live marker from `compacted` event; keeps scroll position. */
export function insertLiveCompactionMarker(marker, box = document.getElementById('chat-history')) {
  if (!box || !marker || !marker.metadata?.compaction_event) return null;
  const dbId = marker.metadata._db_id;
  if (dbId && box.querySelector(`.msg-compaction[data-db-id="${CSS.escape(String(dbId))}"]`)) return null;
  const el = buildCompactionMarker(marker.content, marker.metadata);
  const users = box.querySelectorAll('.msg-user');
  const anchor = users.length ? users[users.length - 1] : null;
  const pinned = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  const before = box.scrollHeight;
  if (anchor) anchor.before(el); else appendBeforeTail(box, el);
  el.classList.add('compaction-live');
  if (pinned) box.scrollTop = box.scrollHeight;
  else if (el.getBoundingClientRect().bottom <= box.getBoundingClientRect().top + 1) {
    box.scrollTop += box.scrollHeight - before;
  }
  return el;
}

const chatSummaries = { summaryBody, refreshRecapCard, clearRecapCard, runRecap, buildSummaryMarker,
  buildCompactionMarker, insertLiveCompactionMarker, compactionLabel, compactionDetails, formatTokens };
export default chatSummaries;
