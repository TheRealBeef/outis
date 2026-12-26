import wikiGallery from '../vault/wikiGallery.js';
import { emptyHtml, errorHtml, friendlyError, renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { trackWork } from '../ui/widgets/statusChip.js';
import { mountMine } from './visualLibrary.js';

const SETTINGS_MODULE = '../settings/index.js?v=20261027b9';
const PREVIEW_DEBOUNCE_MS = 350;
const THUMB_CONCURRENCY = 3;

const ICONS = {
  image: icon('images', { size: 22 }),
  chart: icon('ge-bars', { size: 22 }),
  back: icon('chevron-left', { size: 12 }),
  spark: icon('sparkles', { size: 12 }),
  plus: icon('plus', { size: 11 }),
  x: icon('x', { size: 10 }),
  image_sm: icon('images', { size: 12 }),
  doc: icon('file-text', { size: 13 }),
  play: icon('play', { size: 12 }),
  pause: icon('pause', { size: 12 }),
  sliders: icon('sliders-horizontal', { size: 12 }),
  undo: icon('undo-2', { size: 12 }),
};

const S = {
  root: null,
  opts: {},
  catalog: null,
  backend: null,
  view: 'home',
  theme: null,
  style: 'classic',
  group: 'all',
  tpl: null,
  variant: 'default',
  fields: {},
  keep: {},
  editId: null,
  saved: null,
  previewSeq: 0,
  previewTimer: null,
  previewUrls: [],
  anim: { mode: '', step: '', duration: '', loop: true },
  paused: false,
  thumbs: new Map(),
  thumbQueue: [],
  thumbBusy: 0,
  observer: null,
};

function _ui() { return window.uiModule || {}; }
function _error(msg) { try { (_ui().showError || _ui().showToast)?.(msg); } catch (_) { /* no toast */ } }

function _json(url, opts = {}) {
  return apiJson(url, { method: opts.method, body: opts.body || undefined });
}

function _openRoles() {
  import('../settings/toolPages.js?v=20261027b9').then((m) => m.openSetting({
    keys: ['image_model'], tab: 'roles', source: document.getElementById('gallery-modal'),
  })).catch(() => {
    import(SETTINGS_MODULE).then((m) => m.open('roles')).catch(() => _error('Could not open Settings'));
  });
}

async function _loadCatalog() {
  if (!S.catalog) S.catalog = await _json('/api/visuals/templates');
  return S.catalog;
}

async function _loadBackend(force = false) {
  if (!S.backend || force) {
    try { S.backend = await _json('/api/visuals/image-backend'); } catch (_) { S.backend = { available: false, enabled: true }; }
  }
  return S.backend;
}

// ── previews ────────────────────────────────────────────────────

async function _previewFetch(template, fields, theme, style, fmt = 'png') {
  const res = await apiJson('/api/visuals/preview', {
    method: 'POST', body: { template, fields, theme, style, fmt }, fallback: 'Preview failed', raw: true,
  });
  let notes = [];
  try { notes = JSON.parse(res.headers.get('X-Visual-Notes') || '[]'); } catch { notes = []; }
  return { url: URL.createObjectURL(await res.blob()), notes: Array.isArray(notes) ? notes.map(String) : [] };
}

async function _previewUrl(template, fields, theme, style, fmt = 'png') {
  return (await _previewFetch(template, fields, theme, style, fmt)).url;
}

const NOTE_SKIP = /^encoded as /;
function _showNotes(notes) {
  const box = S.root?.querySelector('.gcreate-preview-note-box');
  if (!box) return;
  const list = [...new Set(notes)].filter(n => !NOTE_SKIP.test(n));
  box.hidden = !list.length;
  box.innerHTML = list.length ? `<ul class="gcreate-help gcreate-preview-notes">${list.map(n => `<li>${_esc(n)}</li>`).join('')}</ul>` : '';
}

function _variantFields(tpl, variantId) {
  const v = (tpl.variants || []).find(x => x.id === variantId) || {};
  const out = { ...(tpl.example || {}), ...(v.fields || {}) };
  for (const k of Object.keys(out)) {
    const val = out[k];
    if (val === '' || val == null || (Array.isArray(val) && !val.length)) delete out[k];
  }
  return out;
}

function _themes() { return S.theme === 'both' ? ['dark', 'light'] : [S.theme]; }

function _pumpThumbs() {
  while (S.thumbBusy < THUMB_CONCURRENCY && S.thumbQueue.length) {
    const job = S.thumbQueue.shift();
    if (!job.el.isConnected) continue;
    S.thumbBusy += 1;
    _previewUrl(job.template, job.fields, job.theme, job.style)
      .then((url) => { S.thumbs.set(job.key, url); if (job.el.isConnected) _paintThumb(job.el, url, job.alt); })
      .catch(() => { if (job.el.isConnected) job.el.classList.add('gcreate-thumb-failed'); })
      .finally(() => { S.thumbBusy -= 1; _pumpThumbs(); });
  }
}

function _paintThumb(el, url, alt) {
  el.innerHTML = '';
  const img = document.createElement('img');
  img.src = url;
  img.alt = alt || '';
  img.loading = 'lazy';
  img.addEventListener('load', () => {
    const r = img.naturalWidth / (img.naturalHeight || 1);
    const base = el.classList.contains('gcreate-thumb-sm') ? 4 / 3 : 16 / 10;
    if (r > base) el.style.aspectRatio = String(Math.min(r, el.classList.contains('gcreate-thumb-sm') ? 2 : 3.2));
  }, { once: true });
  el.appendChild(img);
  el.classList.add('gcreate-thumb-ready');
}

function _queueThumb(el) {
  const tpl = S.catalog.templates.find(t => t.name === el.dataset.template);
  if (!tpl) return;
  const theme = el.dataset.theme;
  const key = `${tpl.name}|${el.dataset.variant}|${theme}|${S.style}`;
  const cached = S.thumbs.get(key);
  const alt = `${tpl.label} preview (${theme})`;
  if (cached) { _paintThumb(el, cached, alt); return; }
  let fields = _variantFields(tpl, el.dataset.variant);
  if (tpl.group === 'video') fields = { ...fields, width: 384, height: 216, fps: 6 };
  S.thumbQueue.push({ el, key, alt, template: tpl.name, fields, theme, style: S.style });
  _pumpThumbs();
}

function _observeThumbs(scope) {
  S.observer?.disconnect();
  const els = scope.querySelectorAll('.gcreate-thumb[data-template]');
  if (!('IntersectionObserver' in window)) { els.forEach(_queueThumb); return; }
  S.observer = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      S.observer.unobserve(e.target);
      _queueThumb(e.target);
    }
  }, { root: S.root, rootMargin: '200px' });
  els.forEach(el => S.observer.observe(el));
}

function _thumbHtml(tpl, variantId, small = false, first = false) {
  return (first ? _themes().slice(0, 1) : _themes()).map(theme => `<div class="gcreate-thumb${small ? ' gcreate-thumb-sm' : ''}" data-template="${_esc(tpl.name)}" data-variant="${_esc(variantId)}" data-theme="${theme}" aria-hidden="true"></div>`).join('');
}

// ── home ────────────────────────────────────────────────────────

function _segmented(name, options, value) {
  return `<div class="gcreate-seg" role="group" aria-label="${_esc(name)}">${options.map(([id, label]) => `
    <button type="button" class="gallery-chip${id === value ? ' active' : ''}" data-${_esc(name)}="${_esc(id)}" aria-pressed="${id === value}">${_esc(label)}</button>`).join('')}</div>`;
}

function _styleChips() {
  return `<div class="gcreate-seg gcreate-styles" role="group" aria-label="Style">${S.catalog.styles.map(s => `
    <button type="button" class="gallery-chip${s.id === S.style ? ' active' : ''}" data-style="${_esc(s.id)}" title="${_esc(s.help)}" aria-pressed="${s.id === S.style}">${_esc(s.label)}</button>`).join('')}</div>`;
}

function _backendLine(b) {
  if (!b) return '';
  if (!b.enabled) return '<span class="gcreate-warn">Image generation is off.</span> <a href="#" class="gcreate-roles-link">Turn it on in Settings &gt; Roles</a>';
  if (!b.available) return '<span class="gcreate-warn">No image model set.</span> <a href="#" class="gcreate-roles-link">Pick one in Settings &gt; Roles</a>';
  return `Uses <strong>${_esc(b.model === 'auto' ? 'your image endpoint' : b.model)}</strong> (Image role). <a href="#" class="gcreate-roles-link">Change</a>`;
}

