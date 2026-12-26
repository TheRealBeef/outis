import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { dateField } from '../ui/widgets/dateField.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { attachEntityPicker, openEntity } from '../entities/chips.js';
import { galleryModule } from '../ui/boot/lazyModules.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';

const API = '/api/projects';
const FRESH_MS = 5000;
const THUMBS = 8;
const _cache = new Map();
const _open = new Map();
const _slots = new Set();
const _edit = new Map();

const SUBS = { build: 'Parts, purchases, budget', place: 'Place, dates, people', media: 'Photos, measurements, specs, datasheets' };
const STATE_WORDS = { need: 'Need', ordered: 'Ordered', have: 'Have' };
const _i = (name, size = 12) => icon(name, { size });
const _url = (pid, tail = '') => `${API}/${encodeURIComponent(pid)}/sections${tail}`;

export async function loadSections(pid, { force = false } = {}) {
  const hit = _cache.get(pid);
  if (hit && !force && Date.now() - hit.at < FRESH_MS) return hit.data;
  const data = await apiJson(_url(pid));
  _cache.set(pid, { data, at: Date.now() });
  return data;
}

/** Live ping "sections" (pid null = any): drop the cache; shown slots refetch and redraw in place when the data
 * changed (not while a row or form is open: its Save / Cancel refetches). */
export function forgetSections(pid) {
  if (pid) _cache.delete(pid); else _cache.clear();
  for (const slot of [..._slots]) {
    if (!slot.isConnected) { _slots.delete(slot); continue; }
    if (!pid || slot._secCtx.pid === pid) _refresh(slot);
  }
}

function _refresh(slot) {
  const ctx = slot._secCtx;
  if (_edit.has(ctx.pid)) return;
  loadSections(ctx.pid).then((d) => {
    if (!slot.isConnected || slot._secCtx !== ctx || _edit.has(ctx.pid)) return;
    if (JSON.stringify(slot._secData) !== JSON.stringify(d)) _draw(slot, d);
  }).catch(() => { /* the drawn data stays; the next ping tries again */ });
}

/** Cancel: the form closes on the drawn data, then anything missed meanwhile. */
function _cancelEdit(slot) {
  const { pid } = slot._secCtx;
  _edit.delete(pid);
  _draw(slot, slot._secData);
  if (!_cache.has(pid)) _refresh(slot);
}

/** Sections on from the cache (null = not loaded). */
export function sectionsOn(pid) { return _cache.get(pid)?.data?.on || null; }

