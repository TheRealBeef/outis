/** Document editor: links, image alt / caption, tables and Markdown formatting commands. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { safeUrl } from '../ui/widgets/safeUrl.js';
import { clamp } from '../ui/widgets/placement.js';
import { _emailRichbodyActive, _scheduleEmailRichbodySave, _syncEmailRichbody } from './emailBody.js';
import { _deleteRichImage, _replaceRichImage, _replaceRichImageFigure, _selectedRichImage } from './richImages.js';
import { _applyRichLineSpacing, _clearRichSelectionFormatting, _toggleRichChecklist, _toggleRichInlineCode } from './richTools.js';
import { _savedFormatRichRange, _savedFormatTextareaSelection, _setSavedFormatRichRange, _setSavedFormatTextareaSelection } from './state.js';
import { _scheduleDocumentHistoryControls } from './status.js';
import { _RICH_FONT_SIZE_PX, _applyRichDefaultTextColor, _applyRichHighlight } from './toolbar.js';
import { docEditor } from './editorPort.js';

  let _lastMdFormat = { action: null, t: 0 };

  export function _normalizeRichLinkUrl(rawUrl) {
    let url = String(rawUrl || '').trim();
    if (!url) return '';
    // protocol-relative `//host` stays refused (safeUrl); bare domains get https
    if (!/^(?:#|\/|\.\/|\.\.\/)/.test(url) && !/^[a-z][a-z0-9+.-]*:/i.test(url)) url = `https://${url}`;
    return safeUrl(url, { allow: ['http', 'https', 'mailto', 'tel', 'hash', 'relative'] });
  }

  function _promptLink({ text = '', url = '', editing = false } = {}) {
    const btn = (id, label, cls = 'confirm-btn-secondary') => `<button type="button" id="${id}" class="confirm-btn ${cls}">${label}</button>`;
    const dlg = uiModule.styledDialog({
      id: 'doc-link-prompt-overlay', title: editing ? 'Edit link' : 'Insert link',
      className: 'styled-prompt-box', portal: true,
      body: '<input type="text" id="doc-link-text" class="styled-prompt-input" placeholder="Link text (optional)" maxlength="500" />'
        + '<input type="url" id="doc-link-url" class="styled-prompt-input" placeholder="https://example.com" maxlength="2048" style="margin-top:8px;" />',
      foot: (editing ? btn('doc-link-open', 'Open') + btn('doc-link-remove', 'Remove', 'confirm-btn-secondary doc-link-remove-btn') : '')
        + '<span style="flex:1"></span>'
        + btn('doc-link-cancel', 'Cancel')
        + btn('doc-link-ok', editing ? 'Save' : 'Insert', 'confirm-btn-primary'),
      focus: (d) => d.box.querySelector(editing || text ? '#doc-link-url' : '#doc-link-text'),
    });
    const { overlay } = dlg;
    const textEl = overlay.querySelector('#doc-link-text');
    const urlEl = overlay.querySelector('#doc-link-url');
    textEl.value = text;
    urlEl.value = url;
    function submit() {
      const safeUrl = _normalizeRichLinkUrl(urlEl.value);
      if (!safeUrl) {
        urlEl.setAttribute('aria-invalid', 'true');
        urlEl.focus();
        urlEl.select();
        return;
      }
      dlg.close({ action: 'save', url: safeUrl, text: (textEl.value || '').trim() });
    }
    overlay.querySelector('#doc-link-ok').addEventListener('click', submit);
    overlay.querySelector('#doc-link-cancel').addEventListener('click', () => dlg.close(null));
    overlay.querySelector('#doc-link-open')?.addEventListener('click', () => {
      const safeUrl = _normalizeRichLinkUrl(urlEl.value);
      if (!safeUrl) { urlEl.setAttribute('aria-invalid', 'true'); urlEl.focus(); return; }
      dlg.close({ action: 'open', url: safeUrl });
    });
    overlay.querySelector('#doc-link-remove')?.addEventListener('click', () => dlg.close({ action: 'remove' }));
    urlEl.addEventListener('input', () => urlEl.removeAttribute('aria-invalid'));
    urlEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); submit(); } });
    textEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); urlEl.focus(); } });
    if (editing) requestAnimationFrame(() => urlEl.select());
    return dlg.done;
  }

  function _promptImageAlt(defaultAlt = '') {
    return uiModule.styledPrompt('', {
      title: 'Image description', defaultValue: defaultAlt || '', placeholder: 'Describe the image', maxLength: 500,
    });
  }

  function _promptImageCaption(defaultCaption = '') {
    return uiModule.styledPrompt('', {
      title: 'Image caption', defaultValue: defaultCaption || '', placeholder: 'Caption shown below the image', maxLength: 500,
    });
  }

  async function _editRichImageAlt(rich) {
    const image = _selectedRichImage(rich);
    if (!image) {
      uiModule?.showToast?.('Select an image first');
      return;
    }
    const alt = await _promptImageAlt(image.alt || '');
    if (alt === null || !image.isConnected) return;
    const clone = image.cloneNode(true);
    clone.alt = alt;
    _replaceRichImage(rich, image, clone);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
  }

  async function _editRichImageCaption(rich) {
    const image = _selectedRichImage(rich);
    if (!image) {
      uiModule?.showToast?.('Select an image first');
      return;
    }
    const existingFigure = image.closest('figure.richtext-image');
    const existingCaption = existingFigure?.querySelector(':scope > .richtext-image-caption, :scope > figcaption');
    const caption = await _promptImageCaption(existingCaption?.textContent || '');
    if (caption === null || !image.isConnected) return;

    const replacementImage = image.cloneNode(true);
    replacementImage.removeAttribute('data-editor-image-selected');
    let replacement = replacementImage;
    if (caption) {
      const figure = existingFigure?.cloneNode(true) || document.createElement('figure');
      figure.classList.add('richtext-image');
      const clonedImage = figure.querySelector('img');
      if (clonedImage) clonedImage.replaceWith(replacementImage);
      else figure.prepend(replacementImage);
      let captionElement = figure.querySelector(':scope > .richtext-image-caption, :scope > figcaption');
      if (!captionElement || captionElement.tagName === 'FIGCAPTION') {
        const stableCaption = document.createElement('div');
        stableCaption.className = 'richtext-image-caption';
        stableCaption.setAttribute('role', 'note');
        stableCaption.setAttribute('aria-label', 'Image caption');
        stableCaption.setAttribute('contenteditable', 'false');
        if (captionElement) captionElement.replaceWith(stableCaption);
        else figure.appendChild(stableCaption);
        captionElement = stableCaption;
      }
      captionElement.setAttribute('contenteditable', 'false');
      captionElement.textContent = caption;
      replacement = figure;
    }
    _replaceRichImageFigure(rich, image, replacement);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
  }

  export function _applyRichImageAction(rich, action) {
    const image = _selectedRichImage(rich);
    if (!image) {
      uiModule?.showToast?.('Select an image first');
      return false;
    }
    if (action === 'image:delete') {
      _deleteRichImage(rich, image);
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
      return true;
    }

    const clone = image.cloneNode(true);
    if (action.startsWith('image:size:')) {
      Array.from(clone.classList).forEach(name => {
        if (name.startsWith('richtext-image-size-')) clone.classList.remove(name);
      });
      const size = action.slice('image:size:'.length);
      if (size !== 'auto') clone.classList.add(`richtext-image-size-${size}`);
    } else if (action.startsWith('image:align:')) {
      Array.from(clone.classList).forEach(name => {
        if (name.startsWith('richtext-image-align-')) clone.classList.remove(name);
      });
      clone.classList.add(`richtext-image-align-${action.slice('image:align:'.length)}`);
    } else {
      return false;
    }
    _replaceRichImage(rich, image, clone);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
    return true;
  }

  export function _richLinkAtRange(rich, range) {
    if (!rich || !range) return null;
    const closestLink = node => {
      const element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
      const link = element?.closest?.('a[href]');
      return link && rich.contains(link) ? link : null;
    };
    const startLink = closestLink(range.startContainer);
    const endLink = closestLink(range.endContainer);
    return startLink && (!endLink || endLink === startLink) ? startLink : null;
  }

  export function _restoreRichLinkRange(rich, range) {
    if (!range) return;
    try {
      rich.focus();
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    } catch (_) {}
  }

  function _removeRichLink(rich, link) {
    if (!link?.isConnected || !rich.contains(link)) return false;
    const range = document.createRange();
    range.selectNode(link);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    rich.focus();
    return document.execCommand('insertHTML', false, link.innerHTML);
  }

  async function _wysiwygInsertLink(rich) {
    const selObj = window.getSelection();
    let savedRange = null;
    if (selObj && selObj.rangeCount) {
      const r = selObj.getRangeAt(0);
      if (rich.contains(r.commonAncestorContainer)) savedRange = r.cloneRange();
    }
    const existingLink = _richLinkAtRange(rich, savedRange);
    if (existingLink) {
      savedRange = document.createRange();
      savedRange.selectNode(existingLink);
    }
    const selText = existingLink?.textContent || (savedRange ? savedRange.toString() : '');
    let res;
    try {
      res = await _promptLink({
        text: selText,
        url: existingLink?.getAttribute('href') || '',
        editing: !!existingLink,
      });
    } catch (_) { res = null; }
    if (!res) { _restoreRichLinkRange(rich, savedRange); return; }
    if (res.action === 'open') {
      window.open(res.url, '_blank', 'noopener,noreferrer');
      _restoreRichLinkRange(rich, savedRange);
      return;
    }

    if (!savedRange) {
      savedRange = document.createRange();
      savedRange.selectNodeContents(rich);
      savedRange.collapse(false);
    }

    const replacementRange = savedRange.cloneRange();
    if (existingLink?.isConnected) replacementRange.selectNode(existingLink);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(replacementRange);
    rich.focus();

    if (res.action === 'remove') {
      if (!_removeRichLink(rich, existingLink)) return;
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
      rich._syncActive?.();
      return;
    }

    const url = _normalizeRichLinkUrl(res.url);
    if (!url) { _restoreRichLinkRange(rich, savedRange); return; }
    const linkText = (res.text || '').trim() || selText || url;
    const a = document.createElement('a');
    a.setAttribute('href', url);
    a.setAttribute('rel', 'noopener noreferrer');
    const preserveContents = existingLink
      ? linkText === (existingLink.textContent || '')
      : !!savedRange && linkText === selText;
    if (preserveContents) {
      const contents = existingLink
        ? existingLink.cloneNode(true)
        : savedRange.cloneContents();
      if (existingLink) a.append(...Array.from(contents.childNodes));
      else a.appendChild(contents);
    } else {
      a.textContent = linkText;
    }
    const token = `doc-link-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    a.dataset.editorLinkToken = token;
    if (!document.execCommand('insertHTML', false, a.outerHTML)) {
      _restoreRichLinkRange(rich, savedRange);
      return;
    }
    const inserted = rich.querySelector(`[data-editor-link-token="${token}"]`);
    if (!inserted) return;
    inserted.removeAttribute('data-editor-link-token');
    const after = document.createRange();
    after.setStartAfter(inserted);
    after.collapse(true);
    rich.focus();
    const s = window.getSelection();
    s.removeAllRanges();
    s.addRange(after);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
    rich._syncActive?.();
  }

  export function _richSelectionCell(rich) {
    const selection = window.getSelection();
    if (!selection?.rangeCount) return null;
    const range = selection.getRangeAt(0);
    if (!rich.contains(range.commonAncestorContainer)) return null;
    const node = range.startContainer;
    const element = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    const cell = element?.closest?.('td, th');
    return cell && rich.contains(cell) ? cell : null;
  }

  export function _focusRichTableCell(rich, cell) {
    if (!cell) return;
    rich.focus();
    const range = document.createRange();
    range.selectNodeContents(cell);
    range.collapse(true);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  function _replaceRichTableCellTag(cell, tagName) {
    if (!cell || cell.tagName.toLowerCase() === tagName) return cell;
    const replacement = document.createElement(tagName);
    for (const attr of Array.from(cell.attributes)) {
      replacement.setAttribute(attr.name, attr.value);
    }
    replacement.innerHTML = cell.innerHTML;
    cell.replaceWith(replacement);
    return replacement;
  }

  function _richTableHeaderModes(table) {
    const firstRow = table?.rows?.[0];
    return {
      headerRow: !!firstRow?.cells?.length && Array.from(firstRow.cells).every(item => item.tagName === 'TH'),
      headerColumn: !!table?.rows?.length && Array.from(table.rows).every(row => row.cells[0]?.tagName === 'TH'),
    };
  }

  function _applyRichTableHeaderModes(table, { headerRow, headerColumn }) {
    Array.from(table?.rows || []).forEach((row, rowIndex) => {
      Array.from(row.cells).forEach((cell, columnIndex) => {
        const shouldBeHeader = (headerRow && rowIndex === 0) || (headerColumn && columnIndex === 0);
        _replaceRichTableCellTag(cell, shouldBeHeader ? 'th' : 'td');
      });
    });
  }

  function _replaceRichTable(rich, original, replacement, targetRow = 0, targetCell = 0) {
    const token = `doc-table-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    if (replacement) replacement.dataset.editorTableToken = token;
    const range = document.createRange();
    range.selectNode(original);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    const html = replacement ? replacement.outerHTML : '<p><br></p>';
    const applied = document.execCommand('insertHTML', false, html);
    if (!applied) return false;
    if (!replacement) {
      rich.focus();
      return true;
    }
    const inserted = rich.querySelector(`[data-editor-table-token="${token}"]`);
    if (!inserted) return false;
    inserted.removeAttribute('data-editor-table-token');
    const row = inserted.rows[clamp(targetRow, 0, inserted.rows.length - 1)];
    const cell = row?.cells[clamp(targetCell, 0, row.cells.length - 1)];
    _focusRichTableCell(rich, cell);
    return true;
  }

  export function _appendRichTableRow(rich, original) {
    if (!original?.rows?.length) return false;
    const clone = original.cloneNode(true);
    const headerModes = _richTableHeaderModes(clone);
    const lastRow = clone.rows[clone.rows.length - 1];
    const columnCount = Math.max(1, lastRow?.cells.length || 1);
    const row = clone.insertRow(-1);
    for (let index = 0; index < columnCount; index++) {
      row.insertCell(-1).innerHTML = '<br>';
    }
    _applyRichTableHeaderModes(clone, headerModes);
    return _replaceRichTable(rich, original, clone, clone.rows.length - 1, 0);
  }

  function _insertRichTable(rich, rows, columns) {
    const table = document.createElement('table');
    const tbody = document.createElement('tbody');
    table.appendChild(tbody);
    for (let rowIndex = 0; rowIndex < rows; rowIndex++) {
      const row = document.createElement('tr');
      for (let columnIndex = 0; columnIndex < columns; columnIndex++) {
        const cell = document.createElement(rowIndex === 0 ? 'th' : 'td');
        cell.innerHTML = '<br>';
        row.appendChild(cell);
      }
      tbody.appendChild(row);
    }
    const token = `doc-table-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    table.dataset.editorTableToken = token;
    document.execCommand('insertHTML', false, table.outerHTML + '<p><br></p>');
    const inserted = rich.querySelector(`[data-editor-table-token="${token}"]`);
    if (!inserted) return;
    inserted.removeAttribute('data-editor-table-token');
    _focusRichTableCell(rich, inserted.rows[0]?.cells[0]);
  }

  function _richTableCellHasContent(cell) {
    return !!cell?.textContent?.trim() || !!cell?.querySelector?.('img, table, hr');
  }

  export function _richTableCanMergeRight(cell) {
    const right = cell?.nextElementSibling;
    return !!right && right.matches('td, th') && cell.rowSpan === right.rowSpan;
  }

  export function _richTableCanSplitCell(cell) {
    return !!cell && cell.colSpan > 1;
  }

  function _mergeRichTableCellRight(cell) {
    if (!_richTableCanMergeRight(cell)) return false;
    const right = cell.nextElementSibling;
    const leftHasContent = _richTableCellHasContent(cell);
    const rightHasContent = _richTableCellHasContent(right);
    if (!leftHasContent) cell.innerHTML = '';
    if (leftHasContent && rightHasContent) cell.appendChild(document.createElement('br'));
    if (rightHasContent) cell.append(...Array.from(right.childNodes));
    if (!leftHasContent && !rightHasContent) cell.innerHTML = '<br>';
    cell.colSpan += right.colSpan;
    right.remove();
    return true;
  }

  function _splitRichTableCell(cell) {
    if (!_richTableCanSplitCell(cell)) return false;
    const span = cell.colSpan;
    const segments = Array.from({ length: span }, () => document.createDocumentFragment());
    let segmentIndex = 0;
    Array.from(cell.childNodes).forEach(node => {
      if (node.nodeType === Node.ELEMENT_NODE && node.tagName === 'BR' && segmentIndex < span - 1) {
        segmentIndex += 1;
        return;
      }
      segments[segmentIndex].appendChild(node);
    });
    const tagName = cell.tagName.toLowerCase();
    const rowSpan = cell.rowSpan;
    cell.colSpan = 1;
    cell.innerHTML = '';
    cell.appendChild(segments[0]);
    if (!_richTableCellHasContent(cell)) cell.innerHTML = '<br>';
    let previous = cell;
    for (let index = 1; index < span; index++) {
      const created = document.createElement(tagName);
      created.rowSpan = rowSpan;
      created.appendChild(segments[index]);
      if (!_richTableCellHasContent(created)) created.innerHTML = '<br>';
      previous.after(created);
      previous = created;
    }
    return true;
  }

  function _applyRichTableAction(rich, action) {
    const insert = action.match(/^table:insert:(\d+):(\d+)$/);
    if (insert) {
      _insertRichTable(rich, Number(insert[1]), Number(insert[2]));
      return true;
    }

    const cell = _richSelectionCell(rich);
    if (!cell) {
      uiModule?.showToast?.('Place the cursor inside a table first');
      return false;
    }
    const original = cell.closest('table');
    const clone = original.cloneNode(true);
    const headerModes = _richTableHeaderModes(clone);
    const rowIndex = cell.parentElement.rowIndex;
    const cellIndex = cell.cellIndex;
    let targetRow = rowIndex;
    let targetCell = cellIndex;

    if (action === 'table:row-above' || action === 'table:row-below') {
      const insertAt = rowIndex + (action.endsWith('below') ? 1 : 0);
      const sourceRow = clone.rows[Math.min(rowIndex, clone.rows.length - 1)];
      const row = clone.insertRow(insertAt);
      const columnCount = Math.max(1, sourceRow?.cells.length || 1);
      for (let i = 0; i < columnCount; i++) {
        const newCell = document.createElement('td');
        newCell.innerHTML = '<br>';
        row.appendChild(newCell);
      }
      targetRow = insertAt;
      targetCell = Math.min(cellIndex, columnCount - 1);
    } else if (action === 'table:toggle-header-row') {
      headerModes.headerRow = !headerModes.headerRow;
    } else if (action === 'table:toggle-header-column') {
      headerModes.headerColumn = !headerModes.headerColumn;
    } else if (action === 'table:merge-right') {
      const target = clone.rows[rowIndex]?.cells[cellIndex];
      if (!_mergeRichTableCellRight(target)) return false;
    } else if (action === 'table:split-cell') {
      const target = clone.rows[rowIndex]?.cells[cellIndex];
      if (!_splitRichTableCell(target)) return false;
    } else if (action.startsWith('table:cell-align:')) {
      const alignment = action.slice('table:cell-align:'.length);
      if (!['top', 'middle', 'bottom'].includes(alignment)) return false;
      const target = clone.rows[rowIndex]?.cells[cellIndex];
      if (!target) return false;
      if (alignment === 'top') target.style.removeProperty('vertical-align');
      else target.style.verticalAlign = alignment;
      if (!target.getAttribute('style')) target.removeAttribute('style');
    } else if (action === 'table:column-left' || action === 'table:column-right') {
      const insertAt = cellIndex + (action.endsWith('right') ? 1 : 0);
      Array.from(clone.rows).forEach(row => {
        const reference = row.cells[insertAt] || null;
        const newCell = document.createElement('td');
        newCell.innerHTML = '<br>';
        row.insertBefore(newCell, reference);
      });
      targetCell = insertAt;
    } else if (action === 'table:delete-row') {
      if (clone.rows.length <= 1) {
        _replaceRichTable(rich, original, null);
        return true;
      }
      clone.deleteRow(rowIndex);
      targetRow = Math.min(rowIndex, clone.rows.length - 1);
      targetCell = Math.min(cellIndex, clone.rows[targetRow].cells.length - 1);
    } else if (action === 'table:delete-column') {
      const rowLengths = Array.from(clone.rows).map(row => row.cells.length);
      const maxColumns = rowLengths.length ? Math.max(...rowLengths) : 0;
      if (maxColumns <= 1) {
        _replaceRichTable(rich, original, null);
        return true;
      }
      Array.from(clone.rows).forEach(row => {
        if (row.cells[cellIndex]) row.deleteCell(cellIndex);
      });
      targetCell = clamp(cellIndex, 0, maxColumns - 2);
    } else if (action === 'table:delete') {
      _replaceRichTable(rich, original, null);
      return true;
    } else {
      return false;
    }

    _applyRichTableHeaderModes(clone, headerModes);
    return _replaceRichTable(rich, original, clone, targetRow, targetCell);
  }

  function _insertRichPageBreak(rich) {
    const token = `doc-page-break-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const html = `<hr class="richtext-page-break" data-editor-page-break-token="${token}"><p><br></p>`;
    if (!document.execCommand('insertHTML', false, html)) return false;
    const pageBreak = rich.querySelector(`[data-editor-page-break-token="${token}"]`);
    if (!pageBreak) return false;
    pageBreak.removeAttribute('data-editor-page-break-token');
    pageBreak.setAttribute('title', 'Page break');
    const next = pageBreak.nextElementSibling;
    const range = document.createRange();
    if (next) {
      range.selectNodeContents(next);
      range.collapse(true);
    } else {
      range.setStartAfter(pageBreak);
      range.collapse(true);
    }
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    return true;
  }

  function _applyRichPixelFontSize(rich, pixels) {
    const size = clamp(Math.round(Number(pixels) || 16), 8, 96);
    document.execCommand('styleWithCSS', false, true);
    document.execCommand('fontSize', false, '7');
    const selection = window.getSelection();
    const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
    if (!range || !rich.contains(range.commonAncestorContainer)) return;
    rich.querySelectorAll('font[size="7"]').forEach(font => {
      try {
        if (!range.intersectsNode(font)) return;
        const span = document.createElement('span');
        span.style.fontSize = `${size}px`;
        span.append(...Array.from(font.childNodes));
        font.replaceWith(span);
      } catch (_) {}
    });
  }

  function _applyRichFontFamily(rich, family) {
    const name = String(family || '').trim();
    if (!rich || !name) return;
    const selection = window.getSelection();
    const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
    if (!range || !rich.contains(range.commonAncestorContainer)) return;

    if (range.collapsed) {
      document.execCommand('styleWithCSS', false, true);
      document.execCommand('fontName', false, name);
      return;
    }

    const span = document.createElement('span');
    span.style.fontFamily = name;
    span.appendChild(range.extractContents());
    range.insertNode(span);
    range.selectNodeContents(span);
    selection.removeAllRanges();
    selection.addRange(range);
  }

  export function applyMdFormat(action) {
    const _now = Date.now();
    const isPaletteAction = action.startsWith('highlight:') || action.startsWith('forecolor:');
    if (!isPaletteAction && _lastMdFormat.action === action && _now - _lastMdFormat.t < 120) return;
    _lastMdFormat = { action, t: _now };
    const _rich = _emailRichbodyActive();
    if (_rich) {
      let _richFormatRange = null;
      const _selection = window.getSelection?.();
      const _range = _savedFormatRichRange || (_selection?.rangeCount ? _selection.getRangeAt(0) : null);
      if (_range && !_range.collapsed && _rich.contains(_range.commonAncestorContainer)) {
        _richFormatRange = _range.cloneRange();
      }
      _setSavedFormatRichRange(null);
      _rich.focus();
      if (_richFormatRange && _selection) {
        try {
          _selection.removeAllRanges();
          _selection.addRange(_richFormatRange.cloneRange());
        } catch (_) {}
      }
      if (action === 'link') {
        const selection = window.getSelection();
        const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
        const existingLink = _richLinkAtRange(_rich, range);
        if (existingLink) {
          if (!_removeRichLink(_rich, existingLink)) return;
          _syncEmailRichbody(_rich);
          _scheduleEmailRichbodySave();
          _rich._syncActive?.();
          return;
        }
        _wysiwygInsertLink(_rich);
        return;
      }
      if (action === 'removeformat') {
        if (_clearRichSelectionFormatting(_rich)) {
          _syncEmailRichbody(_rich);
          _scheduleEmailRichbodySave();
          _rich._syncActive?.();
          return;
        }
        document.execCommand('removeFormat');
        _applyRichPixelFontSize(_rich, _RICH_FONT_SIZE_PX[3]);
        document.execCommand('unlink');
        document.execCommand('formatBlock', false, 'p');
        _syncEmailRichbody(_rich);
        _scheduleEmailRichbodySave();
        _rich._syncActive?.();
        return;
      }
      if (action === 'image:alt') { _editRichImageAlt(_rich); return; }
      if (action === 'image:caption') { _editRichImageCaption(_rich); return; }
      const _cmd = {
        bold: 'bold', italic: 'italic', underline: 'underline', strike: 'strikeThrough',
        superscript: 'superscript', subscript: 'subscript',
        ul: 'insertUnorderedList', ol: 'insertOrderedList',
        indent: 'indent', outdent: 'outdent', alignleft: 'justifyLeft',
        aligncenter: 'justifyCenter', alignright: 'justifyRight', alignjustify: 'justifyFull',
        removeformat: 'removeFormat',
      };
      try {
        if (_cmd[action]) {
          document.execCommand(_cmd[action]);
          if (action === 'removeformat') document.execCommand('unlink');
        } else if (action === 'unlink') {
          const selection = window.getSelection();
          const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
          if (!_removeRichLink(_rich, _richLinkAtRange(_rich, range))) return;
        } else if (action.startsWith('forecolor:')) {
          const requestedColor = action.slice('forecolor:'.length);
          const color = requestedColor === 'default' || requestedColor === 'theme-fg'
            ? 'var(--fg)'
            : requestedColor === 'theme-bg'
              ? getComputedStyle(_rich).getPropertyValue('--bg').trim()
              : requestedColor;
          if (requestedColor === 'default') _applyRichDefaultTextColor(_rich);
          else document.execCommand('foreColor', false, color);
        } else if (action.startsWith('highlight:')) {
          const color = action.slice('highlight:'.length);
          _applyRichHighlight(_rich, color, _richFormatRange);
        } else if (action.startsWith('fontname:')) {
          _applyRichFontFamily(_rich, action.slice('fontname:'.length));
        } else if (action.startsWith('fontsize:')) {
          const value = action.slice('fontsize:'.length);
          if (/^\d+(?:\.\d+)?px$/.test(value)) _applyRichPixelFontSize(_rich, parseFloat(value));
          else document.execCommand('fontSize', false, value);
        } else if (action === 'check') {
          if (!_toggleRichChecklist(_rich)) return;
        } else if (action.startsWith('image:')) {
          if (!_applyRichImageAction(_rich, action)) return;
        } else if (action.startsWith('table:')) {
          if (!_applyRichTableAction(_rich, action)) return;
        } else if (action.startsWith('linespacing:')) {
          if (!_applyRichLineSpacing(_rich, action.slice('linespacing:'.length))) return;
        } else if (action.startsWith('separator:')) {
          const style = action.slice('separator:'.length);
          const border = style === 'double' ? '3px double currentColor' : `1px ${style} currentColor`;
          const token = `doc-separator-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
          document.execCommand('insertHTML', false,
            `<hr class="richtext-separator" data-editor-separator-token="${token}" style="border:0;border-top:${border};margin:1em 0;" /><p data-editor-separator-caret="${token}"><br></p>`);
          const nextParagraph = _rich.querySelector(`[data-editor-separator-caret="${token}"]`);
          if (nextParagraph) {
            nextParagraph.removeAttribute('data-editor-separator-caret');
            const caretRange = document.createRange();
            caretRange.selectNodeContents(nextParagraph);
            caretRange.collapse(true);
            const caretSelection = window.getSelection();
            caretSelection?.removeAllRanges();
            caretSelection?.addRange(caretRange);
          }
          _rich.querySelector(`[data-editor-separator-token="${token}"]`)?.removeAttribute('data-editor-separator-token');
        } else if (action === 'pagebreak') {
          if (!_insertRichPageBreak(_rich)) return;
        } else if (action === 'paragraph') {
          document.execCommand('formatBlock', false, 'p');
        } else if (/^h[1-6]$/.test(action)) {
          const cur = _currentBlockTag(_rich);
          document.execCommand('formatBlock', false, (cur === action) ? 'p' : action);
        } else if (action === 'code') {
          if (!_toggleRichInlineCode(_rich)) return;
        } else if (action === 'codeblock') {
          const cur = _currentBlockTag(_rich);
          document.execCommand('formatBlock', false, (cur === 'pre') ? 'div' : 'pre');
        } else if (action === 'quote') {
          const cur = _currentBlockTag(_rich);
          document.execCommand('formatBlock', false, (cur === 'blockquote') ? 'div' : 'blockquote');
        }
      } catch (_) {}
      _syncEmailRichbody(_rich);
      _scheduleEmailRichbodySave();
      _scheduleDocumentHistoryControls();
      if (_rich._syncActive) _rich._syncActive();
      return;
    }
    const ta = docEditor();
    if (!ta) return;
    if (_savedFormatTextareaSelection && ta.selectionStart === ta.selectionEnd) {
      ta.selectionStart = _savedFormatTextareaSelection.start;
      ta.selectionEnd = _savedFormatTextareaSelection.end;
    }
    _setSavedFormatTextareaSelection(null);
    const start = ta.selectionStart;
    const end = ta.selectionEnd;
    const val = ta.value;
    const sel = val.substring(start, end);
    const before = val.substring(0, start);
    const after = val.substring(end);

    const wrapMarks = { bold: '**', italic: '*', strike: '~~', code: '`' };
    if (wrapMarks[action]) {
      const m = wrapMarks[action];
      _applyWrapToggle(ta, before, sel, after, start, end, m, action);
      return;
    }

    if (action === 'ol') {
      _applyOrderedList(ta, start, end);
      return;
    }

    if (action === 'paragraph' || /^h[1-6]$/.test(action)) {
      _applyHeadingToggle(ta, start, {
        paragraph: '', h1: '# ', h2: '## ', h3: '### ', h4: '#### ', h5: '##### ', h6: '###### ',
      }[action]);
      return;
    }

    const prefixMap = { quote: '> ', ul: '- ', check: '- [ ] ' };
    if (prefixMap[action]) {
      _applyLinePrefixToggle(ta, start, end, prefixMap[action]);
      return;
    }

    let insert = '';
    let sS = start, sE = start;
    switch (action) {
      case 'link':
        if (sel) {
          insert = `[${sel}](url)`;
          sS = start + 1; sE = start + 1 + sel.length;
        } else {
          insert = '[text](url)';
          sS = start + 1; sE = start + 5;
        }
        break;
      case 'codeblock': {
        const linesBefore = val.substring(0, start).split('\n');
        const linesAfter = val.substring(end).split('\n');
        let openIdx = -1;
        for (let i = linesBefore.length - 1; i >= 0; i--) {
          if (/^```/.test(linesBefore[i].trimEnd())) { openIdx = i; break; }
        }
        let closeIdx = -1;
        for (let i = 0; i < linesAfter.length; i++) {
          if (/^```\s*$/.test(linesAfter[i].trimEnd())) { closeIdx = i; break; }
        }
        if (openIdx >= 0 && closeIdx >= 0) {
          const openLineStart = linesBefore.slice(0, openIdx).join('\n').length + (openIdx > 0 ? 1 : 0);
          const openLineEnd = openLineStart + linesBefore[openIdx].length + 1;
          const closeLineStart = end + linesAfter.slice(0, closeIdx).join('\n').length + (closeIdx > 0 ? 1 : 0);
          const closeLineEnd = closeLineStart + linesAfter[closeIdx].length + (closeIdx < linesAfter.length - 1 ? 1 : 0);
          ta.replaceRange(closeLineStart, closeLineEnd, '');
          ta.replaceRange(openLineStart, openLineEnd, '');
          const inner = val.substring(openLineEnd, closeLineStart);
          ta.selectionStart = openLineStart;
          ta.selectionEnd = openLineStart + inner.length;
          return;
        }
        const nl = before.length > 0 && !before.endsWith('\n') ? '\n' : '';
        insert = nl + '```\n' + (sel || '') + '\n```\n';
        sS = start + nl.length + 4;
        sE = sS + (sel ? sel.length : 0);
        break;
      }
      case 'hr': {
        const nl = before.length > 0 && !before.endsWith('\n') ? '\n' : '';
        insert = `${nl}---\n`;
        sE = sS = start + insert.length;
        break;
      }
      default: return;
    }
    ta.replaceRange(start, end, insert);
    ta.selectionStart = sS;
    ta.selectionEnd = sE;
  }

  /** Toggle inline wrap markers (**, *, ~~, `). */
  function _applyWrapToggle(ta, before, sel, after, start, end, mark, action) {
    const mLen = mark.length;

    if (sel.startsWith(mark) && sel.endsWith(mark) && sel.length > mLen * 2) {
      const inner = sel.slice(mLen, -mLen);
      ta.replaceRange(start, end, inner);
      ta.selectionStart = start;
      ta.selectionEnd = start + inner.length;
      return;
    }

    if (before.endsWith(mark) && after.startsWith(mark)) {
      ta.replaceRange(start - mLen, end + mLen, sel);
      ta.selectionStart = start - mLen;
      ta.selectionEnd = end - mLen;
      return;
    }

    const inner = sel;
    const wrapped = mark + inner + mark;
    ta.replaceRange(start, end, wrapped);
    ta.selectionStart = start + mLen;
    ta.selectionEnd = start + mLen + inner.length;
  }

  export function _currentBlockTag(root) {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return '';
    let node = sel.getRangeAt(0).startContainer;
    if (node.nodeType === 3) node = node.parentNode;
    while (node && node !== root) {
      const tag = node.tagName && node.tagName.toLowerCase();
      if (tag && /^(h1|h2|h3|h4|h5|h6|p|div|pre|blockquote|li)$/.test(tag)) return tag;
      node = node.parentNode;
    }
    return '';
  }

  function _applyHeadingToggle(ta, caret, prefix) {
    const val = ta.value;
    const lineStart = val.lastIndexOf('\n', caret - 1) + 1;
    const nlIdx = val.indexOf('\n', caret);
    const lineEnd = nlIdx === -1 ? val.length : nlIdx;
    const line = val.substring(lineStart, lineEnd);
    const m = line.match(/^(#{1,6}) /);
    let newLine;
    if (!prefix) {
      newLine = line.replace(/^#{1,6} /, '');
    } else if (m && m[1].length === prefix.trim().length) {
      newLine = line.slice(m[0].length);
    } else if (m) {
      newLine = prefix + line.slice(m[0].length);
    } else {
      newLine = prefix + line;
    }
    ta.replaceRange(lineStart, lineEnd, newLine);
    const delta = newLine.length - line.length;
    const pos = Math.max(lineStart, caret + delta);
    ta.selectionStart = ta.selectionEnd = pos;
    ta.focus();
  }

  function _applyLinePrefixToggle(ta, start, end, prefix) {
    const val = ta.value;
    const sel = val.substring(start, end);
    const lineStart = val.lastIndexOf('\n', start - 1) + 1;

    if (sel) {
      const lines = sel.split('\n');
      const nonEmpty = lines.filter(l => l.trim());
      const allPrefixed = nonEmpty.length > 0 && nonEmpty.every(l => l.startsWith(prefix));
      const result = allPrefixed
        ? lines.map(l => l.startsWith(prefix) ? l.slice(prefix.length) : l).join('\n')
        : lines.map(l => l.trim() ? prefix + l : l).join('\n');
      ta.replaceRange(start, end, result);
      ta.selectionStart = start;
      ta.selectionEnd = start + result.length;
    } else {
      const lineBefore = val.substring(lineStart, start);

      if (lineBefore.startsWith(prefix)) {
        ta.replaceRange(lineStart, lineStart + prefix.length, '');
      } else {
        ta.replaceRange(lineStart, lineStart, prefix);
      }
    }
  }

  /** Toggle ordered list with incrementing numbers. */
  function _applyOrderedList(ta, start, end) {
    const val = ta.value;
    const sel = val.substring(start, end);
    const lineStart = val.lastIndexOf('\n', start - 1) + 1;

    if (sel) {
      const lines = sel.split('\n');
      const nonEmpty = lines.filter(l => l.trim());
      const allNumbered = nonEmpty.length > 0 && nonEmpty.every(l => /^\d+\.\s/.test(l));
      const result = allNumbered
        ? lines.map(l => l.replace(/^\d+\.\s/, '')).join('\n')
        : (() => { let n = 0; return lines.map(l => l.trim() ? `${++n}. ${l}` : l).join('\n'); })();
      ta.replaceRange(start, end, result);
      ta.selectionStart = start;
      ta.selectionEnd = start + result.length;
    } else {
      const lineBefore = val.substring(lineStart, start);
      if (/^\d+\.\s/.test(lineBefore)) {
        const prefixLen = lineBefore.match(/^\d+\.\s/)[0].length;
        ta.replaceRange(lineStart, lineStart + prefixLen, '');
      } else {
        const prevText = val.substring(0, lineStart);
        const prevMatch = prevText.match(/(\d+)\.\s[^\n]*\n$/);
        const num = prevMatch ? parseInt(prevMatch[1]) + 1 : 1;
        ta.replaceRange(lineStart, lineStart, `${num}. `);
      }
    }
  }
