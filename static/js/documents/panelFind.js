/** Document editor: in-document find and replace (Ctrl+F / Ctrl+H) for the source textarea and the rich body. */

import { clamp } from '../ui/widgets/placement.js';
import { _emailRichbodyActive, _scheduleEmailRichbodySave, _syncEmailRichbody } from './emailBody.js';
import { docEditor, onEditorSurface } from './editorPort.js';
import { _openDocumentOutline } from './status.js';

  const _richFindAllName = 'doc-find-results';
  const _richFindCurrentName = 'doc-find-current';

  /** Per-open find state: source matches (offsets, or rich range indexes), current index, painted rich ranges. */
  export function _createFindState() {
    return { matches: [], idx: -1, richRanges: [], richFallbackSelection: false };
  }

  function _clearRichFindHighlights(find) {
    try {
      CSS.highlights?.delete(_richFindAllName);
      CSS.highlights?.delete(_richFindCurrentName);
    } catch (_) {}
    if (find.richFallbackSelection) {
      try { window.getSelection()?.removeAllRanges(); } catch (_) {}
      find.richFallbackSelection = false;
    }
    find.richRanges = [];
  }

  function _buildRichFindRanges(rich, query) {
    const nodes = [];
    const walker = document.createTreeWalker(rich, NodeFilter.SHOW_TEXT);
    const blockSelector = 'p,div,h1,h2,h3,h4,h5,h6,li,blockquote,pre,td,th';
    let fullText = '';
    let node;
    let previousNode = null;
    let previousBlock = null;
    while ((node = walker.nextNode())) {
      const value = node.nodeValue || '';
      if (!value) continue;
      const closestBlock = node.parentElement?.closest?.(blockSelector);
      const block = closestBlock && rich.contains(closestBlock) ? closestBlock : rich;
      let startsNewSegment = !!nodes.length && block !== previousBlock;
      if (!startsNewSegment && previousNode) {
        try {
          const between = document.createRange();
          between.setStartAfter(previousNode);
          between.setEndBefore(node);
          startsNewSegment = !!between.cloneContents().querySelector?.('br');
        } catch (_) {}
      }
      if (startsNewSegment) fullText += '\n';
      nodes.push({ node, start: fullText.length, end: fullText.length + value.length });
      fullText += value;
      previousNode = node;
      previousBlock = block;
    }
    if (!query || !fullText) return [];

    const lowerText = fullText.toLocaleLowerCase();
    const lowerQuery = query.toLocaleLowerCase();
    const ranges = [];
    let from = 0;
    while (from <= lowerText.length - lowerQuery.length) {
      const hit = lowerText.indexOf(lowerQuery, from);
      if (hit < 0) break;
      const end = hit + query.length;
      const startPart = nodes.find(part => hit >= part.start && hit < part.end);
      const endPart = nodes.find(part => end > part.start && end <= part.end);
      if (startPart && endPart) {
        const range = document.createRange();
        range.setStart(startPart.node, hit - startPart.start);
        range.setEnd(endPart.node, end - endPart.start);
        ranges.push(range);
      }
      from = hit + Math.max(1, query.length);
    }
    return ranges;
  }

  function _renderRichFindRanges(find, rich, ranges, currentIdx) {
    _clearRichFindHighlights(find);
    find.richRanges = ranges;
    if (!ranges.length) return;
    let painted = false;
    try {
      if (CSS.highlights && typeof Highlight === 'function') {
        CSS.highlights.set(_richFindAllName, new Highlight(...ranges));
        if (ranges[currentIdx]) {
          CSS.highlights.set(_richFindCurrentName, new Highlight(ranges[currentIdx]));
        }
        painted = true;
      }
    } catch (_) {}

    const current = ranges[currentIdx];
    if (!current) return;
    if (!painted) {
      try {
        const selection = window.getSelection();
        selection.removeAllRanges();
        selection.addRange(current);
        find.richFallbackSelection = true;
      } catch (_) {}
    }
    const rect = current.getBoundingClientRect();
    const hostRect = rich.getBoundingClientRect();
    if (rect.top < hostRect.top + 24 || rect.bottom > hostRect.bottom - 24) {
      rich.scrollTop += rect.top - hostRect.top - (hostRect.height / 2) + (rect.height / 2);
    }
  }

  function _setReplaceVisible(visible, focus = false) {
    const bar = document.getElementById('doc-find-bar');
    const row = document.getElementById('doc-replace-row');
    const toggle = document.getElementById('doc-find-replace-toggle');
    if (!bar || !row || !toggle) return;
    row.hidden = !visible;
    bar.classList.toggle('replace-open', visible);
    toggle.classList.toggle('is-active', visible);
    toggle.setAttribute('aria-expanded', visible ? 'true' : 'false');
    toggle.setAttribute('aria-label', visible ? 'Hide replace' : 'Show replace');
    toggle.title = visible ? 'Hide replace' : 'Show replace';
    if (visible && focus) {
      const replacement = document.getElementById('doc-replace-input');
      replacement?.focus();
      replacement?.select();
    }
  }

  export function _openFindBar(find, showReplace = false) {
    const ta = docEditor();
    const bar = document.getElementById('doc-find-bar');
    if (!bar) return;
    bar.style.display = 'flex';
    _setReplaceVisible(showReplace);
    document.body.classList.add('doc-find-active');
    const inp = document.getElementById('doc-find-input');
    if (inp) {
      const rich = _emailRichbodyActive();
      const selection = window.getSelection();
      let selectedText = '';
      if (rich && selection?.rangeCount && rich.contains(selection.getRangeAt(0).commonAncestorContainer)) {
        selectedText = selection.toString();
      } else if (ta.hasFocus()) {
        selectedText = ta.value.slice(ta.selectionStart, ta.selectionEnd);
      }
      selectedText = selectedText.replace(/\s+/g, ' ').trim();
      if (selectedText && selectedText.length <= 120) inp.value = selectedText;
      inp.focus();
      inp.select();
      if (inp.value) _doFind(find, 'first', false);
    }
  }
  function _closeFindBar(find) {
    const ta = docEditor();
    const bar = document.getElementById('doc-find-bar');
    if (bar) bar.style.display = 'none';
    document.body.classList.remove('doc-find-active');
    _clearRichFindHighlights(find);
    find.matches = [];
    find.idx = -1;
    const cnt = document.getElementById('doc-find-count');
    if (cnt) cnt.textContent = '';
    ta.markFind('', [], -1);
    const rich = _emailRichbodyActive();
    if (rich) rich.focus();
    else ta.focus();
  }

  function _replaceAllLiteral(text, query, replacement) {
    if (!query) return { text, count: 0 };
    const lowerText = text.toLocaleLowerCase();
    const lowerQuery = query.toLocaleLowerCase();
    const parts = [];
    let cursor = 0;
    let count = 0;
    while (cursor <= text.length - query.length) {
      const hit = lowerText.indexOf(lowerQuery, cursor);
      if (hit < 0) break;
      parts.push(text.slice(cursor, hit), replacement);
      cursor = hit + query.length;
      count += 1;
    }
    if (!count) return { text, count: 0 };
    parts.push(text.slice(cursor));
    return { text: parts.join(''), count };
  }

  function _replaceFindCurrent(find) {
    const ta = docEditor();
    const query = document.getElementById('doc-find-input')?.value || '';
    const replacementInput = document.getElementById('doc-replace-input');
    if (!query || !replacementInput) return;
    const rich = _emailRichbodyActive();
    if (rich) {
      const ranges = _buildRichFindRanges(rich, query);
      if (!ranges.length) { _doFind(find, 'refresh', false); return; }
      const index = clamp(find.idx, 0, ranges.length - 1);
      const range = ranges[index];
      _clearRichFindHighlights(find);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      rich.focus();
      document.execCommand('insertText', false, replacementInput.value);
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
    } else {
      if (!find.matches.length || find.idx < 0) _doFind(find, 'first', false);
      const match = find.matches[find.idx];
      if (match == null) return;
      ta.replaceRange(match, match + query.length, replacementInput.value);
    }
    _doFind(find, 'refresh', false);
    replacementInput.focus();
  }

  function _replaceFindAll(find) {
    const ta = docEditor();
    const query = document.getElementById('doc-find-input')?.value || '';
    const replacementInput = document.getElementById('doc-replace-input');
    if (!query || !replacementInput) return;
    const replacement = replacementInput.value;
    const rich = _emailRichbodyActive();
    let count = 0;
    if (rich) {
      const clone = rich.cloneNode(true);
      const ranges = _buildRichFindRanges(clone, query);
      count = ranges.length;
      if (count) {
        [...ranges].reverse().forEach(range => {
          range.deleteContents();
          range.insertNode(document.createTextNode(replacement));
        });
        _clearRichFindHighlights(find);
        const selection = window.getSelection();
        const wholeDocument = document.createRange();
        wholeDocument.selectNodeContents(rich);
        selection.removeAllRanges();
        selection.addRange(wholeDocument);
        rich.focus();
        document.execCommand('insertHTML', false, clone.innerHTML);
        _syncEmailRichbody(rich);
        _scheduleEmailRichbodySave();
      }
    } else {
      const result = _replaceAllLiteral(ta.value, query, replacement);
      count = result.count;
      if (count) ta.replaceText(result.text);
    }
    _doFind(find, 'refresh', false);
    const cnt = document.getElementById('doc-find-count');
    if (cnt) cnt.textContent = count ? `${count} replaced` : '0 results';
    replacementInput.focus();
  }

  function _doFind(find, dir, focusTextarea) {
    const ta = docEditor();
    const inp = document.getElementById('doc-find-input');
    const cnt = document.getElementById('doc-find-count');
    if (!inp) return;
    const q = inp.value;
    const rich = _emailRichbodyActive();
    if (!q) {
      find.matches = []; find.idx = -1;
      _clearRichFindHighlights(find);
      if (cnt) cnt.textContent = '';
      ta.markFind('', [], -1);
      return;
    }
    if (rich) {
      const ranges = _buildRichFindRanges(rich, q);
      find.matches = ranges.map((_, index) => index);
      if (!find.matches.length) {
        find.idx = -1;
        if (cnt) cnt.textContent = '0 results';
        _renderRichFindRanges(find, rich, [], -1);
        return;
      }
      if (dir === 'next') {
        find.idx = find.idx < find.matches.length - 1 ? find.idx + 1 : 0;
      } else if (dir === 'prev') {
        find.idx = find.idx > 0 ? find.idx - 1 : find.matches.length - 1;
      } else if (dir === 'refresh') {
        find.idx = clamp(find.idx, 0, find.matches.length - 1);
      } else {
        find.idx = 0;
      }
      if (cnt) cnt.textContent = `${find.idx + 1} / ${find.matches.length}`;
      _renderRichFindRanges(find, rich, ranges, find.idx);
      return;
    }
    const text = ta.value;
    const lq = q.toLowerCase();
    const lt = text.toLowerCase();
    find.matches = [];
    let pos = 0;
    while (true) {
      const i = lt.indexOf(lq, pos);
      if (i < 0) break;
      find.matches.push(i);
      pos = i + Math.max(1, q.length);
    }
    if (find.matches.length === 0) {
      find.idx = -1;
      if (cnt) cnt.textContent = '0 results';
      ta.markFind(q, [], -1);
      return;
    }
    if (dir === 'next') {
      find.idx = find.idx < find.matches.length - 1 ? find.idx + 1 : 0;
    } else if (dir === 'prev') {
      find.idx = find.idx > 0 ? find.idx - 1 : find.matches.length - 1;
    } else if (dir === 'refresh') {
      find.idx = clamp(find.idx, 0, find.matches.length - 1);
    } else {
      find.idx = 0;
    }
    if (cnt) cnt.textContent = `${find.idx + 1} / ${find.matches.length}`;
    const matchPos = find.matches[find.idx];
    ta.setSelectionRange(matchPos, matchPos + q.length);
    ta.reveal(matchPos);
    ta.markFind(q, find.matches, find.idx);
    if (focusTextarea) ta.focus();
  }

  let _offSurface = null;
  export function _wireFindBar(find) {
    _offSurface?.();
    _offSurface = onEditorSurface(() => {
      if (document.getElementById('doc-find-bar')?.style.display !== 'none') _doFind(find, 'refresh', false);
    });
    document.getElementById('doc-find-close')?.addEventListener('click', () => _closeFindBar(find));
    document.getElementById('doc-find-next')?.addEventListener('click', () => _doFind(find, 'next', true));
    document.getElementById('doc-find-prev')?.addEventListener('click', () => _doFind(find, 'prev', true));
    document.getElementById('doc-find-toolbar-btn')?.addEventListener('click', () => _openFindBar(find, false));
    document.getElementById('doc-outline-toolbar-btn')?.addEventListener('click', _openDocumentOutline);
    document.getElementById('doc-find-replace-toggle')?.addEventListener('click', () => {
      const row = document.getElementById('doc-replace-row');
      _setReplaceVisible(Boolean(row?.hidden), Boolean(row?.hidden));
    });
    document.getElementById('doc-replace-current')?.addEventListener('click', () => _replaceFindCurrent(find));
    document.getElementById('doc-replace-all')?.addEventListener('click', () => _replaceFindAll(find));
    document.getElementById('doc-find-input')?.addEventListener('input', () => _doFind(find, 'first', false));
    document.getElementById('doc-find-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.preventDefault(); _closeFindBar(find); }
      else if (e.key === 'Enter') { e.preventDefault(); _doFind(find, e.shiftKey ? 'prev' : 'next', false); }
    });
    document.getElementById('doc-replace-input')?.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.preventDefault(); _closeFindBar(find); }
      else if (e.key === 'Enter') { e.preventDefault(); e.shiftKey ? _replaceFindAll(find) : _replaceFindCurrent(find); }
    });
  }
