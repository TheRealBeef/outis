import { el, settingRow, saveStatus, compactHints, markChangedRows, fieldFromSpec, specLabel as _strip, ICONS, advancedGroup, advancedHeading } from './kit.js';
import { postSettings } from './api.js';
import { onSettingsChanged, watchServerChanges, setPollSeconds } from './bus.js';
import { errorText, friendlyError } from '../ui/widgets/panelStates.js';
import { CARD_DEFS } from './cardDefs.js';
import { KEY_FIELD_IDS } from './toolPages.js?v=20261027b9';
import { whenPageShown } from './lazy.js';
import { apiJson } from '../ui/boot/http.js';
import { getSettingsPanel } from './registry.js';

export { CARD_DEFS };


let _specs = null;
let _specsP = null;

/** {key: spec} from server (cached; failed load retried). */
export function loadSpecs() {
  if (_specs) return Promise.resolve(_specs);
  if (!_specsP) {
    _specsP = apiJson('/api/auth/settings/specs')
      .then(data => {
        _specs = (data && data.specs) || {};
        if (data && data.poll_seconds) setPollSeconds(data.poll_seconds);
        return _specs;
      })
      .finally(() => { _specsP = null; });
  }
  return _specsP;
}

/** Key's spec (after loadSpecs), or null. */
export function specOf(key) { return (_specs && _specs[key]) || null; }

/** Choice key's [{value, label}] (after loadSpecs). */
export async function choicesOf(key) {
  const specs = await loadSpecs();
  return ((specs[key] && specs[key].choices) || []).map(c => ({ ...c }));
}

/** Label of ``value`` for choice key, or ''. */
export function choiceLabel(key, value) {
  const spec = specOf(key);
  const hit = spec && (spec.choices || []).find(c => _same(c.value, value));
  return hit ? hit.label : '';
}


let _valuesP = null;
let _valuesAt = 0;
let _valuesSeq = -1;
let _changeSeq = 0;
onSettingsChanged(() => { _changeSeq += 1; });

/** GET /api/auth/settings, shared within 300 ms absent changes. */
export function loadValues({ fresh = false } = {}) {
  const now = Date.now();
  if (_valuesP && _valuesSeq === _changeSeq && (!fresh || now - _valuesAt < 300)) return _valuesP;
  _valuesAt = now;
  _valuesSeq = _changeSeq;
  _valuesP = apiJson('/api/auth/settings')
    .catch(e => { _valuesP = null; throw e; });
  return _valuesP;
}

/** Own copy of the shared settings read (panels opening together send one GET). */
export function settingsSnapshot() {
  return loadValues({ fresh: true }).then(v => structuredClone(v));
}