function _renderHome() {
  const cat = S.catalog;
  const b = S.backend;
  const groups = cat.groups.filter(g => S.group === 'all' || g.id === S.group);
  S.root.innerHTML = `
    <div class="gcreate">
      <div class="gcreate-paths">
        <button type="button" class="gcreate-path" data-path="image">
          <span class="gcreate-path-icon">${ICONS.image}</span>
          <span class="gcreate-path-text"><strong>Image from a prompt</strong>
            <span class="gcreate-path-sub">Describe a picture; your image model draws it.</span>
            <span class="gcreate-path-model">${_backendLine(b)}</span></span>
        </button>
        <button type="button" class="gcreate-path" data-path="visual">
          <span class="gcreate-path-icon">${ICONS.chart}</span>
          <span class="gcreate-path-text"><strong>Chart, diagram or card</strong>
            <span class="gcreate-path-sub">Pick a template below and fill in a form. No AI model needed.</span>
            <span class="gcreate-path-model">${cat.templates.length} templates, ${cat.styles.length} styles, dark and light.</span></span>
        </button>
      </div>
      <div class="gcreate-mine" data-mine-root></div>
      <div class="gcreate-gallery-head" id="gcreate-templates">
        <h3 class="gcreate-h">Templates</h3>
        <div class="gcreate-controls">
          ${_segmented('group', [['all', 'All'], ...cat.groups.map(g => [g.id, g.label])], S.group)}
          ${_segmented('theme', [['dark', 'Dark'], ['light', 'Light'], ['both', 'Both']], S.theme)}
        </div>
        ${_styleChips()}
      </div>
      ${groups.map(g => `
        <section class="gcreate-group">
          <h4 class="gcreate-group-title">${_esc(g.label)}</h4>
          <div class="gcreate-grid">
            ${cat.templates.filter(t => t.group === g.id).map(t => `
              <div class="gcreate-tpl" data-template="${_esc(t.name)}">
                <button type="button" class="gcreate-tpl-main" data-variant="default" title="${_esc(t.summary)}">
                  <div class="gcreate-thumbs${S.theme === 'both' ? ' gcreate-thumbs-both' : ''}">${_thumbHtml(t, 'default')}</div>
                  <span class="gcreate-tpl-name">${_esc(t.label)}</span>
                  <span class="gcreate-tpl-sum">${_esc(t.summary)}</span>
                </button>
                ${t.variants.length > 1 ? `<div class="gcreate-variants" role="group" aria-label="${_esc(t.label)} variants">${t.variants.filter(v => v.id !== 'default' && !v.sheet).map(v => `
                  <button type="button" class="gcreate-variant" data-variant="${_esc(v.id)}" title="${_esc(t.label)}: ${_esc(v.label)}">
                    <div class="gcreate-thumbs">${_thumbHtml(t, v.id, true, true)}</div>
                    <span>${_esc(v.label)}</span>
                  </button>`).join('')}</div>` : ''}
              </div>`).join('')}
          </div>
        </section>`).join('')}
    </div>`;
  _wireHome();
  _observeThumbs(S.root);
  mountMine(S.root.querySelector('[data-mine-root]'), _libCtx());
}

function _libCtx() {
  return {
    root: S.root, back: () => _showHome(), pickImage: (name) => _pickImage(name),
    onSaved: () => S.opts.onSaved?.(), theme: () => (S.theme === 'both' ? 'dark' : S.theme),
  };
}

function _wireHome() {
  const r = S.root;
  r.querySelectorAll('.gcreate-roles-link').forEach(a => a.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); _openRoles(); }));
  r.querySelector('[data-path="image"]')?.addEventListener('click', () => _showImage());
  r.querySelector('[data-path="visual"]')?.addEventListener('click', () => {
    r.querySelector('#gcreate-templates')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  });
  r.querySelectorAll('[data-group]').forEach(b => b.addEventListener('click', () => { S.group = b.dataset.group; _renderHome(); }));
  r.querySelectorAll('.gcreate-gallery-head [data-theme]').forEach(b => b.addEventListener('click', () => { S.theme = b.dataset.theme; _renderHome(); }));
  r.querySelectorAll('.gcreate-styles [data-style]').forEach(b => b.addEventListener('click', () => { S.style = b.dataset.style; _renderHome(); }));
  r.querySelectorAll('.gcreate-tpl').forEach(card => {
    card.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-variant]');
      if (!btn) return;
      _openForm(card.dataset.template, { variant: btn.dataset.variant });
    });
  });
}

// ── image from a prompt ─────────────────────────────────────────

function _showImage() {
  S.view = 'image';
  _scrollTop();
  const b = S.backend || {};
  const ok = b.enabled !== false && b.available;
  const sizes = b.sizes || [];
  S.root.innerHTML = `
    <div class="gcreate gcreate-image">
      <div class="gcreate-bar">
        <button type="button" class="memory-toolbar-btn gcreate-back">${ICONS.back} Create</button>
        <strong class="gcreate-bar-title">Image from a prompt</strong>
      </div>
      ${ok ? `
      <p class="gcreate-model-line">${_backendLine(b)}</p>
      <label class="gcreate-label" for="gcreate-prompt">Prompt</label>
      <textarea id="gcreate-prompt" class="settings-input gcreate-textarea" rows="4" maxlength="4000" placeholder="A lighthouse on a cliff at dusk, watercolour"></textarea>
      <div class="gcreate-help">Say what is in the picture, the setting and the look (photo, watercolour, flat icon...).</div>
      <div class="gcreate-image-opts">
        ${sizes.length ? `<label class="gcreate-opt"><span>Size</span><select id="gcreate-size" class="settings-input">${sizes.map(s => `<option value="${_esc(s)}"${s === '1024x1024' ? ' selected' : ''}>${_esc(s)}</option>`).join('')}${b.free_size ? '<option value="custom">Custom...</option>' : ''}</select></label>` : ''}
        ${b.free_size ? '<label class="gcreate-opt gcreate-custom-size" hidden><span>Width x height</span><input id="gcreate-size-custom" class="settings-input" placeholder="896x1152" inputmode="numeric"></label>' : ''}
        ${(b.qualities || []).length ? `<label class="gcreate-opt"><span>Quality</span><select id="gcreate-quality" class="settings-input">${b.qualities.map(q => `<option value="${_esc(q)}"${q === b.quality ? ' selected' : ''}>${_esc(q)}</option>`).join('')}</select></label>` : ''}
        ${(b.styles || []).length ? `<label class="gcreate-opt"><span>Style</span><select id="gcreate-istyle" class="settings-input"><option value="">Model default</option>${b.styles.map(s => `<option value="${_esc(s)}">${_esc(s)}</option>`).join('')}</select></label>` : ''}
        ${b.seed ? '<label class="gcreate-opt"><span>Seed</span><input id="gcreate-seed" class="settings-input" type="number" step="1" placeholder="random"></label>' : ''}
      </div>
      <div class="gcreate-help">${b.seed ? 'Same seed and prompt give the same picture.' : 'This model does not take a seed.'}${(b.styles || []).length ? '' : ' Style presets are not offered by this model; describe the look in the prompt.'}</div>
      <div class="gcreate-actions">
        <button type="button" class="memory-toolbar-btn active gcreate-generate">Generate</button>
        <span class="gcreate-status" role="status" aria-live="polite"></span>
      </div>
      <div class="gcreate-result" hidden></div>` : `
      ${emptyHtml({ icon: 'image',
        text: (b.enabled === false ? 'Image generation is off. Turn it on with the Image role (the "Allow image generation" switch) and pick its model.' : 'To make pictures from a prompt, pick an image model for the Image role (an OpenAI image model, DALL-E, or a local diffusion server).')
          + ' Charts, diagrams and cards need no model: go back and pick a template.',
        action: { label: 'Open Settings > Roles', className: 'gcreate-roles-btn' } })}`}
    </div>`;
  const r = S.root;
  r.querySelector('.gcreate-back').addEventListener('click', () => _showHome());
  r.querySelectorAll('.gcreate-roles-link').forEach(a => a.addEventListener('click', (e) => { e.preventDefault(); _openRoles(); }));
  r.querySelector('.gcreate-roles-btn')?.addEventListener('click', () => _openRoles());
  const sizeSel = r.querySelector('#gcreate-size');
  sizeSel?.addEventListener('change', () => {
    const custom = r.querySelector('.gcreate-custom-size');
    if (custom) custom.hidden = sizeSel.value !== 'custom';
  });
  r.querySelector('.gcreate-generate')?.addEventListener('click', _generate);
  r.querySelector('#gcreate-prompt')?.focus();
}

async function _generate() {
  const r = S.root;
  const prompt = r.querySelector('#gcreate-prompt').value.trim();
  const status = r.querySelector('.gcreate-status');
  if (!prompt) { status.textContent = 'Describe the image first.'; return; }
  let size = r.querySelector('#gcreate-size')?.value || '';
  if (size === 'custom') size = (r.querySelector('#gcreate-size-custom')?.value || '').trim();
  const body = {
    prompt,
    size,
    quality: r.querySelector('#gcreate-quality')?.value || '',
    style: r.querySelector('#gcreate-istyle')?.value || '',
    seed: r.querySelector('#gcreate-seed')?.value || '',
  };
  const btn = r.querySelector('.gcreate-generate');
  btn.disabled = true;
  const jobId = (crypto.randomUUID?.() || `${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`).replace(/[^A-Za-z0-9_-]/g, '');
  body.job_id = jobId;
  status.innerHTML = '<span class="gcreate-work"></span> <span class="gcreate-hint">This can take a minute. You can close this: it carries on in Running and lands in the Gallery.</span>';
  const stopWork = trackWork(btn, { key: `image_gen:${jobId}`, kind: 'image_gen', slot: status.querySelector('.gcreate-work') });
  try {
    const out = await _json('/api/gallery/generate', { body });
    stopWork();
    if (!out.ok) {
      status.innerHTML = `${_esc(out.error || 'Generation failed')}${out.settings_tab ? ' <a href="#" class="gcreate-roles-link">Settings &gt; Roles</a>' : ''}`;
      status.querySelector('.gcreate-roles-link')?.addEventListener('click', (e) => { e.preventDefault(); _openRoles(); });
      return;
    }
    status.textContent = '';
    _showResult(r.querySelector('.gcreate-result'), { image_id: out.image_id, image_url: out.image_url, alt: prompt, vault_path: out.vault_path });
    S.opts.onSaved?.();
  } catch (err) {
    stopWork();
    status.textContent = err.message || 'Generation failed';
  } finally {
    stopWork();
    status.querySelector('.gcreate-hint')?.remove();
    btn.disabled = false;
  }
}

