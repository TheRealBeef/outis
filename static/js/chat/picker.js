// Shared chat picker (share sheet, Lookout). Incognito never offered.

import { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const RECENT_MAX = 8;
const SEARCH_DELAY_MS = 150;
const HIDDEN_NAMES = new Set(['nobody', 'incognito']);

function _sm() { return window.sessionModule || null; }

function _when(s) { return s.last_message_at || s.updated_at || s.created_at || ''; }

/** Chats the picker may offer (ordinary, not archived, not incognito). */
export function pickable(s) {
  if (!s || !s.id || s.archived) return false;
  if (_sm()?.isIncognitoSession?.(s.id)) return false;
  const name = String(s.name || '').trim().toLowerCase();
  if (HIDDEN_NAMES.has(name)) return false;
  if (String(s.folder || '').toLowerCase() === 'assistant') return false;
  return true;
}

/** Groups before typing: [{label, items:[{id,name}]}]. */
export function groups({ allowCurrent = true } = {}) {
  const sm = _sm();
  const all = (sm?.getSessions?.() || []).filter(pickable);
  const byId = new Map(all.map(s => [s.id, s]));
  const seen = new Set();
  const out = [];
  const row = (s) => ({ id: s.id, name: (s.name || '').trim() || 'Untitled chat' });
  const cur = sm?.getCurrentSessionId?.() || '';
  if (allowCurrent && cur && byId.has(cur)) {
    out.push({ label: 'This chat', items: [{ ...row(byId.get(cur)), isCurrent: true }] });
    seen.add(cur);
  }
  const open = (sm?.getOpenSessionIds?.() || []).filter(id => byId.has(id) && !seen.has(id));
  if (open.length) {
    out.push({ label: 'Open', items: open.map(id => row(byId.get(id))) });
    open.forEach(id => seen.add(id));
  }
  const recent = all.filter(s => !seen.has(s.id))
    .sort((a, b) => (_when(b) > _when(a) ? 1 : _when(b) < _when(a) ? -1 : 0))
    .slice(0, RECENT_MAX).map(row);
  if (recent.length) out.push({ label: 'Recent', items: recent });
  return out;
}

async function _search(q) {
  try {
    const data = await apiJson('/api/refs/search', { query: { kind: 'chat', q } });
    const sm = _sm();
    const cur = sm?.getCurrentSessionId?.() || '';
    // Judge hits by folder too, so Assistant chats never offered.
    const items = (data.items || [])
      .filter(it => it.detail !== 'archived' && pickable({ id: it.id, name: it.label, folder: it.folder || '' }))
      .map(it => ({ id: it.id, name: it.label || 'Untitled chat', isCurrent: it.id === cur }));
    return { items };
  } catch (_) {
    return { items: [], error: 'Search failed.' };
  }
}

let _active = null;

/** Ask which chat. Resolves null (cancelled), {isNew: true}, or {id, name, isCurrent}. */
export function pickChat({ title = 'Send to chat', hint = '', allowCurrent = true, allowNew = true } = {}) {
  if (_active) _active(null);
  // styledDialog owns Escape, backdrop, Tab trap, focus return.
  const dlg = styledDialog({
    id: 'chat-picker', title, className: 'chat-picker-box',
    classes: { overlay: 'modal chat-picker' },
    body: '<div class="chat-picker-hint"></div>'
      + '<input type="text" class="styled-prompt-input chat-picker-query" autocomplete="off" placeholder="Search chats..." aria-label="Search chats" />'
      + '<div class="chat-picker-note" role="status"></div>'
      + '<div class="chat-picker-results" role="listbox" aria-label="Chats"></div>',
    buttons: [{ label: 'Cancel', value: null, className: 'chat-picker-cancel' }],
    focus: '.chat-picker-query',
  });
  const { overlay } = dlg;
  const input = overlay.querySelector('.chat-picker-query');
  const note = overlay.querySelector('.chat-picker-note');
  const list = overlay.querySelector('.chat-picker-results');
  overlay.querySelector('.chat-picker-hint').textContent = hint;
  overlay.querySelector('.chat-picker-hint').hidden = !hint;

  return new Promise((resolve) => {
    let rows = [];
    let sel = 0;
    let seq = 0;
    let timer = null;

    const draw = (sections) => {
      rows = [];
      let html = '';
      if (allowNew) {
        rows.push({ isNew: true, name: 'New chat' });
        html += '<div class="chat-picker-row slash-ac-row chat-picker-new" role="option" data-idx="0">'
          + '<span class="slash-ac-token">+ New chat</span><span class="slash-ac-help">start one</span></div>';
      }
      for (const sec of sections) {
        if (!sec.items.length) continue;
        html += `<div class="chat-picker-group" role="presentation">${_esc(sec.label)}</div>`;
        for (const it of sec.items) {
          const i = rows.length;
          rows.push(it);
          html += `<div class="chat-picker-row slash-ac-row" role="option" data-idx="${i}" data-id="${_esc(it.id)}">`
            + `<span class="slash-ac-token">${_esc(it.name)}</span>`
            + (it.isCurrent && sec.label !== 'This chat' ? '<span class="slash-ac-help">this chat</span>' : '')
            + '</div>';
        }
      }
      list.innerHTML = html || '<div class="slash-ac-empty">No chats yet</div>';
      sel = Math.min(sel, Math.max(0, rows.length - 1));
      mark();
    };
    const mark = () => {
      list.querySelectorAll('.chat-picker-row').forEach((el) => {
        const on = Number(el.dataset.idx) === sel;
        el.classList.toggle('slash-ac-row-sel', on);
        el.setAttribute('aria-selected', String(on));
        if (on) el.scrollIntoView?.({ block: 'nearest' });
      });
    };
    const refresh = () => {
      clearTimeout(timer);
      note.textContent = '';
      const q = input.value.trim();
      if (!q) { sel = 0; draw(groups({ allowCurrent })); return; }
      const mine = ++seq;
      timer = setTimeout(async () => {
        const data = await _search(q);
        if (mine !== seq) return;
        if (data.error) note.textContent = data.error;
        sel = allowNew && data.items.length ? 1 : 0;
        draw([{ label: 'Chats', items: data.items }]);
        if (!data.items.length && !data.error) note.textContent = 'No chat matches.';
      }, SEARCH_DELAY_MS);
    };
    const finish = (value) => {
      if (_active !== finish) return;
      _active = null;
      clearTimeout(timer);
      dlg.close(value);
    };
    dlg.done.then((value) => {
      if (_active === finish) { _active = null; clearTimeout(timer); }
      resolve(value);
    });
    const choose = (row) => {
      if (!row) return;
      finish(row.isNew ? { isNew: true } : { id: row.id, name: row.name, isCurrent: !!row.isCurrent });
    };
    const onClick = (e) => {
      const row = e.target.closest('.chat-picker-row');
      if (row) choose(rows[Number(row.dataset.idx)]);
    };
    const onKey = (e) => {
      if (e.key === 'Enter') { e.preventDefault(); choose(rows[sel]); return; }
      if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && rows.length) {
        e.preventDefault();
        sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length;
        mark();
      }
    };

    _active = finish;
    draw(groups({ allowCurrent }));
    overlay.addEventListener('click', onClick);
    input.addEventListener('input', refresh);
    input.addEventListener('keydown', onKey);
  });
}

/** Start new chat; `materialize` also creates it server-side. Returns id or ''. */
export async function startNewChat({ materialize = true } = {}) {
  const sm = _sm();
  const before = sm?.getCurrentSessionId?.() || '';
  if (typeof window !== 'undefined' && typeof window.newChat === 'function') {
    try { await window.newChat({ preferModel: true, focus: false, carryDocument: false }); } catch (_) {}
  }
  if (materialize && sm?.hasPendingChat?.()) {
    try { await sm.materializePendingSession(); } catch (_) { /* reported by sessions.js */ }
  }
  const id = sm?.getCurrentSessionId?.() || '';
  if (materialize && (!id || id === before)) return '';
  return id;
}

/** Open an existing chat (no-op when it is already open). */
export async function openChat(id) {
  const sm = _sm();
  if (!id || sm?.getCurrentSessionId?.() === id) return;
  await sm?.selectSession?.(id);
}

if (typeof window !== 'undefined') window.chatPicker = { pickChat, startNewChat, openChat };

export default { pickChat, startNewChat, openChat, groups, pickable };