function _same(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

function _camel(key) {
  return String(key).replace(/_([a-z0-9])/g, (_m, c) => c.toUpperCase());
}

/** Key's field id on its Settings page. */
export function fieldIdFor(key) {
  const mapped = KEY_FIELD_IDS[key];
  return mapped && !/^set-role-/.test(mapped) ? mapped : `set-${_camel(key)}`;
}


let _seq = 0;
const _pageInstances = new Set();
const _liveInstances = new Set();

function _share(from, patch) {
  const keys = Object.keys(patch);
  for (const other of _liveInstances) {
    if (other === from || !other.loaded) continue;
    const hit = keys.filter(k => other.rows.has(k) || other.keys.has(k));
    if (!hit.length) continue;
    hit.forEach(k => { other.values[k] = patch[k]; });
    _fill(other, hit);
  }
}

function _panelOf(node) {
  return node && node.closest ? node.closest('[data-settings-panel]') : null;
}

/**
 * Render card ``id`` into ``host``. ``mode``: 'page' | 'drawer' | 'embed'.
 * Returns {id, el, ready, reload(keys), dispose()} at once; fields disabled until loaded.
 */
export function renderCard(id, host, { mode = 'page', readonly = null, onSaved = null, bare = false } = {}) {
  const def = CARD_DEFS[id];
  if (!def || !host) return null;
  const token = `card-${id}-${++_seq}`;
  const isPage = mode === 'page';
  const isReadonly = () => (readonly == null ? (def.adminOnly !== false && !window._isAdmin) : !!readonly);
  host.dataset.settingsCard = id;
  host.dataset.cardMounted = mode;
  host.classList.add('set-card', 'set-grammar');
  host.replaceChildren();

  let statusHost;
  if (bare) {
    statusHost = el('div', { class: 'set-card-status' });
  } else if (isPage) {
    const h2 = el('h2', { class: 'set-card-title' });
    if (def.icon) h2.append(el('span', { class: 'set-card-icon', html: def.icon }));
    h2.append(document.createTextNode(def.title));
    statusHost = h2;
    host.append(h2);
  } else {
    const title = el('div', { class: 'set-drawer-section-title set-card-title' }, def.title);
    statusHost = title;
    host.append(title);
  }
  const status = saveStatus(statusHost);
  if (status.el) status.el.dataset.cardStatus = id;
  if (def.intro && !bare) host.append(el('div', { class: 'admin-toggle-sub set-card-intro' }, def.intro));
  const body = el('div', { class: 'settings-col set-card-body' });
  host.append(body);
  if (bare) host.append(statusHost);
  body.append(el('div', { class: 'admin-toggle-sub set-card-loading', role: 'status' }, 'Loading…'));

  const inst = {
    id, token, mode, el: host, values: {}, rows: new Map(), links: [], extras: [], disposers: [],
    ready: null, keys: new Set(def.keys || []), loaded: false, saves: 0,
  };
  let chain = Promise.resolve();

  const ctx = {
    def, mode, isPage, body, host, status, token,
    get readonly() { return isReadonly(); },
    get values() { return inst.values; },
    spec: specOf,
    strip: def.strip || [],
    /** Build generic row for ``key`` (opts: hint, info, scale, blank, placeholder, describe, rows, id). */
    row(key, opts = {}) { return _row(inst, ctx, key, opts); },
    /** Save several keys at once. */
    save(patch, opts = {}) { return _save(inst, ctx, patch, opts); },
    /** Run ``fn(values, changedKeys)`` after every load / reload / save. */
    onValues(fn) { inst.extras.push(fn); },
    /** Listener removed on dispose. */
    listen(target, type, fn, o) { target.addEventListener(type, fn, o); inst.disposers.push(() => target.removeEventListener(type, fn, o)); },
    fieldId(key) { return isPage ? fieldIdFor(key) : null; },
    label(key) { const s = specOf(key); return _strip(s ? s.label : key, def.strip); },
    queue(fn) { chain = chain.then(fn, fn); return chain; },
    get chain() { return chain; },
    set chain(p) { chain = p; },
    rerunRules() { _rules(inst); },
  };
  inst.ctx = ctx;

  async function load() {
    try {
      const [specs, values] = await Promise.all([loadSpecs(), loadValues({ fresh: true })]);
      inst.values = { ...values };
      body.replaceChildren();
      let adv = null;
      for (const r of def.rows || []) {
        let node = null;
        if (typeof r === 'function') node = await r(ctx);
        else if (r.custom) node = await r.custom(ctx);
        else if (r.heading) node = advancedHeading(r.heading);
        else if (r.link) node = _linkRow(inst, ctx, r);
        // Page HTML (ids, listeners kept) moved into the card; drawers never take it.
        else if (r.borrow) node = isPage ? document.querySelector(r.borrow) : null;
        else if (specs[r.key]) node = ctx.row(r.key, r);
        if (!node) continue;
        if (isAdvancedRow(r, specs)) {
          if (!adv) adv = advancedGroup({ id });
          adv.body.append(node);
        } else body.append(node);
      }
      if (adv) body.append(adv.el);
      if (typeof def.render === 'function') await def.render(ctx);
      inst.loaded = true;
      _fill(inst, null);
      host.dataset.cardLoaded = '1';
      compactHints(host);
      if (isPage) {
        const panel = _panelOf(host);
        if (panel) markChangedRows(panel);
      }
      if (want !== null) inst.reload([]);
    } catch (e) {
      body.replaceChildren(el('div', { class: 'admin-toggle-sub set-card-error', role: 'alert' },
        friendlyError(e, `${def.title}: the settings could not be loaded.`), ' ',
        el('button', { type: 'button', class: 'admin-btn-sm', 'data-card-retry': '' }, 'Retry')));
      body.querySelector('[data-card-retry]').addEventListener('click', () => { inst.ready = load(); });
    }
  }
  inst.ready = isPage
    ? new Promise(resolve => whenPageShown(host, () => { const p = load(); resolve(p); return p; }, null, { fields: true }))
    : load();

  // Changes during load reload after; newest overlapping reload wins, union of keys.
  let want = null;
  let reloadSeq = 0;
  const wantedNow = () => (want === '*' ? null : want.filter(k => inst.keys.has(k)));
  inst.reload = async (keys = null) => {
    const all = !keys || keys.includes('*');
    if (all || want === '*') want = '*';
    else want = [...new Set([...(want || []), ...keys])];
    if (!inst.loaded) return;
    const first = wantedNow();
    if (first && !first.length) { want = null; return; }
    const seq = ++reloadSeq;
    const saves = inst.saves;
    let values;
    try {
      values = await loadValues({ fresh: true });
    } catch (_) { return; /* keep shown; next change retries */ }
    if (seq !== reloadSeq || want === null) return;
    if (inst.saves !== saves) { inst.reload([]); return; }
    const wanted = wantedNow();
    want = null;
    if (wanted && !wanted.length) return;
    for (const k of wanted || Object.keys(values)) inst.values[k] = values[k];
    if (!wanted) inst.values = { ...values };
    _fill(inst, wanted);
    if (isPage) { const panel = _panelOf(host); if (panel) markChangedRows(panel); }
  };

  inst.disposers.push(onSettingsChanged(({ keys, source }) => {
    if (source === token) return;
    inst.reload(keys || ['*']);
  }));
  const onReset = (event) => inst.reload((event.detail && event.detail.keys && event.detail.keys.length) ? event.detail.keys : ['*']);
  document.addEventListener('outis:settings-reset', onReset);
  inst.disposers.push(() => document.removeEventListener('outis:settings-reset', onReset));
  if (!isPage) inst.disposers.push(watchServerChanges());

  inst.dispose = () => {
    for (const fn of inst.disposers.splice(0)) { try { fn(); } catch (_) { /* gone */ } }
    _pageInstances.delete(inst);
    _liveInstances.delete(inst);
  };
  if (isPage) _pageInstances.add(inst);
  _liveInstances.add(inst);
  if (typeof onSaved === 'function') inst.onSaved = onSaved;
  return inst;
}

/** Row goes in the card's Advanced group: own flag, or its key's spec flag. */
export function isAdvancedRow(r, specs = _specs || {}) {
  if (!r || typeof r !== 'object') return false;
  if (r.advanced) return true;
  return !!(r.key && specs[r.key] && specs[r.key].advanced);
}

function _row(inst, ctx, key, opts) {
  const spec = specOf(key);
  if (!spec) return null;
  inst.keys.add(key);
  const label = opts.label || _strip(spec.label, ctx.strip);
  const field = fieldFromSpec(spec, {
    id: opts.id !== undefined ? opts.id : ctx.fieldId(key), scale: opts.scale ?? spec.display?.scale, blank: opts.blank,
    showBlank: opts.showBlank, placeholder: opts.placeholder, rows: opts.rows, label, strip: ctx.strip,
    readonly: ctx.readonly,
  });
  if (field.input) field.input.dataset.settingKey = key;
  let control = field.node;
  const unit = opts.unit ?? spec.display?.unit;
  if (unit) {
    control = el('span', { class: 'set-row-control-inline' }, field.node, el('span', { class: 'set-unit' }, unit));
  }
  const wrap = (spec.kind === 'lines' || spec.kind === 'textarea')
    ? _blockRow(label, field, opts, key)
    : settingRow({ label, control, hint: opts.hint || '', info: opts.info || '', key });
  const err = el('div', { class: 'sp-error', role: 'alert' });
  wrap.append(err);
  wrap.dataset.settingWrap = key;
  const row = { key, field, wrap, err, opts };
  inst.rows.set(key, row);
  field.input.disabled = true;
  field.input.addEventListener('input', () => { row.dirty = true; });
  const commit = () => {
    row.dirty = false;
    let value;
    try {
      value = field.get();
    } catch (e) {
      err.textContent = e.message;
      field.input.setAttribute('aria-invalid', 'true');
      return;
    }
    if (_same(value, inst.values[key])) { err.textContent = ''; return; }
    // Refusal shown under field (_save).
    _save(inst, ctx, { [key]: value }, { describe: opts.describe ? () => opts.describe(value, inst.values) : null })
      .catch(() => {});
  };
  field.input.addEventListener('change', commit);
  return wrap;
}

/** Shown value of ``key`` for a link row (read-only). */
export function shownValue(spec, v) {
  if (!spec) return v == null ? '' : String(v);
  if (spec.switch) return _same(v, spec.switch[1]) ? 'On' : 'Off';
  if (spec.kind === 'bool') return v ? 'On' : 'Off';
  const c = (spec.choices || []).find(x => _same(x.value, v));
  if (c) return c.label;
  if (Array.isArray(v)) return v.length ? v.join(', ') : 'None';
  if (v && typeof v === 'object') return 'Set per type';
  if (v === '' || v == null) return 'Not set';
  return `${v}${spec.unit ? ` ${spec.unit}` : ''}`;
}

function _linkRow(inst, ctx, r) {
  const spec = specOf(r.link);
  if (!spec) return null;
  inst.keys.add(r.link);
  const page = r.page || '';
  const pageLabel = (getSettingsPanel(page) || {}).label || page;
  const value = el('span', { class: 'set-link-value' });
  const go = el('button', { type: 'button', class: 'admin-btn-sm', 'data-setting-link': r.link }, `Set in ${pageLabel}`);
  go.addEventListener('click', async () => {
    const { openSetting } = await import('./toolPages.js?v=20261027b9');
    openSetting({ keys: [r.link], tab: page });
  });
  const wrap = settingRow({ label: r.label || _strip(spec.label, ctx.strip),
    control: el('span', { class: 'set-link' }, value, go), hint: r.hint || '' });
  wrap.dataset.settingLinkRow = r.link;
  inst.links.push({ key: r.link, spec, value, empty: r.empty || '' });
  return wrap;
}

function _blockRow(label, field, opts, key) {
  const wrap = el('div', { class: 'set-row-wrap set-row-block', 'data-setting-row': key });
  const head = el('div', { class: 'settings-row set-row' },
    el('label', { class: 'settings-label', for: field.input.id || null }, label));
  wrap.append(head, field.node);
  if (opts.hint || opts.info) {
    const hint = el('div', { class: 'admin-toggle-sub set-hint' }, opts.hint || opts.info);
    wrap.append(hint);
  }
  return wrap;
}

function _fill(inst, keys) {
  for (const [key, row] of inst.rows) {
    if (keys && !keys.includes(key)) continue;
    const active = document.activeElement === row.field.input || row.dirty;
    if (!active) {
      row.field.set(inst.values[key]);
      row.err.textContent = '';
      row.field.input.removeAttribute('aria-invalid');
    }
    if (!inst.ctx.readonly) row.field.input.disabled = false;
  }
  _rules(inst, keys);
}

function _rules(inst, keys = null) {
  for (const link of inst.links) {
    const v = inst.values[link.key];
    link.value.textContent = (v === '' || v == null) && link.empty ? link.empty : shownValue(link.spec, v);
  }
  for (const row of inst.rows.values()) {
    const rule = row.opts.enabledWhen;
    if (typeof rule === 'function') {
      const on = !!rule(inst.values);
      row.field.input.disabled = inst.ctx.readonly || !on;
      row.wrap.classList.toggle('set-row-off', !on);
      if (!on && row.opts.offTitle) row.field.input.title = row.opts.offTitle; else row.field.input.removeAttribute('title');
    }
    if (typeof row.opts.shownWhen === 'function') row.wrap.hidden = !row.opts.shownWhen(inst.values);
  }
  for (const fn of inst.extras) { try { fn(inst.values, keys); } catch (e) { console.warn('card extra', e); } }
}

async function _save(inst, ctx, patch, { describe = null, quiet = false } = {}) {
  const keys = Object.keys(patch);
  keys.forEach(k => inst.keys.add(k));
  const run = async () => {
    const before = {};
    keys.forEach(k => { before[k] = inst.values[k]; });
    keys.forEach(k => { inst.values[k] = patch[k]; });
    // Dependent rows follow at once (restored on refusal).
    _rules(inst, keys);
    _share(inst, patch);
    if (!quiet) ctx.status.saving();
    try {
      const res = await postSettings(patch, { source: inst.token });
      inst.saves += 1;
      let saved = null;
      try { saved = await res.clone().json(); } catch (_) { saved = null; }
      for (const k of keys) {
        if (saved && k in saved) inst.values[k] = saved[k];
        const row = inst.rows.get(k);
        if (row) {
          row.err.textContent = '';
          row.field.input.removeAttribute('aria-invalid');
          row.field.set(inst.values[k]);
        }
      }
      if (!quiet) ctx.status.saved(describe ? describe() : 'Saved');
      _rules(inst, keys);
      if (typeof CARD_DEFS[inst.id].onSaved === 'function') CARD_DEFS[inst.id].onSaved(keys, inst.values, ctx, saved);
      if (typeof inst.onSaved === 'function') inst.onSaved(keys, inst.values);
      return saved || true;
    } catch (e) {
      keys.forEach(k => { inst.values[k] = before[k]; });
      _share(inst, before);
      const text = errorText(e, 'Not saved.');
      if (!quiet) ctx.status.failed(keys.every(k => inst.rows.has(k)) ? 'Not saved' : text);
      for (const k of keys) {
        const row = inst.rows.get(k);
        if (row) {
          row.err.textContent = text;
          row.field.input.setAttribute('aria-invalid', 'true');
          row.field.set(before[k]);
        }
      }
      _rules(inst, keys);
      throw e;
    }
  };
  const p = ctx.chain.then(run, run);
  ctx.chain = p.catch(() => {});
  return p;
}


/** Render unmounted `[data-settings-card]` hosts under ``root`` (before More wrapping). */
export function mountCards(root = document) {
  const out = [];
  root.querySelectorAll('[data-settings-card]:not([data-card-mounted])').forEach(host => {
    const inst = renderCard(host.dataset.settingsCard, host, { mode: 'page', bare: host.hasAttribute('data-card-bare') });
    if (inst) out.push(inst);
  });
  _bindPageReloads();
  return out;
}

let _pageBound = false;
let _stopWatch = null;

function _bindPageReloads() {
  if (_pageBound || typeof document === 'undefined') return;
  _pageBound = true;
  document.addEventListener('outis:settings-panel-activated', (event) => {
    const tab = event && event.detail && event.detail.tab;
    for (const inst of _pageInstances) {
      const panel = _panelOf(inst.el);
      if (panel && panel.dataset.settingsPanel === tab) inst.reload(['*']);
    }
  });
  const modal = document.getElementById('settings-modal');
  if (!modal || typeof MutationObserver !== 'function') return;
  const sync = () => {
    const shown = !modal.classList.contains('hidden') && modal.style.display !== 'none';
    if (shown && !_stopWatch) _stopWatch = watchServerChanges();
    if (!shown && _stopWatch) { _stopWatch(); _stopWatch = null; }
  };
  new MutationObserver(sync).observe(modal, { attributes: true, attributeFilter: ['class', 'style'] });
  sync();
}

/** Render ``tool``'s cards into ``host``; returns dispose. */
export function renderToolCards(cardIds, host, opts = {}) {
  const insts = [];
  for (const id of cardIds || []) {
    if (!CARD_DEFS[id]) continue;
    const box = el('div', { class: 'set-card-drawer' });
    host.append(box);
    const inst = renderCard(id, box, { mode: 'drawer', ...opts });
    if (inst) insts.push(inst);
  }
  return { instances: insts, dispose: () => insts.forEach(i => i.dispose()) };
}

export default {
  CARD_DEFS, renderCard, mountCards, renderToolCards, loadSpecs, specOf, choicesOf, choiceLabel,
  fieldIdFor, loadValues,
};

export { fieldFromSpec };

export { ICONS };
