/** Document editor: fullscreen, Markdown / DOCX / CSV / HTML previews and linked documents. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import markdownModule from '../ui/widgets/markdown.js';
import { openDocumentInLibrary } from './library.js?v=20261027b9';
import { prepareDocLinks, fillDocLinkSlots, linkifyDocLinks } from './docLinks.js';
import { errorState, renderLoading } from '../ui/widgets/panelStates.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _escHtml, esc } from '../ui/widgets/escape.js';
import { detailText } from '../ui/boot/http.js';
import { _libraryHostBackLabel, _libraryHostEl, _libraryHostOnLeave, _paneHost, _syncHeaderActions, openInLibraryHost } from './chrome.js';
import { loadDocument } from './crud.js';
import { _syncRichEmptyImport } from './emailBody.js';
import { saveDocument } from './save.js';
import { API_BASE, _htmlPreviewActive, _isDocxLang, _isRichTextLang, _setHtmlPreviewActive, activeDocId, docs } from './state.js';
import { _documentOutlineEntries, _jumpToDocumentOutlineEntry } from './status.js';
import { _refreshMarkdownPreviewIfVisible } from './stream.js';
import { parkReview } from './suggestions.js';
import { renderTabs, switchToDoc } from './tabs.js';
import { docEditor, setMdEditorMode, setMdPreviewWanted } from './editorPort.js';
import { syncHighlighting } from './sourceView.js';

  export function toggleFullscreen() {
    const pane = document.getElementById('doc-editor-pane');
    const container = document.getElementById('chat-container');
    if (!pane) return;
    if (pane.classList.contains('doc-windowed') && window.toolWindows?.toggleFullscreen) {
      window.toolWindows.toggleFullscreen(pane);
      return;
    }

    const tabBar = document.getElementById('doc-tab-bar');
    if (tabBar) {
      tabBar.style.visibility = 'hidden';
      clearTimeout(tabBar._fsHideTimer);
      tabBar._fsHideTimer = setTimeout(() => {
        tabBar.style.visibility = '';
      }, 100);
    }

    if (pane.classList.contains('doc-fullscreen')) {
      pane.classList.remove('doc-fullscreen');
      if (container) container.style.display = '';
    } else {
      pane.classList.add('doc-fullscreen');
      if (container) container.style.display = 'none';
    }
    const mdToolbar = document.getElementById('doc-md-toolbar');
    if (mdToolbar?._syncOverflow) requestAnimationFrame(mdToolbar._syncOverflow);
  }

  function _installMarkdownPreviewEditButton(preview) {
    if (!preview || preview.querySelector('.doc-preview-hover-edit')) return;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'doc-preview-hover-edit';
    button.title = 'Edit document';
    button.setAttribute('aria-label', 'Edit document');
    button.innerHTML = svgIcon('square-pen', { size: 13 }) + '<span>Edit</span>';
    button.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      _setMarkdownPreviewActive(false, { remember: true });
      requestAnimationFrame(() => docEditor()?.focus());
    });
    preview.prepend(button);
  }

  export function _setMarkdownPreviewActive(active, { remember = true } = {}) {
    const preview = document.getElementById('doc-md-preview');
    const wrap = document.getElementById('doc-editor-wrap');
    const textarea = docEditor();
    const emptyImport = document.getElementById('doc-rich-empty-import');
    if (!preview || !wrap || !textarea) return;

    if (active) {
      parkReview();
      if (emptyImport) emptyImport.style.display = 'none';
      const md = textarea.value || '';
      const richMode = _isRichTextLang(document.getElementById('doc-language-select')?.value || '');
      let _docLinkRaws = null;
      if (richMode) {
        const safe = markdownModule?.sanitizeAllowedHtml
          ? markdownModule.sanitizeAllowedHtml(md)
          : md;
        preview.classList.add('doc-rich-preview');
        preview.innerHTML = safe || '<p class="doc-rich-preview-empty">No preview yet.</p>';
      } else if (markdownModule && markdownModule.mdToHtml) {
        const prepared = prepareDocLinks(md);
        _docLinkRaws = prepared.raws;
        preview.innerHTML = markdownModule.mdToHtml(prepared.text, { shortcodes: false });
      } else {
        preview.innerHTML = md.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\n/g, '<br>');
      }
      if (window.hljs) {
        preview.querySelectorAll('pre code').forEach(b => window.hljs.highlightElement(b));
      }
      if (markdownModule && markdownModule.renderMermaid) {
        markdownModule.renderMermaid(preview);
      }
      markdownModule?.renderMath?.(preview);
      const _linkHandlers = { onOpen: _openLinkedDocument, onMissing: _missingLinkedDocument };
      (_docLinkRaws ? fillDocLinkSlots(preview, _docLinkRaws, _linkHandlers) : linkifyDocLinks(preview, _linkHandlers)).catch(() => {});
      if (!richMode) {
        const blkDocId = activeDocId;
        import('../ui/boot/lazyModules.js').then(L => L.importRetry(new URL('../vault/blockEdit.js', import.meta.url).href)).then((be) => be.attachPreviewBlocks(preview, {
          getSource: () => docEditor()?.value || '',
          setSource: (next) => {
            if (activeDocId !== blkDocId) throw new Error('Another document is open now.');
            docEditor().replaceText(next);
            _refreshMarkdownPreviewIfVisible(blkDocId, next);
          },
          title: () => docs.get(blkDocId)?.title || '',
          readOnly: () => activeDocId !== blkDocId || !!docEditor()?.readOnly,
        })).catch(() => {});
      }
      _installMarkdownPreviewEditButton(preview);
      preview.style.display = '';
      wrap.style.display = 'none';
      const rich = document.getElementById('doc-email-richbody');
      if (richMode && rich) rich.style.display = 'none';
    } else {
      preview.style.display = 'none';
      preview.innerHTML = '';
      preview.classList.remove('doc-rich-preview');
      const isEmailDoc = docs.get(activeDocId)?.language === 'email';
      const richEmailBody = document.getElementById('doc-email-richbody');
      const currentLang = document.getElementById('doc-language-select')?.value || '';
      const richMode = _isRichTextLang(currentLang);
      if (richMode && richEmailBody) {
        richEmailBody.style.display = '';
      }
      if (richMode) {
        wrap.style.display = 'none';
      } else if (!(isEmailDoc && richEmailBody && richEmailBody.style.display !== 'none')) {
        wrap.style.display = '';
      }
      _syncRichEmptyImport(richEmailBody);
    }
    if (remember && activeDocId && docs.has(activeDocId)) {
      const currentLang = document.getElementById('doc-language-select')?.value || '';
      if (_isRichTextLang(currentLang)) docs.get(activeDocId)._richPreviewActive = !!active;
      else if (currentLang === 'markdown') setMdPreviewWanted(active);
    }
    _syncHeaderActions();
  }

  export async function _openLinkedDocument({ id, heading = '' } = {}) {
    if (!id) return;
    try {
      if (id !== activeDocId) {
        if (_paneHost === 'library' && _libraryHostEl?.isConnected) {
          await openInLibraryHost(id, _libraryHostEl, { onLeave: _libraryHostOnLeave, backLabel: _libraryHostBackLabel });
        } else if (_paneHost === 'library') await openDocumentInLibrary(id);
        else await loadDocument(id);
      }
    } catch (e) {
      console.warn('Could not open the linked document:', e);
      uiModule?.showToast?.('Could not open the document');
      return;
    }
    if (!heading || activeDocId !== id) return;
    const want = heading.replace(/\s+/g, ' ').trim().toLowerCase();
    const jump = () => {
      const entry = _documentOutlineEntries().find(e => e.text.toLowerCase() === want);
      if (entry) _jumpToDocumentOutlineEntry(entry);
      return !!entry;
    };
    requestAnimationFrame(() => { if (!jump()) setTimeout(jump, 250); });
  }

  export function _missingLinkedDocument(title) {
    uiModule?.showToast?.(`No document named "${title}" (the link finds documents by title).`);
  }

  /** 'formatted', 'source' or 'preview', kept for the user. */
  export function setMarkdownMode(mode) {
    if (mode !== 'preview') setMdEditorMode(mode);
    _setMarkdownPreviewActive(mode === 'preview');
    if (mode === 'preview') return;
    parkReview();
    syncHighlighting();
    if (!window.matchMedia('(pointer: coarse)').matches) docEditor()?.focus({ preventScroll: true });
    _syncHeaderActions();
  }

  export function toggleMarkdownPreview() {
    const preview = document.getElementById('doc-md-preview');
    _setMarkdownPreviewActive(!(preview && preview.style.display !== 'none'));
  }

  export function toggleRichTextPreview() {
    const preview = document.getElementById('doc-md-preview');
    _setMarkdownPreviewActive(!(preview && preview.style.display !== 'none'));
  }

  let _docxPreviewRequest = 0;
  export async function _setDocxPreviewActive(active, { remember = true } = {}) {
    const requestId = ++_docxPreviewRequest;
    const docId = activeDocId;
    const isCurrent = () => requestId === _docxPreviewRequest && activeDocId === docId;
    const preview = document.getElementById('doc-docx-preview');
    const wrap = document.getElementById('doc-editor-wrap');
    if (!preview || !wrap) return;
    if (!active) {
      preview.style.display = 'none';
      preview.replaceChildren();
      wrap.style.display = '';
      if (remember && activeDocId && docs.has(activeDocId)) docs.get(activeDocId)._docxPreviewActive = false;
      _syncHeaderActions();
      return;
    }
    preview.style.display = '';
    wrap.style.display = 'none';
    renderLoading(preview, 'Loading Word preview…');
    try {
      const response = await fetch(`${API_BASE}/api/document/${encodeURIComponent(docId)}/render-docx`, { credentials: 'same-origin' });
      const payload = await response.json().catch(() => ({}));
      if (!isCurrent()) return;
      if (!response.ok) throw new Error(detailText(payload, `HTTP ${response.status}`));
      const raw = String(payload.html || '');
      const safe = markdownModule.sanitizeAllowedHtml
        ? markdownModule.sanitizeAllowedHtml(raw)
        : _escHtml(raw);
      preview.innerHTML = `<article class="doc-docx-paper">${safe || '<p>No preview content.</p>'}</article>`;
      if (remember && activeDocId && docs.has(activeDocId)) docs.get(activeDocId)._docxPreviewActive = true;
    } catch (error) {
      if (!isCurrent()) return;
      preview.replaceChildren(errorState({ text: "Couldn't render the Word preview.", error, className: 'doc-docx-preview-error' }));
    }
    _syncHeaderActions();
  }

  export function toggleDocxPreview() {
    const preview = document.getElementById('doc-docx-preview');
    _setDocxPreviewActive(!(preview && preview.style.display !== 'none'));
  }

  export async function _convertDocxToRichText() {
    const docId = activeDocId;
    const doc = docs.get(docId);
    if (!doc || !_isDocxLang(doc.language)) return;
    const originalContent = doc.content;
    try {
      const response = await fetch(`${API_BASE}/api/document/${encodeURIComponent(docId)}/render-docx`, { credentials: 'same-origin' });
      const payload = await response.json().catch(() => ({}));
      if (activeDocId !== docId || docs.get(docId) !== doc
          || doc.content !== originalContent || !_isDocxLang(doc.language)) return;
      if (!response.ok) throw new Error(detailText(payload, `HTTP ${response.status}`));
      const html = String(payload.html || '');
      if (!html.trim()) throw new Error('The DOCX contained no readable content');
      doc.content = html;
      doc.language = 'richtext';
      doc._docxPreviewActive = false;
      const textarea = docEditor();
      if (textarea) textarea.value = html;
      switchToDoc(activeDocId);
      await saveDocument({ silent: true, forceVersion: true });
      if (uiModule?.showToast) uiModule.showToast('Converted DOCX to Rich Text');
    } catch (error) {
      if (uiModule?.showError) uiModule.showError(`DOCX conversion failed: ${error.message || error}`);
    }
  }

  /** Parse CSV to 2D array (quoted fields). */
  function parseCSV(text) {
    const rows = [];
    let row = [];
    let field = '';
    let inQuotes = false;
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (inQuotes) {
        if (ch === '"' && text[i + 1] === '"') { field += '"'; i++; }
        else if (ch === '"') { inQuotes = false; }
        else { field += ch; }
      } else {
        if (ch === '"') { inQuotes = true; }
        else if (ch === ',') { row.push(field); field = ''; }
        else if (ch === '\n' || (ch === '\r' && text[i + 1] === '\n')) {
          if (ch === '\r') i++;
          row.push(field); field = '';
          if (row.some(c => c.trim())) rows.push(row);
          row = [];
        } else { field += ch; }
      }
    }
    row.push(field);
    if (row.some(c => c.trim())) rows.push(row);
    return rows;
  }

  function csvEscapeField(val) {
    if (val.includes(',') || val.includes('"') || val.includes('\n')) {
      return '"' + val.replace(/"/g, '""') + '"';
    }
    return val;
  }

  function syncTableToTextarea(preview, textarea) {
    const table = preview.querySelector('.csv-table');
    if (!table) return;
    const lines = [];
    const ths = table.querySelectorAll('thead th');
    if (ths.length) lines.push([...ths].map(th => csvEscapeField(th.textContent)).join(','));
    table.querySelectorAll('tbody tr').forEach(tr => {
      const cells = [...tr.querySelectorAll('td')].map(td => csvEscapeField(td.textContent));
      lines.push(cells.join(','));
    });
    textarea.value = lines.join('\n') + '\n';
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
  }

  export function toggleCsvPreview() {
    const preview = document.getElementById('doc-csv-preview');
    const wrap = document.getElementById('doc-editor-wrap');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!preview || !wrap || !textarea) return;

    if (preview.style.display === 'none') {
      parkReview();
      const rows = parseCSV(textarea.value || '');
      if (rows.length === 0) {
        let outputPanel = document.getElementById('doc-run-output');
        if (!outputPanel) {
          outputPanel = document.createElement('div');
          outputPanel.id = 'doc-run-output';
          outputPanel.className = 'doc-run-output';
          const editorWrap = document.getElementById('doc-editor-wrap');
          if (editorWrap) editorWrap.after(outputPanel);
        }
        outputPanel.style.display = 'block';
        outputPanel.innerHTML = '<pre class="doc-run-error">No data — CSV is empty or unparseable.</pre>';
        return;
      } else {
        const colCount = Math.max(...rows.map(r => r.length));
        let html = '<div class="csv-table-wrap"><table class="csv-table"><thead><tr>';
        for (let j = 0; j < colCount; j++) {
          html += `<th contenteditable="true">${esc(rows[0][j] || '')}</th>`;
        }
        html += '</tr></thead><tbody>';
        for (let i = 1; i < rows.length; i++) {
          html += '<tr>';
          for (let j = 0; j < colCount; j++) {
            html += `<td contenteditable="true">${esc(rows[i][j] || '')}</td>`;
          }
          html += '</tr>';
        }
        html += '</tbody></table>';
        html += '</div>';
        preview.innerHTML = html;

        const table = preview.querySelector('.csv-table');
        if (table) {
          table.addEventListener('input', () => syncTableToTextarea(preview, textarea));
          table.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              const cell = e.target.closest('td,th');
              if (!cell) return;
              const colIdx = [...cell.parentElement.children].indexOf(cell);
              const nextRow = cell.parentElement.nextElementSibling;
              if (nextRow && nextRow.children[colIdx]) {
                nextRow.children[colIdx].focus();
              }
            } else if (e.key === 'Tab') {
              e.preventDefault();
              const cell = e.target.closest('td,th');
              if (!cell) return;
              const next = e.shiftKey ? cell.previousElementSibling : cell.nextElementSibling;
              if (next) next.focus();
            }
          });
        }

        const addBtn = preview.querySelector('.csv-add-row-btn');
        if (addBtn && table) {
          addBtn.addEventListener('click', () => {
            const tbody = table.querySelector('tbody');
            const tr = document.createElement('tr');
            for (let j = 0; j < colCount; j++) {
              const td = document.createElement('td');
              td.contentEditable = 'true';
              tr.appendChild(td);
            }
            tbody.appendChild(tr);
            tr.children[0].focus();
            syncTableToTextarea(preview, textarea);
          });
        }
      }
      preview.style.display = '';
      wrap.style.display = 'none';
    } else {
      preview.style.display = 'none';
      wrap.style.display = '';
    }
    _syncHeaderActions();
  }

  export function _themedRenderSrcdoc(code, lang) {
    const rootStyle = getComputedStyle(document.documentElement);
    const bg = rootStyle.getPropertyValue('--bg').trim() || '#111';
    const fg = rootStyle.getPropertyValue('--fg').trim() || '#f5f5f5';
    const theme = `html,body{margin:0;min-height:100%;background:${bg};color:${fg}}body{box-sizing:border-box;padding:20px}`;
    const source = String(code || '');
    if ((lang || '').toLowerCase() === 'svg' || (lang || '').toLowerCase() === 'xml') {
      return `<!doctype html><html><head><style>${theme}</style></head><body>${source}</body></html>`;
    }
    if (/<head\b[^>]*>/i.test(source)) {
      return source.replace(/(<head\b[^>]*>)/i, `$1<style>${theme}</style>`);
    }
    return `<style>${theme}</style>${source}`;
  }

  export function toggleHtmlPreview() {
    const iframe = document.getElementById('doc-html-preview');
    const wrap = document.getElementById('doc-editor-wrap');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!iframe || !wrap || !textarea) return;

    if (!_htmlPreviewActive) {
      parkReview();
      const mdPreview = document.getElementById('doc-md-preview');
      if (mdPreview) mdPreview.style.display = 'none';
      const code = textarea.value || '';
      const lang = document.getElementById('doc-language-select')?.value || '';
      iframe.srcdoc = _themedRenderSrcdoc(code, lang);
      iframe.style.display = '';
      wrap.style.display = 'none';
      _setHtmlPreviewActive(true);
      renderTabs();
    } else {
      exitHtmlPreview();
    }
  }

  export function exitHtmlPreview() {
    const iframe = document.getElementById('doc-html-preview');
    const wrap = document.getElementById('doc-editor-wrap');
    if (!_htmlPreviewActive) return;
    _setHtmlPreviewActive(false);
    if (iframe) { iframe.style.display = 'none'; iframe.srcdoc = ''; }
    if (wrap) wrap.style.display = '';
    renderTabs();
  }
