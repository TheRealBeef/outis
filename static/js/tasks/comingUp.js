import { apiJson } from '../ui/boot/http.js';
import { openHref } from '../ui/boot/lazyModules.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { wikiLinkText } from '../ui/widgets/wikiLinkText.js';
import Storage from '../ui/boot/storage.js';

const OPEN_KEY = 'todos-coming-open';
const KIND_WORD = { goal: 'Goal', deadline: 'Deadline' };
const KIND_ICON = { goal: 'target', deadline: 'flag' };
const SUBJECT_WORD = { entity: 'Entity', project: 'Project', page: 'Wiki page', memory: 'Memory' };

/** Open goals and deadlines up to `days` ahead (server default when omitted), overdue included. */
export function loadUpcoming(days = null) {
  const q = days ? `?days=${encodeURIComponent(days)}` : '';
  return apiJson(`/api/timeline/upcoming${q}`, { tz: true, fallback: "Couldn't load what is coming up." });
}

/** "Deadline: Renew passport". */
export function entryTitle(e) {
  const word = KIND_WORD[e?.kind];
  return `${word ? `${word}: ` : ''}${wikiLinkText(e?.text || '') || '(no text)'}`;
}

/** "by Jun 2027 · Ana Costa" (date label and what it belongs to). */
export function entryMeta(e) {
  const s = e?.subject || {};
  const who = wikiLinkText(s.title || '') || SUBJECT_WORD[s.type] || '';
  return [e?.label || e?.when || '', who].filter(Boolean).join(' · ');
}

/** Follow the entry's subject link; true when it opened something. */
export function openSubject(e) {
  const s = e?.subject || {};
  if (s.href && openHref(s.href)) return true;
  if (s.type === 'entity' && s.id) {
    window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id: s.id } }));
    return true;
  }
  if (s.type === 'project' && s.id) {
    window.dispatchEvent(new CustomEvent('outis:open-project', { detail: { id: s.id } }));
    return true;
  }
  return false;
}

/** Overdue first (soonest first within each), as the server sorts by end date. */
export function ordered(entries) {
  const list = Array.isArray(entries) ? entries : [];
  return [...list.filter(e => e.overdue), ...list.filter(e => !e.overdue)];
}

function _rowHtml(e, i) {
  const s = e.subject || {};
  return `<li><button type="button" class="todos-coming-row${e.overdue ? ' todos-coming-overdue' : ''}" data-i="${i}"
      title="Open ${esc(wikiLinkText(s.title || '') || (SUBJECT_WORD[s.type] || 'it').toLowerCase())}">
    <span class="todos-coming-ico" aria-hidden="true">${icon(KIND_ICON[e.kind] || 'flag', { size: 12 })}</span>
    <span class="todos-coming-main"><span class="todos-coming-text">${esc(entryTitle(e))}</span>
      <span class="todo-hint">${esc(entryMeta(e))}</span></span>
    ${e.overdue ? '<span class="tl-chip tl-chip-missed">Overdue</span>' : ''}
  </button></li>`;
}

/** Coming up section in `host`; drawn only while `shown()` (a time view of the Tasks window). */
export function mountComingUp(host, { shown = () => true } = {}) {
  let data = null;
  let failed = null;
  let loading = null;
  let revealed = false;
  let destroyed = false;
  host.classList.add('todos-coming');

  function draw() {
    if (destroyed) return;
    const want = shown();
    const entries = ordered(data?.entries);
    host.hidden = !want || (!revealed && !failed && data != null && !entries.length);
    if (host.hidden) return;
    const late = entries.filter(e => e.overdue).length;
    const isOpen = revealed || Storage.getBool(OPEN_KEY, true);
    const facts = data == null ? '' : [`${entries.length}`, late ? `<span class="todos-coming-late">${late} overdue</span>` : '']
      .filter(Boolean).join(' · ');
    let inner;
    if (failed) {
      inner = errorHtml({ text: errorText(failed, "Couldn't load what is coming up."), compact: true,
        action: { label: 'Retry', data: { act: 'coming-retry' } } });
    } else if (data == null) inner = loadingHtml('Loading…');
    else if (!entries.length) {
      inner = emptyHtml({ icon: 'calendar', compact: true,
        text: Number(data.days) > 0 ? `No goals or deadlines in the next ${Number(data.days)} days.`
          : 'No goals or deadlines coming up.' });
    } else inner = `<ul class="todos-coming-list">${entries.map(_rowHtml).join('')}</ul>`;
    host.innerHTML = `<details class="todos-coming-box"${isOpen ? ' open' : ''}>
      <summary class="todos-coming-sum"><span class="todos-coming-chev" aria-hidden="true">${icon('chevron-right', { size: 12 })}</span>
        <span class="todos-coming-title">Coming up</span><span class="todo-hint todos-coming-facts">${facts}</span>
        <span class="todo-hint todos-coming-what">Goals and deadlines from Timelines</span></summary>
      ${inner}
    </details>`;
    host.querySelector('details').addEventListener('toggle', (ev) => {
      Storage.setBool?.(OPEN_KEY, ev.target.open);
      if (!ev.target.open) revealed = false;
    });
  }

  async function refresh() {
    if (loading) return loading;
    loading = (async () => {
      try {
        data = await loadUpcoming();
        failed = null;
      } catch (e) {
        failed = e;
      } finally {
        loading = null;
      }
      draw();
    })();
    return loading;
  }

  host.addEventListener('click', (ev) => {
    if (ev.target.closest('[data-act="coming-retry"]')) { failed = null; data = null; draw(); refresh(); return; }
    const row = ev.target.closest('.todos-coming-row');
    if (!row) return;
    const e = ordered(data?.entries)[Number(row.dataset.i)];
    if (e) openSubject(e);
  });

  const live = liveWindow('tasks', ['timeline'], () => refresh());

  const ctl = {
    /** Show / hide for the current view; first time shown, load. */
    sync() {
      draw();
      if (shown() && data == null && !failed) refresh();
    },
    /** Unfold and scroll into view (Home "Show all"). */
    async reveal() {
      revealed = true;
      draw();
      await refresh();
      host.scrollIntoView?.({ block: 'nearest' });
      host.querySelector('.todos-coming-row, summary')?.focus({ preventScroll: true });
    },
    refresh,
    destroy() { destroyed = true; live.stop(); },
  };
  return ctl;
}

export default { mountComingUp, loadUpcoming, entryTitle, entryMeta, openSubject, ordered };