function _showResult(box, out, { visual = false } = {}) {
  if (!box) return;
  box.hidden = false;
  if (visual) {
    box.classList.add('gcreate-result-row');
    box.innerHTML = `
    <div class="gcreate-result-meta">Saved to the Gallery${out.vault_path ? ` as <code>${_esc(out.vault_path)}</code>` : ''}.</div>
    <div class="gcreate-actions">
      <button type="button" class="memory-toolbar-btn" data-act="open">Open in Gallery</button>
      <a class="memory-toolbar-btn gcreate-link-btn" href="/api/visuals/${encodeURIComponent(out.image_id)}/export?fmt=svg" download>Export SVG</a>
      <a class="memory-toolbar-btn gcreate-link-btn" href="/api/visuals/${encodeURIComponent(out.image_id)}/export?fmt=png" download>Export PNG</a>
    </div>`;
    box.querySelector('[data-act="open"]').addEventListener('click', () => S.opts.onOpenImage?.(out.image_id));
    return;
  }
  box.innerHTML = `
    <img class="gcreate-result-img" src="${_esc(out.image_url)}" alt="${_esc(out.alt || '')}">
    <div class="gcreate-result-meta">Saved to the Gallery${out.vault_path ? ` as <code>${_esc(out.vault_path)}</code> in the wiki` : ''}.</div>
    <div class="gcreate-actions">
      <button type="button" class="memory-toolbar-btn" data-act="open">Open in Gallery</button>
      <button type="button" class="memory-toolbar-btn" data-act="wiki">Insert into wiki page...</button>
      <button type="button" class="memory-toolbar-btn" data-act="doc">Attach to document...</button>
    </div>`;
  box.querySelector('[data-act="open"]').addEventListener('click', () => S.opts.onOpenImage?.(out.image_id));
  box.querySelector('[data-act="wiki"]').addEventListener('click', () => wikiGallery.insertIntoWiki({ id: out.image_id, vault_path: out.vault_path }));
  box.querySelector('[data-act="doc"]').addEventListener('click', () => _attachToDocument(out));
}

// ── attach to a document ────────────────────────────────────────

const _TEXT_LANGS = new Set(['', 'markdown', 'md', 'text', 'plaintext', 'txt']);

