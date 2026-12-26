import { esc, portalZ } from './chips.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { request } from './api.js';
import { datesText } from './graph.js';
import { placeNear } from '../ui/widgets/placement.js';

const enc = encodeURIComponent;
export const history = (id) => request(`/${enc(id)}/history`, { fallback: 'Could not load the history' }).then(d => d.events || []);
export const confirmValue = (id, key, value) => request(`/${enc(id)}/confirm`, { method: 'POST', body: { key, value }, fallback: 'Could not confirm' });
export const rejectValue = (id, key, value) => request(`/${enc(id)}/reject`, { method: 'POST', body: { key, value }, fallback: 'Could not remove it' });
export const relationDates = (relId, body) => request(`/relations/${enc(relId)}`, { method: 'PATCH', body, fallback: 'Could not save the dates' });
export const mergeSuggestions = () => request('/merge-suggestions', { fallback: 'Could not load merge suggestions' }).then(d => d.suggestions || []);
export const unconfirmedList = () => request('/unconfirmed', { fallback: 'Could not load unconfirmed values' }).then(d => d.entities || []);
export const notSame = (a, b) => request('/not-same', { method: 'POST', body: { a, b }, fallback: 'Could not save' });

export { datesText };

const _ico = (name, size = 11) => icon(name, { size });
const _WORD = { you: 'you', chat: 'chat', email: 'email', wiki: 'wiki', note: 'note', task: 'task', doc: 'doc',
  research: 'research', organise: 'organise', automation: 'automation', agent: 'assistant', import: 'import',
  contacts: 'contacts', merge: 'merge' };
const _THE = { chat: 'the chat', email: 'the email', wiki: 'the page', note: 'the note', doc: 'the document',
  research: 'the research', task: 'the task', automation: 'the automation' };
const _PARTIAL = /^\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?$/;

/** "" or a YYYY / YYYY-MM / YYYY-MM-DD date. */
export const validDate = (s) => !s || _PARTIAL.test(String(s).trim());

/** Provenance of a field ("summary", "x:plate") or one list value; null = none recorded (older value). */
export function provOf(e, field, value) {
  const p = e?.provenance;
  if (!p) return null;
  const key = String(field || '').replace(/^x:/, '');
  if (value != null) return (p.values?.[key] || {})[String(value).toLowerCase()] || null;
  return p.fields?.[key] || null;
}

export const relProv = (e, relId) => e?.provenance?.relations?.[relId] || null;

function _when(at) {
  if (!at) return '';
  try { return fmtDate(at); } catch (_) { return String(at).slice(0, 10); }
}

export function provTitle(p) {
  if (!p) return '';
  return [`From ${p.label || p.source}`, _when(p.at), p.confirmed ? 'confirmed' : 'not confirmed yet'].filter(Boolean).join(' · ');
}

/** Small source chip; a click opens the source menu (key = field:<f> | rel:<id>). */
export function srcChipHtml(p, key, value = null) {
  if (!p || (p.kind === 'you' && p.confirmed)) return '';
  const word = _WORD[p.kind] || String(p.kind || 'source').slice(0, 10);
  return `<button type="button" class="entity-fact-source entity-src${p.confirmed ? '' : ' entity-src-unconfirmed'}" data-act="src"
    data-key="${esc(key)}"${value != null ? ` data-value="${esc(value)}"` : ''} title="${esc(provTitle(p))}"
    aria-label="${esc(provTitle(p))}">${p.confirmed ? '' : _ico('circle-help', 10)}<span>${esc(word)}</span></button>`;
}

/** Source menu: where it came from, Open, Confirm / Not right. */
export function sourceMenu(anchor, p, { onConfirm, onReject, onOpen } = {}) {
  document.querySelectorAll('.entities-menu').forEach(m => dismissOrRemove(m));
  const menu = document.createElement('div');
  menu.className = 'todo-menu entities-menu entity-src-menu';
  menu.style.zIndex = portalZ();
  menu.setAttribute('role', 'menu');
  const items = [
    p.link ? { key: 'open', label: `Open ${_THE[p.kind] || 'it'}` } : null,
    !p.confirmed ? { key: 'confirm', label: 'Confirm: it is right' } : null,
    !p.confirmed ? { key: 'reject', label: 'Not right: remove it', danger: true } : null,
  ].filter(Boolean);
  menu.innerHTML = `<div class="entity-src-head">${esc(provTitle(p))}</div>`
    + items.map(i => `<button type="button" role="menuitem" data-m="${i.key}"${i.danger ? ' class="danger"' : ''}>${esc(i.label)}</button>`).join('');
  document.body.appendChild(menu);
  placeNear(anchor, menu);
  const close = bindMenuDismiss(menu, () => menu.remove(), (ev) => !menu.contains(ev.target) && ev.target !== anchor);
  menu.addEventListener('click', (ev) => {
    const act = ev.target.closest('[data-m]')?.dataset.m;
    if (!act) return;
    close();
    if (act === 'open') (onOpen || openSource)(p.link);
    else if (act === 'confirm') onConfirm?.();
    else if (act === 'reject') onReject?.();
  });
}

