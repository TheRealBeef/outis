import { apiJson } from '../ui/boot/http.js';
import { timelineHtml } from '../ui/widgets/timeline.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import * as api from './api.js';

const API = '/api/timeline/entries';
const PAGE = 100;
const KIND_FILTERS = [['', 'All kinds'], ['goal', 'Goals'], ['deadline', 'Deadlines'], ['event', 'Events'], ['change', 'Changes']];

const _filters = { kind: '' };

function _url(offset) {
  const q = new URLSearchParams({ subject: 'entity', limit: String(PAGE), offset: String(offset) });
  if (_filters.kind) q.set('kind', _filters.kind);
  return `${API}?${q}`;
}

function _matches(e, q) {
  if (!q) return true;
  const hay = `${e.text || ''} ${e.subject?.title || ''} ${e.label || ''}`.toLowerCase();
  return q.toLowerCase().split(/\s+/).filter(Boolean).every(w => hay.includes(w));
}

/** Draw the all-entities Timeline into `host`. */
export function mountTimelineAll(host, { onOpen = null, query = () => '' } = {}) {
  host._entlCtl?.destroy();
  let entries = [];
  let total = 0;
  let loaded = false;
  let failed = null;
  let seq = 0;
  let destroyed = false;

  const kindOpts = KIND_FILTERS.map(([k, l]) => `<option value="${k}"${k === _filters.kind ? ' selected' : ''}>${l}</option>`).join('');
  host.innerHTML = `<div class="entities-tl">
      <div class="entities-tl-filters" role="group" aria-label="Timeline filters">
        <select class="todo-input entities-tl-kind" aria-label="Entry kind">${kindOpts}</select>
        <span class="todo-hint entities-tl-count" aria-live="polite"></span>
      </div>
      <div class="tl entities-tl-body"><div class="tl-body"></div></div>
      <button type="button" class="memory-toolbar-btn entities-tl-more" hidden>Show more</button>
    </div>`;
  const $ = s => host.querySelector(s);
  const body = $('.tl-body');
  const more = $('.entities-tl-more');

  function draw() {
    if (destroyed) return;
    const filtered = !!_filters.kind;
    if (!loaded) {
      body.innerHTML = failed
        ? errorHtml({ text: errorText(failed, "Couldn't load the Timeline."), action: { label: 'Retry', data: { act: 'entl-retry' } } })
        : loadingHtml('Loading the Timeline…');
      $('.entities-tl-count').textContent = '';
      more.hidden = true;
      return;
    }
    const q = String(query() || '').trim();
    const shown = entries.filter(e => _matches(e, q));
    $('.entities-tl-count').textContent = total ? `${total} ${total === 1 ? 'entry' : 'entries'}` : '';
    more.hidden = entries.length >= total;
    if (!shown.length) {
      const text = q ? 'Nothing on the Timeline matches the search.'
        : filtered ? 'Nothing on the Timeline matches these filters.'
          : 'No entity has anything on its Timeline yet. Goals, deadlines and dated events added to an entity show up here.';
      body.innerHTML = emptyHtml({ text, icon: 'calendar', compact: true,
        action: filtered && !q ? { label: 'Clear filters', data: { act: 'entl-clear' } } : null });
      return;
    }
    const rows = shown.map((e, i) => ({ ...e, id: String(i) }));
    body.innerHTML = timelineHtml({ subject: { writable: false }, entries: rows });
    for (const li of body.querySelectorAll('.tl-row')) {
      const e = rows[Number(li.dataset.id)];
      if (!e) continue;
      const s = e.subject || {};
      li.classList.add('entities-tl-row');
      li.dataset.entity = s.id || '';
      li.tabIndex = 0;
      li.setAttribute('role', 'button');
      li.setAttribute('aria-label', `${s.title || 'Entity'}: ${e.text || ''}. Open its Timeline`);
      li.querySelector('.tl-acts')?.remove();
      const who = document.createElement('span');
      who.className = 'entities-tl-who';
      who.innerHTML = `${icon(api.kindIcon(s.entity_kind), { size: 11 })}<span>${esc(s.title || 'Unnamed')}</span>`;
      li.querySelector('.tl-line')?.appendChild(who);
    }
  }

  async function load({ append = false } = {}) {
    const my = ++seq;
    if (!append && !loaded) { failed = null; draw(); }
    more.disabled = true;
    try {
      const out = await apiJson(_url(append ? entries.length : 0), { fallback: "Couldn't load the Timeline." });
      if (destroyed || my !== seq) return;
      const got = Array.isArray(out?.entries) ? out.entries : [];
      entries = append ? [...entries, ...got] : got;
      total = Number(out?.total ?? entries.length) || 0;
      loaded = true;
      failed = null;
    } catch (e) {
      if (destroyed || my !== seq) return;
      if (append || !loaded) { failed = e; if (!append) loaded = false; }
      if (append) { try { (window.uiModule?.showError || window.uiModule?.showToast)?.(errorText(e, "Couldn't load more.")); } catch (_) { /* no toast */ } }
    } finally {
      if (!destroyed && my === seq) more.disabled = false;
    }
    draw();
  }

  const open = (li) => { if (li?.dataset.entity) onOpen?.(li.dataset.entity); };
  host.addEventListener('change', (e) => {
    if (!e.target.matches('.entities-tl-kind')) return;
    _filters.kind = e.target.value;
    loaded = false; entries = []; total = 0;
    load();
  });
  host.addEventListener('click', (e) => {
    const act = e.target.closest('[data-act]')?.dataset.act;
    if (act === 'entl-retry') { load(); return; }
    if (act === 'entl-clear') {
      _filters.kind = '';
      $('.entities-tl-kind').value = '';
      loaded = false; load();
      return;
    }
    if (e.target.closest('.entities-tl-more')) { load({ append: true }); return; }
    open(e.target.closest('.entities-tl-row'));
  });
  host.addEventListener('keydown', (e) => {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.classList?.contains('entities-tl-row')) {
      e.preventDefault();
      open(e.target);
    }
  });

  load();
  const ctl = {
    refresh: () => load(),
    redraw: () => draw(),
    destroy() { destroyed = true; if (host._entlCtl === ctl) host._entlCtl = null; },
  };
  host._entlCtl = ctl;
  return ctl;
}

export default { mountTimelineAll };
