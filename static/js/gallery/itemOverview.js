import { apiJson } from '../ui/boot/http.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { errorHtml, loadingHtml, friendlyError } from '../ui/widgets/panelStates.js';
import uiModule, { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { buildToolWindow, focusIntoWindow } from '../ui/window/shell.js';
import { raise as raiseWindow } from '../ui/window/toolWindowZOrder.js';
import { openWindow } from '../ui/window/registry.js';
import { debounce } from '../ui/widgets/timing.js';
import { currentTheme, schemeOf } from '../ui/theme/mode.js';

const API = '/api/studio/library';
const ID = 'studio-item-window';
const TABS = [['motions', 'Motions', 'activity'], ['settings', 'Settings', 'sliders-horizontal'],
  ['drawn', 'How it’s drawn', 'list-tree'], ['use', 'Use', 'code'], ['json', 'JSON', 'brackets']];
const REDUCED = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

const S = { win: null, ref: '', data: null, s: {}, theme: 'dark', playing: true, tab: 'motions', seq: 0, ctx: {}, checks: null, sendPreview: true };

function _error(e, fallback) { uiModule.showError(friendlyError(e, fallback)); }
function _q(sel) { return S.win?.modal?.querySelector(sel) || null; }
function _label(t) { return String(t || '').replace(/_/g, ' ').replace(/^./, c => c.toUpperCase()); }

/** Open (or refill) the overview window for one library item. ctx: {onChanged(), openLook(name),
 *  openTemplate(name), openCreate(template, fields), openStill(row)}. */
export async function openItemOverview(ref, ctx = {}) {
  S.ctx = ctx || {};
  if (!S.win || !S.win.isOpen()) {
    document.getElementById(ID)?.remove();
    S.win = buildToolWindow({
      id: ID, title: 'Item', icon: icon('layers', { size: 14 }), chrome: 'popup',
      contentClass: 'studio-item-content', closeId: `${ID}-close`,
      body: '<div class="modal-body studio-item-body" data-role="body"></div>',
      onClosed: () => { S.win = null; S.ref = ''; },
    });
  } else {
    raiseWindow(S.win.modal);
  }
  S.ref = ref;
  S.s = {};
  S.checks = null;
  S.theme = schemeOf(currentTheme());
  S.playing = !REDUCED?.matches;
  const seq = ++S.seq;
  const body = _q('[data-role="body"]');
  body.innerHTML = loadingHtml('Loading the item…');
  try {
    const data = await apiJson(`${API}/overview`, { query: { ref } });
    if (seq !== S.seq || !S.win) return;
    S.data = data;
  } catch (e) {
    if (seq !== S.seq || !S.win) return;
    body.innerHTML = errorHtml({ text: friendlyError(e, 'The item could not be loaded.'), action: { label: 'Retry' } });
    body.querySelector('.panel-error button')?.addEventListener('click', () => openItemOverview(ref, ctx));
    return;
  }
  const d = S.data;
  if (d.preview?.on) S.s.on = d.preview.on;
  if (!_tabShown(S.tab)) S.tab = TABS.find(([k]) => _tabShown(k))?.[0] || 'use';
  const title = S.win.modal.querySelector('.modal-header h4 > span');
  if (title) title.textContent = `${_kindOne()}: ${d.head.label}`;
  body.innerHTML = _shellHtml();
  _wire(body);
  _paintPreview();
  _paintTab();
  requestAnimationFrame(() => focusIntoWindow(S.win?.modal));
}

export function closeItemOverview() { S.win?.close(); }
export function isItemOverviewOpen() { return !!S.win?.isOpen(); }

function _kindOne() { return String(S.data?.head?.kind_label || '').replace(/s$/, ''); }

function _tabShown(k) {
  const d = S.data;
  if (!d) return false;
  if (k === 'motions') return (d.motions || []).length > 0 || (d.preview?.rigs || []).length > 0;
  if (k === 'settings') {
    const st = d.settings || {};
    return !!((st.colours || []).length || (st.variants || []).length || (st.params || []).length || (st.fields || []).length);
  }
  if (k === 'drawn') return !!d.drawn || ['rig', 'motion'].includes(d.head.kind);
  if (k === 'json') return d.json != null;
  return true;
}

// ── layout ──────────────────────────────────────────────────────

function _shellHtml() {
  const h = S.data.head;
  const tags = (h.tags || []).map(t => `<span class="studio-lib-tag">${esc(t)}</span>`).join('');
  const facts = [
    ['Kind', h.kind_label.replace(/s$/, '')], ['Source', h.source], h.style_label ? ['Style', h.style_label] : null,
    h.pack ? ['Pack group', _label(h.pack.group) + (h.pack.subgroup ? ` · ${h.pack.subgroup}` : '')] : null,
    h.where ? ['Where', h.where] : null, ['Folder', h.folder || 'Not in a folder'],
    (h.collections || []).length ? ['Collections', h.collections.join(', ')] : null,
  ].filter(Boolean);
  const enabled = h.pack ? `<label class="studio-lib-check studio-item-pack" title="Turn this pack item on or off for your renders">
      <input type="checkbox" data-act="pack-toggle"${h.enabled ? ' checked' : ''}> In use</label>` : '';
  const tabs = TABS.filter(([k]) => _tabShown(k)).map(([k, l, ic]) =>
    `<button type="button" class="lib-tab studio-item-tab${k === S.tab ? ' active' : ''}" role="tab" id="${ID}-tab-${k}" aria-controls="${ID}-panel" aria-selected="${k === S.tab}" tabindex="${k === S.tab ? 0 : -1}" data-tab="${k}" title="${esc(l)}">${icon(ic, { size: 12 })}<span>${esc(l)}</span></button>`).join('');
  return `
    <div class="studio-item">
      <header class="studio-item-head">
        <div class="studio-item-title">
          <span class="studio-item-name">${esc(h.label)}</span>
          ${h.description ? `<p class="studio-item-desc">${esc(h.description)}</p>` : ''}
          <dl class="studio-item-facts">${facts.map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>
          ${tags ? `<div class="studio-lib-tags-row" aria-label="Tags">${tags}</div>` : ''}
        </div>
        <div class="studio-item-actions">
          ${enabled}
          ${_previewable() ? `<label class="studio-lib-check" title="Attach the preview picture (or a short loop when a motion plays) with the item"><input type="checkbox" data-role="send-preview"${S.sendPreview ? ' checked' : ''}> With a preview</label>` : ''}
          <button type="button" class="gallery-select-btn" data-act="send" title="Put this item and the settings below in a chat's message box">${icon('send', { size: 12 })}<span>Send to chat…</span></button>
          ${_openButton()}
        </div>
      </header>
      <div class="studio-item-main">
        <section class="studio-item-stage-wrap" aria-label="Preview">
          <div class="studio-item-stage" data-theme="${S.theme}" data-role="stage" aria-live="polite"></div>
          <div class="studio-item-controls" data-role="controls">${_controlsHtml()}</div>
        </section>
        <section class="studio-item-side">
          <div class="lib-tabs studio-item-tabs" role="tablist" aria-label="Item details">${tabs}</div>
          <div class="studio-item-panel" id="${ID}-panel" role="tabpanel" data-role="panel" tabindex="0"></div>
        </section>
      </div>
    </div>`;
}

function _openButton() {
  const h = S.data.head;
  const btn = (act, ic, label) => `<button type="button" class="gallery-select-btn" data-act="${act}">${icon(ic, { size: 12 })}<span>${esc(label)}</span></button>`;
  if (h.kind === 'storyboard') return btn('open-board', 'layout-template', 'Open storyboard');
  if (h.kind === 'video') return btn('open-video', 'clapperboard', 'Open timeline');
  if (h.kind === 'look' && !h.builtin) return btn('open-look', 'palette', 'Edit look');
  if (h.kind === 'template' && !h.builtin) return btn('open-template', 'layout-template', 'Open form');
  if (h.kind === 'rig') return btn('still', 'image', 'Still picture…');
  return '';
}

function _select(role, label, options, value, empty = '') {
  const opts = (empty ? [`<option value="">${esc(empty)}</option>`] : [])
    .concat(options.map(o => `<option value="${esc(o.value)}"${o.value === value ? ' selected' : ''}>${esc(o.label)}</option>`));
  return `<label class="studio-item-field"><span>${esc(label)}</span><select data-role="${role}" aria-label="${esc(label)}">${opts.join('')}</select></label>`;
}

function _controlsHtml() {
  const p = S.data.preview || {};
  const live = !!p.live;
  const toggle = (act, ic, label, on, title) => `<button type="button" class="gallery-select-btn studio-item-toggle${on ? ' active' : ''}" data-act="${act}" aria-pressed="${on}" title="${esc(title)}">${icon(ic, { size: 12 })}<span>${esc(label)}</span></button>`;
  const row = [
    live && (S.s.motion || S.data.head.kind === 'motion')
      ? `<button type="button" class="gallery-select-btn" data-act="play" aria-pressed="${S.playing}" title="Play or pause the motion">${icon(S.playing ? 'pause' : 'play', { size: 12 })}<span>${S.playing ? 'Pause' : 'Play'}</span></button>` : '',
    toggle('theme', 'sun-moon', S.theme === 'light' ? 'Light' : 'Dark', S.theme === 'light', 'Preview on a light or dark page'),
    p.bones ? toggle('bones', 'bone', 'Bones', !!S.s.bones, 'Show the joints and bones (rest pose)') : '',
    p.person ? toggle('person', 'user', 'Next to a person', !!S.s.person, 'Show its real size next to a person') : '',
  ].join('');
  const sel = [];
  if ((p.views || []).length > 1) sel.push(_select('view', 'View', p.views.map(v => ({ value: v === p.views[0] ? '' : v, label: _label(v) })), S.s.view || ''));
  if ((p.states || []).length) sel.push(_select('state', 'State', p.states.map(v => ({ value: v, label: _label(v) })), S.s.state || '', 'As drawn'));
  if ((p.expressions || []).length) sel.push(_select('expression', 'Expression', p.expressions.map(e => ({ value: e.name, label: e.label })), S.s.expression || '', 'Own face'));
  if ((p.rigs || []).length) sel.push(_select('on', 'Try on', p.rigs.map(r => ({ value: r.rig, label: r.label })), S.s.on || ''));
  return `<div class="studio-item-row">${row}</div>${sel.length ? `<div class="studio-item-row studio-item-selects">${sel.join('')}</div>` : ''}`;
}

// ── wiring ──────────────────────────────────────────────────────

const _redraw = debounce(() => _paintPreview(), 250);

function _wire(body) {
  if (body._studioWired) return;
  body._studioWired = true;
  body.addEventListener('click', (e) => {
    const t = e.target.closest('[data-tab]');
    if (t && body.contains(t)) { _setTab(t.dataset.tab); return; }
    const a = e.target.closest('[data-act]');
    if (a && body.contains(a)) _act(a.dataset.act, a);
  });
  body.addEventListener('change', (e) => {
    const el = e.target;
    const role = el.dataset?.role;
    if (['view', 'state', 'expression', 'on'].includes(role)) {
      if (el.value) S.s[role] = el.value; else delete S.s[role];
      _paintPreview();
    } else if (el.dataset?.act === 'pack-toggle') _packToggle(el.checked);
    else if (el.dataset?.role === 'send-preview') S.sendPreview = el.checked;
    else if (el.dataset?.variant) {
      S.s.variant = { ...(S.s.variant || {}) };
      if (el.value) S.s.variant[el.dataset.variant] = el.value; else delete S.s.variant[el.dataset.variant];
      if (!Object.keys(S.s.variant).length) delete S.s.variant;
      _dirty();
    } else if (el.dataset?.field) {
      _setField(el);
    }
  });
  body.addEventListener('input', (e) => {
    const el = e.target;
    if (el.dataset?.slot) {
      S.s.colours = { ...(S.s.colours || {}), [el.dataset.slot]: el.value };
      _dirty();
    } else if (el.dataset?.field && el.type !== 'checkbox') {
      _setField(el);
    } else if (el.dataset?.param) {
      const out = el.parentElement.querySelector('output');
      if (out) out.textContent = Number(el.value).toFixed(2);
      S.s.params = { ...(S.s.params || {}), [el.dataset.param]: Number(el.value) };
      _dirty();
    }
  });
  body.addEventListener('keydown', (e) => {
    if (!e.target.closest?.('.studio-item-tabs') || !['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
    const tabs = [...body.querySelectorAll('.studio-item-tab')];
    let i = tabs.findIndex(t => t.dataset.tab === S.tab);
    i = e.key === 'Home' ? 0 : e.key === 'End' ? tabs.length - 1 : (i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
    e.preventDefault();
    _setTab(tabs[i].dataset.tab);
    tabs[i].focus();
  });
}

function _setField(el) {
  const v = el.type === 'checkbox' ? el.checked : el.type === 'number' ? Number(el.value) : el.value;
  S.s.fields = { ...(S.s.fields || {}), [el.dataset.field]: v };
  _dirty();
}

function _dirty(live = true) {
  const save = _q('[data-act="save"]');
  if (save) save.disabled = false;
  const reset = _q('[data-act="reset"]');
  if (reset) reset.disabled = false;
  if (live) _redraw();
}

function _setTab(k) {
  S.tab = k;
  _q('[data-role="body"]')?.querySelectorAll('.studio-item-tab').forEach((t) => {
    const on = t.dataset.tab === k;
    t.classList.toggle('active', on);
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
  const panel = _q('[data-role="panel"]');
  panel?.setAttribute('aria-labelledby', `${ID}-tab-${k}`);
  _paintTab();
}

function _act(act, el) {
  const h = S.data.head;
  if (act === 'play') { S.playing = !S.playing; _repaintControls(); _paintPreview(); }
  else if (act === 'theme') { S.theme = S.theme === 'light' ? 'dark' : 'light'; _repaintControls(); _paintPreview(); }
  else if (act === 'bones' || act === 'person') { if (S.s[act]) delete S.s[act]; else S.s[act] = true; _repaintControls(); _paintPreview(); }
  else if (act === 'motion') {
    const name = el.dataset.name;
    if (S.s.motion === name) delete S.s.motion; else S.s.motion = name;
    if (S.s.motion) S.playing = !REDUCED?.matches || S.playing;
    _paintTab();
    _repaintControls();
    _paintPreview();
  } else if (act === 'send') sendItemToChat();
  else if (act === 'save') _save(false);
  else if (act === 'duplicate') _save(true);
  else if (act === 'reset') { const keep = { on: S.s.on }; S.s = keep.on ? keep : {}; _paintTab(); _repaintControls(); _paintPreview(); }
  else if (act === 'checks') _runChecks();
  else if (act === 'copy-call') _copy(JSON.stringify(S.data.use?.call || {}, null, 2), 'Call copied');
  else if (act === 'copy-ref') _copy(h.ref, 'Ref copied');
  else if (act === 'open-create') _openCreate();
  else if (act === 'storyboard') _insertStoryboard();
  else if (act === 'open-board' || act === 'open-video') {
    const sc = h.scope || {};
    const where = sc.kind === 'project' ? { project: sc.id } : { chat: sc.id };
    openWindow(h.kind, h.kind === 'storyboard' ? { ...where, board: h.name } : { ...where, video: h.name });
  } else if (act === 'open-look') S.ctx.openLook?.(h.name);
  else if (act === 'open-template') S.ctx.openTemplate?.(h.name);
  else if (act === 'still') S.ctx.openStill?.({ ref: h.ref, name: h.name, label: h.label, kind: h.kind });
  else if (act === 'save-json') _saveJson();
}

function _repaintControls() {
  const box = _q('[data-role="controls"]');
  if (box) box.innerHTML = _controlsHtml();
  const stage = _q('[data-role="stage"]');
  if (stage) stage.dataset.theme = S.theme;
}

// ── preview ─────────────────────────────────────────────────────

function _settingsQuery() {
  const s = { ...S.s };
  if (S.data?.head?.kind !== 'motion' && S.data?.head?.kind !== 'expression') delete s.on;
  return JSON.stringify(s);
}

function _paintPreview() {
  const stage = _q('[data-role="stage"]');
  if (!stage || !S.data) return;
  const h = S.data.head;
  if (h.kind === 'sfx') {
    stage.innerHTML = `<img class="studio-item-img studio-lib-thumb-wave" alt="Waveform of ${esc(h.label)}" src="${API}/preview?ref=${encodeURIComponent(h.ref)}&theme=${S.theme}">`
      + `<audio controls preload="metadata" src="${esc(h.url)}" aria-label="Play ${esc(h.label)}"></audio>`;
    return;
  }
  if (h.kind === 'video') {
    stage.innerHTML = h.clip ? `<video controls muted playsinline preload="metadata" src="${esc(h.clip)}" aria-label="Preview of ${esc(h.label)}"></video>`
      : `<p class="studio-lib-hint">No preview render yet: open the timeline to render one.</p>`;
    return;
  }
  const q = new URLSearchParams({ ref: h.ref, settings: _settingsQuery(), theme: S.theme, anim: S.playing ? '1' : '0' });
  const src = `${API}/render?${q}`;
  let img = stage.querySelector('img.studio-item-img');
  if (!img) {
    stage.innerHTML = `<img class="studio-item-img" decoding="async" alt="">${loadingHtml('Drawing…')}`;
    img = stage.querySelector('img');
    img.addEventListener('load', () => { stage.classList.remove('studio-item-busy'); stage.querySelector('.lib-loading-row')?.remove(); stage.querySelector('.panel-error')?.remove(); });
    img.addEventListener('error', () => {
      stage.classList.remove('studio-item-busy');
      stage.querySelector('.lib-loading-row')?.remove();
      if (!stage.querySelector('.panel-error')) stage.insertAdjacentHTML('beforeend', errorHtml({ text: 'This combination does not draw.', compact: true }));
    });
  }
  const what = [S.s.motion ? _label(S.s.motion.replace(/^state:/, '')) : '', S.s.view ? `${_label(S.s.view)} view` : '', S.s.state ? _label(S.s.state) : '',
    S.s.expression ? _label(S.s.expression) : '', S.s.on && h.kind !== 'rig' ? `on ${S.s.on}` : ''].filter(Boolean).join(', ');
  img.alt = `${h.label}${what ? ` (${what})` : ''}`;
  if (img.getAttribute('src') !== src) {
    stage.classList.add('studio-item-busy');
    img.src = src;
  }
}

// ── tabs ────────────────────────────────────────────────────────

function _paintTab() {
  const panel = _q('[data-role="panel"]');
  if (!panel || !S.data) return;
  panel.setAttribute('aria-labelledby', `${ID}-tab-${S.tab}`);
  const fn = { motions: _motionsHtml, settings: _settingsHtml, drawn: _drawnHtml, use: _useHtml, json: _jsonHtml }[S.tab];
  panel.innerHTML = fn ? fn() : '';
  if (S.tab === 'drawn' && S.data.drawn && ['rig', 'motion'].includes(S.data.head.kind) && !S.checks) _runChecks();
  else if (S.tab === 'drawn' && S.checks) _paintChecks();
}

function _motionsHtml() {
  const d = S.data;
  const list = d.motions || [];
  const rows = list.map(m => `<button type="button" class="gallery-chip studio-item-motion${S.s.motion === m.name ? ' active' : ''}" data-act="motion" data-name="${esc(m.name)}" aria-pressed="${S.s.motion === m.name}">${icon(S.s.motion === m.name ? 'pause' : 'play', { size: 11 })}<span>${esc(m.label)}</span></button>`).join('');
  const hint = d.head.kind === 'motion'
    ? `<p class="studio-lib-hint">Pick any rig it suits under Try on (the preview plays it there).</p>`
    : d.head.kind === 'expression' ? '<p class="studio-lib-hint">Pick a character under Try on; a motion shows the face while it moves.</p>'
      : `<p class="studio-lib-hint">${list.length} motion${list.length === 1 ? '' : 's'} suit this item (by its kind and body plan). Pick one to play it.</p>`;
  return `${hint}${rows ? `<div class="studio-item-chips" role="group" aria-label="Motions">${rows}</div>` : ''}`;
}

function _settingsHtml() {
  const st = S.data.settings || {};
  const h = S.data.head;
  const parts = [];
  if ((st.colours || []).length) {
    parts.push(`<h5 class="studio-item-h">Colours</h5><div class="studio-item-grid">${st.colours.map(c => {
      const v = S.s.colours?.[c.slot] || c.value;
      return `<label class="studio-item-field"><span>${esc(_label(c.slot))}</span><input type="color" data-slot="${esc(c.slot)}" value="${esc(_hex6(v))}" aria-label="${esc(_label(c.slot))} colour"></label>`;
    }).join('')}</div>`);
  }
  if ((st.variants || []).length) {
    parts.push(`<h5 class="studio-item-h">Variants</h5><div class="studio-item-grid">${st.variants.map(v =>
      `<label class="studio-item-field"><span>${esc(_label(v.param))}</span><select data-variant="${esc(v.param)}" aria-label="${esc(_label(v.param))}"><option value="">Default</option>${v.values.map(x => `<option value="${esc(x)}"${S.s.variant?.[v.param] === x ? ' selected' : ''}>${esc(_label(x))}</option>`).join('')}</select></label>`).join('')}</div>`);
  }
  if ((st.params || []).length) {
    parts.push(`<h5 class="studio-item-h">Motion settings</h5><p class="studio-lib-hint">How the picked motion plays (speed, stride, bounce...).</p><div class="studio-item-params">${st.params.map((p) => {
      const v = S.s.params?.[p.name] ?? p.default;
      return `<label class="studio-still-row"><span>${esc(_label(p.name))}</span><input type="range" min="${p.min}" max="${p.max}" step="0.05" value="${v}" data-param="${esc(p.name)}" aria-label="${esc(_label(p.name))}"><output>${Number(v).toFixed(2)}</output></label>`;
    }).join('')}</div>`);
  }
  if ((st.fields || []).length) {
    parts.push(`<h5 class="studio-item-h">Fields</h5><div class="studio-item-grid">${st.fields.map((f) => {
      const v = S.s.fields?.[f.path] ?? f.value;
      const label = esc(f.path.split('.').map(_label).join(' › '));
      const input = f.type === 'colour' ? `<input type="color" data-field="${esc(f.path)}" value="${esc(_hex6(v))}">`
        : f.type === 'bool' ? `<input type="checkbox" data-field="${esc(f.path)}"${v ? ' checked' : ''}>`
          : f.type === 'number' ? `<input type="number" step="any" class="styled-prompt-input" data-field="${esc(f.path)}" value="${esc(v)}">`
            : `<input type="text" class="styled-prompt-input" data-field="${esc(f.path)}" value="${esc(v)}">`;
      return `<label class="studio-item-field"><span>${label}</span>${input}</label>`;
    }).join('')}</div>`);
  }
  const savable = !['storyboard', 'video', 'sfx'].includes(h.kind) && ((st.colours || []).length || (st.fields || []).length);
  const changed = !!(S.s.colours || S.s.fields || S.s.variant || S.s.params);
  const buttons = [`<button type="button" class="confirm-btn confirm-btn-secondary" data-act="reset"${changed ? '' : ' disabled'}>Reset</button>`];
  if (savable) {
    buttons.push(h.builtin
      ? `<button type="button" class="confirm-btn confirm-btn-primary" data-act="duplicate" title="Built-ins are read only: save your own copy with these settings">Duplicate to edit</button>`
      : `<button type="button" class="confirm-btn confirm-btn-secondary" data-act="duplicate">Save as a copy</button><button type="button" class="confirm-btn confirm-btn-primary" data-act="save"${changed ? '' : ' disabled'}>Save</button>`);
  }
  const note = savable ? `<p class="studio-lib-hint">${h.builtin ? 'Built-in: read only. Duplicate to edit makes your own copy with these colours.' : 'Save keeps every version (How it’s drawn lists them).'} Variants and motion settings go with Send to chat and Use; they are not saved in the item.</p>` : '';
  return `${parts.join('')}${note}<div class="studio-item-buttons">${buttons.join('')}</div><p class="studio-lib-err" role="alert" data-role="save-err"></p>`;
}

function _hex6(v) {
  const s = String(v || '#000000');
  return /^#[0-9a-f]{3}$/i.test(s) ? '#' + s.slice(1).split('').map(c => c + c).join('') : (/^#[0-9a-f]{6}$/i.test(s) ? s : '#000000');
}

function _dl(rows) {
  return `<dl class="studio-item-facts studio-item-facts-wide">${rows.filter(r => r && r[1] !== undefined && r[1] !== null && r[1] !== '')
    .map(([k, v]) => `<div><dt>${esc(k)}</dt><dd>${esc(typeof v === 'string' ? v : JSON.stringify(v))}</dd></div>`).join('')}</dl>`;
}

function _fold(title, inner, open = false) {
  return `<details class="studio-item-fold"${open ? ' open' : ''}><summary>${esc(title)}</summary>${inner}</details>`;
}

function _drawnHtml() {
  const d = S.data.drawn;
  const h = S.data.head;
  const out = [];
  if (d?.type === 'rig') {
    const size = d.size_cm ? Object.entries(d.size_cm).map(([k, v]) => `${({ h: 'height', w: 'width', d: 'depth' })[k] || k} ${v} cm`).join(', ') : '';
    out.push(_dl([['Template', d.template], ['Kind', d.asset_kind], ['Body plan', d.plan], ['Drawn view', _label(d.drawn)],
      ['Real size', size], ['Units', d.unit != null ? `${d.unit} px` : ''], ['Ground', d.ground ? JSON.stringify(d.ground) : 'Feet at y = 0'],
      ['Shadow', d.shadow === false ? 'None' : 'Drawn by the style'], ['Outline', d.line ? `${d.line.colour || ''} ${d.line.width || ''}`.trim() : ''],
      ['Merged outline', (d.merge_outline || []).join(', ')], ['Based on', d.base], ['Pack file', d.file], ['Builder', d.builder]]));
    out.push(`<h5 class="studio-item-h">Checks</h5><div data-role="checks">${loadingHtml('Checking…')}</div>`);
    out.push(_fold(`Parts (${d.parts.length})`, `<div class="studio-item-table-wrap"><table class="studio-item-table"><thead><tr><th scope="col">Part</th><th scope="col">Plays (joint)</th><th scope="col">Pivot x, y</th><th scope="col">Z</th><th scope="col">Drawings</th></tr></thead><tbody>${d.parts.map(p =>
      `<tr><th scope="row" style="--depth:${p.depth}"><span class="studio-item-indent">${esc(p.id)}</span></th><td>${esc(p.std || '-')}</td><td>${p.joint.map(n => esc(n)).join(', ')}</td><td>${esc(p.z)}</td><td title="${esc(p.drawings.join(', '))}">${p.drawings.length} (${esc(p.drawings.slice(0, 4).join(', '))}${p.drawings.length > 4 ? '…' : ''})</td></tr>`).join('')}</tbody></table></div>`, true));
    const sets = (title, list) => list.length ? _fold(`${title} (${list.length})`, list.map(v => `<p class="studio-item-sub"><strong>${esc(_label(v.name))}</strong>: ${esc(v.parts.join('; ') || 'no changes')}</p>`).join('')) : '';
    out.push(sets('Views', d.views || []), sets('States', d.states || []));
    const vars = Object.entries(d.variants || {});
    if (vars.length) out.push(_fold(`Variants (${vars.length})`, vars.map(([k, v]) => `<p class="studio-item-sub"><strong>${esc(_label(k))}</strong>: ${esc(v.join(', '))}</p>`).join('')));
    if ((d.face || []).length) out.push(_fold('Face parts', d.face.map(f => `<p class="studio-item-sub"><strong>${esc(_label(f.slot))}</strong> (${esc(f.part)}): ${esc(f.drawings.join(', '))}</p>`).join('')));
    const cols = Object.entries(d.colours || {});
    if (cols.length) out.push(_fold(`Colour slots (${cols.length})`, `<div class="studio-item-swatches">${cols.map(([k, v]) => `<span class="studio-item-swatch"><span class="studio-item-chip-col" style="background:${esc(String(v))}"></span>${esc(k)} ${esc(String(v))}</span>`).join('')}</div>`));
    if (d.style_rules) out.push(_fold('Style sheet rules', `<pre class="studio-item-pre">${esc(d.style_rules)}</pre>`));
  } else if (d?.type === 'motion') {
    out.push(_dl([['Clip', _label(d.clip_kind)], ['Length', d.length != null ? `${d.length} s` : ''], ['Travels', d.travel ? `${d.travel} units a cycle` : ''],
      ['Layer', d.additive ? 'Adds on top of another motion' : ''], ['For', (d.for || []).join(', ') || 'Any rig with the joints'],
      ['Blend', d.blend != null ? `${d.blend} s` : ''], ['Own gait for', (d.by_plan || []).join(', ')], ['Own keys for', (d.by_kind || []).join(', ')]]));
    out.push(`<h5 class="studio-item-h">Checks</h5><div data-role="checks">${loadingHtml('Checking…')}</div>`);
    out.push(_fold(`Joints (${d.joints.length})`, `<div class="studio-item-table-wrap"><table class="studio-item-table"><thead><tr><th scope="col">Joint</th><th scope="col">Where</th><th scope="col">Keys</th></tr></thead><tbody>${d.joints.map(j =>
      `<tr><th scope="row">${esc(j.joint)}</th><td>${esc(j.where || 'all')}</td><td>${esc(Object.entries(j.props).map(([k, v]) => `${k} ${v}`).join(', '))}</td></tr>`).join('')}</tbody></table></div>`, true));
  } else if (d) {
    out.push(_dl([['Keys', (d.keys || Object.keys(d.slots || {})).join(', ')]]));
  }
  const hist = S.data.history || [];
  if (hist.length) {
    out.push(_fold(`Version history (${hist.length})`, `<ol class="studio-item-history">${hist.map(v => `<li>${esc(v.ts.replace('T', ' ').slice(0, 16))} · ${esc(v.author || 'unknown')} · ${esc(v.op)}${v.current ? ' · current' : ''}</li>`).join('')}</ol>`));
  } else if (h.builtin) {
    out.push(`<p class="studio-lib-hint">Built-in: no saved versions here; its pack file changes with app updates.</p>`);
  }
  return out.join('') || `<p class="studio-lib-hint">Nothing more to show for this kind.</p>`;
}

async function _runChecks() {
  const ref = S.ref;
  S.checks = null;
  try {
    const out = await apiJson(`${API}/checks`, { query: { ref } });
    if (ref !== S.ref) return;
    S.checks = out;
  } catch (e) {
    if (ref !== S.ref) return;
    S.checks = { issues: [friendlyError(e, 'The checks did not run.')], ran: false };
  }
  _paintChecks();
}

function _paintChecks() {
  const box = _q('[data-role="checks"]');
  if (!box || !S.checks) return;
  const list = S.checks.issues || [];
  box.innerHTML = list.length
    ? `<ul class="studio-item-issues">${list.map(i => `<li>${esc(i)}</li>`).join('')}</ul>`
    : `<p class="studio-item-clear">${icon('circle-check', { size: 12 })}<span>All clear: the self-check finds nothing.</span></p>`;
  box.insertAdjacentHTML('beforeend', `<button type="button" class="gallery-select-btn" data-act="checks">${icon('refresh-cw', { size: 12 })}<span>Check again</span></button>`);
}

function _useHtml() {
  const u = S.data.use || {};
  const h = S.data.head;
  const btns = [`<button type="button" class="gallery-select-btn" data-act="copy-ref">${icon('copy', { size: 12 })}<span>Copy ref</span></button>`];
  if (u.call) btns.push(`<button type="button" class="gallery-select-btn" data-act="copy-call">${icon('copy', { size: 12 })}<span>Copy call</span></button>`);
  if (u.create && S.ctx.openCreate) btns.push(`<button type="button" class="gallery-select-btn" data-act="open-create">${icon('square-pen', { size: 12 })}<span>Open in Create</span></button>`);
  if (u.storyboard) btns.push(`<button type="button" class="gallery-select-btn" data-act="storyboard">${icon('layout-template', { size: 12 })}<span>Insert into storyboard</span></button>`);
  return `<p class="studio-item-sub">${esc(u.line || '')}</p>
    <p class="studio-lib-hint">Ref <code>${esc(h.ref)}</code>. The agent uses it by name (L1); the call below has the settings you picked.</p>
    ${u.call ? `<pre class="studio-item-pre" data-role="call">${esc(JSON.stringify(_callWithSettings(u.call), null, 2))}</pre>` : ''}
    <div class="studio-item-buttons">${btns.join('')}</div>`;
}

function _callWithSettings(call) {
  const c = JSON.parse(JSON.stringify(call));
  const ch = c.characters?.[0];
  const b = c.beats?.[0];
  const k = S.data.head.kind;
  if (ch && k === 'rig') {
    for (const key of ['view', 'state']) if (S.s[key]) ch[key] = S.s[key];
    if (S.s.colours) ch.colours = { ...S.s.colours };
    if (S.s.variant) ch.variant = { ...S.s.variant };
    if (S.s.expression) ch.face = S.s.expression;
    if (b && S.s.motion) b.do = S.s.motion.replace(/^state:/, '');
  }
  if (ch && (k === 'motion' || k === 'expression') && S.s.on) { ch.rig = S.s.on; }
  if (b && S.s.params) b.params = { ...S.s.params };
  return c;
}

function _jsonHtml() {
  const h = S.data.head;
  const ro = h.builtin;
  return `<p class="studio-lib-hint">${ro ? 'Built-in: read only. Duplicate it to make your own version.' : 'Saved in your wiki (every save is a version). The agent uses it by name.'}</p>
    <textarea class="studio-lib-json" spellcheck="false" aria-label="${esc(h.label)} as JSON"${ro ? ' readonly' : ''} data-role="json">${esc(JSON.stringify(S.data.json, null, 2))}</textarea>
    ${ro ? '' : '<div class="studio-item-buttons"><button type="button" class="confirm-btn confirm-btn-primary" data-act="save-json">Save JSON</button></div>'}
    <p class="studio-lib-err" role="alert" data-role="json-err"></p>`;
}

// ── actions ─────────────────────────────────────────────────────

async function _copy(text, msg) {
  try {
    const { copyText } = await import('../ui/widgets/clipboard.js');
    await copyText(text);
    uiModule.showToast(msg);
  } catch (e) { _error(e, 'Could not copy.'); }
}

async function _save(asCopy) {
  const h = S.data.head;
  const err = _q('[data-role="save-err"]');
  if (err) err.textContent = '';
  try {
    const out = await apiJson(`${API}/apply`, { body: { ref: h.ref, settings: { colours: S.s.colours, fields: S.s.fields }, copy: asCopy }, fallback: 'Could not save' });
    const row = out.item || {};
    uiModule.showToast(asCopy || h.builtin ? `Saved your copy: ${row.label || row.name}` : `${h.label} saved`);
    S.ctx.onChanged?.();
    if (row.ref) openItemOverview(row.ref, S.ctx);
  } catch (e) {
    if (err) err.textContent = friendlyError(e, 'Could not save.');
  }
}

async function _saveJson() {
  const h = S.data.head;
  const area = _q('[data-role="json"]');
  const err = _q('[data-role="json-err"]');
  let data;
  try { data = JSON.parse(area.value); } catch (e) { err.textContent = `Not valid JSON: ${e.message}`; return; }
  try {
    const out = await apiJson(`${API}/item`, { body: { kind: h.kind, data, rename_from: data?.name && data.name !== h.name ? h.name : '' }, fallback: 'Could not save' });
    uiModule.showToast(`${data.name || h.label} saved`);
    S.ctx.onChanged?.();
    openItemOverview(out.item?.ref || h.ref, S.ctx);
  } catch (e) { err.textContent = friendlyError(e, 'Could not save.'); }
}

async function _packToggle(on) {
  const h = S.data.head;
  try {
    await apiJson('/api/studio/packs', { body: { items: [h.name], enabled: on }, fallback: 'Could not change the pack' });
    uiModule.showToast(on ? `${h.label}: in use` : `${h.label}: turned off (renders use another style)`);
    S.ctx.onChanged?.();
  } catch (e) { _error(e, 'Could not change the pack.'); }
}

function _openCreate() {
  const call = _callWithSettings(S.data.use?.call || {});
  const h = S.data.head;
  if (h.kind === 'look') { S.ctx.openLook?.(h.name); return; }
  if (h.kind === 'template') { S.ctx.openTemplate?.(h.name); return; }
  if (call.recipe === 'cutout') {
    const { recipe: _r, ...fields } = call;
    S.ctx.openCreate?.('cutout', fields);
  } else if (call.template) S.ctx.openCreate?.(call.template, call.fields || {});
}

async function _insertStoryboard() {
  const h = S.data.head;
  const rig = h.kind === 'rig' ? h.name : (S.s.on || 'person');
  const motion = h.kind === 'motion' ? h.name : (S.s.motion || '').replace(/^state:/, '');
  let sid = window.sessionModule?.getCurrentSessionId?.() || '';
  let name = '';
  if (!sid) {
    const { pickChat, startNewChat, openChat } = await import('../chat/picker.js');
    const pick = await pickChat({ title: 'Insert into a storyboard', hint: `${h.label} goes on the storyboard of the chat you pick.` });
    if (!pick) return;
    if (pick.isNew) sid = await startNewChat();
    else { sid = pick.id; await openChat(sid); }
    if (!sid) { uiModule.showToast('Could not start a chat'); return; }
    name = pick.isNew ? 'the new chat' : pick.name;
  }
  name = name || (window.sessionModule?.getSessions?.() || []).find(x => x.id === sid)?.name || 'this chat';
  let state;
  try { state = await apiJson('/api/storyboard/state', { query: { chat: sid } }); } catch (e) { _error(e, 'Could not read the storyboard.'); return; }
  let board = state.board?.id || '';
  if (!state.available) {
    const ok = await new Promise((resolve) => {
      styledDialog({
        title: 'No storyboard yet', className: 'studio-item-sb-box',
        body: `<p class="memory-desc">${esc(name)} has no storyboard. Make one and put ${esc(h.label)} on its first panel?</p>`,
        buttons: [{ label: 'Cancel', value: null },
          { label: `Create a storyboard for ${name} and insert`, kind: 'primary', className: 'studio-item-sb-create', value: true }],
        closeButton: true,
      }).done.then(v => resolve(!!v));
    });
    if (!ok) return;
    try {
      board = (await apiJson('/api/storyboard/new', { method: 'POST', query: { chat: sid }, body: { title: `${h.label} storyboard` } })).board?.id || '';
    } catch (e) { _error(e, 'Could not make the storyboard.'); return; }
  }
  openWindow('storyboard', { chat: sid, board });
  const t0 = Date.now();
  while (Date.now() - t0 < 10000) {
    const sb = document.querySelector('#storyboard-window .sb-window-body')?._sb;
    if (sb?.panel && sb.chat === sid && (!board || sb.board === board)) {
      const b = sb.addBlock('character', { rig, label: h.label });
      if (b && motion) { b.act = { do: motion }; sb._touch?.(); }
      uiModule.showToast(`${h.label} added to the storyboard`);
      return;
    }
    await new Promise(r => setTimeout(r, 150));
  }
  uiModule.showToast('The storyboard did not open in time; try again');
}

/** Pick a chat and put this item + the chosen settings in its composer as a `studio` chip. */
export async function sendItemToChat() {
  const h = S.data?.head;
  if (!h) return;
  const { pickChat, startNewChat, openChat } = await import('../chat/picker.js');
  const pick = await pickChat({ title: 'Send to chat', hint: `${h.label} and the settings you picked go in that chat's message box as a chip; the agent gets them with your next message.` });
  if (!pick) return;
  let chip;
  try {
    chip = (await apiJson(`${API}/chip`, { body: { ref: h.ref, settings: S.s }, fallback: 'Could not send' })).chip;
  } catch (e) { _error(e, 'Could not send the item.'); return; }
  let name = pick.name;
  if (pick.isNew) {
    if (!(await startNewChat())) { uiModule.showToast('Could not start a chat'); return; }
    name = 'the new chat';
  } else if (!pick.isCurrent) {
    try { await openChat(pick.id); } catch (e) { _error(e, 'Could not open that chat.'); return; }
  }
  const refs = window.contextRefs || await import('../chat/contextRefs.js');
  const added = refs.addRef(chip);
  const pic = S.sendPreview && _previewable() ? await _attachPreview(h) : false;
  if (added) uiModule.showToast(`${h.label}${pic ? ' and its preview' : ''} added to ${name}: ${pic ? 'they go' : 'it goes'} with your next message`);
  else uiModule.showToast('Already in that message (or 8 items are attached)');
}

function _previewable() {
  return !!S.data && !['sfx', 'video'].includes(S.data.head.kind);
}

/** The preview of the current settings as a composer attachment (the chat's own upload path): a short loop when
 *  a motion plays, else a still; bones (an SVG overlay) left out. */
async function _attachPreview(h) {
  try {
    const s = { ...S.s };
    delete s.bones;
    if (h.kind !== 'motion' && h.kind !== 'expression') delete s.on;
    const anim = !!(s.motion || h.kind === 'motion');
    const q = new URLSearchParams({ ref: h.ref, settings: JSON.stringify(s), theme: S.theme, anim: anim ? '1' : '0' });
    const res = await fetch(`${API}/render?${q}`, { credentials: 'same-origin' });
    if (!res.ok) throw new Error(`preview ${res.status}`);
    const blob = await res.blob();
    const ext = ({ 'image/webp': 'webp', 'image/png': 'png', 'image/svg+xml': 'svg' })[blob.type] || 'png';
    const slug = String(h.label || 'item').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'item';
    const file = new File([blob], `${slug}-preview.${ext}`, { type: blob.type || 'image/png' });
    const fh = (await import('../chat/fileHandler.js?v=20261027b9')).default;
    await fh.addFiles([file], { skipCrop: true });
    return true;
  } catch (e) {
    uiModule.showToast('The preview could not be attached; the item chip is there');
    return false;
  }
}

export default { openItemOverview, closeItemOverview, isItemOverviewOpen, sendItemToChat };
if (typeof window !== 'undefined') window.studioItemOverview = { openItemOverview, closeItemOverview };