/** Open a source ref: chat:<id>, email:<Message-ID>, wiki:/note:<path>, doc:<id>, research:<id>, task:<id>. */
export async function openSource(ref) {
  const raw = String(ref || '');
  const cut = raw.indexOf(':');
  const kind = raw.slice(0, cut);
  const id = raw.slice(cut + 1);
  if (cut < 1 || !id) return;
  if (kind === 'chat') {
    const m = await import('../chat/sessions.js');
    await m.selectSession(id);
  } else if (kind === 'wiki' || kind === 'note') {
    const m = await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'));
    await (m.openPage || m.default?.openPage)?.(id);
  } else if (kind === 'task') {
    window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id } }));
  } else if (kind === 'doc') {
    window.location.hash = `document-${id}`;
  } else if (kind === 'research') {
    const m = await import('../research/panel.js?v=20261027b9');
    m.openProject(id);
  } else if (kind === 'email') {
    const api = await import('../automations/api.js');
    const hit = await api.locateEmail(raw);
    const m = await import('../ui/boot/lazyModules.js').then(L => L.loaded('email'));
    await m.openEmailFromTool({ account: hit.account_id, folder: hit.folder, uid: hit.uid });
  }
}

/** "works at Acme · 2019–2022"; ended = muted. */
export function relWhenHtml(r) {
  const d = datesText(r.since, r.until);
  return d ? `<span class="todo-hint entity-rel-when">${esc(d)}${r.current === false ? ' (ended)' : ''}</span>` : '';
}

export function sharedHtml(e) {
  const rows = (e.shared || []).map(s => `<li class="entity-rel entity-shared">
      <span class="entity-rel-type">${esc(s.label)}</span>
      <button type="button" class="todo-subtask-title" data-act="open-entity" data-id="${esc(s.other_id)}">${esc(s.other_name)}</button>
      <span class="todo-hint entity-shared-value" title="${esc(s.value)}">${esc(s.value)}</span>
    </li>`).join('');
  return rows ? `<ul class="entity-list">${rows}</ul>` : '';
}

/** "Possibly the same: A and B (same email)" with Merge / Not the same. */
export function suggestionHtml(s) {
  return `<div class="todos-banner entity-suggestion" data-a="${esc(s.a.id)}" data-b="${esc(s.b.id)}">${_ico('merge', 12)}
      <span>Possibly the same: <strong>${esc(s.a.name)}</strong> and <strong>${esc(s.b.name)}</strong> (${esc(s.label)}${s.value ? `: ${esc(s.value)}` : ''})</span>
      <button type="button" class="memory-toolbar-btn" data-act="sug-merge" data-keep="${esc(s.a.id)}" data-drop="${esc(s.b.id)}"
        data-keep-name="${esc(s.a.name)}" data-drop-name="${esc(s.b.name)}" title="Fold ${esc(s.b.name)} into ${esc(s.a.name)}">Merge</button>
      <button type="button" class="memory-toolbar-btn" data-act="sug-not-same" data-a="${esc(s.a.id)}" data-b="${esc(s.b.id)}">Not the same</button>
    </div>`;
}

const _DOT = { field: 'pencil', relation: 'waypoints', fact: 'list', page: 'file-text' };

export function historyHtml(events) {
  if (!events.length) return '<p class="todo-hint entity-history-empty">No recorded changes yet. Changes from now on are listed here with where they came from.</p>';
  return `<ol class="entity-history">${events.map(ev => `<li class="entity-history-row${ev.confirmed ? '' : ' entity-history-unconfirmed'}">
      <span class="entity-history-ico" aria-hidden="true">${_ico(_DOT[ev.type] || 'dot', 11)}</span>
      <span class="entity-history-main">
        <span class="entity-history-text${ev.confirmed ? '' : ' entity-unconfirmed-text'}">${esc(ev.text)}</span>
        <span class="todo-hint entity-history-meta">${ev.link
          ? `<button type="button" class="entity-history-src" data-act="open-source" data-ref="${esc(ev.link)}" title="Open it">from ${esc(ev.label)}</button>`
          : `<span>${ev.kind === 'you' ? esc(ev.label) : `from ${esc(ev.label)}`}</span>`}
          · <time datetime="${esc(ev.at)}">${esc(_when(ev.at))}</time>${ev.confirmed ? '' : ' · not confirmed'}</span>
      </span>
    </li>`).join('')}</ol>`;
}

/** Entities > Questions: entities holding values nobody confirmed (open one: its chips say which). */
export function unconfirmedHtml(rows) {
  if (!rows.length) return '';
  return `<section class="entity-unconfirmed-list"><h4 class="todos-nav-head"><span>Not confirmed yet</span></h4>
    <ul class="entity-list">${rows.map(r => `<li class="entity-rel">
      <button type="button" class="todo-subtask-title" data-act="open-unconfirmed" data-id="${esc(r.id)}">${esc(r.name)}</button>
      <span class="todo-hint">${r.count} value${r.count === 1 ? '' : 's'}</span></li>`).join('')}</ul></section>`;
}
