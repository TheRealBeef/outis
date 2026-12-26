/** Document editor: AI edit suggestions and the line diff review. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { diffLineLists, pairLines, renderLineDiff, wordBudget } from '../ui/widgets/lineDiff.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import Storage from '../ui/boot/storage.js';
import { _deferToChatPane, _fetchDocIntoTabs, loadDocument } from './crud.js';
import { _showRichTextEditor } from './emailBody.js';
import { _showEmailFields } from './emailCompose.js';
import { openPanel } from './panel.js';
import { _setMarkdownPreviewActive, _themedRenderSrcdoc } from './previews.js';
import { saveDocument } from './save.js';
import { _lineNumberContentEl, syncHighlighting, updateLineNumbers } from './sourceView.js';
import { _htmlPreviewActive, _isRenderLang, _isRichTextLang, activeDocId, docs, isOpen } from './state.js';
import { _refreshMarkdownPreviewIfVisible } from './stream.js';
import { saveCurrentToMap, switchToDoc } from './tabs.js';
import { docEditor, mdPreviewWanted, syncEditorSurface } from './editorPort.js';
import { _syncHeaderActions } from './chrome.js';

  export let _diffModeActive = false;
  let _diffOldContent = null;
  let _diffNewContent = null;
  let _diffChunks = [];
  let _diffParts = [];
  let _diffUnresolvedCount = 0;


  export let _activeSuggestions = [];
  let _suggDocId = null;
  let _suggDeferred = [];
  let _suggCursor = 0;
  let _suggLeftPreview = false;
  let _suggAcceptAll = false;
  let _reviewKind = 'diff';

  const _suggKey = (docId) => 'outis-suggestions-' + docId;
  const _plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

  function _saveSuggestionsToStorage(docId = _suggDocId || activeDocId) {
    if (!docId) return;
    const data = _activeSuggestions.map(s => ({ id: s.id, find: s.find, replace: s.replace, reason: s.reason }));
    if (data.length) Storage.setJSON(_suggKey(docId), data);
    else Storage.remove(_suggKey(docId));
  }

  function _cleanSuggestion(s) {
    if (!s || typeof s.find !== 'string' || !s.find) return null;
    return { id: s.id, find: s.find, replace: typeof s.replace === 'string' ? s.replace : '', reason: String(s.reason || '').trim() };
  }

  function _mergeSuggestions(list, extra) {
    const seen = new Set(list.map(s => s.find));
    for (const raw of extra || []) {
      const s = _cleanSuggestion(raw);
      if (!s || seen.has(s.find)) continue;
      seen.add(s.find);
      list.push(s);
    }
    return list;
  }

  /** Doc shown (switchToDoc): park another doc's queue, then show this doc's stored one. */
  export function _restoreSuggestionsFromStorage(docId) {
    if (!docId || docId !== activeDocId || _diffModeActive) return;
    if (_suggDocId && _suggDocId !== docId) {
      _saveSuggestionsToStorage(_suggDocId);
      _activeSuggestions = [];
      _suggDeferred = [];
      _suggLeftPreview = false;
      _removeSuggestBar();
    }
    _suggDocId = null;
    let data = [];
    try { data = Storage.getJSON(_suggKey(docId), []); } catch { data = []; }
    if (!Array.isArray(data) || !data.length) return;
    _activeSuggestions = _mergeSuggestions([], data);
    _suggDocId = docId;
    _suggCursor = 0;
    _showSuggestions();
  }

  /** doc_suggestions SSE: merge into this doc's queue, then review. */
  export async function handleDocSuggestions(data) {
    if (!data.suggestions || !data.suggestions.length) return;
    if (data.doc_id && _deferToChatPane(data.doc_id)) {
      if (!docs.has(data.doc_id)) await _fetchDocIntoTabs(data.doc_id);
      try {
        const kept = _mergeSuggestions(Storage.getJSON(_suggKey(data.doc_id), []), data.suggestions);
        Storage.setJSON(_suggKey(data.doc_id), kept);
      } catch (_) {}
      return;
    }
    if (_diffModeActive) exitDiffMode(true);

    const openedPanel = !isOpen;
    if (openedPanel) openPanel();
    if (data.doc_id && data.doc_id !== activeDocId) {
      if (!docs.has(data.doc_id)) await loadDocument(data.doc_id);
      else switchToDoc(data.doc_id);
    } else if (data.doc_id && openedPanel && docs.has(data.doc_id)) {
      // Rebind fresh shell even if id unchanged; empty shell autosave would overwrite.
      switchToDoc(data.doc_id);
    }
    if (data.doc_id && activeDocId !== data.doc_id) {
      console.error('Could not activate suggestion document:', data.doc_id);
      if (uiModule) uiModule.showError('Could not open the document for these suggestions.');
      return;
    }
    if (_diffModeActive) exitDiffMode(true);
    const docId = activeDocId;
    let stored = [];
    try { stored = Storage.getJSON(_suggKey(docId), []); } catch { stored = []; }
    const base = _suggDocId === docId ? _activeSuggestions : [];
    _activeSuggestions = _mergeSuggestions(_mergeSuggestions([...base], stored), data.suggestions);
    _suggDocId = docId;
    _saveSuggestionsToStorage(docId);
    _showSuggestions();
  }

  function _inlineReviewable(doc) {
    const wrap = document.getElementById('doc-editor-wrap');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!wrap || !textarea || !doc) return false;
    if (_isRichTextLang(doc.language) || doc.language === 'email') return false;
    if (_markdownPreviewShown()) return true;
    return wrap.style.display !== 'none' && !(_htmlPreviewActive && _isRenderLang(doc.language));
  }

  function _markdownPreviewShown() {
    const preview = document.getElementById('doc-md-preview');
    return !!preview && preview.style.display !== 'none';
  }

  /** Drop suggestions whose text is gone; toast how many. */
  function _dropStaleSuggestions(text) {
    const before = _activeSuggestions.length;
    _activeSuggestions = _activeSuggestions.filter(s => s.find && text.split(s.find).length === 2);
    const dropped = before - _activeSuggestions.length;
    if (dropped) {
      _saveSuggestionsToStorage();
      uiModule?.showToast?.(`${_plural(dropped, 'suggestion')} no longer match${dropped === 1 ? 'es' : ''} the document`);
    }
    return dropped;
  }

  /** Show pending suggestions for the active doc. */
  function _showSuggestions() {
    _removeSuggestBar();
    if (!activeDocId || !docs.has(activeDocId) || _suggDocId !== activeDocId) return;
    const doc = docs.get(activeDocId);
    const inline = _inlineReviewable(doc);
    const textarea = docEditor();
    const text = inline ? (textarea.value || '') : (doc.content || '');
    _dropStaleSuggestions(text);
    if (!_activeSuggestions.length) { _finishSuggestions(); return; }
    if (inline) {
      if (_markdownPreviewShown()) {
        _setMarkdownPreviewActive(false, { remember: false });
        _suggLeftPreview = true;
      }
      _enterSuggestReview(text);
    } else {
      _suggCursor = Math.min(_suggCursor, _activeSuggestions.length - 1);
      _renderSuggestBar();
    }
  }

  function _finishSuggestions() {
    _suggAcceptAll = false;
    _suggDeferred = [];
    _saveSuggestionsToStorage();
    _removeSuggestBar();
    if (_suggLeftPreview) {
      _suggLeftPreview = false;
      if (activeDocId && mdPreviewWanted()) {
        requestAnimationFrame(() => _setMarkdownPreviewActive(true, { remember: false }));
      }
    }
  }

  function _removeSuggestBar() {
    document.getElementById('doc-suggest-bar')?.remove();
  }

  /** Tracked changes on the review surface: one chunk per suggestion, whole lines. */
  function _enterSuggestReview(text) {
    const lines = text.split('\n');
    const lineStart = [0];
    for (let i = 0; i < text.length; i++) if (text[i] === '\n') lineStart.push(i + 1);
    const lineOf = (pos) => {
      let lo = 0, hi = lineStart.length - 1;
      while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (lineStart[mid] <= pos) lo = mid; else hi = mid - 1; }
      return lo;
    };
    const located = _activeSuggestions.map(s => {
      const idx = text.indexOf(s.find);
      return { s, idx, sl: lineOf(idx), el: lineOf(idx + s.find.length - 1) };
    }).sort((a, b) => a.idx - b.idx);

    _suggDeferred = [];
    const shown = [];
    let lastLine = -1;
    for (const l of located) {
      if (l.sl <= lastLine) { _suggDeferred.push(l.s); continue; }
      shown.push(l);
      lastLine = l.el;
    }

    const parts = [], chunks = [], entries = [];
    let line = 0;
    const equalRun = (from, to) => {
      if (to <= from) return;
      const run = lines.slice(from, to);
      parts.push(run);
      for (const t of run) entries.push({ type: 'equal', line: t });
    };
    for (const l of shown) {
      equalRun(line, l.sl);
      const oldLines = lines.slice(l.sl, l.el + 1);
      const block = oldLines.join('\n');
      const off = l.idx - lineStart[l.sl];
      const newLines = (block.slice(0, off) + l.s.replace + block.slice(off + l.s.find.length)).split('\n');
      const chunk = { id: chunks.length, oldLines, newLines, startLine: l.sl, resolved: false, accepted: false, sugg: l.s };
      chunks.push(chunk);
      parts.push(chunk);
      for (const t of oldLines) entries.push({ type: 'delete', line: t, chunk: chunk.id });
      for (const t of newLines) entries.push({ type: 'insert', line: t, chunk: chunk.id });
      if (l.s.reason) entries.push({ type: 'note', line: l.s.reason, chunk: chunk.id });
      line = l.el + 1;
    }
    equalRun(line, lines.length);

    _diffModeActive = true;
    _reviewKind = 'suggest';
    _diffOldContent = text;
    _diffNewContent = null;
    _diffChunks = chunks;
    _diffParts = parts;
    _diffUnresolvedCount = chunks.length;
    _suggCursor = 0;

    syncEditorSurface();
    const textarea = document.getElementById('doc-editor-textarea');
    if (textarea) textarea.readOnly = true;
    const wrap = document.getElementById('doc-editor-wrap');
    if (wrap) wrap.classList.add('diff-mode', 'suggest-review');

    _renderDiffOverlay(entries);
    _renderSuggestBar();
    _renderDiffGutter();
    _syncHeaderActions();
    requestAnimationFrame(() => _focusSuggestion(false));
  }

  function _unresolvedChunks() {
    return _diffChunks.filter(c => !c.resolved);
  }

  /** Pending count shown in the bar: unresolved chunks + deferred (inline) or queue (bar). */
  function _pendingCount() {
    return _reviewKind === 'suggest' && _diffModeActive
      ? _unresolvedChunks().length + _suggDeferred.length
      : _activeSuggestions.length;
  }

  function _stepCount() {
    return _reviewKind === 'suggest' && _diffModeActive ? _unresolvedChunks().length : _activeSuggestions.length;
  }

  function _iconBtn(cls, icon, label, onClick) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = cls;
    b.title = label;
    b.setAttribute('aria-label', label);
    b.innerHTML = svgIcon(icon, { size: 12 });
    b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); onClick(); });
    return b;
  }

  /** Docked bar above the editor: what this is, step, Accept all, Dismiss all. */
  function _renderSuggestBar() {
    _removeSuggestBar();
    const wrap = document.getElementById('doc-editor-wrap');
    if (!wrap || !wrap.parentNode) return;
    const inline = _reviewKind === 'suggest' && _diffModeActive;
    const pending = _pendingCount();
    const steps = _stepCount();

    const bar = document.createElement('div');
    bar.id = 'doc-suggest-bar';
    bar.className = 'doc-suggest-bar';
    bar.tabIndex = 0;
    bar.setAttribute('role', 'region');
    bar.setAttribute('aria-label', 'Agent suggestions');

    const row = document.createElement('div');
    row.className = 'diff-toolbar';
    const status = document.createElement('span');
    status.className = 'diff-toolbar-status doc-suggest-status';
    status.textContent = `${_plural(pending, 'agent suggestion')}`
      + (steps > 1 ? ` · ${Math.min(_suggCursor, steps - 1) + 1} / ${steps}` : '');
    status.title = 'Edits the agent proposed with suggest_document; nothing changes until you accept';
    row.appendChild(status);
    if (steps > 1) {
      const nav = document.createElement('span');
      nav.className = 'doc-suggest-nav';
      nav.append(
        _iconBtn('diff-chunk-btn doc-suggest-prev', 'chevron-left', 'Previous suggestion', () => _stepSuggestion(-1)),
        _iconBtn('diff-chunk-btn doc-suggest-next', 'chevron-right', 'Next suggestion', () => _stepSuggestion(1)),
      );
      row.appendChild(nav);
    }
    const acceptAll = document.createElement('button');
    acceptAll.type = 'button';
    acceptAll.className = 'diff-toolbar-btn diff-toolbar-btn-accept doc-suggest-accept-all';
    acceptAll.textContent = 'Accept all';
    acceptAll.addEventListener('click', _acceptAllSuggestions);
    const dismissAll = document.createElement('button');
    dismissAll.type = 'button';
    dismissAll.className = 'diff-toolbar-btn diff-toolbar-btn-reject doc-suggest-dismiss-all';
    dismissAll.textContent = 'Dismiss all';
    dismissAll.addEventListener('click', clearAllSuggestions);
    row.append(acceptAll, dismissAll);
    bar.appendChild(row);

    if (!inline && _activeSuggestions.length) {
      const sugg = _activeSuggestions[Math.min(_suggCursor, _activeSuggestions.length - 1)];
      const cur = document.createElement('div');
      cur.className = 'doc-suggest-current';
      if (sugg.reason) {
        const why = document.createElement('div');
        why.className = 'doc-suggest-reason';
        why.textContent = sugg.reason;
        cur.appendChild(why);
      }
      cur.appendChild(renderLineDiff(sugg.find, sugg.replace, { header: false, numbers: false, context: Infinity, label: 'Suggested change' }));
      const acts = document.createElement('span');
      acts.className = 'doc-suggest-current-actions';
      acts.append(
        _iconBtn('diff-chunk-btn diff-chunk-btn-accept', 'check', 'Accept suggestion', () => _resolveCurrentSuggestion(true)),
        _iconBtn('diff-chunk-btn diff-chunk-btn-reject', 'x', 'Skip suggestion', () => _resolveCurrentSuggestion(false)),
      );
      cur.appendChild(acts);
      bar.appendChild(cur);
    }

    bar.addEventListener('keydown', _suggestKeydown);
    wrap.parentNode.insertBefore(bar, wrap);
  }

  function _suggestKeydown(e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    const onButton = e.target instanceof Element && e.target.closest('button');
    const own = e.target instanceof Element && e.target.closest('.diff-chunk-actions[data-chunk-id]');
    if (own) {
      const at = _unresolvedChunks().findIndex(c => String(c.id) === own.dataset.chunkId);
      if (at >= 0) _suggCursor = at;
    }
    if (e.key === 'Enter' && !onButton) { e.preventDefault(); _resolveCurrentSuggestion(true); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); _resolveCurrentSuggestion(false); }
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); _stepSuggestion(-1); }
    else if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); _stepSuggestion(1); }
  }

  function _stepSuggestion(delta) {
    const steps = _stepCount();
    if (steps < 2) return;
    _suggCursor = (Math.min(_suggCursor, steps - 1) + delta + steps) % steps;
    if (_reviewKind === 'suggest' && _diffModeActive) { _updateSuggestStatus(); _focusSuggestion(true); }
    else _renderSuggestBar();
    document.getElementById('doc-suggest-bar')?.focus({ preventScroll: true });
  }

  function _updateSuggestStatus() {
    const status = document.querySelector('#doc-suggest-bar .doc-suggest-status');
    if (!status) return;
    const steps = _stepCount();
    status.textContent = `${_plural(_pendingCount(), 'agent suggestion')}`
      + (steps > 1 ? ` · ${Math.min(_suggCursor, steps - 1) + 1} / ${steps}` : '');
    const nav = document.querySelector('#doc-suggest-bar .doc-suggest-nav');
    if (nav) nav.style.display = steps > 1 ? '' : 'none';
  }

  /** Mark + scroll the current inline chunk. */
  function _focusSuggestion(scroll) {
    const list = _unresolvedChunks();
    document.querySelectorAll('#doc-editor-code .diff-chunk-current').forEach(el => el.classList.remove('diff-chunk-current'));
    if (!list.length) return;
    const chunk = list[Math.min(_suggCursor, list.length - 1)];
    document.querySelectorAll(`#doc-editor-code [data-chunk-id="${chunk.id}"]`).forEach(el => el.classList.add('diff-chunk-current'));
    if (scroll !== false) _scrollToDiffChunk(chunk.id);
  }

  function _resolveCurrentSuggestion(accept) {
    if (_reviewKind === 'suggest' && _diffModeActive) {
      const list = _unresolvedChunks();
      if (!list.length) return;
      _resolveChunk(list[Math.min(_suggCursor, list.length - 1)].id, accept);
      return;
    }
    if (!_activeSuggestions.length) return;
    const idx = Math.min(_suggCursor, _activeSuggestions.length - 1);
    const sugg = _activeSuggestions[idx];
    if (accept && !_applySuggestions([sugg]).length) return;
    _activeSuggestions.splice(idx, 1);
    _saveSuggestionsToStorage();
    _showSuggestions();
  }

  function _acceptAllSuggestions() {
    if (_reviewKind === 'suggest' && _diffModeActive) {
      _suggAcceptAll = true;
      _resolveAllChunks(true);
      return;
    }
    const applied = new Set(_applySuggestions(_activeSuggestions));
    if (!applied.size) return;
    _activeSuggestions = _activeSuggestions.filter(s => !applied.has(s.id));
    _saveSuggestionsToStorage();
    _showSuggestions();
  }

  function clearAllSuggestions() {
    if (_reviewKind === 'suggest' && _diffModeActive) {
      _suggDeferred = [];
      _resolveAllChunks(false);
      return;
    }
    _activeSuggestions = [];
    _finishSuggestions();
  }


  // ── Diff mode (line-level review) ───────────────────────────────

  const DIFF_MODE_THRESHOLD = 3;

  /** Line diff entries. Shared Myers diff, work budget not clock. Called once per review. */
  function _computeLineDiff(oldText, newText) {
    const TYPE = { eq: 'equal', del: 'delete', add: 'insert' };
    return diffLineLists(oldText.split('\n'), newText.split('\n'))
      .map(r => ({ type: TYPE[r.op], line: r.text }));
  }

  /** Group entries into chunks. Tags entries; returns parts in order. */
  function _buildDiffChunks(entries) {
    const chunks = [], parts = [];
    let chunkId = 0;
    let lineIdx = 0;
    let i = 0;
    while (i < entries.length) {
      const e = entries[i];
      if (e.type === 'equal') {
        const run = [];
        while (i < entries.length && entries[i].type === 'equal') { run.push(entries[i].line); i++; }
        parts.push(run);
        lineIdx += run.length;
      } else {
        const startLine = lineIdx;
        const oldLines = [], newLines = [];
        const id = chunkId++;
        while (i < entries.length && entries[i].type !== 'equal') {
          entries[i].chunk = id;
          if (entries[i].type === 'delete') oldLines.push(entries[i].line);
          else newLines.push(entries[i].line);
          i++;
        }
        const chunk = { id, oldLines, newLines, startLine, resolved: false, accepted: false };
        chunks.push(chunk);
        parts.push(chunk);
        lineIdx += oldLines.length + newLines.length;
      }
    }
    return { chunks, parts };
  }

  /** Review text: current text with rejected chunks reverted. */
  export function _diffReviewText() {
    const out = [];
    for (const part of _diffParts) {
      if (Array.isArray(part)) { for (const line of part) out.push(line); continue; }
      const old = part.sugg ? !part.accepted : (part.resolved && !part.accepted);
      const lines = old ? part.oldLines : part.newLines;
      for (const line of lines) out.push(line);
    }
    return out.join('\n');
  }

  export function enterDiffMode(oldContent, newContent) {
    if (_diffModeActive) exitDiffMode(true);

    _diffModeActive = true;
    _reviewKind = 'diff';
    _diffOldContent = oldContent;
    _diffNewContent = newContent;

    const entries = _computeLineDiff(oldContent, newContent);
    const built = _buildDiffChunks(entries);
    _diffChunks = built.chunks;
    _diffParts = built.parts;
    _diffUnresolvedCount = _diffChunks.length;

    if (_diffChunks.length === 0) {
      _diffModeActive = false;
      _diffParts = [];
      if (uiModule) uiModule.showToast('No changes');
      return;
    }

    syncEditorSurface();
    const textarea = document.getElementById('doc-editor-textarea');
    if (textarea) textarea.readOnly = true;
    const wrap = document.getElementById('doc-editor-wrap');
    if (wrap) wrap.classList.add('diff-mode');

    _renderDiffOverlay(entries);
    _renderDiffToolbar();
    _renderDiffGutter();
    _syncHeaderActions();
    requestAnimationFrame(() => _scrollToDiffChunk(_diffChunks[0]?.id));

    const diffBtn = document.getElementById('doc-diff-toggle-btn');
    if (diffBtn) diffBtn.classList.add('active');
  }

  function _renderDiffOverlay(entries) {
    const codeEl = document.getElementById('doc-editor-code');
    const gutter = document.getElementById('doc-line-numbers');
    if (!codeEl) return;

    codeEl.innerHTML = '';
    let gutterHtml = '';
    let oldNum = 0, newNum = 0;

    const budget = wordBudget();
    const wordSegs = new Array(entries.length).fill(null);
    for (let s = 0; s < entries.length;) {
      if (entries[s].type === 'equal') { s++; continue; }
      let e = s;
      while (e < entries.length && entries[e].type !== 'equal') e++;
      const delIdx = [], addIdx = [];
      for (let k = s; k < e; k++) {
        if (entries[k].type !== 'note') (entries[k].type === 'delete' ? delIdx : addIdx).push(k);
      }
      for (const p of pairLines(delIdx.map(k => entries[k].line), addIdx.map(k => entries[k].line), budget)) {
        if (!p.words) continue;
        wordSegs[delIdx[p.del]] = p.words.a;
        wordSegs[addIdx[p.add]] = p.words.b;
      }
      s = e;
    }
    const lineEl = (cls, i, line) => {
      const el = document.createElement('span');
      el.className = cls;
      if (entries[i].chunk != null) el.dataset.chunkId = entries[i].chunk;
      for (const seg of wordSegs[i] || [{ text: line, changed: false }]) {
        if (!seg.changed) { el.appendChild(document.createTextNode(seg.text)); continue; }
        const w = document.createElement('span');
        w.className = 'sp-diff-w';
        w.textContent = seg.text;
        el.appendChild(w);
      }
      el.appendChild(document.createTextNode('\n'));
      codeEl.appendChild(el);
    };
    for (let i = 0; i < entries.length; i++) {
      const e = entries[i];
      if (e.type === 'equal') {
        oldNum++; newNum++;
        lineEl('diff-line-equal', i, e.line);
        gutterHtml += newNum + '\n';
      } else if (e.type === 'note') {
        lineEl('diff-line-note', i, e.line);
        gutterHtml += '\n';
      } else if (e.type === 'delete') {
        oldNum++;
        lineEl('diff-line-del sp-diff-del', i, e.line);
        gutterHtml += '−\n';
      } else {
        newNum++;
        lineEl('diff-line-add sp-diff-add', i, e.line);
        gutterHtml += '+\n';
      }
    }

    if (gutter) gutter.textContent = gutterHtml;
    codeEl.dataset.hasDiff = '1';

    const textarea = document.getElementById('doc-editor-textarea');
    if (textarea) {
      const allLines = entries.map(e => e.line);
      textarea.value = allLines.join('\n') + '\n';
    }
  }

  function _renderDiffToolbar() {
    let toolbar = document.getElementById('doc-diff-toolbar');
    if (toolbar) toolbar.remove();

    toolbar = document.createElement('div');
    toolbar.id = 'doc-diff-toolbar';
    toolbar.className = 'diff-toolbar';

    const status = document.createElement('span');
    status.className = 'diff-toolbar-status';
    status.id = 'diff-toolbar-status';
    _updateDiffStatus(status);

    const acceptAll = document.createElement('button');
    acceptAll.className = 'diff-toolbar-btn diff-toolbar-btn-accept';
    acceptAll.textContent = 'Accept All';
    acceptAll.addEventListener('click', () => _resolveAllChunks(true));

    const rejectAll = document.createElement('button');
    rejectAll.className = 'diff-toolbar-btn diff-toolbar-btn-reject';
    rejectAll.textContent = 'Reject All';
    rejectAll.addEventListener('click', () => _resolveAllChunks(false));

    toolbar.appendChild(status);
    toolbar.appendChild(acceptAll);
    toolbar.appendChild(rejectAll);

    const wrap = document.getElementById('doc-editor-wrap');
    if (wrap) wrap.parentNode.insertBefore(toolbar, wrap);
  }

  function _renderDiffGutter() {
    let gutterEl = document.getElementById('doc-diff-gutter');
    if (gutterEl) gutterEl.remove();

    gutterEl = document.createElement('div');
    gutterEl.id = 'doc-diff-gutter';
    gutterEl.className = 'diff-gutter';

    const codeEl = document.getElementById('doc-editor-code');
    if (!codeEl) return;

    requestAnimationFrame(() => {
      for (const chunk of _diffChunks) {
        if (chunk.resolved) continue;
        const firstEl = codeEl.querySelector(`[data-chunk-id="${chunk.id}"]`);
        if (!firstEl) continue;

        const actions = document.createElement('span');
        actions.className = 'diff-chunk-actions';
        actions.dataset.chunkId = chunk.id;

        const acceptBtn = document.createElement('button');
        acceptBtn.className = 'diff-chunk-btn diff-chunk-btn-accept';
        acceptBtn.title = chunk.sugg ? 'Accept suggestion (Enter)' : 'Accept change';
        acceptBtn.setAttribute('aria-label', acceptBtn.title);
        acceptBtn.innerHTML = svgIcon('check', { size: 12 });
        acceptBtn.addEventListener('click', (e) => { e.stopPropagation(); _resolveChunk(chunk.id, true); });

        const rejectBtn = document.createElement('button');
        rejectBtn.className = 'diff-chunk-btn diff-chunk-btn-reject';
        rejectBtn.title = chunk.sugg ? 'Skip suggestion (Delete)' : 'Reject change';
        rejectBtn.setAttribute('aria-label', rejectBtn.title);
        rejectBtn.innerHTML = svgIcon('x', { size: 12 });
        rejectBtn.addEventListener('click', (e) => { e.stopPropagation(); _resolveChunk(chunk.id, false); });

        actions.appendChild(acceptBtn);
        actions.appendChild(rejectBtn);
        if (chunk.sugg) actions.addEventListener('keydown', _suggestKeydown);

        firstEl.style.position = 'relative';
        firstEl.appendChild(actions);
      }
    });
  }

  function _updateDiffStatus(statusEl) {
    const el = statusEl || document.getElementById('diff-toolbar-status');
    if (!el) return;
    const resolved = _diffChunks.length - _diffUnresolvedCount;
    el.textContent = `${resolved} / ${_diffChunks.length} changes resolved`;
  }

  function _scrollToDiffChunk(chunkId) {
    if (chunkId == null) return;
    const firstEl = document.querySelector(`[data-chunk-id="${chunkId}"]`);
    const highlight = document.getElementById('doc-editor-highlight');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!firstEl || !highlight) return;
    const target = Math.max(0, firstEl.offsetTop - 80);
    highlight.scrollTop = target;
    if (textarea) textarea.scrollTop = target;
    const gutter = document.getElementById('doc-line-numbers');
    const lineNums = gutter && _lineNumberContentEl(gutter);
    if (lineNums) lineNums.style.transform = `translateY(${-target}px)`;
  }

  function _resolveChunk(chunkId, accept) {
    const chunk = _diffChunks.find(c => c.id === chunkId);
    if (!chunk || chunk.resolved) return;

    chunk.resolved = true;
    chunk.accepted = accept;
    _diffUnresolvedCount--;

    const codeEl = document.getElementById('doc-editor-code');
    if (codeEl) {
      codeEl.querySelectorAll(`[data-chunk-id="${chunkId}"]`).forEach(el => {
        el.classList.add('diff-chunk-resolved');
      });
    }

    const gutterActions = document.querySelector(`.diff-chunk-actions[data-chunk-id="${chunkId}"]`);
    if (gutterActions) gutterActions.remove();

    _updateDiffStatus();
    if (chunk.sugg) {
      _activeSuggestions = _activeSuggestions.filter(s => s !== chunk.sugg);
      _saveSuggestionsToStorage();
      _updateSuggestStatus();
    }

    saveDocument({ silent: true });

    if (_diffUnresolvedCount === 0) {
      const review = _diffChunks;
      setTimeout(() => { if (_diffModeActive && _diffChunks === review) exitDiffMode(false); }, 300);
    } else if (chunk.sugg) {
      requestAnimationFrame(() => _focusSuggestion(true));
    } else {
      const nextChunk = _diffChunks.find(c => !c.resolved);
      requestAnimationFrame(() => _scrollToDiffChunk(nextChunk?.id));
    }
  }

  function _resolveAllChunks(accept) {
    for (const chunk of _diffChunks) {
      if (!chunk.resolved) {
        chunk.resolved = true;
        chunk.accepted = accept;
      }
    }
    _diffUnresolvedCount = 0;
    if (_reviewKind === 'suggest') {
      _activeSuggestions = accept ? _suggDeferred.slice() : [];
      if (!accept) _suggDeferred = [];
      _saveSuggestionsToStorage();
    }
    exitDiffMode(false);
  }

  /** Exit diff mode. Keeps current text with explicit rejects; never reverts. Only Reject all restores old. */
  export function exitDiffMode(discard, { persist = true } = {}) {
    if (!_diffModeActive) return;
    const finalText = _diffReviewText();
    const kind = _reviewKind;
    _diffModeActive = false;
    _reviewKind = 'diff';

    const textarea = document.getElementById('doc-editor-textarea');
    const codeEl = document.getElementById('doc-editor-code');
    const wrap = document.getElementById('doc-editor-wrap');
    if (wrap) wrap.classList.remove('diff-mode', 'suggest-review');

    if (textarea) textarea.value = finalText;

    if (textarea) textarea.readOnly = false;
    if (codeEl) delete codeEl.dataset.hasDiff;

    const toolbar = document.getElementById('doc-diff-toolbar');
    if (toolbar) toolbar.remove();
    document.querySelectorAll('#doc-editor-code .diff-chunk-actions').forEach(el => el.remove());
    _removeSuggestBar();

    _diffOldContent = null;
    _diffNewContent = null;
    _diffChunks = [];
    _diffParts = [];
    _diffUnresolvedCount = 0;

    const diffBtn = document.getElementById('doc-diff-toggle-btn');
    if (diffBtn) diffBtn.classList.remove('active');

    syncHighlighting();
    updateLineNumbers(textarea ? textarea.value : '');
    if (persist) saveDocument({ silent: true });
    _syncHeaderActions();
    if (kind === 'suggest') _afterSuggestReview(discard);
  }

  export function isDiffModeActive() { return _diffModeActive; }

  /** User left a review in place (Esc, preview, compare): close it; a suggestion queue stays
   *  stored and a toast offers it back. Returns the closed review's kind, or null. */
  export function parkReview() {
    if (!_diffModeActive) return null;
    const kind = _reviewKind;
    const docId = _suggDocId;
    const pending = kind === 'suggest' ? _pendingCount() : 0;
    exitDiffMode(true);
    if (pending && docId) {
      uiModule?.showToast?.(`${_plural(pending, 'suggestion')} kept for later`, {
        duration: 8000,
        action: 'Review',
        onAction: () => {
          if (_diffModeActive && _reviewKind === 'diff') exitDiffMode(true);
          _restoreSuggestionsFromStorage(docId);
        },
      });
    }
    return kind;
  }

  /** Suggestion review closed: next round, or park the queue (doc switch, agent edit, Esc). */
  function _afterSuggestReview(discard) {
    if (discard) {
      _saveSuggestionsToStorage();
      _activeSuggestions = [];
      _suggDeferred = [];
      _suggAcceptAll = false;
      const leftPreview = _suggLeftPreview;
      _suggLeftPreview = false;
      if (leftPreview && activeDocId === _suggDocId && mdPreviewWanted()) {
        _setMarkdownPreviewActive(true, { remember: false });
      }
      _suggDocId = null;
      return;
    }
    if (!_activeSuggestions.length || activeDocId !== _suggDocId) { _finishSuggestions(); return; }
    const acceptAll = _suggAcceptAll;
    _showSuggestions();
    if (acceptAll && _reviewKind === 'suggest' && _diffModeActive) _resolveAllChunks(true);
  }

  /** Apply exact suggestion matches to visible editor; save once. */
  function _applySuggestions(suggestions) {
    if (!activeDocId || !docs.has(activeDocId)) return [];
    saveCurrentToMap();
    const doc = docs.get(activeDocId);
    let content = doc.content || '';
    const applied = [];
    for (const sugg of suggestions) {
      if (!sugg.find || content.split(sugg.find).length !== 2) continue;
      content = content.replace(sugg.find, sugg.replace || '');
      applied.push(sugg.id);
    }
    if (!applied.length) {
      uiModule?.showError?.('Suggestion no longer matches the document. Refresh suggestions to review it.');
      return [];
    }
    doc.content = content;
    const textarea = docEditor();
    if (_isRichTextLang(doc.language)) {
      _showRichTextEditor(doc);
    } else if (doc.language === 'email') {
      _showEmailFields(doc, { applyLocalDraft: false, forceHeaderFields: true });
    } else if (textarea) {
      textarea.value = content;
      syncHighlighting();
      _refreshMarkdownPreviewIfVisible(doc.id, content);
      if (_htmlPreviewActive && _isRenderLang(doc.language)) {
        const iframe = document.getElementById('doc-html-preview');
        if (iframe) iframe.srcdoc = _themedRenderSrcdoc(content, doc.language);
      }
    }
    saveDocument({ silent: true });
    return applied;
  }