function _pickDocument() {
  const dlg = wikiGallery.wikiDialog({ title: 'Attach to document', className: 'wiki-page-picker' });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-page-search" placeholder="Search documents" aria-label="Search documents" spellcheck="false">
    <ul class="wiki-page-list" role="listbox" aria-label="Documents"></ul>`;
  dlg.foot.innerHTML = '<span class="wiki-dialog-hint">The image is added at the end of the document (Markdown and text documents).</span>';
  const input = dlg.body.querySelector('input');
  const list = dlg.body.querySelector('ul');
  let seq = 0;
  const load = async () => {
    const mine = ++seq;
    const params = new URLSearchParams({ sort: 'recent', limit: '30' });
    if (input.value.trim()) params.set('search', input.value.trim());
    let docs = [];
    try {
      const data = await _json('/api/documents/library?' + params);
      docs = (data.documents || data.items || []).filter(d => _TEXT_LANGS.has(String(d.language || '').toLowerCase()));
    } catch (err) { if (mine === seq) list.innerHTML = `<li class="lib-empty-row">${errorHtml({ text: friendlyError(err, "Couldn't load the documents."), compact: true })}</li>`; return; }
    if (mine !== seq) return;
    list.innerHTML = docs.length ? docs.map(d => `
      <li><button type="button" class="wiki-page-item" role="option" data-id="${_esc(d.id)}" data-title="${_esc(d.title || 'Untitled')}">
        ${ICONS.doc}<span class="wiki-page-item-title">${_esc(d.title || 'Untitled')}</span>
      </button></li>`).join('') : emptyHtml({ text: 'No Markdown or text documents match.', compact: true, li: true });
  };
  let t = null;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 180); });
  list.addEventListener('click', (e) => {
    const b = e.target.closest('.wiki-page-item');
    if (b) dlg.close({ id: b.dataset.id, title: b.dataset.title });
  });
  load();
  requestAnimationFrame(() => input.focus());
  return dlg.done;
}

// ── Gallery image picker (logo / picture fields) ────────────────

function _pickImage(name) {
  const dlg = wikiGallery.wikiDialog({ title: name === 'logo' ? 'Choose a logo' : 'Choose a picture', className: 'wiki-page-picker gcreate-image-picker' });
  dlg.body.innerHTML = `
    <input type="search" class="wiki-dialog-input wiki-page-search" placeholder="Search the Gallery" aria-label="Search the Gallery" spellcheck="false">
    <div class="gcreate-variants gcreate-pick-grid" role="listbox" aria-label="Gallery images"></div>`;
  const input = dlg.body.querySelector('input');
  const grid = dlg.body.querySelector('.gcreate-pick-grid');
  let seq = 0;
  const load = async () => {
    const mine = ++seq;
    const params = new URLSearchParams({ sort: 'recent', limit: '48' });
    if (input.value.trim()) params.set('search', input.value.trim());
    renderLoading(grid, 'Loading the Gallery…');
    let items = [];
    try { items = (await _json('/api/gallery/library?' + params)).items || []; } catch (err) {
      if (mine === seq) renderError(grid, { text: friendlyError(err, "Couldn't load the Gallery."), error: err });
      return;
    }
    if (mine !== seq) return;
    grid.innerHTML = items.length ? items.map(it => `
      <button type="button" class="gcreate-variant" role="option" data-id="${_esc(it.id)}" title="${_esc(it.prompt || it.caption || '')}">
        <span class="gcreate-thumb gcreate-thumb-sm"><img src="${_esc((it.url || '') + ((it.url || '').startsWith('/api/vault/file?') ? '&thumb=1' : ''))}" alt="" loading="lazy" decoding="async"></span>
        <span>${_esc(it.title || it.prompt || it.filename || 'Image')}</span>
      </button>`).join('') : emptyHtml({ text: 'No images match.', compact: true });
  };
  let t = null;
  input.addEventListener('input', () => { clearTimeout(t); t = setTimeout(load, 180); });
  grid.addEventListener('click', (e) => {
    const b = e.target.closest('[data-id]');
    if (b) dlg.close(b.dataset.id);
  });
  load();
  requestAnimationFrame(() => input.focus());
  return dlg.done;
}

async function _attachToDocument(out) {
  const doc = await _pickDocument();
  if (!doc) return;
  try {
    const cur = await _json(`/api/document/${encodeURIComponent(doc.id)}`);
    const alt = String(out.alt || 'Image').replace(/[[\]]/g, '').slice(0, 200);
    const body = String(cur.current_content || '').replace(/\s+$/, '');
    const content = `${body}${body ? '\n\n' : ''}![${alt}](${out.image_url})\n`;
    await _json(`/api/document/${encodeURIComponent(doc.id)}`, { method: 'PUT', body: { content, base_revision: cur.revision || null } });
    _ui().showToast?.(`Added to ${doc.title}`);
  } catch (err) {
    _error(err.message || 'Could not add the image to the document');
  }
}

// ── the form ────────────────────────────────────────────────────

function _allFields(tpl) { return [...tpl.common, ...tpl.fields]; }
function _isEmpty(v) { return v == null || v === '' || (Array.isArray(v) && !v.length); }

function _splitNumbers(s) {
  return String(s || '').split(/[\s;]+|,\s*/).map(x => x.trim()).filter(Boolean).map(x => (/^(null|none|-|n\/a)$/i.test(x) ? null : x));
}

function _subFormValue(sub, v) {
  if (v == null) return sub.kind === 'bool' ? false : '';
  if (sub.kind === 'bool') return v === true || v === 'true';
  if (Array.isArray(v)) return v.map(x => (x == null ? '' : (typeof x === 'object' ? _itemText(x) : x))).join(sub.kind === 'numbers' ? ', ' : '; ');
  if (typeof v === 'object') return sub.spread ? _kvText(v) : JSON.stringify(v);
  return String(v);
}

function _kvText(o) {
  const vals = Object.values(o || {});
  if (!vals.length) return '';
  if (vals.some(x => x && typeof x === 'object')) return JSON.stringify(o);
  return Object.entries(o).map(([k, x]) => `${k}=${x}`).join(', ');
}

function _scalar(x) {
  const t = String(x).trim();
  if (/^-?\d+(\.\d+)?$/.test(t)) return Number(t);
  if (t === 'true' || t === 'false') return t === 'true';
  return t;
}

function _parseKv(s) {
  const t = String(s ?? '').trim();
  if (!t) return {};
  if (t[0] === '{') { try { const o = JSON.parse(t); if (o && typeof o === 'object' && !Array.isArray(o)) return o; } catch (_) { /* name=value */ } }
  const out = {};
  t.split(',').map(x => x.trim()).filter(Boolean).forEach((part) => {
    const m = /^([A-Za-z_][\w]*)\s*[=:]\s*(.*)$/.exec(part);
    if (m) out[m[1]] = _scalar(m[2]); else out[part] = true;
  });
  return out;
}

function _itemText(x) {
  if (x.kind) { const { kind, ...rest } = x; const kv = _kvText(rest); return kv ? `${kind}(${kv})` : kind; }
  return JSON.stringify(x);
}

function _parseItem(s) {
  const m = /^([A-Za-z_][\w-]*)\s*\((.*)\)$/.exec(s);
  return m ? { kind: m[1], ..._parseKv(m[2]) } : s;
}

function _rowsOf(f, v) {
  if (v == null || v === '') return [];
  const subs = f.item || [];
  const names = subs.map(s => s.name);
  if (!Array.isArray(v) && typeof v === 'object') {
    if (names.includes('label') && names.includes('value')) v = Object.entries(v).map(([label, value]) => ({ label, value }));
    else if (names.includes('label') && names.includes('values')) v = Object.entries(v).map(([label, values]) => ({ label, values }));
    else v = [v];
  }
  if (!Array.isArray(v)) v = [v];
  return v.map((item) => {
    const row = {};
    if (typeof item === 'string' || typeof item === 'number') {
      row[f.shorthand || names[0]] = String(item);
    } else if (Array.isArray(item)) {
      if (names[0] === 'label' && names[1] === 'values') { row.label = String(item[0] ?? ''); row.values = item.slice(1); } else item.forEach((x, i) => { if (names[i]) row[names[i]] = x; });
    } else if (item && typeof item === 'object') {
      const low = {};
      Object.entries(item).forEach(([k, x]) => { low[k.toLowerCase()] = x; });
      names.forEach((n) => { if (n in low) row[n] = low[n]; });
    }
    const out = {};
    subs.forEach((s) => { out[s.name] = _subFormValue(s, row[s.name]); });
    const own = new Set([...names, ...((S.tpl?.fields || []).filter(x => x.nest?.startsWith(`${f.name}.`)).map(x => x.nest.split('.')[1]))]);
    const extra = {};
    if (item && typeof item === 'object' && !Array.isArray(item)) Object.entries(item).forEach(([k, x]) => { if (!own.has(k.toLowerCase())) extra[k] = x; });
    const spread = subs.find(s => s.spread);
    if (Object.keys(extra).length) { if (spread) out[spread.name] = _kvText(extra); else out._keep = JSON.stringify(extra); }
    return out;
  });
}

function _lineOf(tplName, fieldName, item) {
  if (item == null) return '';
  if (typeof item !== 'object') return String(item);
  if (Array.isArray(item)) return item.map(x => (x == null ? '' : String(x))).join(' | ');
  if (fieldName === 'nodes') return String(item.id || item.label || '');
  if (fieldName === 'messages') {
    if (item.note) return String(item.note);
    const arrow = { reply: '-->', async: '->>' }[item.style] || '->';
    return `${item.from || ''} ${arrow} ${item.to || ''}${item.text ? `: ${item.text}` : ''}`;
  }
  const directed = tplName !== 'network' || S.fields.directed === true;
  const arrow = item.style === 'dashed' ? '-->' : (directed ? '->' : '-');
  return `${item.from || ''} ${arrow} ${item.to || ''}${item.label ? `: ${item.label}` : ''}`;
}

function _outlineOf(v) {
  const lines = [];
  const walk = (node, depth) => {
    if (node == null) return;
    if (typeof node === 'string' || typeof node === 'number') { lines.push(`${'  '.repeat(depth)}${node}`); return; }
    if (typeof node !== 'object') return;
    let n = node;
    const keys = Object.keys(node);
    if (keys.length === 1 && !['label', 'name', 'title', 'text', 'children'].includes(keys[0].toLowerCase())) {
      n = { label: keys[0], children: Array.isArray(node[keys[0]]) ? node[keys[0]] : [node[keys[0]]] };
    }
    const label = n.label ?? n.name ?? n.title ?? n.text ?? '';
    const detail = n.detail ?? n.role ?? n.description ?? '';
    lines.push(`${'  '.repeat(depth)}${label}${detail ? ` | ${detail}` : ''}`);
    (n.children || n.items || []).forEach(c => walk(c, depth + 1));
  };
  walk(v, 0);
  return lines.join('\n');
}

function _parseOutline(text) {
  const rows = String(text || '').split('\n').filter(l => l.trim()).map((l) => {
    const indent = (l.match(/^[\t ]*/)[0] || '').replace(/\t/g, '  ').length;
    const [label, ...rest] = l.trim().replace(/^[-*]\s+/, '').split('|');
    return { indent, label: label.trim(), detail: rest.join('|').trim() };
  });
  if (!rows.length) return null;
  const root = { label: rows[0].label, detail: rows[0].detail, children: [] };
  const stack = [{ indent: rows[0].indent, node: root }];
  for (const r of rows.slice(1)) {
    const node = { label: r.label, detail: r.detail, children: [] };
    while (stack.length > 1 && stack[stack.length - 1].indent >= r.indent) stack.pop();
    if (r.indent <= stack[0].indent) { root.children.push(node); stack.length = 1; } else stack[stack.length - 1].node.children.push(node);
    stack.push({ indent: r.indent, node });
  }
  const clean = (n) => { if (!n.detail) delete n.detail; n.children.forEach(clean); return n; };
  return clean(root);
}

function _formValue(tplName, f, v) {
  switch (f.editor) {
    case 'bool': return v == null || v === '' ? f.default === true : (v === true || v === 'true');
    case 'choice': return v == null || v === '' ? (f.default ?? '') : String(v);
    case 'numbers': return Array.isArray(v) ? v.map(x => (x == null ? '' : x)).join(', ') : String(v ?? '');
    case 'lines': return Array.isArray(v) ? v.map(it => _lineOf(tplName, f.name, it)).filter(Boolean).join('\n') : String(v ?? '');
    case 'rows': return _rowsOf(f, v);
    case 'outline': return _outlineOf(v);
    case 'json': return v == null ? '' : (typeof v === 'string' ? v : JSON.stringify(v));
    case 'code': return v == null ? '' : String(v);
    default: return v == null ? '' : (typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
}

function _nested(fields, path) { return String(path).split('.').reduce((o, k) => (o && typeof o === 'object' ? o[k] : undefined), fields); }

function _toForm(tpl, fields) {
  const out = {};
  _allFields(tpl).forEach((f) => { out[f.name] = _formValue(tpl.name, f, fields ? (f.nest ? _nested(fields, f.nest) : fields[f.name]) : undefined); });
  const names = new Set(_allFields(tpl).map(f => f.name));
  S.keep = {};
  Object.entries(fields || {}).forEach(([k, v]) => { if (!names.has(k) && k !== 'animate' && !_isEmpty(v)) S.keep[k] = v; });
  return out;
}

function _subCollect(sub, v) {
  if (sub.kind === 'bool') return v === true ? true : undefined;
  const s = String(v ?? '').trim();
  if (!s) return undefined;
  if (sub.spread) return _parseKv(s);
  if (s[0] === '{') { try { return JSON.parse(s); } catch (_) { /* plain text */ } }
  if (sub.kind === 'numbers') return _splitNumbers(s);
  if (sub.kind === 'list') return s.split(';').map(x => x.trim()).filter(Boolean).map(x => (sub.effect_list ? _parseItem(x) : x));
  if (sub.numeric && /^-?\d+(\.\d+)?$/.test(s)) return Number(s);
  return s;
}

function _collect() {
  const tpl = S.tpl;
  const out = {};
  _allFields(tpl).forEach((f) => {
    const v = S.fields[f.name];
    let val;
    switch (f.editor) {
      case 'bool': val = (v === true || f.default !== undefined) ? v === true : undefined; break;
      case 'choice': val = v || undefined; break;
      case 'numbers': val = _splitNumbers(v); break;
      case 'lines': val = String(v || '').split('\n').map(x => x.trim()).filter(Boolean); break;
      case 'rows':
        val = (v || []).map((row) => {
          let o = {};
          if (row._keep) { try { o = { ...JSON.parse(row._keep) }; } catch (_) { /* dropped */ } }
          (f.item || []).forEach((sub) => {
            const x = _subCollect(sub, row[sub.name]);
            if (sub.spread && x) Object.assign(o, x); else if (x !== undefined) o[sub.name] = x;
          });
          return o;
        }).filter(o => Object.keys(o).length);
        if (f.single) val = val[0];
        break;
      case 'outline': val = _parseOutline(v); break;
      case 'json': val = _parseJsonish(v); break;
      default: val = String(v ?? '').trim();
    }
    if (_isEmpty(val)) return;
    if (f.nest) {
      const [root, key] = f.nest.split('.');
      out[root] = { ...(out[root] && typeof out[root] === 'object' ? out[root] : {}), [key]: val };
    } else out[f.name] = val;
  });
  Object.entries(S.keep || {}).forEach(([k, v]) => { if (!(k in out)) out[k] = v; });
  const anim = _animValue();
  if (anim) out.animate = anim;
  return out;
}

function _parseJsonish(v) {
  const t = String(v ?? '').trim();
  if (!t) return undefined;
  try { return JSON.parse(t); } catch (_) { return t; }
}

// ── animate option (templates that move) ────────────────────────

function _animOf(raw) {
  const a = { mode: '', step: '', duration: '', loop: true };
  if (typeof raw === 'string') a.mode = raw;
  else if (raw && typeof raw === 'object') {
    a.mode = String(raw.mode || '');
    a.step = raw.step ?? '';
    a.duration = raw.duration ?? '';
    a.loop = raw.loop !== false;
  }
  if (a.mode && !(S.tpl?.animate_modes || []).includes(a.mode)) a.mode = '';
  return a;
}

function _animValue() {
  const a = S.anim;
  if (!a.mode || !(S.tpl?.animate_modes || []).includes(a.mode)) return undefined;
  const step = parseFloat(a.step);
  const duration = parseFloat(a.duration);
  if (!(step > 0) && !(duration > 0) && a.loop) return a.mode;
  const o = { mode: a.mode };
  if (step > 0) o.step = step;
  if (duration > 0) o.duration = duration;
  if (!a.loop) o.loop = false;
  return o;
}

const ANIM_HELP = {
  build: 'parts appear in order', flow: 'dots run along the arrows', highlight: 'each step lights up in turn',
  grow: 'bars and lines rise from the axis',
};

function _animHtml() {
  const modes = S.tpl.animate_modes || [];
  if (!modes.length) return '';
  const a = S.anim;
  return `
    <div class="gcreate-section gcreate-anim">
      <div class="gcreate-field">
        <label class="gcreate-label" for="gcreate-anim-mode">Animate</label>
        <select id="gcreate-anim-mode" class="settings-input" data-anim="mode">
          <option value="">Still (no animation)</option>
          ${modes.map(m => `<option value="${_esc(m)}"${m === a.mode ? ' selected' : ''}>${_esc(m)}: ${_esc(ANIM_HELP[m] || '')}</option>`).join('')}
        </select>
        <div class="gcreate-help">Saved as an animated WebP; the first frame is the finished picture.</div>
      </div>
      <div class="gcreate-anim-more"${a.mode ? '' : ' hidden'}>
        <div class="gcreate-field">
          <label class="gcreate-label" for="gcreate-anim-step">Step</label>
          <input id="gcreate-anim-step" class="settings-input" inputmode="decimal" data-anim="step" value="${_esc(a.step)}" placeholder="seconds per step (auto)">
        </div>
        <div class="gcreate-field">
          <label class="gcreate-label" for="gcreate-anim-duration">Duration</label>
          <input id="gcreate-anim-duration" class="settings-input" inputmode="decimal" data-anim="duration" value="${_esc(a.duration)}" placeholder="seconds in all (auto)">
        </div>
        <label class="gcreate-check"><input type="checkbox" data-anim="loop"${a.loop ? ' checked' : ''}> Loop</label>
      </div>
    </div>`;
}

function _isAnimated() { return !!(S.tpl?.animated || _animValue()); }

function _sentence(t) { const x = String(t || '').replace(/_/g, ' ').trim(); return x ? x[0].toUpperCase() + x.slice(1) : x; }

function _fieldLabel(f) {
  return `${_esc(_sentence(f.name))}${f.required ? ' <span class="gcreate-req" title="required">*</span>' : ''}`;
}

function _limits(f) {
  const bits = [];
  if (f.max_items && !f.single) bits.push(`${f.min_items || 0}-${f.max_items} items`);
  return bits.length ? ` (${bits.join(', ')})` : '';
}

function _inputHtml(f, v, idAttr) {
  switch (f.editor) {
    case 'textarea': return `<textarea ${idAttr} class="settings-input gcreate-textarea" rows="3" maxlength="${f.max_len || 600}">${_esc(v)}</textarea>`;
    case 'number': return `<input ${idAttr} class="settings-input" inputmode="decimal" value="${_esc(v)}"${f.minimum != null ? ` placeholder=">= ${_esc(f.minimum)}"` : ''}>`;
    case 'bool': return `<label class="gcreate-check"><input type="checkbox" ${idAttr}${v ? ' checked' : ''}> ${_esc(f.help || 'on')}</label>`;
    case 'choice': return `<select ${idAttr} class="settings-input">${f.default === undefined ? `<option value="">${_esc(f.default_label || '(none)')}</option>` : ''}${(f.choices || []).map(c => `<option value="${_esc(c)}"${c === v ? ' selected' : ''}>${_esc(c)}</option>`).join('')}</select>`;
    case 'numbers': return `<input ${idAttr} class="settings-input" value="${_esc(v)}" placeholder="12, 18, 15, 22" spellcheck="false">`;
    case 'lines': return `<textarea ${idAttr} class="settings-input gcreate-textarea gcreate-mono" rows="5" spellcheck="false" placeholder="one per line">${_esc(v)}</textarea>`;
    case 'outline': return `<textarea ${idAttr} class="settings-input gcreate-textarea gcreate-mono" rows="7" spellcheck="false" placeholder="Topic&#10;  Branch&#10;    Leaf | detail">${_esc(v)}</textarea>`;
    case 'json': return `<textarea ${idAttr} class="settings-input gcreate-textarea gcreate-mono" rows="3" spellcheck="false">${_esc(v)}</textarea>`;
    case 'code': return `<textarea ${idAttr} class="settings-input gcreate-textarea gcreate-mono" rows="8" spellcheck="false">${_esc(v)}</textarea>`;
    case 'image': return `<div class="gcreate-image-field"><input ${idAttr} class="settings-input" value="${_esc(v)}" maxlength="${f.max_len || 400}" spellcheck="false" placeholder="Gallery image id or wiki path">
      <button type="button" class="memory-toolbar-btn" data-pick-image="${_esc(f.name)}">${ICONS.image_sm} Choose</button></div>`;
    default: return `<input ${idAttr} class="settings-input" value="${_esc(v)}" maxlength="${f.max_len || 200}">`;
  }
}

function _hint(sub, row) {
  const by = sub.hints_by && S.catalog?.hints?.[sub.hints]?.[row?.[sub.hints_by]];
  return by || null;
}

function _hintAttrs(sub, row) {
  const h = _hint(sub, row);
  const ph = h ? h[0] : (sub.kind === 'numbers' ? '1, 2, 3' : sub.kind === 'list' ? 'a; b; c' : '');
  return `placeholder="${_esc(ph)}"${h ? ` title="${_esc(h[1])}"` : ''}`;
}

const CHAR_ID_ROWS = new Set(['camera', 'camera_moves']);
const CHAR_ID_SUBS = new Set(['subject', 'follow', 'other']);
const CHAR_ID_LIST = 'gcreate-dl-charids';

function _charIds() {
  const rows = Array.isArray(S.fields?.characters) ? S.fields.characters : [];
  return [...new Set(rows.map(r => String(r?.id ?? '').trim()).filter(Boolean))];
}

function _charIdsHtml() {
  if (!_allFields(S.tpl).some(f => f.name === 'characters' && f.editor === 'rows')) return '';
  return `<datalist id="${CHAR_ID_LIST}">${_charIds().map(c => `<option value="${_esc(c)}"></option>`).join('')}</datalist>`;
}

function _syncCharIds() {
  const dl = S.root?.querySelector(`#${CHAR_ID_LIST}`);
  if (!dl) return;
  const html = _charIds().map(c => `<option value="${_esc(c)}"></option>`).join('');
  if (dl.innerHTML !== html) dl.innerHTML = html;
}

