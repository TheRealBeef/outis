// Built-in packs manager. Turn whole art-style packs (Rounded, Simple, Professional, ...) or single items in them
// on or off for this user. Off = not offered anywhere (agent, Create pickers, the Animation library); files are
// never deleted. Opened from Studio > Animation library (Packs button) and Settings > Visuals (next to Default art
// style). API: GET / POST /api/studio/packs (src/gallery/asset_packs.py).

import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { friendlyError, loadingHtml } from '../ui/widgets/panelStates.js';
import { debounce } from '../ui/widgets/timing.js';
import uiModule, { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';

const API = '/api/studio/packs';

/** Open the manager; `onChanged()` runs after each change (the library reloads). Returns the dialog. */
export function openPackManager({ onChanged } = {}) {
  const S = { data: null, style: '', q: '', picked: new Set() };
  const body = document.createElement('div');
  body.className = 'pack-mgr';
  body.innerHTML = `
    <p class="pack-mgr-note" data-role="note" role="status"></p>
    <div class="pack-mgr-packs" data-role="packs" role="list" aria-label="Packs">${loadingHtml('Loading packs…')}</div>
    <div class="pack-mgr-items-head">
      <select class="gallery-sort" data-role="style" aria-label="Pack"></select>
      <input type="search" class="gallery-search" data-role="q" placeholder="Search items" aria-label="Search items" autocomplete="off">
    </div>
    <div class="pack-mgr-bulk" data-role="bulk">
      <label class="studio-lib-check"><input type="checkbox" data-role="all"> All shown</label>
      <button type="button" class="admin-btn-sm" data-act="on" disabled>Turn on</button>
      <button type="button" class="admin-btn-sm" data-act="off" disabled>Turn off</button>
    </div>
    <div class="pack-mgr-items" data-role="items" role="list" aria-label="Items"></div>
    <p class="studio-lib-err" role="alert" data-role="err"></p>`;
  const $ = (r) => body.querySelector(`[data-role="${r}"]`);
  const err = $('err');

  const set = async (payload) => {
    err.textContent = '';
    try {
      S.data = await apiJson(API, { body: payload, fallback: 'Not saved' });
      paint();
      onChanged?.();
    } catch (e) { err.textContent = friendlyError(e, 'Not saved.'); }
  };
  const pack = () => (S.data?.packs || []).find(p => p.style === S.style) || (S.data?.packs || [])[0];
  const shown = () => {
    const p = pack();
    if (!p) return [];
    const words = S.q.toLowerCase().split(/\s+/).filter(Boolean);
    return p.items.filter(it => words.every(w => `${it.name} ${it.id} ${it.group}`.toLowerCase().includes(w)));
  };

  function paint() {
    const d = S.data;
    if (!d) return;
    $('note').textContent = d.note || `Default art style in use: ${d.default_in_use}.`;
    $('packs').innerHTML = d.packs.map(p => {
      const on = p.items.filter(i => i.enabled).length;
      return `<label class="pack-mgr-pack${p.enabled ? '' : ' pack-mgr-off'}" role="listitem">
        <input type="checkbox" data-pack="${esc(p.style)}"${p.enabled ? ' checked' : ''} aria-label="${esc(p.label)} pack on">
        <span class="pack-mgr-name">${esc(p.label)}</span>
        <span class="pack-mgr-count">${p.enabled ? `${on} of ${p.items.length} items on` : 'Off'}</span></label>`;
    }).join('');
    const sel = $('style');
    if (!S.style) S.style = d.packs[0]?.style || '';
    sel.innerHTML = d.packs.map(p => `<option value="${esc(p.style)}"${p.style === S.style ? ' selected' : ''}>${esc(p.label)} items</option>`).join('');
    const rows = shown();
    const p = pack();
    $('items').innerHTML = rows.map(it => `<div class="pack-mgr-item${it.enabled && p.enabled ? '' : ' pack-mgr-off'}" role="listitem">
        <input type="checkbox" data-pick="${esc(it.ref)}"${S.picked.has(it.ref) ? ' checked' : ''} aria-label="Select ${esc(it.name)}">
        <span class="pack-mgr-name">${esc(it.name)}</span><span class="pack-mgr-count">${esc(it.group.replace(/_/g, ' '))}</span>
        <label class="pack-mgr-switch"><input type="checkbox" role="switch" data-item="${esc(it.ref)}"${it.enabled ? ' checked' : ''}${p.enabled ? '' : ' disabled'} aria-label="${esc(it.name)} on"> On</label>
      </div>`).join('') || `<p class="studio-lib-hint">No items match.</p>`;
    $('all').checked = rows.length > 0 && rows.every(it => S.picked.has(it.ref));
    const any = S.picked.size > 0;
    body.querySelectorAll('[data-act]').forEach(b => { b.disabled = !any; });
  }

  body.addEventListener('change', (e) => {
    const t = e.target;
    if (t.dataset.pack) set({ styles: [t.dataset.pack], enabled: t.checked });
    else if (t.dataset.item) set({ items: [t.dataset.item], enabled: t.checked });
    else if (t.dataset.pick) { if (t.checked) S.picked.add(t.dataset.pick); else S.picked.delete(t.dataset.pick); paint(); }
    else if (t.dataset.role === 'all') { shown().forEach(it => (t.checked ? S.picked.add(it.ref) : S.picked.delete(it.ref))); paint(); }
    else if (t.dataset.role === 'style') { S.style = t.value; S.picked.clear(); paint(); }
  });
  $('q').addEventListener('input', debounce(() => { S.q = $('q').value.trim(); paint(); }, 150));
  body.addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]');
    if (!b || !S.picked.size) return;
    const items = [...S.picked];
    S.picked.clear();
    set({ items, enabled: b.dataset.act === 'on' }).then(() => uiModule.showToast?.(`${items.length} item${items.length === 1 ? '' : 's'} turned ${b.dataset.act}`));
  });

  const dlg = styledDialog({ title: 'Built-in packs', className: 'pack-mgr-box', body, closeButton: true,
    buttons: [{ label: 'Done', kind: 'primary', value: true }] });
  apiJson(API).then((d) => { S.data = d; paint(); }).catch((e) => { err.textContent = friendlyError(e, 'Could not load the packs.'); });
  return dlg;
}

