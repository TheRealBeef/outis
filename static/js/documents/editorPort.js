/** Document editor: one editor interface over the source textarea and the formatted view (Markdown live preview),
 *  the Markdown mode, and line ends kept on save. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import Storage from '../ui/boot/storage.js';
import { importRetry } from '../ui/boot/lazyModules.js';
import { loadCM } from '../ui/widgets/livePreview.js';
import { FormattedEditor } from './formattedEditor.js';
import { _lineNumberContentEl, applyFindMarks, renderFindRects } from './sourceView.js';
import { activeDocId, docs } from './state.js';
import { _diffModeActive } from './suggestions.js';
import { _isFormBackedDoc } from './tabs.js';

const MD_EDITOR_KEY = 'outis-doc-md-editor';
const MD_PREVIEW_KEY = 'outis-doc-md-preview';

const _textarea = () => document.getElementById('doc-editor-textarea');
const _wrap = () => document.getElementById('doc-editor-wrap');

/** Source textarea behind the editor interface; FormattedEditor has the same members. */
class SourceEditor {
  constructor(el) { this.el = el; this.kind = 'source'; }

  get value() { return this.el.value; }
  set value(text) { this.el.value = text; }
  get selectionStart() { return this.el.selectionStart; }
  set selectionStart(at) { this.el.selectionStart = at; }
  get selectionEnd() { return this.el.selectionEnd; }
  set selectionEnd(at) { this.el.selectionEnd = at; }
  setSelectionRange(from, to) { this.el.setSelectionRange(from, to); }
  get readOnly() { return this.el.readOnly; }
  set readOnly(on) { this.el.readOnly = on; }
  get disabled() { return this.el.disabled; }
  set disabled(on) { this.el.disabled = on; }
  set placeholder(text) { this.el.placeholder = text; }
  get visible() { return this.el.getClientRects().length > 0; }

  hasFocus() { return document.activeElement === this.el; }
  focus(opts) { if (_waiting) _focusWhenReady = true; this.el.focus(opts); }
  blur() { this.el.blur(); }

  /** Replace [from, to) through execCommand, which keeps the native undo. */
  replaceRange(from, to, text) {
    const { el } = this;
    el.focus();
    el.setSelectionRange(from, to);
    const before = el.value;
    let ok = false;
    try { ok = document.execCommand('insertText', false, text); } catch (_) { ok = false; }
    if (!ok && el.value === before) {
      el.value = before.slice(0, from) + text + before.slice(to);
      el.selectionStart = el.selectionEnd = from + text.length;
      el.dispatchEvent(new Event('input', { bubbles: true }));
    }
  }

  replaceText(text) { this.replaceRange(0, this.el.value.length, text); }

  _command(name) {
    this.el.focus();
    document.execCommand(name);
    this.el.dispatchEvent(new Event('input', { bubbles: true }));
  }
  undo() { this._command('undo'); }
  redo() { this._command('redo'); }
  canUndo() { try { return document.queryCommandEnabled('undo'); } catch (_) { return false; } }
  canRedo() { try { return document.queryCommandEnabled('redo'); } catch (_) { return false; } }

  /** Drawn height of each line; wrapped lines are taller. */
  _heights() {
    const gutter = document.getElementById('doc-line-numbers');
    return (gutter && _lineNumberContentEl(gutter)._lineNumberHeights) || [];
  }

  _topOf(offset) {
    const line = this.el.value.slice(0, offset).split('\n').length - 1;
    const heights = this._heights();
    const plain = parseFloat(getComputedStyle(this.el).lineHeight) || 18;
    let top = 0;
    for (let i = 0; i < line; i++) top += heights[i] ?? plain;
    return top;
  }

  /** Scroll so that `offset` sits in the upper third. */
  reveal(offset) { this.el.scrollTop = Math.max(0, this._topOf(offset) - this.el.clientHeight / 3); }
  scrollToTop(offset) { this.el.scrollTop = this._topOf(offset); }
  scrollToEnd() { this.el.scrollTop = this.el.scrollHeight; }

  /** Offset of the first line on screen. */
  topOffset() {
    const heights = this._heights();
    let line = 0;
    for (let y = 0; line < heights.length && y + heights[line] <= this.el.scrollTop; line++) y += heights[line];
    let at = 0;
    for (let i = 0; i < line; i++) {
      const next = this.el.value.indexOf('\n', at);
      if (next < 0) break;
      at = next + 1;
    }
    return at;
  }

  markFind(query, starts, current) {
    const code = document.getElementById('doc-editor-code');
    if (code) {
      if (query) code.dataset.findQuery = query; else delete code.dataset.findQuery;
      if (current >= 0) code.dataset.findCurrent = String(current); else delete code.dataset.findCurrent;
      applyFindMarks(code);
    }
    renderFindRects(starts.map(s => [s, s + query.length]), current);
  }
}

let _source = null;
let _formatted = null;
let _formattedOn = false;
let _heldForReview = false;
let _sourceShownFor = null;
let _carryScroll = null;
let _waiting = false;
let _focusWhenReady = false;
let _failed = false;
let _placeholder = '';
const _surfaceWatchers = new Set();

/** The editor the document is in now, or null without a pane. */
export function docEditor() {
  const el = _textarea();
  if (!el) return null;
  if (_formattedOn && _formatted?.host.isConnected) return _formatted;
  if (_source?.el !== el) _source = new SourceEditor(el);
  return _source;
}

