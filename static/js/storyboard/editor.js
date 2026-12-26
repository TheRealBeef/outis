import { apiJson } from '../ui/boot/http.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { renderLoading, renderError, emptyHtml } from '../ui/widgets/panelStates.js';
import { openWindow } from '../ui/window/registry.js';
import { colourControlHtml, mountLookComposer, paintSwatches, savedLooks } from '../gallery/visualLibrary.js';
import { openPopup } from './popup.js';

const PREVIEW_DEBOUNCE_MS = 450;
const RENDERER = '../chat/renderer.js?v=20261027b9';
const ICONS = {
  play: icon('play', { size: 12 }), pause: icon('pause', { size: 12 }), check: icon('check', { size: 12 }),
  undo: icon('undo-2', { size: 12 }), send: icon('send', { size: 12 }), full: icon('maximize-2', { size: 13 }),
};
const PRESETS = ['minimal', 'kinetic', 'cinematic', 'glitch', 'editorial', 'grunge'];

function _ui() { return window.uiModule || {}; }
function _clone(o) { return JSON.parse(JSON.stringify(o ?? null)); }
function _sentence(t) { const x = String(t || '').replace(/[_.]/g, ' ').trim(); return x ? x[0].toUpperCase() + x.slice(1) : x; }
function _sid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }

function _getPath(obj, path) {
  return String(path).split('.').reduce((o, k) => (o == null ? o : o[Array.isArray(o) ? Number(k) : k]), obj);
}

function _setPath(obj, path, value) {
  const parts = String(path).split('.');
  let o = obj;
  for (const k of parts.slice(0, -1)) o = o[Array.isArray(o) ? Number(k) : k];
  o[Array.isArray(o) ? Number(parts.at(-1)) : parts.at(-1)] = value;
}

function _input(id, c, value) {
  const attrs = `id="${id}" data-path="${_esc(c.path)}" data-type="${_esc(c.type)}"`;
  if (c.type === 'bool') return `<label class="gcreate-check"><input type="checkbox" ${attrs}${value ? ' checked' : ''}> ${_esc(_sentence(c.label || c.path))}</label>`;
  if (c.type === 'colour') return colourControlHtml(attrs, value, { keys: ['bg', 'surface', 'text', 'text2', 'muted', 'accent', 'accent2', 'good', 'bad', 'warn'] });
  if (c.type === 'number') return `<input class="settings-input" inputmode="decimal" ${attrs} value="${_esc(value)}">`;
  if (c.type === 'text' && String(value || '').length > 70) return `<textarea class="settings-input gcreate-textarea" rows="3" ${attrs}>${_esc(value)}</textarea>`;
  return `<input class="settings-input" ${attrs} value="${_esc(value ?? '')}" spellcheck="${c.type === 'text' ? 'true' : 'false'}">`;
}

function _fieldsHtml(list, fields, prefix) {
  return list.map((c, i) => {
    const id = `${prefix}-${i}`;
    const label = _esc(_sentence(c.label || c.name || c.path));
    return c.type === 'bool' ? `<div class="gcreate-field">${_input(id, c, _getPath(fields, c.path))}</div>`
      : `<div class="gcreate-field"><label class="gcreate-label vadj-label" for="${id}" id="${id}-label">${label}</label>${_input(id, c, _getPath(fields, c.path))}</div>`;
  }).join('');
}

function _readFields(host, fields) {
  host.querySelectorAll('[data-path]').forEach((el) => {
    let v = el.type === 'checkbox' ? el.checked : el.value;
    if (el.dataset.type === 'number' && v !== '' && Number.isFinite(Number(v))) v = Number(v);
    try { _setPath(fields, el.dataset.path, v); } catch (_) {   }
  });
}

/** Mix to start the composer from: the field's look (saved name -> its mix, preset name -> that preset). */
async function _lookOf(value) {
  if (value && typeof value === 'object') return { parts: value };
  if (typeof value === 'string' && value) {
    if (PRESETS.includes(value.toLowerCase())) return { parts: { base: value.toLowerCase() } };
    const hit = (await savedLooks()).find(l => l.name.toLowerCase() === value.toLowerCase());
    if (hit) return hit;
  }
  return null;
}