function _rowsHtml(f, rows) {
  const subs = f.item || [];
  const idCell = sub => CHAR_ID_ROWS.has(f.name) && CHAR_ID_SUBS.has(sub.name);
  const dl = sub => `gcreate-dl-${f.name}-${sub.name}`;
  const lists = subs.filter(sub => sub.kind !== 'choice' && (sub.choices || []).length)
    .map(sub => `<datalist id="${_esc(dl(sub))}">${sub.choices.map(c => `<option value="${_esc(c)}"></option>`).join('')}</datalist>`).join('');
  return `
    <div class="gcreate-rows" data-rows="${_esc(f.name)}">
      ${(rows || []).map((row, i) => `
        <div class="gcreate-row" data-row="${i}">
          ${subs.map(sub => `<label class="gcreate-cell${sub.kind === 'bool' ? ' gcreate-cell-bool' : ''}" title="${_esc(sub.help || sub.name)}">
            <span>${_esc(_sentence(sub.name))}${sub.required ? '*' : ''}</span>
            ${sub.kind === 'bool' ? `<input type="checkbox" data-sub="${_esc(sub.name)}"${row[sub.name] ? ' checked' : ''}>`
              : sub.kind === 'choice' ? `<select class="settings-input" data-sub="${_esc(sub.name)}"><option value=""></option>${(sub.choices || []).map(c => `<option${c === row[sub.name] ? ' selected' : ''}>${_esc(c)}</option>`).join('')}</select>`
              : `<input class="settings-input" data-sub="${_esc(sub.name)}" value="${_esc(row[sub.name])}"${idCell(sub) ? ` list="${CHAR_ID_LIST}"` : (sub.choices || []).length ? ` list="${_esc(dl(sub))}"` : ''} ${_hintAttrs(sub, row)}>`}
          </label>`).join('')}
          ${row._keep ? `<input type="hidden" data-sub="_keep" value="${_esc(row._keep)}">` : ''}
          <button type="button" class="gcreate-row-del" data-del="${i}" title="Remove" aria-label="Remove row">${ICONS.x}</button>
        </div>`).join('')}
      <button type="button" class="memory-toolbar-btn gcreate-row-add" data-add="${_esc(f.name)}"${f.max_items && (rows || []).length >= f.max_items ? ' disabled' : ''}>${ICONS.plus} Add</button>${lists}
    </div>`;
}

