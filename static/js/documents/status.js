/** Document editor: save state, undo/redo controls, live stats and the outline menu. */

import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { getDocumentStats } from './stats.js?v=20260831richtexttools91';
import { parseMarkdownOutline } from './outline.js?v=20260831richtexttools91';
import { placeNear, PLACE_MARGIN, clamp } from '../ui/widgets/placement.js';
import { _activeDocLanguage } from './richImages.js';
import { _isRichTextLang, activeDocId, docs } from './state.js';
import { docEditor, setEditorPlaceholder } from './editorPort.js';
  let _docStatsFrame = 0;
  let _docStatsTimer = 0;
  let _docHistoryTimer = 0;
  let _docOutlineTimer = 0;
  const DOC_STATS_LIVE_MAX_CHARS = 50000;
  const DOC_STATS_IDLE_MS = 400;
  let _docOutlineMenu = null;
  let _docOutlineClose = null;

  let _docHistoryStateFrame = 0;

  const _DOC_SAVE_STATE = {
    dirty: { label: 'Unsaved', title: 'Changes are waiting to be saved' },
    saving: { label: 'Saving', title: 'Saving document' },
    saved: { label: 'Saved', title: 'All changes saved' },
    error: { label: 'Save failed', title: 'Document could not be saved' },
    conflict: { label: 'Changed elsewhere', title: 'This document was changed in another place — choose which version to keep' },
  };

  export function _renderDocumentSaveState() {
    const status = document.getElementById('doc-footer-copy-btn');
    if (!status) return;
    const doc = activeDocId && docs.get(activeDocId);
    const state = doc?._saveState || 'saved';
    const meta = _DOC_SAVE_STATE[state] || _DOC_SAVE_STATE.saved;
    status.dataset.saveState = state;
    status.title = `${meta.title} (Ctrl+S)`;
    status.setAttribute('aria-label', meta.label);
    const label = status.querySelector('.doc-save-button-label');
    if (label) label.textContent = meta.label;
  }

  export function _setDocumentSaveState(state, docId = activeDocId) {
    const doc = docId && docs.get(docId);
    if (!doc || !_DOC_SAVE_STATE[state]) return;
    if (doc._saveState === state) return;
    doc._saveState = state;
    if (docId === activeDocId) _renderDocumentSaveState();
  }

  export function _markDocumentDirty(docId = activeDocId) {
    const doc = docId && docs.get(docId);
    if (!doc || doc.language === 'email') return;
    doc._editRevision = (doc._editRevision || 0) + 1;
    _setDocumentSaveState('dirty', docId);
  }

  export function _syncEditorPlaceholder() {
    const lang = (document.getElementById('doc-language-select')?.value || '').toLowerCase();
    const placeholders = {
      '': 'Start typing or paste text to create a document...',
      markdown: 'Write in Markdown...',
      richtext: 'Start writing...',
      email: 'Write your email...',
      csv: 'Enter CSV data...',
      json: 'Enter JSON...',
      yaml: 'Enter YAML...',
      toml: 'Enter TOML...',
      ini: 'Enter INI configuration...',
      html: 'Write HTML...',
      css: 'Write CSS...',
      xml: 'Write XML...',
      svg: 'Write SVG...',
      sql: 'Write SQL...',
    };
    setEditorPlaceholder(placeholders[lang] || `Write ${lang} code...`);
  }

  export function _setDocumentHistoryControlState(undoAvailable, redoAvailable) {
    const undo = document.getElementById('doc-undo-btn');
    const redo = document.getElementById('doc-redo-btn');
    if (undo) {
      undo.disabled = !undoAvailable;
      undo.setAttribute('aria-disabled', undoAvailable ? 'false' : 'true');
    }
    if (redo) {
      redo.disabled = !redoAvailable;
      redo.setAttribute('aria-disabled', redoAvailable ? 'false' : 'true');
    }
  }

  export function _syncDocumentHistoryControlsNow() {
    if (_docHistoryStateFrame) cancelAnimationFrame(_docHistoryStateFrame);
    _docHistoryStateFrame = 0;
    const pdfPane = document.getElementById('doc-pdf-view');
    if (pdfPane && pdfPane.style.display !== 'none') {
      _setDocumentHistoryControlState(true, false);
      return;
    }
    const editor = docEditor();
    _setDocumentHistoryControlState(!!editor?.canUndo(), !!editor?.canRedo());
  }

  export function _scheduleDocumentHistoryControls() {
    if (_docHistoryStateFrame) return;
    if ((docEditor()?.value?.length || 0) > DOC_STATS_LIVE_MAX_CHARS) {
      if (_docHistoryTimer) clearTimeout(_docHistoryTimer);
      _docHistoryTimer = setTimeout(() => { _docHistoryTimer = 0; _syncDocumentHistoryControlsNow(); }, DOC_STATS_IDLE_MS);
      return;
    }
    _docHistoryStateFrame = requestAnimationFrame(_syncDocumentHistoryControlsNow);
  }

  function _normalizeRichStatsText(value) {
    return String(value ?? '')
      .replace(/\u00a0/gu, ' ')
      .replace(/\n{2,}/gu, '\n')
      .replace(/\n$/u, '');
  }

  function _documentStatsSource() {
    const rich = document.getElementById('doc-email-richbody');
    if (rich && rich.style.display !== 'none') {
      const fullText = _normalizeRichStatsText(rich.innerText || rich.textContent || '');
      const selection = window.getSelection?.();
      if (selection && !selection.isCollapsed && selection.rangeCount) {
        const range = selection.getRangeAt(0);
        if (rich.contains(range.commonAncestorContainer)) {
          return { text: _normalizeRichStatsText(selection.toString()), selected: true };
        }
      }
      return { text: fullText, selected: false };
    }

    const textarea = docEditor();
    if (!textarea) return { text: '', selected: false };
    const start = Number(textarea.selectionStart) || 0;
    const end = Number(textarea.selectionEnd) || 0;
    if (end > start) return { text: textarea.value.slice(start, end), selected: true };
    return { text: textarea.value || '', selected: false };
  }

  export function _renderDocumentStats() {
    _docStatsFrame = 0;
    const root = document.getElementById('doc-stats');
    if (!root) return;
    const source = _documentStatsSource();
    const stats = getDocumentStats(source.text);
    const count = root.querySelector('#doc-stats-count');
    const unit = root.querySelector('#doc-stats-unit');
    const scope = root.querySelector('#doc-stats-scope');
    if (count) count.textContent = stats.words >= 10000
      ? new Intl.NumberFormat(undefined, { notation: 'compact' }).format(stats.words)
      : stats.words.toLocaleString();
    if (unit) unit.textContent = source.selected ? ' selected' : ` word${stats.words === 1 ? '' : 's'}`;
    if (scope) scope.textContent = source.selected ? 'Selection' : 'Document';
    const values = {
      'doc-stats-words': stats.words,
      'doc-stats-characters': stats.characters,
      'doc-stats-characters-no-spaces': stats.charactersNoSpaces,
      'doc-stats-lines': stats.lines,
      'doc-stats-reading': stats.readingMinutes ? `${stats.readingMinutes} min` : '0 min',
    };
    for (const [id, value] of Object.entries(values)) {
      const el = root.querySelector(`#${id}`);
      if (el) el.textContent = typeof value === 'number' ? value.toLocaleString() : value;
    }
    const button = root.querySelector('#doc-stats-btn');
    if (button) {
      button.classList.toggle('doc-stats-selected', source.selected);
      button.title = source.selected
        ? `${stats.words.toLocaleString()} words selected`
        : `${stats.words.toLocaleString()} words in document`;
      button.setAttribute('aria-label', button.title);
    }
  }

  export function _scheduleDocumentStats() {
    if (_docStatsFrame) cancelAnimationFrame(_docStatsFrame);
    if (_docStatsTimer) clearTimeout(_docStatsTimer);
    _docStatsTimer = 0;
    const ta = docEditor();
    if ((ta?.value?.length || 0) > DOC_STATS_LIVE_MAX_CHARS) {
      _docStatsFrame = 0;
      _docStatsTimer = setTimeout(() => { _docStatsTimer = 0; _renderDocumentStats(); }, DOC_STATS_IDLE_MS);
      return;
    }
    _docStatsFrame = requestAnimationFrame(_renderDocumentStats);
  }

  export function _documentOutlineSupported() {
    const language = _activeDocLanguage();
    return language === 'markdown' || _isRichTextLang(language);
  }

  export function _documentOutlineEntries() {
    const doc = activeDocId && docs.get(activeDocId);
    if (!doc) return [];
    if (_isRichTextLang(doc.language)) {
      const rich = document.getElementById('doc-email-richbody');
      if (!rich || rich.style.display === 'none') return [];
      return Array.from(rich.querySelectorAll('h1, h2, h3, h4, h5, h6'))
        .map(node => ({
          level: Number(node.tagName.slice(1)) || 1,
          text: (node.textContent || '').replace(/\s+/g, ' ').trim(),
          node,
          mode: 'richtext',
        }))
        .filter(entry => entry.text);
    }
    if (doc.language !== 'markdown') return [];
    const textarea = docEditor();
    const entries = parseMarkdownOutline(textarea?.value || doc.content || '');
    const preview = document.getElementById('doc-md-preview');
    if (preview && preview.style.display !== 'none') {
      const nodes = Array.from(preview.querySelectorAll('h1, h2, h3, h4, h5, h6'));
      entries.forEach((entry, index) => {
        if (nodes[index]) {
          entry.node = nodes[index];
          entry.mode = 'preview';
        }
      });
    }
    return entries;
  }

  function _flashOutlineTarget(element) {
    if (!element) return;
    element.classList.remove('doc-outline-target');
    void element.offsetWidth;
    element.classList.add('doc-outline-target');
    setTimeout(() => element.classList.remove('doc-outline-target'), 1100);
  }

  export function _jumpToDocumentOutlineEntry(entry) {
    if (entry.node?.isConnected) {
      entry.node.scrollIntoView({ behavior: 'smooth', block: 'center' });
      _flashOutlineTarget(entry.node);
      if (entry.mode === 'richtext') {
        const rich = document.getElementById('doc-email-richbody');
        const selection = window.getSelection?.();
        if (rich && selection) {
          const range = document.createRange();
          range.selectNodeContents(entry.node);
          range.collapse(true);
          selection.removeAllRanges();
          selection.addRange(range);
          try { rich.focus({ preventScroll: true }); } catch (_) { rich.focus(); }
        }
      }
      return;
    }

    const textarea = docEditor();
    if (!textarea) return;
    textarea.focus({ preventScroll: true });
    textarea.setSelectionRange(entry.start, entry.end);
    textarea.reveal(entry.start);
    _flashOutlineTarget(document.getElementById('doc-editor-wrap'));
  }

  function _renderDocumentOutlineMenu() {
    const menu = _docOutlineMenu;
    if (!menu) return;
    const entries = _documentOutlineEntries();
    const count = menu.querySelector('.doc-outline-count');
    const list = menu.querySelector('.doc-outline-list');
    if (count) count.textContent = entries.length ? String(entries.length) : '';
    if (!list) return;
    list.replaceChildren();
    if (!entries.length) {
      const empty = document.createElement('div');
      empty.className = 'doc-outline-empty';
      empty.textContent = 'No headings';
      list.appendChild(empty);
      return;
    }
    entries.forEach(entry => {
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'doc-outline-item';
      item.style.paddingLeft = `${7 + clamp(entry.level - 1, 0, 4) * 11}px`;
      item.title = entry.text;
      item.innerHTML = `<span class="doc-outline-level">H${entry.level}</span><span class="doc-outline-label"></span>`;
      item.querySelector('.doc-outline-label').textContent = entry.text;
      item.addEventListener('click', () => {
        _jumpToDocumentOutlineEntry(entry);
        _docOutlineClose?.();
      });
      list.appendChild(item);
    });
  }

  export function _refreshDocumentOutline() {
    const anchor = document.getElementById('doc-outline-toolbar-btn');
    const hasEntries = _documentOutlineSupported() && _documentOutlineEntries().length > 0;
    if (anchor) anchor.style.display = hasEntries ? '' : 'none';
    if (!hasEntries) _closeDocumentOutline();
    if (_docOutlineMenu) _renderDocumentOutlineMenu();
  }

  /** Outline after an edit: at once, or when typing pauses in a long document. */
  export function _scheduleDocumentOutline() {
    clearTimeout(_docOutlineTimer);
    if ((docEditor()?.value.length || 0) <= DOC_STATS_LIVE_MAX_CHARS) { _refreshDocumentOutline(); return; }
    _docOutlineTimer = setTimeout(_refreshDocumentOutline, DOC_STATS_IDLE_MS);
  }

  export function _closeDocumentOutline() {
    if (_docOutlineClose) _docOutlineClose();
  }

  export function _openDocumentOutline() {
    const anchor = document.getElementById('doc-outline-toolbar-btn');
    if (!anchor || !_documentOutlineSupported()) return;
    if (_docOutlineMenu) {
      _closeDocumentOutline();
      return;
    }

    const menu = document.createElement('div');
    menu.id = 'doc-outline-menu';
    menu.className = 'doc-outline-menu';
    menu.setAttribute('role', 'navigation');
    menu.setAttribute('aria-label', 'Document outline');
    menu.tabIndex = -1;
    menu.innerHTML = `
      <div class="doc-outline-header"><span>Outline</span><span class="doc-outline-count"></span></div>
      <div class="doc-outline-list"></div>
    `;
    document.body.appendChild(menu);
    _docOutlineMenu = menu;
    _renderDocumentOutlineMenu();

    menu.style.width = `${clamp(window.innerWidth - 2 * PLACE_MARGIN, 240, 320)}px`;
    placeNear(anchor, menu, { gap: 6 });
    menu.style.zIndex = String(topPortalZ());
    anchor.classList.add('is-active');
    anchor.setAttribute('aria-expanded', 'true');

    const close = bindMenuDismiss(menu, () => {
      menu.remove();
      window.removeEventListener('resize', close);
      window.visualViewport?.removeEventListener('resize', close);
      if (_docOutlineMenu === menu) _docOutlineMenu = null;
      if (_docOutlineClose === close) _docOutlineClose = null;
      anchor.classList.remove('is-active');
      anchor.setAttribute('aria-expanded', 'false');
    }, event => !menu.contains(event.target) && !anchor.contains(event.target));
    _docOutlineClose = close;
    window.addEventListener('resize', close);
    window.visualViewport?.addEventListener('resize', close);
    menu.addEventListener('keydown', event => {
      const items = Array.from(menu.querySelectorAll('.doc-outline-item'));
      if (!items.length) return;
      const current = items.indexOf(document.activeElement);
      let next = current;
      if (event.key === 'ArrowDown') next = Math.min(items.length - 1, current + 1);
      else if (event.key === 'ArrowUp') next = Math.max(0, current < 0 ? 0 : current - 1);
      else if (event.key === 'Home') next = 0;
      else if (event.key === 'End') next = items.length - 1;
      else return;
      event.preventDefault();
      items[next]?.focus();
    });
    const _focusFirst = () => {
      if (_docOutlineMenu !== menu) return;
      if (menu.contains(document.activeElement)) return;
      (menu.querySelector('.doc-outline-item') || menu).focus();
    };
    _focusFirst();
    requestAnimationFrame(_focusFirst);
  }