function _cardImg(wrap) { return wrap?.querySelector?.('img.generated-image') || null; }

class Editor {
  /** ``wrap``: a visual card (.generated-image-wrap[data-image-id]); ``card``: {el, data} of a storyboard card. */
  constructor({ wrap = null, card = null, opts = {} } = {}) {
    this.wrap = wrap;
    this.card = card;
    this.opts = opts;
    this.id = wrap?.dataset.imageId || '';
    this.img = opts.img || _cardImg(wrap);
    this.orig = this.img?.getAttribute('src') || '';
    this.motion = false;
    this.seq = 0;
    this.urls = [];
    this.timer = null;
    this.board = null;
    this.opened = null;
    this.info = null;
  }

  async open() {
    const visual = !!this.wrap;
    this.h = openPopup({ anchor: this.wrap || this.card?.el, picture: this.img, label: visual ? 'Adjust visual' : 'Edit storyboard',
      title: visual ? 'Adjust' : `Storyboard: ${this.card?.data?.title || this.card?.data?.board || ''}`,
      onCancel: () => this.cancel() });
    const { body, foot, extra } = this.h;
    this.body = body;
    foot.innerHTML = `
      ${visual ? `<button type="button" class="memory-toolbar-btn" data-vadj="play" aria-pressed="false">${ICONS.play} Play</button>` : ''}
      <span class="gcreate-status vadj-status" role="status" aria-live="polite"></span>
      <button type="button" class="memory-toolbar-btn" data-vadj="send" hidden title="Post what changed on the board since the agent last read it">${ICONS.send} Send to agent</button>
      <button type="button" class="memory-toolbar-btn" data-vadj="save-look" hidden>Save as look</button>
      ${visual ? '<button type="button" class="memory-toolbar-btn" data-vadj="save-template">Save as template</button>' : ''}
      <button type="button" class="memory-toolbar-btn" data-vadj="cancel">Cancel</button>
      <button type="button" class="memory-toolbar-btn active" data-vadj="apply">${ICONS.check} ${visual ? 'Apply' : 'Done'}</button>`;
    extra.innerHTML = `<button type="button" class="doc-action-icon-btn" data-vadj="full" hidden title="Open in the Storyboard window" aria-label="Open in the Storyboard window">${ICONS.full}</button>`;
    this.h.pop.addEventListener('click', (e) => {
      const b = e.target.closest('[data-vadj]');
      if (!b || !this.h.pop.contains(b)) return;
      const act = b.dataset.vadj;
      if (act === 'play') this.togglePlay(b);
      else if (act === 'cancel') this.cancel();
      else if (act === 'apply') this.apply();
      else if (act === 'send') this.board?.sendToAgent();
      else if (act === 'full') this.full();
      else if (act === 'save-look') this.askName('look');
      else if (act === 'save-template') this.askName('template');
    });
    if (this.wrap) this.wrap.classList.add('vadj-editing');
    renderLoading(body, visual ? 'Reading the visual…' : 'Loading the storyboard…');
    try {
      if (visual) await this._openVisual(); else await this._openBoard();
    } catch (err) {
      renderError(body, { text: visual ? "This visual can't be adjusted here." : "Couldn't open the storyboard.", error: err });
    }
    this.h.focusFirst?.();
  }