export function setEditorPlaceholder(text) {
  _placeholder = text;
  const el = _textarea();
  if (el) el.placeholder = text;
  if (_formatted) _formatted.placeholder = text;
}

// ── Markdown mode ───────────────────────────────────────────────

/** 'formatted' or 'source': the editor chosen for Markdown. */
export const mdEditorMode = () => (Storage.get(MD_EDITOR_KEY) === 'source' ? 'source' : 'formatted');
export const setMdEditorMode = (mode) => Storage.set(MD_EDITOR_KEY, mode);
/** Markdown opens in Preview. */
export const mdPreviewWanted = () => Storage.getBool(MD_PREVIEW_KEY);
export const setMdPreviewWanted = (on) => Storage.setBool(MD_PREVIEW_KEY, !!on);

function _wantsFormatted() {
  const lang = (document.getElementById('doc-language-select')?.value || '').toLowerCase();
  return lang === 'markdown' && !!activeDocId && !_failed && mdEditorMode() === 'formatted'
    && !_isFormBackedDoc(docs.get(activeDocId)?.content);
}

/** Run `fn` whenever the editor changes between source and formatted; returns the disposer. */
export function onEditorSurface(fn) {
  _surfaceWatchers.add(fn);
  return () => _surfaceWatchers.delete(fn);
}

/** Show the editor that fits the document, the chosen mode and an open review; text, cursor and scroll move along. */
export function syncEditorSurface() {
  const wrap = _wrap();
  if (!wrap) return;
  const wanted = _wantsFormatted();
  _waiting = wanted && !_formatted;
  wrap.classList.toggle('doc-formatted-wait', _waiting);
  const on = wanted && !_waiting && !_diffModeActive;
  if (on === _formattedOn) {
    if (!on) _sourceShownFor = _waiting ? null : activeDocId;
    return;
  }

  const from = docEditor();
  const text = from.value;
  const sel = [from.selectionStart, from.selectionEnd];
  const top = from.topOffset();
  const focused = from.hasFocus();
  const sameDoc = on ? _sourceShownFor === activeDocId : _formatted.docId === activeDocId;
  if (!on) _heldForReview = _diffModeActive;
  _formattedOn = on;
  wrap.classList.toggle('doc-formatted-on', on);
  const to = docEditor();
  if (on) to.adopt(text);
  else if (sameDoc) to.value = text;
  if (sameDoc && !(on && _heldForReview)) {
    to.setSelectionRange(...sel);
    _carryScroll = top;
  }
  if (on) _heldForReview = false;
  _sourceShownFor = on ? null : activeDocId;
  if (focused) to.focus({ preventScroll: true });
  requestAnimationFrame(() => {
    if (docEditor() !== to) return;
    if (_carryScroll !== null) to.scrollToTop(_carryScroll);
    _carryScroll = null;
    for (const fn of _surfaceWatchers) fn(to);
  });
}

/** Build the formatted editor of a new pane. `hooks`: see FormattedEditor. */
export function mountFormattedEditor(hooks) {
  _formatted?.destroy();
  _formatted = null;
  _formattedOn = false;
  _failed = false;
  const host = document.getElementById('doc-formatted');
  if (!host) return;
  importRetry(new URL('../vault/blockEdit.js', import.meta.url).href).catch(() => { /* no block menu */ });
  loadCM().then((cm) => {
    if (!host.isConnected || _formatted) return;
    _formatted = new FormattedEditor(cm, host, hooks);
    _formatted.placeholder = _placeholder;
  }).catch((err) => {
    console.warn('Formatted editor failed to load:', err);
    if (!host.isConnected) return;
    _failed = true;
    if (_waiting) uiModule?.showToast?.('Formatted editing could not be loaded. Showing the source.');
  }).finally(() => {
    if (!host.isConnected) return;
    hooks.onReady();
    if (_focusWhenReady) docEditor()?.focus({ preventScroll: true });
    _focusWhenReady = false;
  });
}

// ── line ends ───────────────────────────────────────────────────

/** `text` (LF, as editors hold it) with the line ends of `stored`: kept lines keep theirs, new lines get the usual one. */
export function keepLineEnds(stored, text) {
  const old = String(stored ?? '');
  if (!old.includes('\r')) return text;
  const plain = old.replace(/\r\n?/g, '\n');
  if (plain === text) return old;
  const ends = old.match(/\r\n|\r|\n/g);
  const was = plain.split('\n');
  const now = text.split('\n');
  const most = Math.min(was.length, now.length);
  let head = 0;
  while (head < most && was[head] === now[head]) head++;
  let tail = 0;
  while (tail < most - head && was[was.length - 1 - tail] === now[now.length - 1 - tail]) tail++;
  const count = {};
  for (const e of ends) count[e] = (count[e] || 0) + 1;
  const usual = Object.keys(count).sort((a, b) => count[b] - count[a])[0];
  let out = now[0];
  for (let i = 1; i < now.length; i++) {
    const back = now.length - i;
    const end = i <= head && i <= ends.length ? ends[i - 1] : back <= tail ? ends[ends.length - back] : usual;
    out += (end || usual) + now[i];
  }
  return out;
}

/** The open document's text as it is stored. */
export function editorDocText() {
  return keepLineEnds(docs.get(activeDocId)?.content, docEditor()?.value ?? '');
}