function _fieldHtml(f) {
  const v = S.fields[f.name];
  const id = `gcreate-f-${f.name}`;
  if (f.hidden) return `<input type="hidden" id="${id}" data-field="${_esc(f.name)}" value="${_esc(v)}">`;
  const body = f.editor === 'rows' ? _rowsHtml(f, v) : _inputHtml(f, v, `id="${id}" data-field="${_esc(f.name)}"`);
  const help = f.editor === 'bool' ? '' : `<div class="gcreate-help">${_esc(f.help || '')}${_esc(_limits(f))}</div>`;
  return `
    <div class="gcreate-field" data-name="${_esc(f.name)}">
      <label class="gcreate-label" for="${id}">${_fieldLabel(f)}</label>
      ${body}
      ${help}
    </div>`;
}

function _openForm(templateName, { variant = 'default', fields = null, theme = null, style = null, editId = null } = {}) {
  const tpl = S.catalog.templates.find(t => t.name === templateName);
  if (!tpl) return false;
  S.view = 'form';
  S.tpl = tpl;
  S.variant = variant;
  S.editId = editId;
  S.saved = null;
  if (theme) S.theme = theme;
  if (style) S.style = style;
  if (S.theme === 'both' && editId) S.theme = 'dark';
  const start = fields || _variantFields(tpl, variant);
  S.fields = _toForm(tpl, start);
  if (tpl.card && fields) {
    const saved = tpl.variants.find(v => v.saved && JSON.stringify(v.fields?.placement || null) === JSON.stringify(start.placement || null) && v.fields?.variant === start.variant && start.placement);
    S.variant = saved?.id || (tpl.variants.some(v => v.id === start.variant) ? start.variant : 'default');
  }
  S.anim = _animOf(start.animate);
  S.paused = false;
  _renderForm();
  _scrollTop();
  return true;
}

function _methodHtml() {
  const ms = S.tpl.methods;
  if (!ms?.length) return '';
  return `<div class="gcreate-field gcreate-method">
    <label class="gcreate-label" for="gcreate-method">Present as</label>
    <select id="gcreate-method" class="settings-input" data-method>${ms.map(m => `<option value="${_esc(m.name)}"${m.name === S.tpl.name ? ' selected' : ''}>${_esc(m.label)}</option>`).join('')}</select>
    <div class="gcreate-help">The card method: fields with the same name carry over, the rest start from its example.</div>
  </div>`;
}

const _KEEP_HIDDEN = new Set(['card_method']);
function _keepHtml() {
  const keys = Object.keys(S.keep || {}).filter(k => !_KEEP_HIDDEN.has(k) && !k.startsWith('_'));
  if (!keys.length) return '';
  return `<div class="gcreate-section gcreate-keep"><div class="gcreate-help">Kept from Adjust or JSON (no field here): ${keys.map(k => `<code>${_esc(k)}</code> <button type="button" class="gcreate-row-del gcreate-keep-del" data-keep-del="${_esc(k)}" title="Drop ${_esc(k)}" aria-label="Drop ${_esc(k)}">${ICONS.x}</button>`).join(' ')}</div></div>`;
}

function _adjustHtml() {
  const on = !!S.editId;
  const chat = !!window.sessionModule?.getCurrentSessionId?.();
  const title = !on ? 'Save it first: Adjust works on the saved visual'
    : chat ? 'Lay out its parts, timing and camera on the storyboard canvas, or change its fields and look'
      : 'Change its fields and look; layout editing needs a chat or project open';
  return `<button type="button" class="memory-toolbar-btn" data-adjust${on ? '' : ' disabled'} title="${title}">${ICONS.sliders} ${chat ? 'Adjust layout...' : 'Adjust...'}</button>${on && !chat ? '<span class="gcreate-help" data-adjust-why>Layout editing needs a chat or project open.</span>' : ''}`;
}

function _switchMethod(name) {
  const next = S.catalog.templates.find(t => t.name === name);
  if (!next || next === S.tpl) return;
  const cur = _collect();
  const names = new Set(_allFields(next).map(f => f.name));
  const carry = {};
  Object.entries(cur).forEach(([k, v]) => { if (names.has(k) && k !== 'variant') carry[k] = v; });
  const start = { ..._variantFields(next, 'default'), ...carry };
  if (cur.animate && (next.animate_modes || []).includes(_animOf(cur.animate).mode)) start.animate = cur.animate;
  _openForm(name, { fields: start, editId: S.editId });
}

async function _openAdjust() {
  if (!S.editId) return;
  const box = S.root.querySelector('.gcreate-preview');
  const img = box?.querySelector('img');
  if (!box || !img) return;
  box.dataset.imageId = S.editId;
  const id = S.editId;
  try {
    const m = await import('../storyboard/editor.js');
    m.openVisualEditor(box, { img, note: false, onApplied: out => _reloadSaved(id, out?.undo) });
  } catch (err) { _error(err.message || 'Adjust failed'); }
}

async function _reloadSaved(id, undo = null) {
  try {
    const data = await _json(`/api/visuals/${encodeURIComponent(id)}`);
    const spec = data.spec || {};
    _openForm(spec.template, { fields: spec.fields || {}, theme: spec.theme, style: spec.style, editId: id });
  } catch (err) { _error(err.message || 'Could not reload the visual'); return; }
  const box = S.root?.querySelector('.gcreate-side .gcreate-result');
  if (!undo || !box) return;
  box.hidden = false;
  box.innerHTML = `<div class="gcreate-actions"><span class="gcreate-help">Adjusted; the previous render is in the Trash.</span>
    <button type="button" class="memory-toolbar-btn" data-adjust-undo>${ICONS.undo} Undo adjust</button></div>`;
  box.querySelector('[data-adjust-undo]').addEventListener('click', async (e) => {
    e.currentTarget.disabled = true;
    try {
      await _json('/api/visuals/adjust/undo', { body: { undo } });
      await _reloadSaved(id);
      _ui().showToast?.('Previous render back');
    } catch (err) { _error(err.message || 'Could not undo'); }
  });
}

function _renderForm() {
  const tpl = S.tpl;
  const textNames = new Set(['title', 'subtitle', 'kicker', 'note']);
  const text = tpl.common.filter(f => textNames.has(f.name));
  const more = tpl.common.filter(f => !textNames.has(f.name));
  S.root.innerHTML = `
    <div class="gcreate gcreate-formview">
      <div class="gcreate-bar">
        <button type="button" class="memory-toolbar-btn gcreate-back">${ICONS.back} Templates</button>
        <strong class="gcreate-bar-title">${_esc(tpl.label)}</strong>
        <span class="gcreate-bar-sub">${_esc(tpl.summary)}</span>
        ${S.editId ? '<span class="gcreate-badge">Editing</span>' : ''}
      </div>
      <div class="gcreate-layout">
        <div class="gcreate-form">
          ${_methodHtml()}
          ${tpl.variants.length > 1 ? `<div class="gcreate-seg gcreate-variant-chips" role="group" aria-label="Variant">${tpl.variants.map(v => `<button type="button" class="gallery-chip${v.id === S.variant ? ' active' : ''}" data-variant="${_esc(v.id)}" aria-pressed="${v.id === S.variant}"${v.sheet ? ' title="Every variant that fits this data, side by side (the agent\'s variant: all)"' : ''}>${_esc(v.label)}</button>`).join('')}</div>` : ''}
          ${S.variant === 'all' ? '<div class="gcreate-help gcreate-sheet-help">The preview shows every variant that fits; pick one above to save a single card (saving now saves the sheet).</div>' : ''}
          <div class="gcreate-llm">
            <label class="gcreate-label" for="gcreate-describe">Describe it (optional)</label>
            <textarea id="gcreate-describe" class="settings-input gcreate-textarea" rows="2" placeholder="e.g. sales per quarter: Q1 12k, Q2 18k, Q3 15k, Q4 22k"></textarea>
            <div class="gcreate-actions">
              <button type="button" class="memory-toolbar-btn gcreate-fill" title="Your utility model fills the fields below from the description">${ICONS.spark} Fill with LLM</button>
              <span class="gcreate-status gcreate-fill-status" role="status" aria-live="polite"></span>
            </div>
          </div>
          <div class="gcreate-section">${text.map(_fieldHtml).join('')}</div>
          <div class="gcreate-section">${tpl.fields.map(_fieldHtml).join('')}</div>
          ${_animHtml()}
          ${_keepHtml()}
          ${_charIdsHtml()}
          <details class="gcreate-more"><summary>Width and font</summary>${more.map(_fieldHtml).join('')}</details>
          <details class="gcreate-json"><summary>Edit as JSON</summary>
            <textarea class="settings-input gcreate-textarea gcreate-mono" rows="8" spellcheck="false"></textarea>
            <div class="gcreate-actions"><button type="button" class="memory-toolbar-btn gcreate-json-apply">Apply JSON</button><span class="gcreate-status gcreate-json-status"></span></div>
          </details>
        </div>
        <div class="gcreate-side">
          <div class="gcreate-preview-controls">
            ${_segmented('theme', [['dark', 'Dark'], ['light', 'Light'], ['both', 'Both']], S.theme)}
            ${tpl.group === 'video' ? '' : _styleChips()}
          </div>
          <div class="gcreate-preview${S.theme === 'both' ? ' gcreate-preview-both' : ''}" aria-live="polite"></div>
          <div class="gcreate-actions gcreate-play-actions"${_isAnimated() ? '' : ' hidden'}>
            <button type="button" class="memory-toolbar-btn gcreate-play" aria-pressed="false">${ICONS.pause} Pause</button>
          </div>
          <div class="gcreate-preview-error" role="alert" hidden></div>
          <div class="gcreate-preview-note-box" role="status" aria-live="polite" hidden></div>
          <div class="gcreate-actions gcreate-save-actions">
            <button type="button" class="memory-toolbar-btn active" data-save="gallery">${S.editId ? 'Save changes' : 'Save to Gallery'}</button>
            ${S.editId ? '<button type="button" class="memory-toolbar-btn" data-save="new">Save as new</button>' : ''}
            <button type="button" class="memory-toolbar-btn" data-save="wiki">Save and insert into wiki page...</button>
            <button type="button" class="memory-toolbar-btn" data-save="doc">Save and attach to document...</button>
            ${_adjustHtml()}
          </div>
          <div class="gcreate-help gcreate-save-help">${S.theme === 'both' ? 'Saving uses the dark version; pick Light to save that one.' : 'Saved into the wiki media folder (Settings › Library & Wiki); the Gallery shows it. Edit on the photo reopens this form.'}</div>
          <div class="gcreate-result" hidden></div>
        </div>
      </div>
    </div>`;
  _wireForm();
  _schedulePreview(0);
}