  _layout(tabs, first) {
    const id = (k, what) => `${this.h.pop.getAttribute('aria-labelledby') || 'vadj'}-${what}-${k}`;
    this.body.innerHTML = `
      <div class="vadj-canvas" hidden></div>
      <div class="lib-tabs vadj-tabs" role="tablist" aria-label="Edit"${tabs.length > 1 ? '' : ' hidden'}>${tabs.map(([k, l]) => `<button type="button" class="lib-tab${k === first ? ' active' : ''}" role="tab" id="${id(k, 'tab')}" aria-controls="${id(k, 'panel')}" tabindex="${k === first ? 0 : -1}" data-vtab="${k}" aria-selected="${k === first}">${l}</button>`).join('')}</div>
      ${tabs.map(([k]) => `<div class="vadj-tab" data-tab="${k}" id="${id(k, 'panel')}"${tabs.length > 1 ? ` role="tabpanel" aria-labelledby="${id(k, 'tab')}"` : ''}${k === first ? '' : ' hidden'}></div>`).join('')}`;
    const list = this.body.querySelector('.vadj-tabs');
    list.addEventListener('click', (e) => {
      const t = e.target.closest('[data-vtab]');
      if (t) this.tab(t.dataset.vtab);
    });
    list.addEventListener('keydown', (e) => {
      const all = [...list.querySelectorAll('[role="tab"]')];
      const at = all.indexOf(e.target.closest('[role="tab"]'));
      if (at < 0) return;
      const to = { ArrowRight: at + 1, ArrowDown: at + 1, ArrowLeft: at - 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
      if (to == null) return;
      e.preventDefault();
      const t = all[(to + all.length) % all.length];
      this.tab(t.dataset.vtab);
      t.focus();
    });
  }

  tab(key) {
    this.body.querySelectorAll('[data-vtab]').forEach(b => { const on = b.dataset.vtab === key; b.classList.toggle('active', on); b.setAttribute('aria-selected', String(on)); b.setAttribute('tabindex', on ? '0' : '-1'); });
    this.body.querySelectorAll('.vadj-tab').forEach(p => { p.hidden = p.dataset.tab !== key; });
  }

  async _mountBoard(q, boardId) {
    const host = this.body.querySelector('.vadj-canvas');
    const pane = this.body.querySelector('.vadj-tab[data-tab="block"]');
    if (!host || !pane) return;
    host.hidden = false;
    pane.innerHTML = '<div class="vadj-insp"></div><div class="vadj-pal"></div>';
    const m = await import('./index.js');
    this.board = m.mountBoard(host, { ...q, board: boardId, panel: q.panel,
      embed: { inspector: pane.querySelector('.vadj-insp'), palette: pane.querySelector('.vadj-pal') },
      onSaved: () => { if (this.wrap) this.preview(); } });
    this.h.pop.querySelector('[data-vadj="send"]').hidden = false;
    this.h.pop.querySelector('[data-vadj="full"]').hidden = false;
    const wait = () => new Promise(r => { const t0 = Date.now(); const tick = () => (this.board?.version || Date.now() - t0 > 8000) ? r() : setTimeout(tick, 60); tick(); });
    await wait();
    this.opened = this.board?.version || null;
  }

  async _openBoard() {
    const d = this.card.data;
    const q = d.scope?.kind === 'project' ? { project: d.scope.id } : { chat: d.scope?.id || d.session_id || _sid() };
    this._layout([['block', 'Block']], 'block');
    await this._mountBoard({ ...q, panel: this.card.panel }, d.board);
  }

  async _openVisual() {
    const sid = _sid();
    const [info, sb] = await Promise.all([
      apiJson(`/api/visuals/${encodeURIComponent(this.id)}/adjust`),
      apiJson(`/api/storyboard/visual/${encodeURIComponent(this.id)}/board`, { method: 'POST', query: { chat: sid }, body: {} }).catch(() => ({ board: null })),
    ]);
    this.info = info;
    this.fields = _clone(info.spec.fields || {});
    this.theme = info.spec.theme || 'dark';
    this.h.setTitle(`Adjust: ${info.title}`);
    this.h.pop.querySelector('[data-vadj="save-look"]').hidden = info.mode !== 'look';
    const tabs = [];
    if (sb.board) tabs.push(['block', 'Block']);
    if (info.mode === 'look') tabs.push(['look', 'Look']); else tabs.push(['fields', 'Fields']);
    this._layout(tabs, info.mode === 'look' ? 'look' : 'fields');
    if (sb.board) await this._mountBoard({ chat: sid }, sb.board);
    await this._renderFieldsTab();
  }

  async _renderFieldsTab() {
    const mode = this.info.mode;
    const host = this.body.querySelector(`.vadj-tab[data-tab="${mode === 'look' ? 'look' : 'fields'}"]`);
    const texts = (this.info.candidates || []).filter(c => c.type === 'text' && c.path.split('.').length <= 2);
    if (mode === 'saved') {
      const tpl = this.info.saved;
      host.innerHTML = `<div class="gcreate vadj-form"><div class="gcreate-help">Saved template "${_esc(tpl.name)}": fill in its fields.</div>
        <div class="gcreate-section">${_fieldsHtml(tpl.slots || [], this.fields, 'vadj-s') || emptyHtml({ text: 'No fields to fill in.', compact: true })}</div>
        ${await this.lookPickerHtml()}</div>`;
    } else if (mode === 'look') {
      host.innerHTML = `<div class="gcreate vadj-form"><div class="gcreate-section">${_fieldsHtml(texts, this.fields, 'vadj-t')}</div>
        <div class="vadj-composer"></div></div>`;
      const start = await _lookOf(this.fields.look) || { parts: { base: 'minimal' } };
      this.composer = await mountLookComposer(host.querySelector('.vadj-composer'), start, {
        onChange: (F) => { this.fields.look = this.composer ? this.composer.get().parts : F.parts; this.preview(); },
      });
    } else {
      const rest = (this.info.candidates || []).filter(c => !texts.includes(c) && c.type !== 'image').slice(0, 24);
      host.innerHTML = `<div class="gcreate vadj-form">
        <div class="gcreate-section">${_fieldsHtml(texts, this.fields, 'vadj-t')}</div>
        ${await this.lookPickerHtml()}
        ${rest.length ? `<details class="gcreate-more" open><summary>Colours and numbers</summary><div class="gcreate-section">${_fieldsHtml(rest, this.fields, 'vadj-r')}</div></details>` : ''}
      </div>`;
    }
    const form = host.querySelector('.vadj-form');
    const onEdit = (e) => {
      if (e.target.closest('.vadj-composer')) return;
      _readFields(form, this.fields);
      const lk = form.querySelector('[data-vadj-look]');
      if (lk && e.target === lk) { if (lk.value) this.fields.look = lk.value; else delete this.fields.look; }
      const th = form.querySelector('[data-vadj-theme]');
      if (th && e.target === th) this.theme = th.value;
      this.preview();
    };
    form.addEventListener('input', onEdit);
    form.addEventListener('change', onEdit);
    if (mode !== 'look') paintSwatches(host, typeof this.fields.look === 'object' ? this.fields.look : null, this.theme);
    this.preview(0);
  }

  async lookPickerHtml() {
    const looks = await savedLooks().catch(() => []);
    const cur = typeof this.fields.look === 'string' ? this.fields.look : '';
    const opt = (v, l) => `<option value="${_esc(v)}"${v.toLowerCase() === cur.toLowerCase() ? ' selected' : ''}>${_esc(l)}</option>`;
    return `<div class="gcreate-section vadj-row">
      <div class="gcreate-field"><label class="gcreate-label vadj-label" for="vadj-look">Look</label>
        <select id="vadj-look" class="settings-input" data-vadj-look>${opt('', 'Default')}${opt('none', 'No saved look')}${looks.map(l => opt(l.name, l.name)).join('')}</select></div>
      <div class="gcreate-field"><label class="gcreate-label vadj-label" for="vadj-theme">Colours</label>
        <select id="vadj-theme" class="settings-input" data-vadj-theme><option value="dark"${this.theme === 'dark' ? ' selected' : ''}>Dark</option><option value="light"${this.theme === 'light' ? ' selected' : ''}>Light</option></select></div>
    </div>`;
  }

  body_() { return { fields: { ...this.fields, theme: this.theme }, theme: this.theme }; }

  preview(delay = PREVIEW_DEBOUNCE_MS) {
    if (!this.wrap) return;
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this._preview(), delay);
  }