/** Overview slot. `ctx`: {pid, writable, onOn(on)} (onOn: the on list changed, e.g. to show the Code fold). */
export function renderSections(slot, ctx) {
  if (!slot) return;
  slot._secCtx = ctx;
  _slots.add(slot);
  const hit = _cache.get(ctx.pid);
  if (hit) _draw(slot, hit.data);
  else slot.innerHTML = '<p class="project-muted">Loading…</p>';
  loadSections(ctx.pid).then(d => { if (slot.isConnected && slot._secCtx === ctx) _draw(slot, d); })
    .catch(e => { if (slot.isConnected && !hit) slot.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`; });
}

async function _send(slot, method, tail, body) {
  const pid = slot._secCtx.pid;
  const data = await apiJson(_url(pid, tail), { method, body });
  _cache.set(pid, { data, at: Date.now() });
  _edit.delete(pid);
  _draw(slot, data);
  return data;
}

function _money(v, cur) {
  if (v === null || v === undefined || v === '') return '';
  const n = Number(v);
  const txt = Number.isFinite(n) ? n.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(v);
  return cur ? `${txt} ${cur}` : txt;
}

function _day(iso) { return iso ? fmtDate(`${iso}T12:00:00`, { year: true }) : ''; }

function _entLink(ref) {
  if (!ref) return '';
  return `<button type="button" class="project-link-btn" data-ent="${esc(ref.id)}"${ref.missing ? ' title="This entity is gone"' : ''}>${esc(ref.name || ref.id)}</button>`;
}

function _linkChip(l, i) {
  const label = l.label || (l.kind === 'url' ? l.url.replace(/^https?:\/\//, '').slice(0, 40) : l.kind === 'wiki' ? l.path.replace(/\.md$/, '').split('/').pop() : `email #${l.uid}`);
  const ico = l.kind === 'email' ? 'mail' : l.kind === 'wiki' ? 'book-open' : 'external-link';
  return `<button type="button" class="project-badge project-link-chip" data-link="${i}" title="${esc(l.kind === 'url' ? l.url : l.kind === 'wiki' ? l.path : `${l.folder} #${l.uid}`)}">${_i(ico, 10)}<span>${esc(label)}</span></button>`;
}

// ── tables ──────────────────────────────────────────────────────

const TABLES = {
  'build:parts': {
    add: 'Add a part', empty: 'No parts yet.',
    cols: [
      { k: 'part', label: 'Part', type: 'text', req: true },
      { k: 'qty', label: 'Qty', type: 'number', num: true },
      { k: 'state', label: 'State', type: 'state' },
      { k: 'supplier', label: 'Supplier', type: 'entity', kind: 'org' },
      { k: 'price', label: 'Price', type: 'number', money: true, num: true },
      { k: 'link', label: 'Link', type: 'url' },
      { k: 'note', label: 'Note', type: 'text' },
    ],
  },
  'build:purchases': {
    add: 'Add a purchase', empty: 'No purchases yet.',
    cols: [
      { k: 'order', label: 'Order', type: 'text', req: true },
      { k: 'cost', label: 'Cost', type: 'number', money: true, num: true },
      { k: 'supplier', label: 'Supplier', type: 'entity', kind: 'org' },
      { k: 'date', label: 'Ordered', type: 'date' },
      { k: 'delivery', label: 'Delivery', type: 'date' },
      { k: 'delivered', label: 'Arrived', type: 'check' },
      { k: 'links', label: 'Links', type: 'links' },
      { k: 'note', label: 'Note', type: 'text' },
    ],
  },
  'place:people': {
    add: 'Add a person', empty: 'No people yet.',
    cols: [
      { k: 'entity', label: 'Who', type: 'entity', kind: 'person', req: true },
      { k: 'role', label: 'Role', type: 'text' },
    ],
  },
  'media:measurements': {
    add: 'Add a measurement', empty: 'No measurements yet.',
    cols: [
      { k: 'name', label: 'Name', type: 'text', req: true },
      { k: 'value', label: 'Value', type: 'text', num: true },
      { k: 'unit', label: 'Unit', type: 'text' },
      { k: 'date', label: 'Date', type: 'date' },
      { k: 'note', label: 'Note', type: 'text' },
    ],
  },
  'media:datasheets': {
    add: 'Add a datasheet', empty: 'No datasheets yet (Reference shelf cards or any wiki page).',
    cols: [
      { k: 'path', label: 'Wiki page', type: 'wiki', req: true },
      { k: 'title', label: 'Title', type: 'text' },
    ],
  },
};

function _cellView(col, row, cur) {
  const v = row[col.k];
  if (col.type === 'entity') return _entLink(v);
  if (col.type === 'state') return esc(STATE_WORDS[v] || v || '');
  if (col.type === 'url') return v ? `<a href="${esc(safeUrl(v))}" target="_blank" rel="noopener noreferrer" title="${esc(v)}">${_i('external-link', 11)}</a>` : '';
  if (col.type === 'date') return esc(_day(v));
  if (col.type === 'check') return v ? _i('check', 12) : '';
  if (col.type === 'links') return (v || []).map(_linkChip).join(' ');
  if (col.type === 'wiki') return `<button type="button" class="project-link-btn" data-wiki="${esc(v)}">${esc(String(v).replace(/\.md$/, ''))}</button>`;
  if (col.money) return esc(_money(v, cur));
  return esc(v ?? '');
}

function _cellEdit(col, d, states) {
  const a = `data-f="${col.k}" aria-label="${esc(col.label)}"`;
  const v = d[col.k];
  if (col.type === 'state') return `<select class="memory-sort-select" ${a}>${states.map(s => `<option value="${s}"${s === (v || 'need') ? ' selected' : ''}>${STATE_WORDS[s] || s}</option>`).join('')}</select>`;
  if (col.type === 'check') return `<input type="checkbox" ${a}${v ? ' checked' : ''}>`;
  if (col.type === 'date') return `<input type="date" class="styled-prompt-input" ${a} value="${esc(v || '')}">`;
  if (col.type === 'entity') return `<span class="project-sec-ent">${v ? `<span class="project-badge">${esc(v.name || v.id)}<button type="button" class="project-link-btn" data-clear="${col.k}" title="Clear">${_i('x', 10)}</button></span>` : `<input class="styled-prompt-input" data-ent-input="${col.k}" aria-label="${esc(col.label)}" placeholder="Search entities…">`}</span>`;
  if (col.type === 'links') {
    return `<span class="project-sec-links">${(v || []).map((l, i) => `<span class="project-badge">${esc(l.label || l.url || l.path || `email #${l.uid}`)}<button type="button" class="project-link-btn" data-unlink="${i}" title="Remove">${_i('x', 10)}</button></span>`).join('')}
      <input class="styled-prompt-input" data-link-input aria-label="Add a link" placeholder="https://… or wiki page"></span>`;
  }
  const type = col.num && col.type === 'number' ? 'inputmode="decimal"' : '';
  return `<input class="styled-prompt-input" ${a} ${type} value="${esc(v ?? '')}">`;
}

function _tableHtml(key, rows, { writable, editing, cur, states }) {
  const t = TABLES[key];
  const filled = (c) => c.req || rows.some(r => Array.isArray(r[c.k]) ? r[c.k].length : r[c.k] !== null && r[c.k] !== undefined && r[c.k] !== '' && r[c.k] !== false);
  const cols = editing ? t.cols : t.cols.filter(filled);
  const head = cols.map(c => `<th scope="col"${c.num ? ' class="project-sec-num"' : ''}>${esc(c.label)}</th>`).join('') + (writable ? '<th scope="col" aria-label="Actions"></th>' : '');
  const body = rows.map(r => {
    if (editing && editing.id === r.id) return _editRow(key, editing, states);
    return `<tr data-row="${esc(r.id)}">${cols.map(c => `<td${c.num ? ' class="project-sec-num"' : ''}>${_cellView(c, r, cur)}</td>`).join('')}${writable ? `<td class="project-sec-actions">
      <button type="button" class="memory-toolbar-btn" data-act="row-edit" title="Edit">${_i('square-pen')}</button>
      <button type="button" class="memory-toolbar-btn" data-act="row-del" title="Remove">${_i('trash-2')}</button></td>` : ''}</tr>`;
  }).join('');
  const adding = editing && editing.id === 'new' ? _editRow(key, editing, states) : '';
  const table = rows.length || adding ? `<div class="project-sec-table-wrap"><table class="todo-stats-lists project-sec-table" data-table="${key}">
      <thead><tr>${head}</tr></thead><tbody>${body}${adding}</tbody></table></div>` : `<div hidden data-table="${key}"></div>`;
  return `${table}
    ${!rows.length && !adding ? `<p class="project-muted">${esc(t.empty)}</p>` : ''}
    ${writable && !adding ? `<div class="project-sec-add"><button type="button" class="memory-toolbar-btn" data-act="row-add" data-table="${key}">${_i('plus')}<span>${esc(t.add)}</span></button></div>` : ''}`;
}

function _editRow(key, editing, states) {
  const t = TABLES[key];
  return `<tr class="project-sec-editing" data-row="${esc(editing.id)}">${t.cols.map(c => `<td>${_cellEdit(c, editing.draft, states)}</td>`).join('')}
    <td class="project-sec-actions"><button type="button" class="memory-toolbar-btn project-primary" data-act="row-save">Save</button>
    <button type="button" class="memory-toolbar-btn" data-act="row-cancel">Cancel</button></td></tr>`;
}

// ── draw ────────────────────────────────────────────────────────

function _folds(pid) {
  if (!_open.has(pid)) _open.set(pid, {});
  return _open.get(pid);
}

function _hasData(sec, data) {
  if (sec === 'build') return !!((data.build?.parts || []).length || (data.build?.purchases || []).length || data.totals?.budget != null);
  if (sec === 'place') return !!(data.place?.place || (data.place?.people || []).length || Object.values(data.place?.dates || {}).some(Boolean));
  const m = data.media || {};
  return !!(m.album_id || m.specs || (m.measurements || []).length || (m.datasheets || []).length);
}

function _isOpen(pid, sec, data) { return _folds(pid)[sec] ?? _hasData(sec, data); }

function _draw(slot, data) {
  const { pid, writable } = slot._secCtx;
  slot._secData = data;
  const on = new Set(data.on || []);
  const ed = _edit.get(pid) || null;
  const chips = (data.keys || []).map(k => `<button type="button" class="memory-cat-chip project-board-chip${on.has(k) ? ' active' : ''}" data-sec="${k}" aria-pressed="${on.has(k)}"${writable ? '' : ' disabled'}>${esc(data.words?.[k] || k)}</button>`).join('');
  const fold = (sec, body) => on.has(sec) ? `
    <details class="project-sec-fold" data-fold="${sec}"${_isOpen(pid, sec, data) ? ' open' : ''}>
      <summary class="project-code-fold-head"><span class="project-field-label">${esc(data.words?.[sec] || sec)}</span><span class="project-muted project-code-fold-sub">${esc(SUBS[sec])}</span>${_summaryOf(sec, data)}</summary>
      <div class="project-sec-body">${body}${data.pages?.[sec] ? `<p class="project-muted project-sec-page">Copy in the wiki: <button type="button" class="project-link-btn" data-wiki="${esc(data.pages[sec])}">${esc(data.pages[sec].replace(/\.md$/, ''))}</button></p>` : ''}</div>
    </details>` : '';
  slot.innerHTML = `
    <div class="project-sections">
      <div class="project-sec-bar" role="group" aria-label="Sections"><span class="project-field-label">Sections</span>${chips}<span class="project-muted" title="The project's Log is always kept in its wiki spot">+ Log</span></div>
      ${fold('build', _buildHtml(data, writable, ed))}
      ${fold('place', _placeHtml(data, writable, ed))}
      ${fold('media', _mediaHtml(data, writable, ed))}
    </div>`;
  _wire(slot, data);
  _upgradeDates(slot);
  if (on.has('media') && data.media?.album_id && _isOpen(pid, 'media', data)) _thumbs(slot, data.media.album_id);
}

function _summaryOf(sec, data) {
  if (sec === 'build') {
    const t = data.totals || {};
    const bits = [];
    if ((data.build?.parts || []).length) bits.push(`${t.parts?.have || 0}/${data.build.parts.length} parts`);
    if (t.spent) bits.push(`spent ${_money(t.spent, t.currency)}${t.budget != null ? ` of ${_money(t.budget, t.currency)}` : ''}`);
    return bits.length ? `<span class="project-badge">${esc(bits.join(' · '))}</span>` : '';
  }
  if (sec === 'place') {
    const p = data.place || {};
    const target = p.dates?.done ? `done ${_day(p.dates.done)}` : p.dates?.target ? `target ${_day(p.dates.target)}` : '';
    const bits = [p.place?.name, target].filter(Boolean);
    return bits.length ? `<span class="project-badge">${esc(bits.join(' · '))}</span>` : '';
  }
  const m = data.media || {};
  const n = (rows, one) => (rows || []).length ? `${rows.length} ${one}${rows.length === 1 ? '' : 's'}` : '';
  const bits = [n(m.measurements, 'measurement'), m.specs ? 'specs' : '', n(m.datasheets, 'datasheet')].filter(Boolean);
  return bits.length ? `<span class="project-badge">${esc(bits.join(' · '))}</span>` : '';
}

function _buildHtml(data, w, ed) {
  const b = data.build || {};
  const t = data.totals || {};
  const cur = b.currency || '';
  const fieldsEdit = ed?.key === 'build:fields';
  const budget = fieldsEdit ? `
    <div class="project-repo-row project-sec-fields" data-form="build:fields">
      <label class="project-field-label">Budget <input class="styled-prompt-input" data-f="budget" inputmode="decimal" value="${esc(ed.draft.budget ?? '')}"></label>
      <label class="project-field-label">Currency <input class="styled-prompt-input" data-f="currency" maxlength="8" value="${esc(ed.draft.currency || '')}" placeholder="zł, EUR…"></label>
      <button type="button" class="memory-toolbar-btn project-primary" data-act="fields-save">Save</button>
      <button type="button" class="memory-toolbar-btn" data-act="fields-cancel">Cancel</button>
    </div>` : `
    <p class="project-repo-line project-sec-totals">
      <span>Budget <b>${esc(_money(t.budget, cur) || 'not set')}</b></span>
      <span>Planned <b>${esc(_money(t.planned, cur) || '0')}</b></span>
      <span>Spent <b>${esc(_money(t.spent, cur) || '0')}</b></span>
      ${t.left != null ? `<span${t.left < 0 ? ' class="project-status-warn"' : ''}>Left <b>${esc(_money(t.left, cur))}</b></span>` : ''}
      ${w ? `<button type="button" class="memory-toolbar-btn" data-act="fields-edit" data-form="build:fields">${_i('square-pen')}<span>Budget</span></button>` : ''}
    </p>`;
  const ctx = (key) => ({ writable: w, cur, states: data.part_states || ['need', 'ordered', 'have'], editing: ed?.key === key ? ed : null });
  return `${budget}
    <section class="project-doc-section"><h6>Parts</h6>${_tableHtml('build:parts', b.parts || [], ctx('build:parts'))}</section>
    <section class="project-doc-section"><h6>Purchases</h6>${_tableHtml('build:purchases', b.purchases || [], ctx('build:purchases'))}</section>`;
}

function _placeHtml(data, w, ed) {
  const p = data.place || {};
  const d = p.dates || {};
  const editing = ed?.key === 'place:fields';
  const head = editing ? `
    <div class="project-main-edit project-sec-fields" data-form="place:fields">
      <span class="project-field-label">Place</span>${_cellEdit({ k: 'place', label: 'Place', type: 'entity' }, ed.draft)}
      <div class="project-repo-row">${['start', 'target', 'done'].map(k => `<label class="project-field-label">${k[0].toUpperCase() + k.slice(1)} <input type="date" class="styled-prompt-input" data-f="${k}" value="${esc(ed.draft.dates?.[k] || '')}"></label>`).join('')}</div>
      <div class="project-actions"><button type="button" class="memory-toolbar-btn" data-act="fields-cancel">Cancel</button><button type="button" class="memory-toolbar-btn project-primary" data-act="fields-save">Save</button></div>
    </div>` : `
    <p class="project-repo-line">${_i('map-pin')}${p.place ? _entLink(p.place) : '<span class="project-muted">No place set.</span>'}
      ${['start', 'target', 'done'].map(k => d[k] ? `<span class="project-badge" title="${k}">${k} ${esc(_day(d[k]))}</span>` : '').join('')}
      ${w ? `<button type="button" class="memory-toolbar-btn" data-act="fields-edit" data-form="place:fields">${_i('square-pen')}<span>Edit</span></button>` : ''}</p>`;
  return `${head}<section class="project-doc-section"><h6>People</h6>${_tableHtml('place:people', p.people || [], { writable: w, cur: '', states: [], editing: ed?.key === 'place:people' ? ed : null })}</section>`;
}

function _mediaHtml(data, w, ed) {
  const m = data.media || {};
  const specsEdit = ed?.key === 'media:fields';
  const album = m.album_id
    ? `<div class="project-sec-thumbs" data-album="${esc(m.album_id)}"></div>
       <p class="project-repo-line"><button type="button" class="memory-toolbar-btn" data-act="album-open">${_i('image')}<span>Open album</span></button>
       ${w ? `<label class="memory-toolbar-btn">${_i('upload')}<span>Add photos</span><input type="file" accept="image/*,video/*" multiple hidden data-act="album-upload"></label>` : ''}</p>`
    : `<p class="project-repo-line"><span class="project-muted">No album yet.</span>${w ? `<button type="button" class="memory-toolbar-btn" data-act="album-make">${_i('plus')}<span>Make the project album</span></button>` : ''}</p>`;
  const specs = specsEdit
    ? `<div class="project-main-edit" data-form="media:fields"><textarea class="styled-prompt-input project-textarea" data-f="specs" rows="6" aria-label="Specs">${esc(ed.draft.specs || '')}</textarea>
       <div class="project-actions"><button type="button" class="memory-toolbar-btn" data-act="fields-cancel">Cancel</button><button type="button" class="memory-toolbar-btn project-primary" data-act="fields-save">Save</button></div></div>`
    : `${m.specs ? `<p class="project-repo-notes">${esc(m.specs)}</p>` : '<p class="project-muted">No specs yet.</p>'}${w ? `<div><button type="button" class="memory-toolbar-btn" data-act="fields-edit" data-form="media:fields">${_i('square-pen')}<span>Edit specs</span></button></div>` : ''}`;
  const ctx = (key) => ({ writable: w, cur: '', states: [], editing: ed?.key === key ? ed : null });
  return `<section class="project-doc-section"><h6>Photos</h6>${album}</section>
    <section class="project-doc-section"><h6>Measurements</h6>${_tableHtml('media:measurements', m.measurements || [], ctx('media:measurements'))}</section>
    <section class="project-doc-section"><h6>Specs</h6>${specs}</section>
    <section class="project-doc-section"><h6>Datasheets</h6>${_tableHtml('media:datasheets', m.datasheets || [], ctx('media:datasheets'))}</section>
    <p class="project-muted">3D / CAD files go in the Files tab.</p>`;
}

async function _thumbs(slot, albumId) {
  const box = slot.querySelector('.project-sec-thumbs');
  if (!box) return;
  try {
    const out = await apiJson('/api/gallery/library', { query: { album: albumId, limit: THUMBS } });
    if (!box.isConnected) return;
    const items = out.items || [];
    box.innerHTML = items.length
      ? items.map(it => `<button type="button" class="project-sec-thumb" data-img="${esc(it.id)}" title="${esc(it.prompt || '')}"><img src="${esc(it.url)}" alt="" loading="lazy"></button>`).join('')
        + (out.total > items.length ? `<span class="project-muted">+${out.total - items.length}</span>` : '')
      : '<p class="project-muted">No photos yet.</p>';
  } catch (e) { box.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`; }
}

function _upgradeDates(slot) {
  slot.querySelectorAll('input[type="date"]').forEach(el => { try { dateField(el); } catch (_) { /* plain input */ } });
}

// ── wiring ──────────────────────────────────────────────────────

function _rowsOf(data, key) {
  const [sec, tbl] = key.split(':');
  return data[sec]?.[tbl] || [];
}

function _readRow(tr, key, draft) {
  for (const c of TABLES[key].cols) {
    const el = tr.querySelector(`[data-f="${c.k}"]`);
    if (!el) continue;
    if (c.type === 'check') draft[c.k] = el.checked;
    else draft[c.k] = el.value.trim();
  }
  const pending = tr.querySelector('[data-link-input]')?.value.trim();
  if (pending) {
    draft.links = [...(draft.links || []), safeUrl(pending, { allow: WEB }) ? { kind: 'url', url: pending } : { kind: 'wiki', path: pending }];
  }
  return draft;
}

function _rowBody(key, draft) {
  const out = {};
  for (const c of TABLES[key].cols) {
    let v = draft[c.k];
    if (c.type === 'entity') v = v ? { id: v.id } : null;
    if (c.type === 'number' && v === '') v = null;
    out[c.k] = v;
  }
  if (key === 'place:people') { out.entity = draft.entity ? { id: draft.entity.id } : null; }
  return out;
}

function _wireOnce(slot) {
  if (slot._secWired) return;
  slot._secWired = true;
  const fail = (e) => uiModule.showError(errorText(e));
  slot.addEventListener('click', (e) => {
    const data = slot._secData;
    if (!data) return;
    const ent = e.target.closest('[data-ent]');
    if (ent) { openEntity(ent.dataset.ent); return; }
    const wiki = e.target.closest('[data-wiki]');
    if (wiki) { window.libraryModule?.openPage?.(wiki.dataset.wiki); return; }
    const chip = e.target.closest('[data-link]');
    if (chip) {
      const row = _rowsOf(data, 'build:purchases').find(r => r.id === chip.closest('[data-row]')?.dataset.row);
      const l = row?.links?.[+chip.dataset.link];
      if (!l) return;
      if (l.kind === 'url') window.open(safeUrl(l.url), '_blank', 'noopener');
      else if (l.kind === 'wiki') window.libraryModule?.openPage?.(l.path);
      else import('../ui/boot/lazyModules.js').then(L => L.loaded('email'))
        .then(m => m.openEmailFromTool({ account: l.account || undefined, folder: l.folder, uid: l.uid })).catch(fail);
      return;
    }
    const img = e.target.closest('[data-img]');
    if (img) { galleryModule.openGalleryImage(img.dataset.img); }
  });
}

function _wire(slot, data) {
  _wireOnce(slot);
  const { pid } = slot._secCtx;
  const redraw = () => _draw(slot, data);
  const fail = (e) => uiModule.showError(errorText(e));
  slot.querySelectorAll('.project-sec-fold').forEach(f => f.addEventListener('toggle', () => {
    if (f.open !== _isOpen(pid, f.dataset.fold, data)) _folds(pid)[f.dataset.fold] = f.open;
    if (f.open && f.dataset.fold === 'media' && data.media?.album_id) _thumbs(slot, data.media.album_id);
  }));
  slot.querySelectorAll('[data-sec]').forEach(b => b.addEventListener('click', async () => {
    const on = new Set(data.on || []);
    if (on.has(b.dataset.sec)) on.delete(b.dataset.sec); else { on.add(b.dataset.sec); _folds(pid)[b.dataset.sec] = true; }
    b.disabled = true;
    try {
      const out = await _send(slot, 'PUT', '', { on: [...on] });
      slot._secCtx.onOn?.(out.on);
    } catch (e) { fail(e); b.disabled = false; }
  }));
  slot.querySelectorAll('[data-act="row-add"]').forEach(b => b.addEventListener('click', () => {
    _edit.set(pid, { key: b.dataset.table, id: 'new', draft: b.dataset.table === 'build:parts' ? { qty: 1, state: 'need' } : {} });
    redraw();
    slot.querySelector('.project-sec-editing input:not([type="hidden"])')?.focus();
  }));
  slot.querySelectorAll('[data-act="row-edit"]').forEach(b => b.addEventListener('click', () => {
    const key = b.closest('[data-table]').dataset.table;
    const id = b.closest('[data-row]').dataset.row;
    const row = _rowsOf(data, key).find(r => r.id === id);
    _edit.set(pid, { key, id, draft: JSON.parse(JSON.stringify(row || {})) });
    redraw();
  }));
  slot.querySelectorAll('[data-act="row-del"]').forEach(b => b.addEventListener('click', async () => {
    const key = b.closest('[data-table]').dataset.table;
    const [sec, table] = key.split(':');
    b.disabled = true;
    try { await _send(slot, 'PATCH', `/${sec}`, { table, remove: [b.closest('[data-row]').dataset.row] }); } catch (e) { fail(e); b.disabled = false; }
  }));
  const ed = _edit.get(pid);
  if (!ed) return;
  const tr = slot.querySelector('.project-sec-editing');
  const form = slot.querySelector(`[data-form="${ed.key}"]:not(button)`);
  const host = tr || form;
  if (host) {
    host.querySelectorAll('[data-ent-input]').forEach(input => attachEntityPicker(input, {
      placeholderKind: input.dataset.entInput === 'place' ? 'place' : input.dataset.entInput === 'entity' ? 'person' : 'org',
      onPick: (picked) => {
        if (tr) _readRow(tr, ed.key, ed.draft);
        ed.draft[input.dataset.entInput] = { id: picked.id, name: picked.name, kind: picked.kind };
        redraw();
      },
    }));
    host.querySelectorAll('[data-clear]').forEach(b => b.addEventListener('click', () => {
      if (tr) _readRow(tr, ed.key, ed.draft);
      ed.draft[b.dataset.clear] = null; redraw();
    }));
    host.querySelectorAll('[data-unlink]').forEach(b => b.addEventListener('click', () => {
      _readRow(tr, ed.key, ed.draft);
      ed.draft.links.splice(+b.dataset.unlink, 1); redraw();
    }));
    host.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.preventDefault(); _cancelEdit(slot); }
      else if (e.key === 'Enter' && e.target.matches('input:not([data-ent-input])')) { e.preventDefault(); host.querySelector('[data-act="row-save"], [data-act="fields-save"]')?.click(); }
    });
  }
  slot.querySelector('[data-act="row-cancel"]')?.addEventListener('click', () => _cancelEdit(slot));
  slot.querySelector('[data-act="row-save"]')?.addEventListener('click', async (e) => {
    const [sec, table] = ed.key.split(':');
    _readRow(tr, ed.key, ed.draft);
    const row = _rowBody(ed.key, ed.draft);
    if (ed.id !== 'new') row.id = ed.id;
    e.currentTarget.disabled = true;
    try { await _send(slot, 'PATCH', `/${sec}`, { table, rows: [row] }); } catch (err) { fail(err); e.currentTarget.disabled = false; }
  });
}

function _fieldsDraft(key, data) {
  if (key === 'build:fields') return { budget: data.build?.budget ?? '', currency: data.build?.currency || '' };
  if (key === 'place:fields') return { place: data.place?.place || null, dates: { ...(data.place?.dates || {}) } };
  return { specs: data.media?.specs || '' };
}

function _fieldsBody(key, form, draft) {
  const v = (f) => form.querySelector(`[data-f="${f}"]`)?.value.trim() ?? '';
  if (key === 'build:fields') return { budget: v('budget') === '' ? null : v('budget'), currency: v('currency') };
  if (key === 'place:fields') return { place: draft.place ? { id: draft.place.id } : null, dates: { start: v('start'), target: v('target'), done: v('done') } };
  return { specs: form.querySelector('[data-f="specs"]').value };
}

document.addEventListener('click', async (e) => {
  const btn = e.target.closest?.('.project-sections [data-act]');
  if (!btn) return;
  const slot = btn.closest('.project-sections')?.parentElement;
  if (!slot?._secCtx) return;
  const pid = slot._secCtx.pid;
  const data = slot._secData;
  if (!data) return;
  const act = btn.dataset.act;
  const fail = (err) => uiModule.showError(errorText(err));
  if (act === 'fields-edit') {
    const key = btn.dataset.form;
    _edit.set(pid, { key, id: null, draft: _fieldsDraft(key, data) });
    _draw(slot, data);
  } else if (act === 'fields-cancel') _cancelEdit(slot);
  else if (act === 'fields-save') {
    const ed = _edit.get(pid);
    const form = btn.closest('[data-form]');
    if (!ed || !form) return;
    btn.disabled = true;
    try { await _send(slot, 'PATCH', `/${ed.key.split(':')[0]}`, { fields: _fieldsBody(ed.key, form, ed.draft) }); } catch (err) { fail(err); btn.disabled = false; }
  } else if (act === 'album-make') {
    btn.disabled = true;
    try { await _send(slot, 'POST', '/media/album'); } catch (err) { fail(err); btn.disabled = false; }
  } else if (act === 'album-open') {
    galleryModule.openGalleryAlbum(data.media.album_id);
  }
});

document.addEventListener('change', async (e) => {
  const input = e.target.closest?.('.project-sections [data-act="album-upload"]');
  if (!input) return;
  const slot = input.closest('.project-sections')?.parentElement;
  const albumId = slot?._secData?.media?.album_id;
  if (!albumId) return;
  const files = [...(input.files || [])];
  let done = 0;
  for (const file of files) {
    const form = new FormData();
    form.append('file', file);
    form.append('album_id', albumId);
    try { await apiJson('/api/gallery/upload', { method: 'POST', form }); done += 1; } catch (err) { uiModule.showError(errorText(err, `${file.name} not added`)); }
  }
  input.value = '';
  if (done) {
    uiModule.showToast(`Added ${done} photo${done === 1 ? '' : 's'} to the project album`);
    window.dispatchEvent(new CustomEvent('gallery-albums-changed'));
    _thumbs(slot, albumId);
  }
});

export default { renderSections, loadSections, forgetSections, sectionsOn };