function _scrollTop() { if (S.root) S.root.scrollTop = 0; }

function _readInputs() {
  const r = S.root;
  r.querySelectorAll('[data-field]').forEach((el) => {
    S.fields[el.dataset.field] = el.type === 'checkbox' ? el.checked : el.value;
  });
  r.querySelectorAll('[data-anim]').forEach((el) => {
    S.anim[el.dataset.anim] = el.type === 'checkbox' ? el.checked : el.value;
  });
  const more = r.querySelector('.gcreate-anim-more');
  if (more) more.hidden = !S.anim.mode;
  const play = r.querySelector('.gcreate-play-actions');
  if (play) play.hidden = !_isAnimated();
  r.querySelectorAll('[data-rows]').forEach((box) => {
    const name = box.dataset.rows;
    S.fields[name] = [...box.querySelectorAll('.gcreate-row')].map((row) => {
      const o = {};
      row.querySelectorAll('[data-sub]').forEach((el) => { o[el.dataset.sub] = el.type === 'checkbox' ? el.checked : el.value; });
      return o;
    });
  });
}

function _rerenderRows(name) {
  const f = _allFields(S.tpl).find(x => x.name === name);
  const box = S.root.querySelector(`[data-rows="${CSS.escape(name)}"]`);
  if (!f || !box) return;
  box.outerHTML = _rowsHtml(f, S.fields[name]);
}

function _wireForm() {
  const r = S.root;
  r.querySelector('.gcreate-back').addEventListener('click', () => _showHome());
  const form = r.querySelector('.gcreate-form');
  form.addEventListener('input', () => { _readInputs(); _syncCharIds(); _schedulePreview(); });
  form.addEventListener('change', (e) => {
    if (e.target.matches('[data-method]')) { _switchMethod(e.target.value); return; }
    _readInputs();
    _syncHints(e.target);
    _schedulePreview();
  });
  form.addEventListener('click', (e) => {
    const add = e.target.closest('[data-add]');
    const del = e.target.closest('[data-del]');
    const vchip = e.target.closest('.gcreate-variant-chips [data-variant]');
    const pick = e.target.closest('[data-pick-image]');
    const keepDel = e.target.closest('[data-keep-del]');
    if (keepDel) {
      _readInputs();
      delete S.keep[keepDel.dataset.keepDel];
      _renderForm();
      return;
    }
    if (pick) {
      _pickImage(pick.dataset.pickImage).then((id) => {
        if (!id) return;
        const input = S.root.querySelector(`[data-field="${CSS.escape(pick.dataset.pickImage)}"]`);
        if (input) input.value = id;
        _readInputs();
        _schedulePreview();
      });
      return;
    }
    if (add) {
      _readInputs();
      const f = _allFields(S.tpl).find(x => x.name === add.dataset.add);
      const blank = {};
      (f.item || []).forEach((s) => { blank[s.name] = s.kind === 'bool' ? false : ''; });
      S.fields[f.name] = [...(S.fields[f.name] || []), blank];
      _rerenderRows(f.name);
      S.root.querySelector(`[data-rows="${CSS.escape(f.name)}"] .gcreate-row:last-of-type input`)?.focus();
      _schedulePreview();
    } else if (del) {
      _readInputs();
      const box = del.closest('[data-rows]');
      const name = box.dataset.rows;
      S.fields[name] = (S.fields[name] || []).filter((_, i) => i !== Number(del.dataset.del));
      _rerenderRows(name);
      _schedulePreview();
    } else if (vchip) {
      _readInputs();
      const v = S.tpl.variants.find(x => x.id === vchip.dataset.variant);
      S.variant = v.id;
      let over = v.id === 'default' ? _variantFields(S.tpl, 'default') : (v.fields || {});
      let base = v.id === 'default' ? {} : _collect();
      if (S.tpl.card) {
        base = _collect();
        delete base.variant;
        if (!v.saved) delete base.placement;
        over = Object.fromEntries(Object.entries(v.fields || {}).filter(([k]) => S.tpl.param_keys.includes(k)));
      }
      const merged = { ...base, ...over };
      S.fields = _toForm(S.tpl, merged);
      _renderForm();
    }
  });
  r.querySelector('.gcreate-fill').addEventListener('click', _fill);
  const json = r.querySelector('.gcreate-json');
  json.addEventListener('toggle', () => { if (json.open) json.querySelector('textarea').value = JSON.stringify(_collect(), null, 2); });
  r.querySelector('.gcreate-json-apply').addEventListener('click', () => {
    const status = r.querySelector('.gcreate-json-status');
    try {
      const data = JSON.parse(json.querySelector('textarea').value || '{}');
      if (!data || typeof data !== 'object' || Array.isArray(data)) throw new Error('Expected a JSON object');
      S.fields = _toForm(S.tpl, data);
      S.anim = _animOf(data.animate);
      _renderForm();
    } catch (err) { status.textContent = err.message; }
  });
  const side = r.querySelector('.gcreate-side');
  side.querySelectorAll('[data-theme]').forEach(b => b.addEventListener('click', () => { _readInputs(); S.theme = b.dataset.theme; _renderForm(); }));
  side.querySelectorAll('[data-style]').forEach(b => b.addEventListener('click', () => { _readInputs(); S.style = b.dataset.style; _renderForm(); }));
  side.querySelectorAll('[data-save]').forEach(b => b.addEventListener('click', () => _save(b.dataset.save)));
  side.querySelector('.gcreate-play')?.addEventListener('click', () => _setPaused(!S.paused));
  side.querySelector('[data-adjust]')?.addEventListener('click', _openAdjust);
}

function _syncHints(el) {
  const row = el?.closest?.('.gcreate-row');
  if (!row || !el.dataset.sub) return;
  const f = _allFields(S.tpl).find(x => x.name === row.closest('[data-rows]')?.dataset.rows);
  (f?.item || []).filter(sub => sub.hints_by === el.dataset.sub).forEach((sub) => {
    const cell = row.querySelector(`[data-sub="${CSS.escape(sub.name)}"]`);
    const h = _hint(sub, { [sub.hints_by]: el.value });
    if (!cell) return;
    cell.placeholder = h ? h[0] : '';
    if (h) cell.title = h[1]; else cell.removeAttribute('title');
  });
}

function _setPaused(paused) {
  S.paused = paused;
  const box = S.root?.querySelector('.gcreate-preview');
  const btn = S.root?.querySelector('.gcreate-play');
  if (!box || !btn) return;
  box.querySelectorAll('canvas.gcreate-frozen').forEach(c => c.remove());
  box.querySelectorAll('img').forEach((img) => {
    img.hidden = false;
    if (!paused || !img.naturalWidth) return;
    const c = document.createElement('canvas');
    c.className = 'gcreate-frozen';
    c.width = img.naturalWidth;
    c.height = img.naturalHeight;
    c.getContext('2d').drawImage(img, 0, 0);
    c.setAttribute('role', 'img');
    c.setAttribute('aria-label', `${img.alt} (paused)`);
    img.after(c);
    img.hidden = true;
  });
  btn.innerHTML = paused ? `${ICONS.play} Play` : `${ICONS.pause} Pause`;
  btn.setAttribute('aria-pressed', paused ? 'true' : 'false');
}

