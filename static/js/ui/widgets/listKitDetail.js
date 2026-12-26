import { enhanceTabStrip } from './libraryChrome.js';
import { renderLoading, renderError } from './panelStates.js';
import { icon } from './icons.js';
import { esc } from './escape.js';

/** Ordered tab list: add / remove / visible / pick. Pure (no DOM). */
export function tabRegistry(tabs = []) {
  const list = [];
  const valid = t => t && typeof t.key === 'string' && t.key && typeof t.render === 'function';
  const reg = {
    list: () => list.slice(),
    keys: () => list.map(t => t.key),
    get: key => list.find(t => t.key === key) || null,
    /** Add `def`; `after` / `before` a key (missing key: end). Same key replaces in place. */
    add(def, { after = null, before = null } = {}) {
      if (!valid(def)) throw new Error('tab needs key and render');
      const at = list.findIndex(t => t.key === def.key);
      if (at >= 0) { list[at] = def; return reg; }
      let i = list.length;
      if (after != null) { const a = list.findIndex(t => t.key === after); if (a >= 0) i = a + 1; }
      else if (before != null) { const b = list.findIndex(t => t.key === before); if (b >= 0) i = b; }
      list.splice(i, 0, def);
      return reg;
    },
    remove(key) { const i = list.findIndex(t => t.key === key); if (i >= 0) list.splice(i, 1); return reg; },
    /** Tabs shown for `item` (when() true or absent). */
    visible(item) {
      return list.filter((t) => { try { return typeof t.when !== 'function' || !!t.when(item); } catch (_) { return false; } });
    },
    /** Key to show: `want` if visible, else `fallback` if visible, else first visible. */
    pick(item, want, fallback) {
      const vis = reg.visible(item).map(t => t.key);
      if (want && vis.includes(want)) return want;
      if (fallback && vis.includes(fallback)) return fallback;
      return vis[0] || null;
    },
  };
  for (const t of tabs || []) reg.add(t);
  return reg;
}

const BACK = icon('chevron-left', { size: 14 });
const CLOSE = icon('x', { size: 14 });

/**
 * Mount a detail into `host`. opts:
 *   kit, onClose(), onTab(key), back (bool: show Back, else CSS decides), closeLabel,
 *   changed(item) -> Promise<{lines, html}> | null   ("What changed" above the tabs)
 * Returns { show(item, {tab}), update(item), close(), refreshTab(key), addTab(def, pos), removeTab(key),
 *           tabs, item, tab, isOpen(), destroy() }.
 */