  async _preview() {
    if (!this.img || !this.h?.pop?.isConnected) return;
    const mine = ++this.seq;
    const status = this.h.pop.querySelector('.vadj-status');
    this.wrap.classList.add('vadj-busy');
    if (status) status.textContent = this.motion ? 'Rendering the motion…' : 'Updating the card…';
    try {
      const res = await apiJson(`/api/storyboard/visual/${encodeURIComponent(this.id)}/preview`, {
        method: 'POST', query: { chat: _sid() }, body: { ...this.body_(), motion: this.motion }, fallback: 'Preview failed', raw: true });
      const url = URL.createObjectURL(await res.blob());
      if (mine !== this.seq || !this.h?.pop?.isConnected) { URL.revokeObjectURL(url); return; }
      this.urls.push(url);
      this.img.src = url;
      this.h.mirror(url);
      this.wrap.dataset.adjustPreview = this.motion ? 'motion' : 'still';
      if (status) status.textContent = this.motion ? 'Playing on the card' : 'Preview on the card';
    } catch (err) {
      if (mine === this.seq && status) status.textContent = err.message || 'Preview failed';
    } finally {
      if (mine === this.seq) this.wrap.classList.remove('vadj-busy');
    }
  }

  togglePlay(btn) {
    this.motion = !this.motion;
    btn.setAttribute('aria-pressed', this.motion ? 'true' : 'false');
    btn.innerHTML = this.motion ? `${ICONS.pause} Still` : `${ICONS.play} Play`;
    this.preview(0);
  }