/** Settings > Visuals row (beside Default art style): what is on, and the manager button. */
export function renderPacksRow(ctx = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'set-row-wrap';
  wrap.dataset.settingRow = 'visual_asset_packs';
  wrap.innerHTML = `
    <div class="settings-row set-row"><span class="settings-label">Built-in packs</span>
      <div class="set-row-control"><button type="button" class="admin-btn-sm" data-open-packs${ctx.readonly ? ' disabled' : ''}>Manage packs</button></div></div>
    <div class="admin-toggle-sub" data-role="sum">Turn art-style packs or single items on or off for you. Off items are not offered to the agent, in Create or in the Animation library; nothing is deleted.</div>`;
  const sum = wrap.querySelector('[data-role="sum"]');
  const limit = (d) => {
    const sel = (ctx.body || ctx.host || document).querySelector?.('[data-setting-row="visual_art_style"] select');
    if (!sel) return;
    const on = new Set(d.packs.filter(p => p.enabled).map(p => p.style));
    for (const o of [...sel.options]) {
      const off = !on.has(o.value);
      o.hidden = off;
      o.disabled = off;
      if (off && o.selected) o.textContent = `${o.textContent.replace(/ \(off.*$/, '')} (off for you: ${d.default_in_use} is used)`;
    }
  };
  const refresh = () => apiJson(API).then((d) => {
    limit(d);
    const on = d.packs.filter(p => p.enabled).map(p => p.label);
    sum.textContent = `${on.length ? `On: ${on.join(', ')}.` : 'All packs off.'} ${d.note || ''} Off items are not offered to the agent, in Create or in the Animation library; nothing is deleted.`.trim();
  }).catch(() => {});
  refresh();
  wrap.querySelector('[data-open-packs]').addEventListener('click', () => openPackManager({ onChanged: refresh }));
  return wrap;
}

export default { openPackManager, renderPacksRow };
