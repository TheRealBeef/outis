import wikiGallery from '../vault/wikiGallery.js';
import { emptyHtml, errorHtml, friendlyError, renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { fmtDate, fmtTime } from '../ui/widgets/fmtTime.js';

const PREVIEW_DEBOUNCE_MS = 500;
const THUMB_CONCURRENCY = 2;
const THUMB_SIZE = { width: 384, height: 216, fps: 8, duration: 2.5 };
const PREVIEW_SIZE = { width: 640, height: 360, fps: 12 };

const ICONS = {
  back: icon('chevron-left', { size: 12 }),
  plus: icon('plus', { size: 22 }),
  image_sm: icon('images', { size: 12 }),
  trash: icon('trash-2', { size: 12 }),
  plus_sm: icon('plus', { size: 11 }),
  spark: icon('sparkles', { size: 12 }),
  x: icon('x', { size: 12 }),
  play: icon('play', { size: 12 }),
  pause: icon('pause', { size: 12 }),
  history: icon('history', { size: 12 }),
  up: icon('chevron-up', { size: 10 }),
  down: icon('chevron-down', { size: 10 }),
};

const S = { ctx: null, looks: null, schema: null, defaultName: '', templates: null, seq: 0, timer: null, urls: [], thumbQ: [], thumbBusy: 0 };

function _ui() { return window.uiModule || {}; }
function _error(msg) { try { (_ui().showError || _ui().showToast)?.(msg); } catch (_) { /* no toast */ } }
function _undoToast(msg, fn) { try { _ui().undoToastFor?.(msg, fn); } catch (_) { /* no toast */ } }
const _enc = encodeURIComponent;

async function _blobUrl(url, body) {
  const res = await apiJson(url, { method: 'POST', body, fallback: 'Preview failed', raw: true });
  return URL.createObjectURL(await res.blob());
}

function _lookFields(look, kind, extra, size) {
  return kind === 'lower_third'
    ? { title: 'Ada Lovelace', subtitle: 'Analyst', look, ...size, ...extra }
    : { title: look.name || 'Your title', subtitle: 'A subtitle in this look', kicker: 'Episode 1', look, ...size, ...extra };
}

// motion = the animated WebP; otherwise the poster (fully built) frame, a name strap over the sample photo
function _lookPreview(look, kind, extra = {}, size = PREVIEW_SIZE, motion = false) {
  const fields = _lookFields(look, kind, extra, size);
  if (motion) return _blobUrl('/api/visuals/preview', { template: kind, fields, fmt: 'webp' });
  return _blobUrl('/api/visuals/still', { template: kind, fields, backdrop: kind === 'lower_third' });
}

function _backdropUrl(size = PREVIEW_SIZE) { return `/api/visuals/looks/backdrop?w=${size.width}&h=${size.height}`; }

async function _load(force = false) {
  if (force || !S.looks) {
    const out = await apiJson('/api/visuals/looks');
    S.looks = out.looks || [];
    S.schema = out.schema || {};
    S.defaultName = out.default || '';
  }
  if (force || !S.templates) S.templates = (await apiJson('/api/visuals/saved')).templates || [];
}

// ── Create home: "My templates" + "Looks" ───────────────────────

function _thumb(el, job) {
  S.thumbQ.push({ el, job });
  _pump();
}

function _pump() {
  while (S.thumbBusy < THUMB_CONCURRENCY && S.thumbQ.length) {
    const { el, job } = S.thumbQ.shift();
    if (!el.isConnected) continue;
    S.thumbBusy += 1;
    job().then((url) => {
      if (!el.isConnected) return;
      el.innerHTML = `<img src="${url}" alt="" loading="lazy">`;
      el.classList.add('gcreate-thumb-ready');
    }).catch(() => { if (el.isConnected) el.classList.add('gcreate-thumb-failed'); })
      .finally(() => { S.thumbBusy -= 1; _pump(); });
  }
}

function _slotsLine(t) {
  const names = (t.slots || []).map(s => s.label || s.name);
  return names.length ? `Fill in: ${names.join(', ')}` : 'No fields to fill in';
}

function _lookLine(lk) {
  const base = lk.parts?.base;
  const preset = (base && _cat().presets?.[base]) || {};
  const own = Object.keys(lk.parts || {}).filter(k => !['base', 'seed'].includes(k)
    && JSON.stringify(lk.parts[k]) !== JSON.stringify(preset[k])).length;
  return `${base ? `From ${base}` : 'Own mix'}${own ? `, ${own} part${own === 1 ? '' : 's'} changed` : ''}${lk.description ? `. ${lk.description}` : ''}`;
}

/** Render the two groups into ``el`` (Create home). */
export async function mountMine(el, ctx) {
  S.ctx = ctx;
  if (!el) return;
  renderLoading(el, 'Loading your templates and looks…');
  try { await _load(true); } catch (err) {
    renderError(el, { text: "Couldn't load your templates and looks.", error: err, onRetry: () => mountMine(el, ctx) });
    return;
  }
  el.innerHTML = `
    <section class="gcreate-group" data-mine="templates">
      <h4 class="gcreate-group-title">My templates</h4>
      ${S.templates.length ? `<div class="gcreate-grid">${S.templates.map(t => `
        <div class="gcreate-tpl" data-saved="${_esc(t.name)}">
          <button type="button" class="gcreate-tpl-main" title="${_esc(t.description || t.name)}">
            <div class="gcreate-thumbs"><div class="gcreate-thumb" data-saved-thumb="${_esc(t.name)}" aria-hidden="true"></div></div>
            <span class="gcreate-tpl-name">${_esc(t.name)}</span>
            <span class="gcreate-tpl-sum">${_esc(_slotsLine(t))}</span>
          </button>
        </div>`).join('')}</div>`
    : emptyHtml({ text: 'No saved templates yet. Open a visual in the Gallery and pick "Save as template" from its menu, or ask the agent to save one.', compact: true })}
    </section>
    <section class="gcreate-group" data-mine="looks">
      <h4 class="gcreate-group-title">Looks</h4>
      <div class="gcreate-help">Your own style: colours, fonts, logo and motion for title cards, name straps and every other visual.${S.defaultName ? ` Default: <strong>${_esc(S.defaultName)}</strong>.` : ''}</div>
      <div class="gcreate-grid">
        ${S.looks.map(lk => `
        <div class="gcreate-tpl" data-look="${_esc(lk.name)}">
          <button type="button" class="gcreate-tpl-main" title="Edit ${_esc(lk.name)}">
            <div class="gcreate-thumbs"><div class="gcreate-thumb" data-look-thumb="${_esc(lk.name)}" aria-hidden="true"></div></div>
            <span class="gcreate-tpl-name">${_esc(lk.name)}${lk.default ? ' <span class="gcreate-badge">Default</span>' : ''}</span>
            <span class="gcreate-tpl-sum">${_esc(_lookLine(lk))}</span>
          </button>
        </div>`).join('')}
        <div class="gcreate-tpl" data-look-new>
          <button type="button" class="gcreate-tpl-main" title="Make a new look">
            <div class="gcreate-thumbs"><div class="gcreate-thumb gcreate-thumb-ready">${ICONS.plus}</div></div>
            <span class="gcreate-tpl-name">New look</span>
            <span class="gcreate-tpl-sum">Start from a built-in look and make it yours.</span>
          </button>
        </div>
      </div>
    </section>`;
  el.querySelectorAll('[data-saved]').forEach(card => card.addEventListener('click', () => openSavedForm(ctx, card.dataset.saved)));
  el.querySelectorAll('[data-look]').forEach(card => card.addEventListener('click', () => openLookEditor(ctx, card.dataset.look)));
  el.querySelector('[data-look-new]')?.addEventListener('click', () => openLookEditor(ctx, null));
  el.querySelectorAll('[data-saved-thumb]').forEach(t => _thumb(t, () => _blobUrl(`/api/visuals/saved/${_enc(t.dataset.savedThumb)}/preview`, { still: true, theme: ctx.theme?.() })));
  el.querySelectorAll('[data-look-thumb]').forEach((t) => {
    const lk = S.looks.find(x => x.name === t.dataset.lookThumb);
    if (lk) _thumb(t, () => _lookPreview(_lookData(lk), 'title_card', {}, THUMB_SIZE));
  });
}

function _lookData(lk) {
  const out = {};
  for (const k of Object.keys(S.schema?.defaults || {})) if (lk[k] !== undefined) out[k] = lk[k];
  return out;
}

function _setPreview(box, urls, alts) {
  S.urls.forEach(u => URL.revokeObjectURL(u));
  S.urls = urls;
  box.innerHTML = urls.map((u, i) => `<img src="${u}" alt="${_esc(alts[i] || '')}">`).join('');
}

// ── look editor ─────────────────────────────────────────────────

function _opt(value, label, cur) {
  return `<option value="${_esc(value)}"${String(value) === String(cur ?? '') ? ' selected' : ''}>${_esc(label)}</option>`;
}

function _select(k, options, cur, label, help = '') {
  const id = `glook-${k}`;
  return `<div class="gcreate-field"><label class="gcreate-label" for="${id}">${_esc(label)}</label>
    <select id="${id}" class="settings-input" data-k="${_esc(k)}">${options.map(([v, l]) => _opt(v, l, cur)).join('')}</select>
    ${help ? `<div class="gcreate-help">${_esc(help)}</div>` : ''}</div>`;
}


function _cat() { return S.schema?.catalogue || { slots: {}, presets: {} }; }
function _clone(o) { return JSON.parse(JSON.stringify(o ?? null)); }
function _kk(spec) { return spec.kind_key || 'kind'; }
function _kindLabel(spec, kind) { return spec.parts?.[kind]?.label || String(kind || '').replace(/_/g, ' '); }
const _PATH_SEP = '|';

function _defaultPart(spec, kind) {
  const part = { [_kk(spec)]: kind };
  for (const [n, p] of Object.entries(spec.parts?.[kind]?.params || {})) if (p.default !== undefined && p.default !== null) part[n] = p.default;
  return part;
}

function _commonDefaults(spec) {
  const out = {};
  for (const [n, p] of Object.entries(spec.common || {})) if (p.default !== undefined && p.default !== null) out[n] = p.default;
  return out;
}

function _sentence(t) { const x = String(t || '').replace(/_/g, ' ').trim(); return x ? x[0].toUpperCase() + x.slice(1) : x; }

function _paramHtml(path, name, p, v) {
  const id = `glp-${path.replace(/[^\w-]/g, '_')}-${name}`;
  const val = v ?? p.default ?? '';
  const label = _esc(_sentence(p.label || name)) + (p.hint ? ` <span class="gcreate-help">${_esc(p.hint)}</span>` : '');
  const attrs = `id="${id}" data-param="${_esc(path)}" data-name="${_esc(name)}" data-default="${_esc(p.default ?? '')}"`;
  if (p.type === 'number' || p.type === 'int') {
    const step = p.step || (p.type === 'int' ? 1 : 0.01);
    if (p.min != null && p.max != null) {
      return `<div class="gcreate-field glook-param"><label class="gcreate-label" for="${id}">${label} <output>${_esc(val)}</output></label>
        <input ${attrs} type="range" min="${p.min}" max="${p.max}" step="${step}" value="${_esc(val)}" data-num="1"></div>`;
    }
    return `<div class="gcreate-field glook-param"><label class="gcreate-label" for="${id}">${label}</label><input ${attrs} class="settings-input" inputmode="decimal" value="${_esc(val)}" data-num="1"></div>`;
  }
  if (p.type === 'bool') return `<label class="gcreate-check glook-param"><input type="checkbox" ${attrs}${val ? ' checked' : ''}> ${label}</label>`;
  let input;
  if (p.type === 'choice') input = `<select ${attrs} class="settings-input">${(p.choices || []).map(c => _opt(c, p.choice_labels?.[c] || _sentence(c), val)).join('')}</select>`;
  else if (p.type === 'colour') input = colourControlHtml(attrs, val);
  else input = `<input ${attrs} class="settings-input" value="${_esc(val)}">`;
  return `<div class="gcreate-field glook-param"><label class="gcreate-label" for="${id}" id="${id}-label">${label}</label>${input}</div>`;
}

function _paramsHtml(path, params, part) {
  const list = Object.entries(params || {});
  return list.length ? `<div class="glook-params">${list.map(([n, p]) => _paramHtml(path, n, p, part?.[n])).join('')}</div>` : '';
}

function _slotName(path, spec) {
  const { slot, role } = _split(path);
  const name = String(spec?.label || _sentence(slot)).toLowerCase();
  return role && role !== '_' ? `${role === 'default' ? 'other lines' : String(role).replace(/_/g, ' ')} ${name}` : name;
}

function _partHtml(path, spec, part, { removable = true, movable = false, common = false } = {}) {
  const kind = part?.[_kk(spec)];
  const def = spec.parts?.[kind] || {};
  const what = _slotName(path, spec);
  const n = Number(_split(path).idx);
  const layer = Number.isInteger(n) ? ` ${n + 1}` : '';
  return `<div class="glook-part" data-part="${_esc(path)}">
    <div class="glook-part-head">
      ${Object.keys(spec.parts || {}).length ? `<button type="button" class="gallery-chip${kind ? ' active' : ''}" data-pick="${_esc(path)}" title="Change part" aria-label="${_esc(kind ? `${_kindLabel(spec, kind)}: change the ${what} part${layer}` : `Pick a part for the ${what}`)}">${_esc(kind ? _kindLabel(spec, kind) : 'Pick a part')}</button>` : '<span></span>'}
      ${movable ? `<button type="button" class="memory-toolbar-btn glook-mini" data-move="${_esc(path)}|-1" title="Move this layer up" aria-label="${_esc(`Up: move ${what} layer${layer} up`)}">${ICONS.up} Up</button><button type="button" class="memory-toolbar-btn glook-mini" data-move="${_esc(path)}|1" title="Move this layer down" aria-label="${_esc(`Down: move ${what} layer${layer} down`)}">${ICONS.down} Down</button>` : ''}
      ${removable ? `<button type="button" class="memory-toolbar-btn glook-mini" data-remove="${_esc(path)}" title="Remove this part (the preset's own comes back)" aria-label="${_esc(`Remove the ${what} part${layer}`)}">${ICONS.x} Remove</button>` : ''}
    </div>
    ${def.help ? `<div class="gcreate-help">${_esc(def.help)}</div>` : ''}
    ${_paramsHtml(path, def.params, part)}
    ${common ? _paramsHtml(path, spec.common, part) : ''}
  </div>`;
}

function _listHtml(slot, role, spec, list) {
  const items = Array.isArray(list) ? list : [];
  return items.map((part, i) => _partHtml([slot, role, i].join(_PATH_SEP), spec, part, { movable: items.length > 1 })).join('')
    + `<button type="button" class="memory-toolbar-btn gcreate-row-add" data-add="${_esc([slot, role, 'new'].join(_PATH_SEP))}" aria-label="${_esc(`Add ${_slotName([slot, role, 'new'].join(_PATH_SEP), spec)} part`)}"${spec.max && items.length >= spec.max ? ' disabled' : ''}>${ICONS.plus_sm} Add</button>`;
}

function _presetNote(slot, role) {
  const base = S.curBase;
  if (!base) return 'Built-in default';
  let v = _cat().presets?.[base]?.[slot];
  if (role !== '_' && v && typeof v === 'object' && !Array.isArray(v)) v = v[role] ?? v.default;
  const spec = _cat().slots?.[slot] || {};
  const kind = v && typeof v === 'object' && !Array.isArray(v) ? v[_kk(spec)] : null;
  const what = kind ? _kindLabel(spec, kind) : Array.isArray(v) ? (v.map(x => _kindLabel(spec, x?.[_kk(spec)])).join(', ') || 'none') : '';
  return `Same as preset ${_sentence(base)}${what ? ` (${what})` : ''}`;
}

function _oneHtml(slot, role, spec, val) {
  const path = [slot, role, '_'].join(_PATH_SEP);
  const hasParts = Object.keys(spec.parts || {}).length > 0;
  if (val == null) {
    return `<div class="glook-unset"><span class="gcreate-help">${_esc(_presetNote(slot, role))}</span>${hasParts
      ? `<button type="button" class="memory-toolbar-btn glook-mini" data-pick="${_esc(path)}" aria-label="${_esc(`Pick a part for the ${_slotName(path, spec)}`)}">${ICONS.plus_sm} Pick a part</button>`
      : `<button type="button" class="memory-toolbar-btn glook-mini" data-set="${_esc(path)}" aria-label="${_esc(`Change ${_slotName(path, spec)}`)}">${ICONS.plus_sm} Change</button>`}</div>`;
  }
  return _partHtml(path, spec, val, { common: true });
}

function _slotHtml(slot, spec, val) {
  const roles = (spec.roles || []).filter(Boolean);
  let body;
  if (roles.length) {
    body = roles.map(role => `<div class="glook-role"><span class="glook-role-head">${_esc(_sentence(role === 'default' ? 'every other line' : role))}</span>${spec.multi ? _listHtml(slot, role, spec, val?.[role]) : _oneHtml(slot, role, spec, val?.[role])}</div>`).join('');
  } else body = spec.multi ? _listHtml(slot, '_', spec, val) : _oneHtml(slot, '_', spec, val);
  return `<div class="glook-slot" data-slot="${_esc(slot)}"><div class="glook-slot-head"><strong>${_esc(spec.label || _sentence(slot))}</strong>${spec.help ? ` <span class="gcreate-help">${_esc(spec.help)}</span>` : ''}</div>${body}</div>`;
}

const GROUPS = [
  ['look', 'Colour and type', ['colour', 'type', 'treatment']],
  ['layout', 'Layout and backdrop', ['layout', 'background', 'image', 'graphics']],
  ['motion', 'Motion', ['motion', 'timing', 'camera', 'enter', 'exit']],
  ['finish', 'Finish and name strap', ['finish', 'strap']],
];

function _slotSummary(slot, spec, val) {
  if (val == null) return null;
  const kk = _kk(spec);
  const name = (p) => (p && typeof p === 'object' && p[kk] ? _kindLabel(spec, p[kk]) : null);
  if (Array.isArray(val)) return val.map(name).filter(Boolean).join(' + ') || 'none';
  if (typeof val === 'object') {
    const own = name(val);
    if (own) return own;
    const roles = Object.entries(val).map(([r, v]) => (Array.isArray(v) ? v.map(name).filter(Boolean).join('+') : name(v)) && `${r} ${Array.isArray(v) ? v.map(name).join('+') : name(v)}`).filter(Boolean);
    return roles.join(', ') || 'changed';
  }
  return String(val);
}

function _groupsHtml(F) {
  const slots = _cat().slots || {};
  const used = new Set(GROUPS.flatMap(g => g[2]));
  const groups = [...GROUPS, ['more', 'More', Object.keys(slots).filter(k => !used.has(k) && !slots[k].group && k !== 'checks')]];
  S.openGroups = S.openGroups || new Set(['look']);
  return groups.map(([id, label, names]) => {
    const here = names.filter(n => slots[n]);
    if (!here.length) return '';
    const sum = here.map(n => { const t = _slotSummary(n, slots[n], F.parts?.[n]); return t ? `${slots[n].label || n}: ${t}` : null; }).filter(Boolean).join(' · ');
    return `<details class="gcreate-more glook-group" data-group="${id}"${S.openGroups.has(id) ? ' open' : ''}>
      <summary><span class="glook-group-title">${_esc(label)}</span> <span class="gcreate-help glook-group-sum">${_esc(sum || 'as the preset')}</span></summary>
      ${here.map(n => _slotHtml(n, slots[n], F.parts?.[n])).join('')}</details>`;
  }).join('');
}

function _checkNames() {
  const c = _cat();
  const slot = c.slots?.checks;
  if (slot) return Object.entries(slot.common || {}).filter(([, p]) => p.type === 'bool').map(([n, p]) => [n, p.label || n]);
  return (c.checks || []).map(x => (Array.isArray(x) ? x : [x.name || x, x.label || x.name || x]));
}

function _checksOff(F) {
  const v = F.parts?.checks;
  if (v === 'off' || v === false) return _checkNames().map(([n]) => n);
  return v && typeof v === 'object' ? Object.keys(v).filter(k => v[k] === false) : [];
}

function _checksHtml(F) {
  const names = _checkNames();
  if (!names.length) return '';
  const v = F.parts?.checks;
  const allOff = v === 'off' || v === false;
  const levels = Object.entries(_cat().slots || {}).filter(([k, sp]) => k !== 'checks' && sp.group && sp.group === _cat().slots?.checks?.group);
  return `<div class="gcreate-section glook-checks">
    <span class="gcreate-label">${_esc(_cat().slots?.checks?.label || 'Readability')}</span>
    <label class="gcreate-check"><input type="checkbox" data-checks-all${allOff ? '' : ' checked'}> All checks on</label>
    <div class="glook-params">${names.map(([n, label]) => `<label class="gcreate-check glook-param"><input type="checkbox" data-check="${_esc(n)}"${allOff || (v && typeof v === 'object' && v[n] === false) ? '' : ' checked'}${allOff ? ' disabled' : ''}> ${_esc(_sentence(label))}</label>`).join('')}</div>
    ${Object.entries(_cat().slots?.checks?.common || {}).filter(([, p]) => p.type === 'choice').map(([n, p]) => {
      const cur = (v && typeof v === 'object' && v[n] !== undefined) ? v[n] : p.default;
      return `<div class="gcreate-field"><label class="gcreate-label" for="glook-check-${_esc(n)}">${_esc(_sentence(p.label || n))}</label>
        <select id="glook-check-${_esc(n)}" class="settings-input" data-check-choice="${_esc(n)}" data-default="${_esc(p.default)}">${(p.choices || []).map(c => _opt(c, p.choice_labels?.[c] || _sentence(c), cur)).join('')}</select>
        ${p.hint ? `<div class="gcreate-help">${_esc(p.hint)}</div>` : ''}</div>`;
    }).join('')}
    ${levels.map(([k, sp]) => _slotHtml(k, sp, F.parts?.[k])).join('')}
    <div class="gcreate-help">On by default: they keep text readable (contrast), inside the safe margins, on screen long enough and fitting. Switch one off when you want the raw effect.</div>
  </div>`;
}

function _composerHtml(F) {
  const sc = S.schema;
  S.curBase = F.parts?.base || null;
  const cat = _cat();
  const pal = F.parts?.palette || {};
  const keys = cat.palette_keys || ['bg', 'bg2', 'text', 'muted', 'accent', 'accent2'];
  const fonts = [['', 'Visuals font (setting)'], ['theme', 'App theme font'], ...(sc.fonts || []).map(f => [f.id, f.label])];
  const w = [['', 'As the mix'], ...[400, 500, 600, 700, 800, 900].map(n => [n, String(n)])];
  return `
          <datalist id="glook-colour-names">${keys.map(k => `<option value="${_esc(k)}">`).join('')}</datalist>
          <div class="gcreate-section">
            <div class="gcreate-field"><label class="gcreate-label" for="glook-start">Start from</label>
              <div class="gcreate-image-field"><select id="glook-start" class="settings-input" data-start>
                ${_opt('', F.parts?.base ? `Preset ${F.parts.base} (current)` : 'Current mix', '')}${_opt('blank', 'Blank', '')}${Object.keys(cat.presets || {}).map(p => _opt(p, `Preset: ${p}`, '')).join('')}
              </select><button type="button" class="memory-toolbar-btn" data-surprise>${ICONS.spark} Surprise me</button></div>
              <div class="gcreate-help">Presets are only starting points: open any part below to change it, add layers or pick another kind.</div></div>
          </div>
          <div class="gcreate-section">
            <span class="gcreate-label">Colours</span>
            <div class="gcreate-colours">${keys.map(k => `
              <label class="gcreate-check gcreate-colour" title="${_esc(k)}">
                <input type="checkbox" data-colour-on="${_esc(k)}"${pal[k] ? ' checked' : ''} aria-label="${_esc(`Use my own ${(_TOKEN_LABELS[k] || _sentence(k)).toLowerCase()}`)}">
                <input type="color" data-colour="${_esc(k)}" value="${_esc(/^#[0-9a-f]{6}$/i.test(pal[k] || '') ? pal[k] : '#808080')}" aria-label="${_esc(`${_TOKEN_LABELS[k] || _sentence(k)} colour`)}">
                <span>${_esc(_TOKEN_LABELS[k] || _sentence(k))}</span>
              </label>`).join('')}</div>
            <div class="gcreate-help">Ticked colours are fixed; the rest come from the colour system part. Charts, cards and diagrams use background, text and accents too.</div>
          </div>
          <div class="gcreate-section glook-parts">
            <div class="gcreate-field"><label class="gcreate-label" for="glook-find">Parts</label>
              <input id="glook-find" type="search" class="settings-input" placeholder="Find a part or slot (grain, wipe, halftone...)" spellcheck="false" data-find></div>
            ${_groupsHtml(F)}
          </div>
          ${_checksHtml(F)}
          <div class="gcreate-section">
            ${_select('font', fonts, F.font, 'Font')}
            ${_select('heading_font', [['', 'Heading face of the font'], ...fonts.slice(1)], F.heading_font, 'Heading font')}
            ${_select('heading_weight', w, F.heading_weight ?? '', 'Heading weight')}
          </div>
          <div class="gcreate-section">
            <div class="gcreate-field"><label class="gcreate-label" for="glook-logo">Logo</label>
              <div class="gcreate-image-field"><input id="glook-logo" class="settings-input" data-k="logo" value="${_esc(F.logo)}" spellcheck="false" placeholder="Gallery image id or wiki path">
              <button type="button" class="memory-toolbar-btn" data-pick-logo>${ICONS.image_sm} Choose</button></div>
              <div class="gcreate-help">Shown on title cards, end cards and bumpers unless a visual brings its own.</div></div>
            ${_select('logo_shape', [['auto', 'As it is'], ['circle', 'Circle crop']], F.logo_shape, 'Logo shape')}
          </div>
`;
}

function _lookFormHtml(F, editing) {
  return `
    <div class="gcreate gcreate-formview gcreate-lookview">
      <div class="gcreate-bar">
        <button type="button" class="memory-toolbar-btn gcreate-back">${ICONS.back} Create</button>
        <strong class="gcreate-bar-title">${editing ? `Look: ${_esc(editing)}` : 'New look'}</strong>
        ${editing && S.defaultName === editing ? '<span class="gcreate-badge">Default</span>' : ''}
        ${editing ? `<button type="button" class="memory-toolbar-btn" data-history>${ICONS.history} History</button>` : ''}
      </div>
      <div class="gcreate-layout">
        <div class="gcreate-form">
          <div class="gcreate-section">
            <div class="gcreate-field"><label class="gcreate-label" for="glook-name">Name <span class="gcreate-req">*</span></label>
              <input id="glook-name" class="settings-input" data-k="name" maxlength="60" value="${_esc(F.name)}" placeholder="e.g. Studio brand"></div>
            <div class="gcreate-field"><label class="gcreate-label" for="glook-description">Description</label>
              <input id="glook-description" class="settings-input" data-k="description" maxlength="300" value="${_esc(F.description)}" placeholder="When to use it"></div>
          </div>
          ${_composerHtml(F)}
          <label class="gcreate-check"><input type="checkbox" data-k="default"${F.default ? ' checked' : ''}> Use as my default look (every visual that names no look)</label>
        </div>
        <div class="gcreate-side">
          <div class="gcreate-preview gcreate-look-preview" aria-live="polite"></div>
          <div class="gcreate-actions"><button type="button" class="memory-toolbar-btn" data-play aria-pressed="${S.motion ? 'true' : 'false'}">${S.motion ? `${ICONS.pause} Show the finished frame` : `${ICONS.play} Play the motion`}</button></div>
          <div class="gcreate-help glook-checks-note" role="status"${_checksOff(F).length ? '' : ' hidden'}>Readability checks off: ${_esc(_checksOff(F).join(', ').replace(/_/g, ' '))}. Text may be hard to read or cut off.</div>
          <div class="gcreate-preview-error" role="alert" hidden></div>
          <div class="gcreate-actions"><button type="button" class="memory-toolbar-btn" data-variations>Show variations</button>
            <span class="gcreate-status glook-var-status" role="status" aria-live="polite"></span></div>
          <div class="gcreate-variants glook-variations" role="list" aria-label="Variations" hidden></div>
          <div class="gcreate-actions gcreate-save-actions">
            <button type="button" class="memory-toolbar-btn active" data-look-save>${editing ? 'Save changes' : 'Save look'}</button>
            ${editing ? '<button type="button" class="memory-toolbar-btn" data-look-copy>Save as new</button>' : ''}
            ${editing ? `<button type="button" class="memory-toolbar-btn" data-look-delete>${ICONS.trash} Move to Trash</button>` : ''}
          </div>
          <div class="gcreate-help gcreate-save-help">Kept as a wiki page in Templates/Looks: every save is a version (see the page's history). The agent uses it with look "${_esc(F.name || 'name')}".</div>
        </div>
      </div>
    </div>`;
}

function _num(v) { const n = Number(v); return Number.isFinite(n) ? n : v; }

function _readLook(root, F) {
  root.querySelectorAll('[data-k]').forEach((el) => {
    const k = el.dataset.k;
    if (el.type === 'checkbox') F[k] = el.checked;
    else if (k === 'heading_weight') F[k] = el.value ? Number(el.value) : null;
    else F[k] = el.value;
  });
  F.parts = F.parts || {};
  const pal = {};
  root.querySelectorAll('[data-colour-on]').forEach((cb) => {
    if (cb.checked) pal[cb.dataset.colourOn] = root.querySelector(`[data-colour="${CSS.escape(cb.dataset.colourOn)}"]`).value;
  });
  if (Object.keys(pal).length) F.parts.palette = pal; else delete F.parts.palette;
  const all = root.querySelector('[data-checks-all]');
  if (all) {
    const offs = [...root.querySelectorAll('[data-check]')].filter(cb => !cb.checked).map(cb => cb.dataset.check);
    root.querySelectorAll('[data-check]').forEach((cb) => { cb.disabled = !all.checked; });
    const choices = Object.fromEntries([...root.querySelectorAll('[data-check-choice]')]
      .filter(el => el.value !== el.dataset.default).map(el => [el.dataset.checkChoice, el.value]));
    if (!all.checked) F.parts.checks = 'off';
    else if (offs.length || Object.keys(choices).length) F.parts.checks = { ...Object.fromEntries(offs.map(n => [n, false])), ...choices };
    else delete F.parts.checks;
    const note = root.querySelector('.glook-checks-note');
    if (note) {
      const off = _checksOff(F);
      note.hidden = !off.length;
      note.textContent = off.length ? `Readability checks off: ${off.join(', ').replace(/_/g, ' ')}. Text may be hard to read or cut off.` : '';
    }
  }
  root.querySelectorAll('[data-param]').forEach((el) => {
    const part = _partAt(F, el.dataset.param);
    if (!part) return;
    const v = el.type === 'checkbox' ? el.checked : el.dataset.num ? _num(el.value) : el.value;
    const name = el.dataset.name;
    if (!(name in part) && String(v) === String(el.dataset.default)) return;
    if (v === '' && !el.dataset.num) delete part[name]; else part[name] = v;
    const out = el.closest('.glook-param')?.querySelector('output');
    if (out) out.textContent = el.value;
  });
  F.parts = _cleanParts(F.parts);
  return F;
}

function _split(path) { const [slot, role, idx] = path.split(_PATH_SEP); return { slot, role, idx }; }

function _holder(F, slot, role, make = false) {
  if (role === '_') return { obj: F.parts, key: slot };
  if (make && (F.parts[slot] == null || typeof F.parts[slot] !== 'object' || Array.isArray(F.parts[slot]))) F.parts[slot] = {};
  return { obj: F.parts[slot] || {}, key: role };
}

function _partAt(F, path) {
  const { slot, role, idx } = _split(path);
  const { obj, key } = _holder(F, slot, role);
  const v = obj?.[key];
  if (v == null) return null;
  return idx === '_' ? v : (Array.isArray(v) ? v[Number(idx)] : null);
}

function _setPart(F, path, part) {
  const { slot, role, idx } = _split(path);
  const { obj, key } = _holder(F, slot, role, true);
  if (idx === '_') { obj[key] = { ...(obj[key] || {}), ...part }; return; }
  const list = Array.isArray(obj[key]) ? obj[key] : [];
  if (idx === 'new') list.push(part); else list[Number(idx)] = part;
  obj[key] = list;
}

function _removePart(F, path) {
  const { slot, role, idx } = _split(path);
  const { obj, key } = _holder(F, slot, role);
  if (!obj) return;
  if (idx === '_') delete obj[key];
  else obj[key] = (obj[key] || []).filter((_, i) => i !== Number(idx));
  if (role !== '_' && F.parts[slot] && !Object.keys(F.parts[slot]).length) delete F.parts[slot];
}

function _pickPart(slot) {
  const spec = _cat().slots[slot] || {};
  const dlg = wikiGallery.wikiDialog({ title: `Pick: ${spec.label || slot}`, className: 'wiki-page-picker glook-part-picker' });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-page-search" placeholder="Search parts" aria-label="Search parts" spellcheck="false">
    <div class="glook-pick-list" role="listbox" aria-label="Parts"></div>`;
  const input = dlg.body.querySelector('input');
  const list = dlg.body.querySelector('.glook-pick-list');
  const draw = () => {
    const q = input.value.trim().toLowerCase();
    const hits = Object.entries(spec.parts || {}).filter(([k, p]) => !q || `${k} ${p.label || ''} ${p.help || ''}`.toLowerCase().includes(q));
    list.innerHTML = hits.length ? hits.map(([k, p]) => `<button type="button" class="wiki-page-item" role="option" data-kind="${_esc(k)}"><strong>${_esc(p.label || k)}</strong>${p.help ? ` <span class="gcreate-help">${_esc(p.help)}</span>` : ''}</button>`).join('')
      : emptyHtml({ text: 'No part matches.', compact: true });
  };
  input.addEventListener('input', draw);
  list.addEventListener('click', (e) => { const b = e.target.closest('[data-kind]'); if (b) dlg.close(b.dataset.kind); });
  const opts = () => [...list.querySelectorAll('[role="option"]')];
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { const o = opts()[0]; if (o) { e.preventDefault(); o.focus(); } }
    else if (e.key === 'Enter') { const o = opts(); if (o.length === 1) { e.preventDefault(); dlg.close(o[0].dataset.kind); } }
  });
  list.addEventListener('keydown', (e) => {
    const all = opts();
    const at = all.indexOf(e.target.closest('[role="option"]'));
    if (at < 0) return;
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to == null) return;
    e.preventDefault();
    if (to < 0) input.focus(); else all[Math.min(to, all.length - 1)].focus();
  });
  draw();
  requestAnimationFrame(() => input.focus());
  return dlg.done;
}

function _fromPreset(name) {
  return { base: name, ..._clone(_cat().presets?.[name] || {}) };
}

function _cleanPart(spec, part) {
  if (!part || typeof part !== 'object') return part;
  const kk = _kk(spec);
  const kind = part[kk];
  const allowed = new Set([kk, ...Object.keys(spec.common || {}), ...Object.keys(spec.parts?.[kind]?.params || {})]);
  return Object.fromEntries(Object.entries(part).filter(([k]) => allowed.has(k)));
}

function _cleanParts(parts) {
  const out = { ...(parts || {}) };
  for (const [slot, spec] of Object.entries(_cat().slots || {})) {
    const v = out[slot];
    if (v == null || typeof v !== 'object') continue;
    const roles = (spec.roles || []).filter(Boolean);
    const one = (x) => (spec.multi ? (Array.isArray(x) ? x.map(p => _cleanPart(spec, p)) : x) : _cleanPart(spec, x));
    out[slot] = roles.length && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).map(([r, x]) => [r, one(x)])) : one(v);
  }
  return out;
}

function _lookBody(F) {
  const look = { ...F, parts: _cleanParts(F.parts) };
  delete look.default;
  return look;
}

/** Look editor in the Create tab; ``name`` = saved look to edit, null = new. */
export async function openLookEditor(ctx, name) {
  S.ctx = ctx;
  const root = ctx.root;
  try { await _load(!S.schema); } catch (err) { renderError(root, { text: "Couldn't load the looks.", error: err, onRetry: () => openLookEditor(ctx, name) }); return; }
  const found = name ? S.looks.find(l => l.name === name) : null;
  const firstPreset = Object.keys(_cat().presets || {})[0];
  const F = { ...(S.schema.defaults || {}), ...(found ? _lookData(found) : {}), default: !!found?.default };
  F.parts = _clone(found ? (found.parts || {}) : _fromPreset(firstPreset));
  let editing = found ? found.name : null;
  const draw = (keepScroll = false) => {
    const top = root.scrollTop;
    root.innerHTML = _lookFormHtml(F, editing);
    root.scrollTop = keepScroll ? top : 0;
    _wireLook(root, F, () => editing, (n) => { editing = n; draw(); }, () => draw(true));
    _schedule(() => _previewLook(root, F), 0);
  };
  draw();
}

function _schedule(fn, delay = PREVIEW_DEBOUNCE_MS) {
  clearTimeout(S.timer);
  S.timer = setTimeout(fn, delay);
}

async function _previewLook(root, F) {
  paintSwatches(root, _cleanParts(F.parts));
  const box = root.querySelector('.gcreate-look-preview');
  const err = root.querySelector('.gcreate-preview-error');
  if (!box) return;
  const mine = ++S.seq;
  box.classList.add('gcreate-preview-busy');
  try {
    const look = _lookBody(F);
    const motion = !!S.motion;
    const urls = await Promise.all([_lookPreview(look, 'title_card', {}, PREVIEW_SIZE, motion), _lookPreview(look, 'lower_third', {}, PREVIEW_SIZE, motion)]);
    if (mine !== S.seq) { urls.forEach(u => URL.revokeObjectURL(u)); return; }
    _setPreview(box, urls, ['Title card in this look', 'Name strap in this look']);
    const strap = box.querySelectorAll('img')[1];
    if (strap && motion) {
      const wrap = document.createElement('span');
      wrap.className = 'glook-backdrop';
      wrap.style.backgroundImage = `url("${_backdropUrl()}")`;
      strap.replaceWith(wrap);
      wrap.append(strap);
    }
    box.dataset.motion = motion ? '1' : '';
    err.hidden = true;
  } catch (e) {
    if (mine !== S.seq) return;
    err.hidden = false;
    err.textContent = e.message || 'Preview failed';
  } finally {
    if (mine === S.seq) box.classList.remove('gcreate-preview-busy');
  }
}

async function _showVariations(root, F, redraw) {
  const strip = root.querySelector('.glook-variations');
  const status = root.querySelector('.glook-var-status');
  _readLook(root, F);
  status.textContent = 'Mixing variations…';
  let vars = [];
  try {
    vars = (await apiJson('/api/visuals/looks/variations', { body: { parts: _cleanParts(F.parts), seed: Math.floor(Math.random() * 1e6) } })).variations || [];
  } catch (e) { status.textContent = friendlyError(e, 'No variations.'); return; }
  strip.hidden = false;
  strip.innerHTML = vars.map((v, i) => `<button type="button" class="gcreate-variant glook-variation" role="listitem" data-var="${i}" title="${_esc(v.changed)}">
    <span class="gcreate-thumb gcreate-thumb-sm" data-var-thumb="${i}"></span><span>${_esc(v.changed)}</span></button>`).join('');
  status.textContent = 'Same mix with one part changed: pick one to use it.';
  strip.querySelectorAll('[data-var-thumb]').forEach((t) => {
    const v = vars[Number(t.dataset.varThumb)];
    _thumb(t, () => _lookPreview({ ..._lookBody(F), parts: v.parts }, 'title_card', {}, THUMB_SIZE));
  });
  strip.onclick = (e) => {
    const b = e.target.closest('[data-var]');
    if (!b) return;
    F.parts = _clone(vars[Number(b.dataset.var)].parts);
    redraw();
  };
}

function _wireComposer(root, form, F, changed, rerender, pickLogo) {
  form.addEventListener('input', (e) => {
    if (e.target.matches('[data-find]')) return;
    const c = e.target.closest('[data-colour]');
    if (c) { const on = root.querySelector(`[data-colour-on="${CSS.escape(c.dataset.colour)}"]`); if (on) on.checked = true; }
    changed();
  });
  form.addEventListener('change', (e) => {
    if (e.target.matches('[data-start]')) {
      const v = e.target.value;
      _readLook(root, F);
      if (v === 'blank') F.parts = { base: null };
      else if (v) F.parts = _fromPreset(v);
      rerender();
      return;
    }
    changed();
  });
  form.addEventListener('click', async (e) => {
    const pick = e.target.closest('[data-pick]');
    const add = e.target.closest('[data-add]');
    const set = e.target.closest('[data-set]');
    const rm = e.target.closest('[data-remove]');
    const mv = e.target.closest('[data-move]');
    if (!(pick || add || rm || mv || set)) return;
    _readLook(root, F);
    if (pick || add) {
      const path = (pick || add).dataset.pick || add.dataset.add;
      const spec = _cat().slots[_split(path).slot] || {};
      const kind = await _pickPart(_split(path).slot);
      if (!kind) return;
      const cur = pick ? _partAt(F, path) : null;
      const keep = {};
      for (const n of Object.keys(spec.common || {})) if (cur && cur[n] !== undefined) keep[n] = cur[n];
      if (cur && _split(path).idx === '_') _removePart(F, path);
      _setPart(F, path, { ...(_split(path).idx === '_' ? _commonDefaults(spec) : {}), ...keep, ..._defaultPart(spec, kind) });
    } else if (set) {
      _setPart(F, set.dataset.set, _commonDefaults(_cat().slots[_split(set.dataset.set).slot] || {}));
    } else if (rm) {
      _removePart(F, rm.dataset.remove);
    } else {
      const parts = mv.dataset.move.split(_PATH_SEP);
      const dir = Number(parts.pop());
      const { slot, role, idx } = _split(parts.join(_PATH_SEP));
      const { obj, key } = _holder(F, slot, role);
      const list = obj[key] || [];
      const i = Number(idx);
      const j = i + dir;
      if (j < 0 || j >= list.length) return;
      [list[i], list[j]] = [list[j], list[i]];
    }
    rerender();
  });
  form.querySelectorAll('.glook-group').forEach(g => g.addEventListener('toggle', () => {
    if (g.open) S.openGroups.add(g.dataset.group); else S.openGroups.delete(g.dataset.group);
  }));
  form.querySelector('[data-find]')?.addEventListener('input', (e) => {
    const q = e.target.value.trim().toLowerCase();
    form.querySelectorAll('.glook-slot').forEach((d) => {
      const spec = _cat().slots[d.dataset.slot] || {};
      const hay = `${d.dataset.slot} ${spec.label || ''} ${Object.entries(spec.parts || {}).map(([k, p]) => `${k} ${p.label || ''}`).join(' ')}`.toLowerCase();
      d.hidden = !!q && !hay.includes(q);
    });
    form.querySelectorAll('.glook-group').forEach((g) => {
      const any = [...g.querySelectorAll('.glook-slot')].some(x => !x.hidden);
      g.hidden = !!q && !any;
      if (q && any) g.open = true;
    });
  });
  root.querySelector('[data-surprise]').addEventListener('click', async () => {
    _readLook(root, F);
    try {
      const keep = F.parts?.palette;
      const checks = F.parts?.checks;
      F.parts = (await apiJson('/api/visuals/looks/surprise', { body: { seed: Math.floor(Math.random() * 1e9), checks } })).parts || {};
      if (keep) F.parts.palette = keep;
      if (checks !== undefined) F.parts.checks = checks; else delete F.parts.checks;
      rerender();
    } catch (err) { _error(err.message || 'No surprise this time'); }
  });
  root.querySelector('[data-pick-logo]')?.addEventListener('click', async () => {
    const id = await pickLogo?.();
    if (!id) return;
    root.querySelector('[data-k="logo"]').value = id;
    changed();
  });
}

function _wireLook(root, F, editing, redraw, rerender) {
  const form = root.querySelector('.gcreate-form');
  root.querySelector('.gcreate-back').addEventListener('click', () => S.ctx.back());
  const changed = () => { _readLook(root, F); _schedule(() => _previewLook(root, F)); };
  _wireComposer(root, form, F, changed, rerender, () => S.ctx?.pickImage?.('logo'));
  root.querySelector('[data-variations]').addEventListener('click', () => _showVariations(root, F, rerender));
  root.querySelector("[data-play]")?.addEventListener('click', (e) => {
    S.motion = !S.motion;
    e.currentTarget.setAttribute('aria-pressed', S.motion ? 'true' : 'false');
    e.currentTarget.innerHTML = S.motion ? `${ICONS.pause} Show the finished frame` : `${ICONS.play} Play the motion`;
    _schedule(() => _previewLook(root, F), 0);
  });
  root.querySelector('[data-history]')?.addEventListener('click', () => _openHistory('look', editing(), () => openLookEditor(S.ctx, editing())));
  const save = async (asNew) => {
    _readLook(root, F);
    if (!F.name.trim()) { _error('Give the look a name'); root.querySelector('[data-k="name"]')?.focus(); return; }
    const look = _lookBody(F);
    const was = editing();
    if (asNew && was && look.name.trim().toLowerCase() === was.toLowerCase()) look.name = `${look.name} copy`;
    const body = { look, default: !!F.default };
    if (was && !asNew && look.name !== was) body.rename_from = was;
    try {
      const out = await apiJson('/api/visuals/looks', { body, fallback: 'Could not save the look' });
      if (!F.default && was && S.defaultName === was && !asNew) await apiJson('/api/visuals/looks/default', { body: { name: '' } });
      await _load(true);
      F.name = out.look.name;
      _ui().showToast?.(asNew ? `Saved new look "${out.look.name}"` : `Saved look "${out.look.name}"`);
      redraw(out.look.name);
    } catch (err) { _error(err.message || 'Could not save the look'); }
  };
  root.querySelector('[data-look-save]').addEventListener('click', () => save(false));
  root.querySelector('[data-look-copy]')?.addEventListener('click', () => save(true));
  root.querySelector('[data-look-delete]')?.addEventListener('click', async () => {
    const name = editing();
    try {
      const gone = await apiJson(`/api/visuals/looks/${_enc(name)}`, { method: 'DELETE', fallback: 'Could not delete the look' });
      _undoToast(`Moved look "${name}" to the Trash`, async () => {
        await apiJson(`/api/visuals/looks/${_enc(name)}/restore`, { body: { page_id: gone.page_id } });
        S.looks = null;
        _ui().showToast?.(`Restored look "${name}"`);
      });
      S.looks = null;
      S.ctx.back();
    } catch (err) { _error(err.message || 'Could not delete the look'); }
  });
}


const _TOKEN_LABELS = { bg: 'Background', bg2: 'Second background', text: 'Text', muted: 'Muted text', accent: 'Accent',
  accent2: 'Accent 2', plate: 'Strap plate', plate_text: 'Strap text', plate_muted: 'Strap 2nd line',
  surface: 'Surface', text2: 'Second text', good: 'Good', bad: 'Bad', warn: 'Warning' };

/** A colour control; ``attrs`` go on its hidden value input (data-param / data-path ...), so readers see one value. */
export function colourControlHtml(attrs, value, { keys = null } = {}) {
  const list = keys || _cat().palette_keys || Object.keys(_TOKEN_LABELS);
  const val = String(value ?? '');
  const hex = /^#[0-9a-f]{6}$/i.test(val);
  const sw = S.swatches || {};
  const lid = /\bid="([^"]+)"/.exec(String(attrs))?.[1];
  return `<div class="glook-colour-ctl" role="group"${lid ? ` aria-labelledby="${_esc(lid)}-label"` : ''}>
    <input type="hidden" ${attrs} value="${_esc(val)}" data-colour-value>
    ${list.map(k => `<button type="button" class="glook-swatch${val === k ? ' active' : ''}" data-colour-token="${_esc(k)}" aria-pressed="${val === k}" title="${_esc(_TOKEN_LABELS[k] || k)}">
      <span class="glook-swatch-dot" data-swatch="${_esc(k)}"${sw[k] ? ` style="background:${_esc(sw[k])}"` : ''}></span><span>${_esc(_TOKEN_LABELS[k] || _sentence(k))}</span></button>`).join('')}
    <label class="glook-swatch glook-swatch-custom${hex ? ' active' : ''}" title="Your own colour"><input type="color" data-colour-custom value="${_esc(hex ? val : (sw.accent || '#808080'))}" aria-label="Custom colour"><span>Custom</span></label>
  </div>`;
}

function _setColour(ctl, value, custom) {
  const hidden = ctl.querySelector('[data-colour-value]');
  if (!hidden) return;
  hidden.value = value;
  ctl.querySelectorAll('[data-colour-token]').forEach((b) => { const on = !custom && b.dataset.colourToken === value; b.classList.toggle('active', on); b.setAttribute('aria-pressed', String(on)); });
  ctl.querySelector('.glook-swatch-custom')?.classList.toggle('active', !!custom);
}

if (typeof document !== 'undefined') {
  document.addEventListener('input', (e) => {
    const c = e.target.closest?.('[data-colour-custom]');
    const ctl = c?.closest('.glook-colour-ctl');
    if (ctl) _setColour(ctl, c.value, true);
  }, true);
  document.addEventListener('click', (e) => {
    const b = e.target.closest?.('[data-colour-token]');
    const ctl = b?.closest('.glook-colour-ctl');
    if (!ctl) return;
    _setColour(ctl, b.dataset.colourToken, false);
    ctl.querySelector('[data-colour-value]').dispatchEvent(new Event('input', { bubbles: true }));
  });
}

/** Fetch the swatch colours of ``parts`` (theme tokens resolved) and paint them into ``root``. */
export async function paintSwatches(root, parts, theme = 'dark') {
  try {
    S.swatches = (await apiJson('/api/visuals/looks/swatches', { body: { parts: parts || {}, theme } })).swatches || {};
  } catch (_) { return; }
  root?.querySelectorAll('[data-swatch]').forEach((d) => { const c = S.swatches[d.dataset.swatch]; if (c) d.style.background = c; });
  root?.querySelectorAll('[data-colour]').forEach((inp) => {
    const on = root.querySelector(`[data-colour-on="${CSS.escape(inp.dataset.colour)}"]`);
    const c = S.swatches[inp.dataset.colour];
    if (c && on && !on.checked) inp.value = c;
  });
}


async function _openHistory(kind, name, after) {
  const list = kind === 'look' ? S.looks : S.templates;
  let pid = (list || []).find(x => x.name === name)?.page_id;
  if (!pid) {
    try { pid = (await apiJson(kind === 'look' ? '/api/visuals/looks' : '/api/visuals/saved'))[kind === 'look' ? 'looks' : 'templates'].find(x => x.name === name)?.page_id; } catch (_) { /* below */ }
  }
  const dlg = wikiGallery.wikiDialog({ title: `History: ${name}`, className: 'wiki-page-picker glook-history' });
  renderLoading(dlg.body, 'Loading versions…');
  let versions = [];
  try { versions = (await apiJson(`/api/vault/history?id=${_enc(pid || '')}`)).versions || []; } catch (err) {
    dlg.body.innerHTML = errorHtml({ text: friendlyError(err, "Couldn't load the history."), compact: true });
    return;
  }
  versions = versions.filter(v => v.op !== 'delete');
  dlg.body.innerHTML = versions.length ? `<div class="glook-pick-list" role="list">${versions.map(v => `
    <div class="wiki-page-item glook-version" role="listitem">
      <span><strong>${_esc(fmtDate(v.ts, { year: true }))} ${_esc(fmtTime(v.ts))}</strong>
        <span class="gcreate-help">${_esc(v.author === 'agent' ? 'by the agent' : v.author === 'user' ? 'by you' : v.author || '')}${v.reason ? `, ${_esc(v.reason)}` : ''}</span></span>
      ${v.current ? '<span class="gcreate-badge">Current</span>' : `<button type="button" class="memory-toolbar-btn glook-mini" data-restore="${v.v}">Restore</button>`}
    </div>`).join('')}</div>`
    : emptyHtml({ text: 'No earlier versions yet.', compact: true });
  dlg.body.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-restore]');
    if (!b) return;
    b.disabled = true;
    try {
      await apiJson('/api/vault/restore', { body: { id: pid, v: Number(b.dataset.restore) }, fallback: 'Could not restore' });
      S.looks = null;
      S.templates = null;
      window.uiModule?.showToast?.(`Restored an earlier version of "${name}"`);
      dlg.close(true);
      after?.();
    } catch (err) { _error(err.message || 'Could not restore'); b.disabled = false; }
  });
}

/** Mount the look composer into ``host`` (chat Adjust pop-up). ``look`` = a mix ({base, slot parts}) or a saved
 *  look's data; ``onChange(F)`` after every edit (debounce there). Returns {get: () => F (clean), redraw}. */
export async function mountLookComposer(host, look, { onChange, pickLogo } = {}) {
  await _load(!S.schema);
  const F = { ...(S.schema.defaults || {}), ...(look && look.parts ? _lookData(look) : {}) };
  F.parts = _clone(look?.parts || (look && !look.parts ? look : null) || _fromPreset(Object.keys(_cat().presets || {})[0]));
  const draw = () => {
    host.innerHTML = `<div class="gcreate glook-composer"><div class="gcreate-form">${_composerHtml(F)}</div></div>`;
    _wireComposer(host, host.querySelector('.gcreate-form'), F, () => { _readLook(host, F); onChange?.(F); paintSwatches(host, _cleanParts(F.parts)); },
      () => { draw(); onChange?.(F); }, pickLogo);
    paintSwatches(host, _cleanParts(F.parts));
  };
  draw();
  return { get: () => ({ ..._lookBody(F) }), redraw: draw, F };
}

/** The saved looks list (name + parts) for pickers outside Create. */
export async function savedLooks() {
  await _load(!S.looks);
  return S.looks || [];
}

// ── saved template form ─────────────────────────────────────────

function _slotInput(s, v) {
  const id = `gsaved-${s.name}`;
  const attrs = `id="${id}" data-slot="${_esc(s.name)}"`;
  switch (s.type) {
    case 'image': return `<div class="gcreate-image-field"><input ${attrs} class="settings-input" value="${_esc(v)}" spellcheck="false" placeholder="Gallery image id or wiki path">
      <button type="button" class="memory-toolbar-btn" data-pick-slot="${_esc(s.name)}">${ICONS.image_sm} Choose</button></div>`;
    case 'colour': return /^#[0-9a-f]{6}$/i.test(String(v)) ? `<input ${attrs} type="color" value="${_esc(v)}">` : `<input ${attrs} class="settings-input" value="${_esc(v)}" placeholder="#e0b040 or accent">`;
    case 'number': return `<input ${attrs} class="settings-input" inputmode="decimal" value="${_esc(v)}" data-num="1">`;
    case 'bool': return `<label class="gcreate-check"><input type="checkbox" ${attrs}${v ? ' checked' : ''}> on</label>`;
    case 'list': return `<textarea ${attrs} class="settings-input gcreate-textarea" rows="4" data-list="1" placeholder="one per line">${_esc((Array.isArray(v) ? v : []).join('\n'))}</textarea>`;
    default: return String(v || '').length > 70
      ? `<textarea ${attrs} class="settings-input gcreate-textarea" rows="3">${_esc(v)}</textarea>`
      : `<input ${attrs} class="settings-input" value="${_esc(v)}">`;
  }
}

function _readSlots(root, values) {
  root.querySelectorAll('[data-slot]').forEach((el) => {
    const k = el.dataset.slot;
    if (el.type === 'checkbox') values[k] = el.checked;
    else if (el.dataset.list) values[k] = el.value.split('\n').map(x => x.trim()).filter(Boolean).map(x => (/^-?\d+(\.\d+)?$/.test(x) ? Number(x) : x));
    else if (el.dataset.num) values[k] = el.value === '' ? '' : Number(el.value);
    else values[k] = el.value;
  });
  return values;
}

/** Form for a saved template (fields = its slots) with a live preview. */
export async function openSavedForm(ctx, name) {
  S.ctx = ctx;
  const root = ctx.root;
  renderLoading(root, 'Loading the template…');
  let tpl;
  try {
    tpl = await apiJson(`/api/visuals/saved/${_enc(name)}`);
    await _load(!S.looks);
  } catch (err) { renderError(root, { text: "Couldn't load the template.", error: err, onRetry: () => openSavedForm(ctx, name) }); return; }
  const values = Object.fromEntries((tpl.slots || []).map(s => [s.name, s.default]));
  const opts = { theme: tpl.theme || ctx.theme?.() || 'dark', look: '' };
  root.innerHTML = `
    <div class="gcreate gcreate-formview gcreate-savedview">
      <div class="gcreate-bar">
        <button type="button" class="memory-toolbar-btn gcreate-back">${ICONS.back} Create</button>
        <strong class="gcreate-bar-title">${_esc(tpl.name)}</strong>
        <span class="gcreate-bar-sub">${_esc(tpl.description || `Saved ${tpl.template} template`)}</span>
        <button type="button" class="memory-toolbar-btn" data-history>${ICONS.history} History</button>
      </div>
      <div class="gcreate-layout">
        <div class="gcreate-form">
          <div class="gcreate-section">${(tpl.slots || []).length ? tpl.slots.map(s => `
            <div class="gcreate-field"><label class="gcreate-label" for="gsaved-${_esc(s.name)}">${_esc(s.label || s.name)}</label>${_slotInput(s, values[s.name])}</div>`).join('')
            : emptyHtml({ text: 'This template has no fields to fill in; it renders as saved.', compact: true })}</div>
          <div class="gcreate-section">
            <div class="gcreate-field"><label class="gcreate-label" for="gsaved-look">Look</label>
              <select id="gsaved-look" class="settings-input" data-opt="look">
                ${_opt('', S.defaultName ? `As saved (default: ${S.defaultName})` : 'As saved', '')}${_opt('none', 'No saved look', '')}
                ${S.looks.map(l => _opt(l.name, l.name, '')).join('')}
              </select></div>
            <div class="gcreate-field"><label class="gcreate-label" for="gsaved-theme">Colours</label>
              <select id="gsaved-theme" class="settings-input" data-opt="theme">${_opt('dark', 'Dark', opts.theme)}${_opt('light', 'Light', opts.theme)}</select></div>
          </div>
        </div>
        <div class="gcreate-side">
          <div class="gcreate-preview" aria-live="polite"></div>
          <div class="gcreate-preview-error" role="alert" hidden></div>
          <div class="gcreate-actions gcreate-save-actions">
            <button type="button" class="memory-toolbar-btn active" data-saved-render>Save to Gallery</button>
            <button type="button" class="memory-toolbar-btn" data-saved-delete>${ICONS.trash} Move template to Trash</button>
          </div>
          <div class="gcreate-help gcreate-save-help">Kept as a wiki page in Templates/Visuals. The agent fills it with saved "${_esc(tpl.name)}".</div>
          <div class="gcreate-result" hidden></div>
        </div>
      </div>
    </div>`;
  root.scrollTop = 0;
  const body = () => {
    _readSlots(root, values);
    root.querySelectorAll('[data-opt]').forEach((el) => { opts[el.dataset.opt] = el.value; });
    return { fields: values, theme: opts.theme, ...(opts.look ? { look: opts.look } : {}) };
  };
  const preview = async () => {
    const box = root.querySelector('.gcreate-preview');
    const err = root.querySelector('.gcreate-preview-error');
    if (!box) return;
    const mine = ++S.seq;
    box.classList.add('gcreate-preview-busy');
    try {
      const url = await _blobUrl(`/api/visuals/saved/${_enc(tpl.name)}/preview`, { ...body(), fmt: 'webp' });
      if (mine !== S.seq) { URL.revokeObjectURL(url); return; }
      _setPreview(box, [url], [`${tpl.name} preview`]);
      err.hidden = true;
    } catch (e) {
      if (mine !== S.seq) return;
      err.hidden = false;
      err.textContent = e.message || 'Preview failed';
    } finally { if (mine === S.seq) box.classList.remove('gcreate-preview-busy'); }
  };
  root.querySelector('.gcreate-back').addEventListener('click', () => ctx.back());
  root.querySelector('[data-history]')?.addEventListener('click', () => _openHistory('template', tpl.name, () => openSavedForm(ctx, tpl.name)));
  const form = root.querySelector('.gcreate-form');
  form.addEventListener('input', () => _schedule(preview));
  form.addEventListener('change', () => _schedule(preview));
  form.addEventListener('click', async (e) => {
    const pick = e.target.closest('[data-pick-slot]');
    if (!pick) return;
    const id = await ctx.pickImage?.(pick.dataset.pickSlot);
    if (!id) return;
    root.querySelector(`[data-slot="${CSS.escape(pick.dataset.pickSlot)}"]`).value = id;
    _schedule(preview, 0);
  });
  root.querySelector('[data-saved-render]').addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const out = await apiJson(`/api/visuals/saved/${_enc(tpl.name)}/render`, { body: body(), fallback: 'Could not save' });
      const box = root.querySelector('.gcreate-result');
      box.hidden = false;
      box.innerHTML = `<img class="gcreate-result-img" src="${_esc(out.image_url)}" alt="${_esc(out.alt || '')}"><div class="gcreate-result-meta">Saved to the Gallery as ${_esc(out.vault_path || '')}.</div>`;
      _ui().showToast?.('Saved to the Gallery');
      ctx.onSaved?.();
    } catch (err) { _error(err.message || 'Could not save'); } finally { btn.disabled = false; }
  });
  root.querySelector('[data-saved-delete]').addEventListener('click', async () => {
    try {
      const gone = await apiJson(`/api/visuals/saved/${_enc(tpl.name)}`, { method: 'DELETE', fallback: 'Could not delete the template' });
      _undoToast(`Moved template "${tpl.name}" to the Trash`, async () => {
        await apiJson(`/api/visuals/saved/${_enc(tpl.name)}/restore`, { body: { page_id: gone.page_id } });
        S.templates = null;
        _ui().showToast?.(`Restored template "${tpl.name}"`);
      });
      S.templates = null;
      ctx.back();
    } catch (err) { _error(err.message || 'Could not delete the template'); }
  });
  _schedule(preview, 0);
}

// ── Gallery item: Save as template ──────────────────────────────

function _short(v) {
  const s = Array.isArray(v) ? v.join(', ') : String(v ?? '');
  return s.length > 48 ? `${s.slice(0, 47)}…` : s;
}

/** Dialog: pick the fields a saved template fills in. Resolves the saved template or null. */
export async function saveAsTemplate(img) {
  const dlg = wikiGallery.wikiDialog({ title: 'Save as template', className: 'gsave-template-dialog' });
  renderLoading(dlg.body, 'Reading the visual…');
  let info;
  try { info = await apiJson(`/api/visuals/${_enc(img.id)}/slots`); } catch (err) {
    dlg.body.innerHTML = errorHtml({ text: friendlyError(err, "This visual can't be a template."), compact: true });
    return dlg.done.then(() => null);
  }
  const cands = info.candidates || [];
  const row = (c, i) => `
    <label class="gcreate-check gsave-slot" title="${_esc(c.path)}">
      <input type="checkbox" data-slot-i="${i}"${c.suggested ? ' checked' : ''}>
      <span class="gsave-slot-text"><strong>${_esc(c.label)}</strong> <span class="gcreate-help">${_esc(c.type)}: ${_esc(_short(c.value))}</span></span>
    </label>`;
  const main = cands.map((c, i) => [c, i]).filter(([c]) => c.suggested);
  const more = cands.map((c, i) => [c, i]).filter(([c]) => !c.suggested);
  dlg.body.innerHTML = `
    <div class="gcreate-field"><label class="gcreate-label" for="gsave-name">Template name</label>
      <input id="gsave-name" class="wiki-dialog-input" maxlength="60" value="${_esc(info.name || '')}"></div>
    <div class="gcreate-field"><label class="gcreate-label" for="gsave-desc">Description</label>
      <input id="gsave-desc" class="wiki-dialog-input" maxlength="300" placeholder="When to use it"></div>
    <div class="gcreate-label">Fields to fill in each time</div>
    <div class="gcreate-section gsave-slots">${main.map(([c, i]) => row(c, i)).join('') || emptyHtml({ text: 'No text or pictures found; pick from the other fields below.', compact: true })}</div>
    ${more.length ? `<details class="gcreate-more"><summary>Other fields (${more.length})</summary><div class="gcreate-section gsave-slots">${more.map(([c, i]) => row(c, i)).join('')}</div></details>` : ''}
    <div class="gcreate-help">Everything not ticked stays as it is in this visual.</div>`;
  dlg.foot.innerHTML = '<button type="button" class="memory-toolbar-btn active" data-gsave>Save template</button>';
  const name = dlg.body.querySelector('#gsave-name');
  requestAnimationFrame(() => name.focus());
  dlg.foot.querySelector('[data-gsave]').addEventListener('click', async (e) => {
    const slots = [...dlg.body.querySelectorAll('[data-slot-i]:checked')].map(cb => ({ name: cands[Number(cb.dataset.slotI)].name, path: cands[Number(cb.dataset.slotI)].path }));
    if (!name.value.trim()) { name.focus(); return; }
    e.currentTarget.disabled = true;
    try {
      const out = await apiJson('/api/visuals/saved', { body: { image_id: img.id, name: name.value.trim(), description: dlg.body.querySelector('#gsave-desc').value.trim(), slots }, fallback: 'Could not save the template' });
      S.templates = null;
      _ui().showToast?.(`Saved template "${out.template.name}" (Studio > Create > My templates)`);
      dlg.close(out.template);
    } catch (err) { _error(err.message || 'Could not save the template'); e.currentTarget.disabled = false; }
  });
  return dlg.done;
}

// ── Settings: Visuals > Default look ────────────────────────────

/** Settings custom row: the default look (per user, from the saved looks). */
export function renderDefaultLookRow(ctx = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'set-row-wrap';
  wrap.dataset.settingRow = 'visual_default_look';
  const id = ctx.isPage ? 'set-visual-default-look' : null;
  wrap.innerHTML = `
    <div class="settings-row set-row"><label class="settings-label"${id ? ` for="${id}"` : ''}>Default look</label>
      <div class="set-row-control"><select class="settings-select"${id ? ` id="${id}"` : ''} aria-label="Default look" disabled><option>Loading…</option></select>
      <button type="button" class="admin-btn-sm" data-open-looks>Edit looks</button></div></div>
    <div class="admin-toggle-sub">Your own style for every visual that names no look (title cards, name straps, charts, cards). Make looks in Studio &gt; Create &gt; Looks.</div>
    <div class="sp-error" role="alert"></div>`;
  const sel = wrap.querySelector('select');
  const err = wrap.querySelector('.sp-error');
  apiJson('/api/visuals/looks').then((out) => {
    const looks = out.looks || [];
    sel.innerHTML = _opt('', 'None (built-in styles)', out.default || '') + looks.map(l => _opt(l.name, l.name, out.default || '')).join('');
    sel.disabled = !!ctx.readonly;
  }).catch((e) => { err.textContent = friendlyError(e, "Couldn't load your looks."); });
  sel.addEventListener('change', async () => {
    err.textContent = '';
    try {
      await apiJson('/api/visuals/looks/default', { body: { name: sel.value } });
      _ui().showToast?.(sel.value ? `Default look: ${sel.value}` : 'No default look');
    } catch (e) { err.textContent = friendlyError(e, 'Not saved.'); }
  });
  wrap.querySelector('[data-open-looks]').addEventListener('click', () => {
    import('./index.js?v=20261027b9').then(m => m.openGallery({ tab: 'create' })).catch(() => _error('Could not open the Gallery'));
  });
  return wrap;
}

export default { mountMine, openLookEditor, openSavedForm, saveAsTemplate, renderDefaultLookRow };
