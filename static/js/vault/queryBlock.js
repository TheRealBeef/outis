import { apiJson } from '../ui/boot/http.js';
import { errorHtml, errorText, loadingHtml, emptyHtml } from '../ui/widgets/panelStates.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';

const CACHE_MS = 15000;
const _cache = new Map();

/** Fence text -> result promise (shared by redraws within CACHE_MS). */
export function runQuery(src, { fresh = false } = {}) {
  const hit = _cache.get(src);
  if (!fresh && hit && Date.now() - hit.at < CACHE_MS) return hit.p;
  const p = apiJson('/api/vault/query', { method: 'POST', body: { source: src }, fallback: 'The query did not run' });
  _cache.set(src, { at: Date.now(), p });
  p.catch(() => { if (_cache.get(src)?.p === p) _cache.delete(src); });
  if (_cache.size > 50) _cache.delete(_cache.keys().next().value);
  return p;
}

/** Results forgotten (a page saved / ticked: the next draw asks again). */
export function forgetQueries() { _cache.clear(); }

/** One cell value as HTML. */
export function cellHtml(v, key) {
  if (v === null || v === undefined || v === '') return '';
  if (Array.isArray(v)) return v.map(x => esc(key === 'tags' ? '#' + String(x).replace(/^#/, '') : String(x))).join(', ');
  if (typeof v === 'boolean') return v ? 'yes' : 'no';
  return esc(String(v));
}

function _noun(res) {
  const n = res.total;
  const one = res.from === 'pages' ? 'page' : res.from === 'questions' ? 'question' : res.from === 'tasks' ? 'task' : 'item';
  return `${n} ${one}${n === 1 ? '' : 's'}${res.shown < n ? ` (first ${res.shown})` : ''}`;
}

function _linkHtml(row, text) {
  return `<a href="#" class="vault-q-link" data-path="${esc(row.path || '')}"${row.line ? ` data-line="${row.line}"` : ''}>${esc(text || row.title || row.path)}</a>`;
}

function _tickHtml(row, i) {
  if (!row.handle) return '';
  const open = row.status !== 'done' && row.status !== 'cancelled';
  return `<input type="checkbox" class="oi-tick vault-q-tick" data-i="${i}"${open ? '' : ' checked'} aria-label="${open ? 'Tick' : 'Untick'} ${esc(row.cells?.[0] ?? '')}">`;
}

/** Result -> HTML (table or list). */
export function resultHtml(res) {
  const cols = res.columns || [];
  const rows = res.rows || [];
  const items = res.from !== 'pages';
  const statusCol = cols.findIndex(c => c.key === 'status');
  const linkCol = cols.findIndex(c => c.key === (items ? 'page' : 'title'));
  const firstLink = linkCol < 0 ? 0 : -1;
  const ticks = items && res.from !== 'questions';
  const withStatus = (r) => ({ ...r, status: statusCol >= 0 ? r.cells[statusCol] : r.status });
  const head = `<div class="vault-q-head">${icon('table', { size: 13 })}<span class="vault-q-count">${esc(_noun(res))}</span>`
    + `<button type="button" class="doc-action-icon-btn vault-q-refresh" title="Run the query again" aria-label="Run the query again">${icon('refresh-cw', { size: 13 })}</button></div>`;
  if (!rows.length) return head + emptyHtml({ text: 'Nothing matches this query.', compact: true });
  const cell = (r, j) => {
    const c = cols[j];
    const html = cellHtml(r.cells[j], c.key);
    return j === linkCol || j === firstLink ? _linkHtml(r, String(r.cells[j] ?? '')) : html;
  };
  if (res.view === 'list') {
    return head + `<ul class="vault-q-list">${rows.map((r, i) => {
      const rest = cols.map((_c, j) => (j === 0 ? '' : cellHtml(r.cells[j], cols[j].key))).filter(Boolean);
      const first = linkCol === 0 || firstLink === 0 ? _linkHtml(r, String(r.cells[0] ?? '')) : cellHtml(r.cells[0], cols[0]?.key);
      return `<li>${ticks ? _tickHtml(withStatus(r), i) : ''}${first}${rest.length ? `<span class="vault-q-rest"> · ${rest.join(' · ')}</span>` : ''}${items && linkCol < 0 ? ` <span class="vault-q-rest">(${_linkHtml(r, r.title)})</span>` : ''}</li>`;
    }).join('')}</ul>`;
  }
  return head + `<div class="cm-vtable-scroll"><table class="vault-q-table"><thead><tr>${ticks ? '<th class="vault-q-tickcol" aria-label="Done"></th>' : ''}${cols.map(c => `<th>${esc(c.label)}</th>`).join('')}</tr></thead>`
    + `<tbody>${rows.map((r, i) => `<tr>${ticks ? `<td class="vault-q-tickcol">${_tickHtml(withStatus(r), i)}</td>` : ''}${cols.map((_c, j) => `<td>${cell(r, j)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

/**
 * Draw fence `src` into `box`; hooks: {openPath(path, line), readOnly}. Links open pages, ticks save
 * (not on a read-only page), Refresh runs it again.
 */
export function drawQueryBlock(box, src, hooks = {}) {
  box.classList.add('vault-q');
  box.innerHTML = loadingHtml('Running the query…');
  let res = null;
  const paint = (fresh = false) => runQuery(src, { fresh }).then((r) => {
    res = r;
    box.innerHTML = resultHtml(r);
  }).catch((err) => {
    box.innerHTML = `<div class="vault-q-head">${icon('table', { size: 13 })}<span class="vault-q-count">Query</span></div>`
      + (Number(err?.status) >= 400 && Number(err?.status) < 500
        ? emptyHtml({ icon: 'error', text: errorText(err, 'The query did not run'), compact: true, role: 'alert', className: 'panel-error' })
        : errorHtml({ text: errorText(err, 'The query did not run'), compact: true }));
  });
  box.addEventListener('click', async (e) => {
    const a = e.target.closest('.vault-q-link');
    if (a) {
      e.preventDefault();
      e.stopPropagation();
      hooks.openPath?.(a.dataset.path, Number(a.dataset.line) || 0, { side: e.ctrlKey || e.metaKey });
      return;
    }
    if (e.target.closest('.vault-q-refresh')) { e.preventDefault(); paint(true); return; }
    const tick = e.target.closest('.vault-q-tick');
    if (tick && res) {
      const row = res.rows[Number(tick.dataset.i)];
      if (!row?.handle || hooks.readOnly) { e.preventDefault(); return; }
      tick.disabled = true;
      try {
        await apiJson(`/api/vault/open-items/${tick.checked ? 'tick' : 'untick'}`, { method: 'POST', body: { handle: row.handle }, fallback: 'Not changed' });
        forgetQueries();
        hooks.onTicked?.(row);
      } catch (err) {
        tick.checked = !tick.checked;
        (window.uiModule?.showError || window.uiModule?.showToast)?.(errorText(err, 'Not changed'));
      }
      paint(true);
    }
  });
  paint();
  return box;
}