  askName(kind) {
    const box = this.h.saveBox;
    box.hidden = false;
    box.innerHTML = `<label class="gcreate-label vadj-label" for="vadj-name">${kind === 'look' ? 'Look name' : 'Template name'}</label>
      <div class="gcreate-image-field"><input id="vadj-name" class="settings-input" maxlength="60" value="${_esc(kind === 'template' ? this.info.title : '')}">
      <button type="button" class="memory-toolbar-btn active" data-vadj-save="${kind}">Save</button></div>`;
    const input = box.querySelector('input');
    input.focus();
    box.querySelector('[data-vadj-save]').addEventListener('click', () => this.saveAs(kind, input.value.trim()));
  }

  async saveAs(kind, name) {
    if (!name) { this.h.pop.querySelector('#vadj-name')?.focus(); return; }
    try {
      if (kind === 'look') {
        const look = { ...(this.composer?.get() || {}), name };
        delete look.description;
        const out = await apiJson('/api/visuals/looks', { body: { look }, fallback: 'Could not save the look' });
        _ui().showToast?.(`Saved look "${out.look.name}"`);
      } else {
        const out = await apiJson('/api/visuals/saved', { body: { name, spec: { template: this.info.spec.template, fields: this.body_().fields, theme: this.theme, style: this.info.spec.style, format: this.info.spec.format } }, fallback: 'Could not save the template' });
        _ui().showToast?.(`Saved template "${out.template.name}"`);
      }
      this.h.saveBox.hidden = true;
    } catch (err) { (_ui().showError || _ui().showToast)?.(err.message || 'Not saved'); }
  }

  full() {
    const b = this.board;
    if (!b) return;
    const q = b.project ? { project: b.project } : { chat: b.chat };
    this.close(false, { restoreFocus: false });
    openWindow('storyboard', { ...q, board: b.board });
  }

  async apply() {
    if (!this.wrap) {
      await this.board?.flush();
      this.close(false);
      return;
    }
    const btn = this.h.pop.querySelector('[data-vadj="apply"]');
    btn.disabled = true;
    const status = this.h.pop.querySelector('.vadj-status');
    status.textContent = 'Applying…';
    await this.board?.flush();  // a save still in flight would leave the server on the old layout
    let out;
    try {
      out = await apiJson(`/api/storyboard/visual/${encodeURIComponent(this.id)}/apply`, { method: 'POST', query: { chat: _sid() }, body: this.body_(), fallback: 'Could not apply' });
    } catch (err) {
      status.textContent = err.message || 'Could not apply';
      btn.disabled = false;
      return;
    }
    const prev = this.orig;
    this.orig = out.image_url;
    this.close(false);
    if (this.img) this.img.src = out.image_url;
    this.wrap.dataset.imageUrl = out.image_url;
    if (this.opts.onApplied) { _ui().showToast?.(out.layout ? 'Visual updated with your layout' : 'Visual updated'); this.opts.onApplied(out); return; }
    _undoOnCard(this.wrap, out.undo, prev);
    await _postNote(out.note);
    _ui().showToast?.(out.layout ? 'Visual updated with your layout' : 'Visual updated');
  }