function _schedulePreview(delay = PREVIEW_DEBOUNCE_MS) {
  clearTimeout(S.previewTimer);
  S.previewTimer = setTimeout(_renderPreview, delay);
}

async function _renderPreview() {
  const box = S.root?.querySelector('.gcreate-preview');
  const err = S.root?.querySelector('.gcreate-preview-error');
  if (!box) return;
  const mine = ++S.previewSeq;
  _syncCharIds();
  const fields = _collect();
  box.classList.add('gcreate-preview-busy');
  try {
    const fmt = _isAnimated() ? 'webp' : 'png';
    const got = await Promise.all(_themes().map(theme => _previewFetch(S.tpl.name, fields, theme, S.style, fmt)));
    const urls = got.map(g => g.url);
    if (mine !== S.previewSeq) { urls.forEach(u => URL.revokeObjectURL(u)); return; }
    _showNotes(got.flatMap(g => g.notes));
    S.previewUrls.forEach(u => URL.revokeObjectURL(u));
    S.previewUrls = urls;
    box.innerHTML = urls.map((u, i) => `<img src="${u}" alt="${_esc(S.tpl.label)} preview (${_themes()[i]})">`).join('');
    box.dataset.animated = fmt === 'webp' ? '1' : '';
    if (S.paused) {
      const imgs = [...box.querySelectorAll('img')];
      Promise.all(imgs.map(im => (im.complete ? null : new Promise(res => im.addEventListener('load', res, { once: true })))))
        .then(() => { if (mine === S.previewSeq) _setPaused(true); });
    }
    err.hidden = true;
    err.textContent = '';
    _markBad('');
  } catch (e) {
    if (mine !== S.previewSeq) return;
    err.hidden = false;
    err.textContent = e.message || 'Preview failed';
    _showNotes([]);
    _markBad(err.textContent);
  } finally {
    if (mine === S.previewSeq) box.classList.remove('gcreate-preview-busy');
  }
}

function _markBad(text) {
  const r = S.root;
  if (!r) return;
  r.querySelectorAll('.gcreate-cell-bad').forEach(c => c.classList.remove('gcreate-cell-bad'));
  for (const m of String(text || '').matchAll(/effects\[(\d+)\]\.(\w+)/g)) {
    const row = r.querySelector(`[data-rows="effects"] .gcreate-row[data-row="${m[1]}"]`);
    const cell = row?.querySelector(`[data-sub="${m[2] === 'kind' ? 'kind' : 'settings'}"]`)?.closest('.gcreate-cell');
    cell?.classList.add('gcreate-cell-bad');
  }
}

async function _fill() {
  const r = S.root;
  const description = r.querySelector('#gcreate-describe').value.trim();
  const status = r.querySelector('.gcreate-fill-status');
  if (!description) { status.textContent = 'Describe what it should show first.'; return; }
  _readInputs();
  const btn = r.querySelector('.gcreate-fill');
  btn.disabled = true;
  status.textContent = 'Filling...';
  try {
    const out = await _json('/api/visuals/fill', { body: { template: S.tpl.name, description, fields: _collect() } });
    if (!out.ok) {
      status.innerHTML = `${_esc(out.error || 'Could not fill the fields')}${out.settings_tab ? ' <a href="#" class="gcreate-roles-link">Settings &gt; Roles</a>' : ''}`;
      status.querySelector('.gcreate-roles-link')?.addEventListener('click', (e) => { e.preventDefault(); _openRoles(); });
      return;
    }
    S.fields = _toForm(S.tpl, out.fields);
    if (out.fields && out.fields.animate !== undefined) S.anim = _animOf(out.fields.animate);
    _renderForm();
    S.root.querySelector('#gcreate-describe').value = description;
    S.root.querySelector('.gcreate-fill-status').textContent = `Filled by ${out.model || 'the utility model'}. Check the values.`;
  } catch (err) {
    status.textContent = err.message || 'Could not fill the fields';
  } finally {
    const b = S.root.querySelector('.gcreate-fill');
    if (b) b.disabled = false;
  }
}

async function _save(mode) {
  _readInputs();
  const r = S.root;
  let page = null;
  if (mode === 'wiki') {
    page = await wikiGallery.pickPage({ title: 'Insert into wiki page' });
    if (!page) return;
  }
  const body = {
    template: S.tpl.name,
    fields: _collect(),
    theme: S.theme === 'both' ? 'dark' : S.theme,
    style: S.style,
  };
  if (S.editId && mode !== 'new') body.replace_id = S.editId;
  if (page) body.wiki_page = page.path;
  const btns = r.querySelectorAll('[data-save]');
  btns.forEach((b) => { b.disabled = true; });
  try {
    const out = await _json('/api/visuals', { body });
    S.saved = out;
    S.editId = out.image_id;
    _showResult(r.querySelector('.gcreate-side .gcreate-result'), out, { visual: true });
    if (out.wiki_error) _error(`Saved, but the wiki insert failed: ${out.wiki_error}`);
    else if (out.wiki) _ui().showToast?.(`Saved and added to ${page.title}`);
    else _ui().showToast?.(mode === 'gallery' && body.replace_id ? 'Visual updated' : 'Saved to the Gallery');
    S.opts.onSaved?.();
    if (mode === 'doc') await _attachToDocument(out);
    const first = r.querySelector('[data-save="gallery"]');
    if (first) first.textContent = 'Save changes';
    r.querySelector('[data-adjust-why]')?.remove();
    r.querySelector('[data-adjust]')?.replaceWith(Object.assign(document.createElement('template'), { innerHTML: _adjustHtml() }).content);
    r.querySelector('[data-adjust]')?.addEventListener('click', _openAdjust);
    if (first && !r.querySelector('[data-save="new"]')) {
      first.insertAdjacentHTML('afterend', '<button type="button" class="memory-toolbar-btn" data-save="new">Save as new</button>');
      r.querySelector('[data-save="new"]').addEventListener('click', () => _save('new'));
    }
  } catch (err) {
    _error(err.message || 'Save failed');
  } finally {
    btns.forEach((b) => { b.disabled = false; });
  }
}

// ── entry points ────────────────────────────────────────────────

function _showHome() {
  S.view = 'home';
  S.editId = null;
  _renderHome();
  _scrollTop();
}

function _appIsLight() {
  const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim();
  const m = /^#?([0-9a-f]{6})$/i.exec(bg);
  if (!m) return false;
  const n = parseInt(m[1], 16);
  return (0.2126 * (n >> 16) + 0.7152 * ((n >> 8) & 255) + 0.0722 * (n & 255)) > 140;
}

async function _boot(container, opts) {
  S.root = container;
  S.opts = opts || {};
  if (!S.theme) S.theme = _appIsLight() ? 'light' : 'dark';
  if (!S.catalog) renderLoading(container, 'Loading templates…');
  try {
    await Promise.all([_loadCatalog(), _loadBackend(true)]);
  } catch (err) {
    renderError(container, { text: "Couldn't load the templates.", error: err, onRetry: () => renderCreate(container, opts) });
    return false;
  }
  if (!S.catalog.styles.some(s => s.id === S.style)) S.style = S.catalog.default_style || 'classic';
  return true;
}

/** The Create tab (Gallery). opts: {onOpenImage(id), onSaved()}. */
export async function renderCreate(container, opts = {}) {
  if (!container) return;
  const shown = container.querySelector('.gcreate');
  const keep = S.root === container && S.view !== 'home' && shown;
  if (!(await _boot(container, opts))) return;
  const now = container.querySelector('.gcreate');
  if (keep || (now && now !== shown)) return;
  _showHome();
}

/** Reopen saved visual's form from its spec. */
export async function openVisualEditor(container, imageId, opts = {}) {
  if (!(await _boot(container, opts))) return;
  try {
    const data = await _json(`/api/visuals/${encodeURIComponent(imageId)}`);
    const spec = data.spec || {};
    if (spec.template === 'scene' || spec.template === 'svg') {
      const be = await import('../ui/boot/lazyModules.js')
        .then(L => L.importRetry(new URL('../vault/blockEdit.js', import.meta.url).href));
      const info = await be.visualInfo(imageId, { title: 'Gallery image' });
      if (info) be.openAgentEdit(info);
      return;
    }
    if (!_openForm(spec.template, { fields: spec.fields || {}, theme: spec.theme, style: spec.style, editId: imageId })) {
      _error(`Template "${spec.template || '?'}" is no longer available`);
      _showHome();
    }
  } catch (err) {
    _error(err.message || 'This image has no saved form');
    _showHome();
  }
}

/** Open a template's form filled with `fields` (Studio item overview "Open in Create"). */
export async function openTemplateForm(container, template, fields, opts = {}) {
  if (!(await _boot(container, opts))) return false;
  if (_openForm(template, { fields: fields || null })) return true;
  _error(`Template "${template}" is not available`);
  _showHome();
  return false;
}

const galleryCreate = { renderCreate, openVisualEditor, openTemplateForm };
export default galleryCreate;