export function createDetail(host, spec = {}, opts = {}) {
  const tabs = tabRegistry(spec.tabs || []);
  host.classList.add('lk-detail');
  host.innerHTML = `<div class="lk-detail-head">
      <button type="button" class="memory-toolbar-btn lk-detail-back" aria-label="Back to the list" title="Back">${BACK}<span>Back</span></button>
      <div class="lk-detail-title"></div>
      <button type="button" class="todo-icon-btn lk-detail-close" aria-label="${esc(opts.closeLabel || 'Close details')}" title="Close (Esc)">${CLOSE}</button>
    </div>
    <div class="lk-changed" hidden></div>
    <div class="lk-tabs" role="tablist" aria-label="Sections" hidden></div>
    <div class="lk-detail-body"></div>`;
  const $ = s => host.querySelector(s);
  const headEl = $('.lk-detail-title');
  const changedEl = $('.lk-changed');
  const strip = $('.lk-tabs');
  const body = $('.lk-detail-body');
  if (opts.back) host.classList.add('lk-detail-has-back');

  let item = null;
  let active = null;
  let open = false;
  let itemCtl = null;
  const tabCtl = new Map();
  const drawn = new Set();
  let stripApi = null;

  const sameItem = (a, b) => a === b || (!!a && !!b && !!opts.idOf && opts.idOf(a) === opts.idOf(b));
  const ctxFor = (key, signal) => ({ tab: key, item, signal, kit: opts.kit || null, refresh: () => refreshTab(key) });

  function bodyFor(key) {
    let el = body.querySelector(`:scope > [data-tab-body="${CSS.escape(key)}"]`);
    if (!el) {
      el = document.createElement('div');
      el.className = 'lk-tab-body';
      el.setAttribute('role', 'tabpanel');
      el.dataset.tabBody = key;
      el.id = `lk-tab-body-${Math.random().toString(36).slice(2, 9)}`;
      body.appendChild(el);
    }
    return el;
  }

  function drawStrip() {
    const vis = tabs.visible(item);
    strip.hidden = vis.length < 2;
    strip.innerHTML = vis.map((t) => {
      let badge = 0;
      try { badge = Number(t.badge?.(item)) || 0; } catch (_) { badge = 0; }
      const on = t.key === active;
      return `<button type="button" class="lk-tab${on ? ' active' : ''}" role="tab" data-tab="${esc(t.key)}" aria-selected="${on}"`
        + ` aria-controls="${esc(bodyFor(t.key).id)}" tabindex="${on ? 0 : -1}"><span>${esc(t.label || t.key)}</span>`
        + `${badge > 0 ? `<span class="lk-tab-badge">${badge > 99 ? '99+' : badge}</span>` : ''}</button>`;
    }).join('');
    if (!strip.hidden && !stripApi) stripApi = enhanceTabStrip(strip, { tabSelector: '.lk-tab', label: 'Sections' });
    stripApi?.sync();
  }

  async function drawTab(key, { force = false } = {}) {
    const t = tabs.get(key);
    if (!t || !item) return;
    const el = bodyFor(key);
    if (drawn.has(key) && !force) return;
    drawn.add(key);
    tabCtl.get(key)?.abort();
    const ctl = new AbortController();
    tabCtl.set(key, ctl);
    const forItem = item;
    const signal = AbortSignal.any ? AbortSignal.any([ctl.signal, itemCtl.signal]) : ctl.signal;
    if (typeof t.load !== 'function') {
      try { el.replaceChildren(); t.render(el, item, ctxFor(key, signal)); } catch (e) { console.error('[listKit] tab', key, e); }
      return;
    }
    renderLoading(el);
    let data;
    try {
      data = await t.load(item, { signal });
    } catch (error) {
      if (signal.aborted || !sameItem(item, forItem)) return;
      drawn.delete(key);
      renderError(el, { text: t.errorText || `Couldn't load ${String(t.label || key).toLowerCase()}.`, error,
        onRetry: () => drawTab(key, { force: true }) });
      return;
    } finally {
      if (tabCtl.get(key) === ctl) tabCtl.delete(key);
    }
    if (signal.aborted || !sameItem(item, forItem)) return;
    try { el.replaceChildren(); t.render(el, item, data, ctxFor(key, signal)); } catch (e) { console.error('[listKit] tab', key, e); }
  }

  function setTab(key, { notify = true } = {}) {
    const want = tabs.pick(item, key, spec.defaultTab);
    active = want;
    drawStrip();
    if (want) bodyFor(want);
    for (const el of body.querySelectorAll(':scope > .lk-tab-body')) el.hidden = el.dataset.tabBody !== want;
    if (want) drawTab(want);
    if (notify) opts.onTab?.(want);
    return want;
  }

  function drawHead() {
    let h = '';
    try { h = spec.head ? spec.head(item, ctxFor(active, itemCtl.signal)) : ''; } catch (e) { console.error('[listKit] head', e); }
    if (h instanceof Element) { if (h.parentNode !== headEl || headEl.childNodes.length !== 1) headEl.replaceChildren(h); }
    else headEl.innerHTML = h || '';
  }

  function drawChanged() {
    changedEl.hidden = true;
    changedEl.replaceChildren();
    const p = opts.changed ? opts.changed(item) : null;
    if (!p || typeof p.then !== 'function') return;
    const forItem = item;
    p.then((d) => {
      if (item !== forItem || !d) return;
      const lines = Array.isArray(d.lines) ? d.lines.filter(Boolean) : [];
      if (!d.html && !lines.length) return;
      changedEl.innerHTML = d.html || (`<details class="fold seen-diff"><summary>What changed</summary>`
        + `<ul class="seen-diff-body lk-changed-lines">${lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul></details>`);
      changedEl.classList.toggle('lk-changed-html', !!d.html);
      changedEl.hidden = false;
      if (!d.html) {
        import('./newSince.js').then((m) => {
          m.watchDiffToggles();
          const det = changedEl.querySelector(':scope > details.seen-diff');
          if (det && item === forItem && m.diffOpen()) det.open = true;
        }).catch(() => {});
      }
    }).catch(() => {});
  }

  function show(next, { tab = null } = {}) {
    const same = open && item && next && opts.idOf && opts.idOf(item) === opts.idOf(next);
    if (!same) {
      itemCtl?.abort();
      itemCtl = new AbortController();
      for (const c of tabCtl.values()) c.abort();
      tabCtl.clear();
      drawn.clear();
      body.replaceChildren();
    }
    item = next;
    open = true;
    host.hidden = false;
    drawHead();
    if (!same) drawChanged();
    return setTab(tab || active, { notify: !same || tab != null });
  }

  /** Same item, new data: head + drawn static tabs redraw; loaded tabs keep their data. */
  function update(next) {
    if (!open) return;
    item = next;
    drawHead();
    drawStrip();
    for (const key of [...drawn]) {
      const t = tabs.get(key);
      if (t && typeof t.load !== 'function') { drawn.delete(key); if (key === active) drawTab(key); }
    }
  }

  function refreshTab(key) {
    if (!open) return;
    drawn.delete(key);
    if (key === active) drawTab(key, { force: true });
  }

  function close() {
    if (!open) return;
    open = false;
    itemCtl?.abort();
    for (const c of tabCtl.values()) c.abort();
    tabCtl.clear();
    drawn.clear();
    item = null;
    host.hidden = true;
    body.replaceChildren();
    headEl.replaceChildren();
    changedEl.hidden = true;
  }

  strip.addEventListener('click', (e) => {
    const b = e.target.closest('.lk-tab');
    if (!b || b.dataset.tab === active) return;
    setTab(b.dataset.tab);
  });
  $('.lk-detail-close').addEventListener('click', () => opts.onClose ? opts.onClose() : close());
  $('.lk-detail-back').addEventListener('click', () => opts.onClose ? opts.onClose() : close());
  host.hidden = true;

  return {
    show, update, close, refreshTab,
    addTab(def, pos = {}) { tabs.add(def, pos); if (open) { drawStrip(); if (def.key === active) refreshTab(def.key); } },
    removeTab(key) { tabs.remove(key); if (open && key === active) setTab(null); else if (open) drawStrip(); },
    setTab: key => (open ? setTab(key) : null),
    tabs,
    get item() { return item; },
    get tab() { return active; },
    isOpen: () => open,
    destroy() { close(); host.replaceChildren(); },
  };
}

const listKitDetail = { tabRegistry, createDetail };
export default listKitDetail;