  async cancel() {
    const b = this.board;
    const back = this.opened;
    this.close(true);
    if (b && back && b.version && b.version !== back) await b.restoreTo(back);
  }

  close(restore, { restoreFocus = true } = {}) {
    clearTimeout(this.timer);
    this.seq += 1;
    if (restore && this.img) this.img.src = this.orig;
    this.urls.forEach(u => URL.revokeObjectURL(u));
    this.urls = [];
    if (this.wrap) { this.wrap.classList.remove('vadj-editing', 'vadj-busy'); delete this.wrap.dataset.adjustPreview; }
    this.board?.destroy?.();
    this.h?.close({ restoreFocus });
    if (_open === this) _open = null;
  }
}

let _open = null;

function _undoOnCard(wrap, undo, prevUrl) {
  if (!undo) return;
  wrap.querySelector('.vadj-undo')?.remove();
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'memory-toolbar-btn vadj-undo';
  btn.innerHTML = `${ICONS.undo} Undo adjust`;
  btn.title = 'Put the previous render back';
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    try {
      await apiJson('/api/visuals/adjust/undo', { body: { undo }, fallback: 'Could not undo' });
      const img = _cardImg(wrap);
      if (img) img.src = `${prevUrl.split('&v=')[0]}&v=undo${Date.now()}`;
      btn.remove();
      await _postNote('[I undid my last adjustment of this visual; it is back to the previous render.]');
      _ui().showToast?.('Previous render back');
    } catch (err) { btn.disabled = false; (_ui().showError || _ui().showToast)?.(err.message || 'Could not undo'); }
  });
  (wrap.querySelector('.msg-actions') || wrap).appendChild(btn);
}

/** The note in the chat: shown as your message and kept in the history (no agent turn starts). */
async function _postNote(text) {
  if (!text) return;
  const sid = _sid();
  try {
    const r = await import(RENDERER);
    (r.default || r).addMessage?.('user', text, null, { source: 'visual_adjust' });
  } catch (_) { /* shown after a reload */ }
  if (!sid) return;
  try {
    await apiJson(`/api/session/${encodeURIComponent(sid)}/message`, { body: { role: 'user', content: text, metadata: { source: 'visual_adjust' } }, fallback: 'Not saved' });
  } catch (_) { (_ui().showError || _ui().showToast)?.("Couldn't save the adjust note to the chat."); }
}

/** A visual card's Adjust: the editor for that visual (``.generated-image-wrap[data-image-id]``). */
export function openVisualEditor(wrap, opts = {}) {
  if (!wrap?.dataset.imageId) return null;
  _open?.cancel();
  _open = new Editor({ wrap, opts });
  _open.open();
  return _open;
}

/** A storyboard card's Open (or one of its panel pictures): the editor for that board, beside the card. */
export function openBoardEditor(el, data, panel) {
  _open?.cancel();
  _open = new Editor({ card: { el, data, panel } });
  _open.open();
  return _open;
}

/** Work-in-progress frames without a spec (Open in storyboard): their one-panel board in the same editor. */
export async function openFramesEditor(wrap) {
  const sid = _sid();
  try {
    const out = await apiJson(`/api/storyboard/visual/${encodeURIComponent(wrap.dataset.imageId)}/board`, { method: 'POST', query: { chat: sid }, body: {} });
    if (!out.board) throw new Error(out.reason || 'Nothing to lay out in it');
    return openBoardEditor(wrap, { board: out.board, scope: out.scope, session_id: sid, title: 'Frames' });
  } catch (err) { (_ui().showError || _ui().showToast)?.(err.message || 'Could not open it in a storyboard'); return null; }
}

export default { openVisualEditor, openBoardEditor, openFramesEditor };
