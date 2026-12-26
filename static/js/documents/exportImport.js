/** Document editor: import from device, export (HTML / PDF / DOCX / Markdown), templates, conversion and delete. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import markdownModule from '../ui/widgets/markdown.js';
import { openLibrary, sourceHiddenToast } from './library.js?v=20261027b9';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { sendDocumentToWiki } from './docToWiki.js';
import { clearDocLinkCache } from './docLinks.js';
import { htmlToMarkdown } from './htmlToMarkdown.js';
import documentComments from './comments.js?v=20261111k1';
import { CLOSE_ICON } from '../ui/window/shell.js';
import { undoToast } from '../data/trash.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { placeNear } from '../ui/widgets/placement.js';
import { _hostWikiPage } from './chrome.js';
import { _ensureDocPaneMounted, addDocToTabs, loadDocument } from './crud.js';
import { _richTextContentToHtml } from './emailBody.js';
import { closePanel, openPanel } from './panel.js';
import { _downloadFilledPdf, _saveActiveDocBeforeExport } from './pdfPane.js';
import { _convertDocxToRichText } from './previews.js';
import { saveDocument } from './save.js';
import { API_BASE, _isDocxLang, _isRichTextLang, _lastSessionId, activeDocId, docs, isOpen, setActiveDocId } from './state.js';
import { _isFormBackedDoc, saveCurrentToMap, switchToDoc } from './tabs.js';
import { trackWork } from '../ui/widgets/statusChip.js';
import { openLatexExportDialog } from './latexExport.js';
import { docEditor, editorDocText } from './editorPort.js';

  function _getExportBaseName() {
    const doc = docs.get(activeDocId);
    const title = (doc && doc.title) || 'document';
    const safeName = title.replace(/[^a-zA-Z0-9_\-. ]/g, '_').trim() || 'document';
    const ver = doc && doc.version ? `_v${doc.version}` : '';
    return safeName + ver;
  }

  function exportDocument() {
    if (!activeDocId) return;
    const textarea = docEditor();
    if (!textarea) return;
    const doc = docs.get(activeDocId);
    const title = (doc && doc.title) || 'document';
    const lang = document.getElementById('doc-language-select')?.value || '';
    const extMap = {
      javascript: '.js', python: '.py', html: '.html', svg: '.svg', xml: '.xml', css: '.css',
      richtext: '.html',
      markdown: '.md', json: '.json', yaml: '.yml', bash: '.sh',
      sql: '.sql', rust: '.rs', go: '.go', java: '.java', c: '.c', cpp: '.cpp', csharp: '.cs',
      typescript: '.ts', ruby: '.rb', php: '.php', text: '.txt',
      xml: '.xml', toml: '.toml', ini: '.ini', csv: '.csv',
    };
    const ext = extMap[lang] || '.txt';
    const safeName = title.replace(/[^a-zA-Z0-9_\-. ]/g, '_').trim() || 'document';
    const ver = doc && doc.version ? `_v${doc.version}` : '';
    const mime = lang === 'csv' ? 'text/csv' : lang === 'json' ? 'application/json' : _isRichTextLang(lang) ? 'text/html' : 'text/plain';
    const blob = new Blob([editorDocText()], { type: mime });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = safeName + ver + ext;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  const _DOC_BINARY_IMPORT_EXTS = ['.ppt', '.odp', '.pages',
    '.key', '.numbers', '.zip', '.7z', '.rar', '.gz', '.tar', '.exe', '.dmg', '.iso'];
  const _DOC_CONVERT_IMPORT_EXTS = ['.pptx', '.epub', '.html', '.htm'];
  const _DOC_OFFICE_IMPORT_EXTS = ['.doc', '.odt', '.rtf'];
  function _looksBinaryText(text) {
    const sample = String(text || '').slice(0, 4000);
    if (!sample) return false;
    let bad = 0;
    for (const ch of sample) {
      const c = ch.charCodeAt(0);
      if (c === 0 || c === 0xFFFD || (c < 9) || (c > 13 && c < 32)) bad++;
    }
    return bad / sample.length > 0.05;
  }

  export function _importFromDevice() {
    const EXT_TO_LANG = {
      '.py':'python','.js':'javascript','.ts':'typescript','.html':'html','.htm':'html',
      '.css':'css','.md':'markdown','.json':'json','.yml':'yaml','.yaml':'yaml',
      '.sh':'bash','.bash':'bash','.sql':'sql','.rs':'rust','.go':'go',
      '.java':'java','.c':'c','.cpp':'cpp','.h':'c','.hpp':'cpp',
      '.rb':'ruby','.php':'php','.xml':'xml','.toml':'toml','.ini':'ini',
      '.txt':'','.log':'','.csv':'csv','.tsv':'csv','.jsx':'javascript','.tsx':'typescript',
    };
    const fi = document.createElement('input');
    fi.type = 'file';
    fi.accept = ['.pdf', '.docx', '.doc', '.odt', '.rtf', '.xlsx', '.xls', '.ods', ..._DOC_CONVERT_IMPORT_EXTS, ...Object.keys(EXT_TO_LANG)].join(',');
    fi.style.display = 'none';
    fi.addEventListener('change', async () => {
      const file = fi.files?.[0];
      if (!file) return;
      const name = file.name;
      const dotIdx = name.lastIndexOf('.');
      const ext = dotIdx >= 0 ? name.slice(dotIdx).toLowerCase() : '';
      const baseTitle = dotIdx > 0 ? name.slice(0, dotIdx) : name;
      const isSpreadsheet = ['.xlsx','.xls','.ods'].includes(ext);
      const isPdf = ext === '.pdf';
      const isDocx = ext === '.docx';
      const isOffice = _DOC_OFFICE_IMPORT_EXTS.includes(ext);
      const isConvert = _DOC_CONVERT_IMPORT_EXTS.includes(ext);
      // Refuse binary formats.
      if (_DOC_BINARY_IMPORT_EXTS.includes(ext)) {
        if (uiModule) uiModule.showError(`${ext} files can't be imported yet. Save it as .docx, .pdf, .md or .txt first.`);
        return;
      }
      if (isSpreadsheet) {
        openLibrary({ tab: 'documents' });
        requestAnimationFrame(() => requestAnimationFrame(() => document.getElementById('doclib-import-file-btn')?.click()));
        return;
      }
      if ((isPdf || isConvert || isDocx || isOffice) && uiModule) uiModule.showToast(`Importing ${name}…`, { history: false });
      try {
        let docId = null;
        if (isPdf) {
          const fd = new FormData();
          fd.append('file', file);
          const sid = (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId()) || _lastSessionId || '';
          if (sid) fd.append('session_id', sid);
          const j = await apiJson(`${API_BASE}/api/documents/import-pdf`, { form: fd, fallback: 'PDF import failed' });
          docId = j.doc_id || j.id;
        } else if (isConvert) {
          const fd = new FormData();
          fd.append('file', file);
          const sid = (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId()) || _lastSessionId || '';
          if (sid) fd.append('session_id', sid);
          const j = await apiJson(`${API_BASE}/api/documents/import-convert`, { form: fd, fallback: `${ext.slice(1).toUpperCase()} import failed` });
          docId = j.id || j.doc_id;
          sourceHiddenToast(j.source_hidden);
        } else if (isDocx || isOffice) {
          const fd = new FormData();
          fd.append('file', file);
          const sid = (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId()) || _lastSessionId || '';
          if (sid) fd.append('session_id', sid);
          fd.append('mode', 'rich');
          const route = isOffice ? 'import-office' : 'import-docx';
          const j = await apiJson(`${API_BASE}/api/documents/${route}`, { form: fd, fallback: `${ext.slice(1).toUpperCase()} import failed` });
          docId = j.id || j.doc_id;
        } else {
          const content = await new Promise((res, rej) => {
            const reader = new FileReader();
            reader.onload = () => res(reader.result || '');
            reader.onerror = () => rej(reader.error);
            reader.readAsText(file);
          });
          if (_looksBinaryText(content)) {
            if (uiModule) uiModule.showError(`${name} looks like a binary file, not text — not imported.`);
            return;
          }
          const lang = EXT_TO_LANG[ext] !== undefined ? EXT_TO_LANG[ext] : null;
          const sid = (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId()) || _lastSessionId || '';
          const body = { title: baseTitle, language: lang, content, imported: true };
          if (sid) body.session_id = sid;
          const j = await apiJson(`${API_BASE}/api/document`, { body, fallback: 'Import failed' });
          docId = j.id || j.doc_id;
        }
        if (docId) {
          try {
            const full = await apiJson(`${API_BASE}/api/document/${docId}`).catch(() => ({ id: docId, title: baseTitle }));
            const sid = (sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId()) || _lastSessionId || '';
            addDocToTabs(full, full.session_id || sid);
            switchToDoc(full.id || docId);
          } catch (_) {
            addDocToTabs({ id: docId, title: baseTitle }, _lastSessionId || '');
            switchToDoc(docId);
          }
        }
      } catch (err) {
        if (uiModule && uiModule.showError) uiModule.showError('Import failed: ' + (err.message || err));
      } finally {
        fi.value = '';
        fi.remove();
      }
    });
    document.body.appendChild(fi);
    fi.click();
  }

  export function showExportMenu(e, anchorRect) {
    if (e) e.stopPropagation();
    const existing = document.getElementById('doc-export-menu');
    if (existing) { dismissOrRemove(existing); return; }

    _exportAnchor = (e && e.target && e.target.closest?.('button')) || null;
    const rect = anchorRect
      || (e && e.target && e.target.closest('button')?.getBoundingClientRect())
      || document.getElementById('doc-language-select')?.getBoundingClientRect();
    if (!rect) return;

    const lang = document.getElementById('doc-language-select')?.value || '';
    const extMap = {
      javascript: '.js', python: '.py', html: '.html', css: '.css',
      richtext: '.html',
      markdown: '.md', json: '.json', yaml: '.yml', bash: '.sh',
      sql: '.sql', rust: '.rs', go: '.go', java: '.java', c: '.c', cpp: '.cpp', csharp: '.cs',
      typescript: '.ts', ruby: '.rb', php: '.php', text: '.txt',
      xml: '.xml', toml: '.toml', ini: '.ini', csv: '.csv',
    };
    const ext = extMap[lang] || '.txt';
    const codeLanguages = new Set([
      'python', 'javascript', 'typescript', 'bash', 'sh', 'shell', 'php',
      'ruby', 'sql', 'java', 'go', 'rust', 'c', 'cpp', 'c++', 'csharp', 'c#',
      'css', 'json', 'yaml', 'ini', 'toml', 'html', 'svg', 'xml',
    ]);
    const isSourceCode = codeLanguages.has(String(lang).toLowerCase());
    const isCsv = String(lang).toLowerCase() === 'csv';

    const menu = document.createElement('div');
    menu.id = 'doc-export-menu';
    menu.className = 'doc-overflow-menu open';
    menu.style.position = 'fixed';
    menu.style.zIndex = String(topPortalZ());

    const langLabel = lang ? lang.toUpperCase() : 'TXT';
    const liveContent = docEditor()?.value
      || docs.get(activeDocId)?.content || '';
    const isForm = _isFormBackedDoc(liveContent);
    const options = [];
    options.push({ label: 'Import from library', fn: () => openLibrary({ tab: 'documents' }) });
    options.push({ label: 'Import from device', fn: () => _importFromDevice() });
    options.push({ label: 'New from template', fn: () => _openTemplatePicker(), _divider: true });
    if (isForm) options.push({ label: 'Filled PDF (.pdf)', fn: _downloadFilledPdf });
    if (isSourceCode) {
      options.push({ label: `Export source (${ext})`, fn: exportDocument });
    } else if (isCsv) {
      options.push({ label: 'Export CSV (.csv)', fn: exportDocument });
    } else {
      options.push({ label: _isRichTextLang(lang) ? 'Export HTML' : 'Export Markdown', fn: exportDocument });
      if (_isRichTextLang(lang)) options.push({ label: 'Export Markdown (.md)', fn: exportRichAsMarkdown });
      else if (lang === 'markdown') options.push({ label: 'Export HTML (.html)', fn: exportAsHtml });
      if (lang === 'markdown' && /```(?:mermaid|svg)\n/i.test(liveContent)) {
        options.push({ label: 'Export Markdown, diagrams as PNG (.zip)', fn: () => {
          const title = docs.get(activeDocId)?.title || 'document';
          import('../ui/boot/lazyModules.js').then(L => L.importRetry(new URL('../vault/blockEdit.js', import.meta.url).href)).then(be => be.exportDiagramsZip(liveContent, title))
            .then(blob => blob && _downloadBlob(blob, `${String(title).replace(/[^\w .-]+/g, '').trim() || 'document'}.zip`))
            .catch(err => uiModule?.showError?.(err?.message || 'PNG export failed'));
        } });
      }
    }
    if (lang === 'markdown') {
      options.push({ label: 'Preview visual report', fn: previewVisualReport });
      options.push({ label: 'Export as visual report', fn: exportAsVisualReport });
    }
    if (_isDocxLang(lang)) {
      options.push({ label: 'Convert to rich text', fn: _convertDocxToRichText });
      options.push({ label: 'Sign / annotate (PDF)', fn: convertOriginalToPdfForSigning });
    }
    // Explicit conversions. Form docs skip print (would lose layout).
    if (!isForm && (_isDocxLang(lang) || typeof window.print === 'function')) {
      options.push({
        label: _isDocxLang(lang) ? 'Convert to PDF' : 'Print / save PDF',
        fn: _isDocxLang(lang) ? () => convertOriginalDocument('pdf') : exportAsPdf,
      });
    }
    if (!isForm && !isCsv && !_isDocxLang(lang) && lang !== 'pdf' && lang !== 'email') {
      options.push({ label: 'Download PDF…', fn: _openServerPdfDialog });
    }
    if (lang === 'pdf') {
      options.push({ label: 'Convert to Word (.docx)', fn: () => convertOriginalDocument('docx') });
    }
    if (!isSourceCode && !isCsv && !_isRichTextLang(lang) && lang !== 'markdown') {
      if (lang !== 'pdf') options.push({ label: 'Export as Word', fn: exportAsDocx });
    } else if (_isRichTextLang(lang) || lang === 'markdown') {
      options.push({ label: 'Export as Word', fn: exportAsDocx });
    }
    if (_isRichTextLang(lang) || lang === 'markdown') {
      options.push({ label: 'Export LaTeX (.tex + PDF)…', fn: _openLatexDialog });
    }

    if (!isForm && !_isDocxLang(lang) && lang !== 'pdf' && lang !== 'email') {
      options.push({ label: 'Save as template', fn: _saveActiveAsTemplate });
    }
    if (activeDocId && !/^_?streaming/.test(String(activeDocId))) {
      options.push({ label: (_hostWikiPage.docId === activeDocId && _hostWikiPage.page) ? 'Update wiki page' : 'Send to wiki', fn: async () => { await _saveActiveDocBeforeExport(); sendDocumentToWiki(activeDocId); } });
    }
    if (activeDocId && !String(activeDocId).startsWith('streaming')) {
      options.push({ label: 'Comments', fn: () => documentComments.open() });
      options.push({ label: 'Share read-only…', fn: () => documentComments.openShareDialog() });
    }

    options.forEach(opt => {
      const item = document.createElement('button');
      item.className = 'doc-overflow-item';
      item.textContent = opt.label;
      item.addEventListener('click', (ev) => { ev.stopPropagation(); close(); opt.fn(); });
      menu.appendChild(item);
      if (opt._divider) {
        const sep = document.createElement('div');
        sep.className = 'doc-overflow-divider';
        sep.style.cssText = 'height:1px;margin:3px 6px;background:color-mix(in srgb,var(--border) 60%,transparent);';
        menu.appendChild(sep);
      }
    });

    document.body.appendChild(menu);
    placeNear(rect, menu, { align: 'end', gap: 2 });
    // Outside-click + Escape via bindMenuDismiss.
    const close = bindMenuDismiss(menu, () => { menu.remove(); });
  }

  function _richTextExportCss() {
    return [
      'html,body{background:#fff;color:#000}',
      'img{max-width:100%;height:auto}',
      'img.richtext-image{display:block;max-width:100%;height:auto;margin:1em 0}',
      'figure.richtext-image{max-width:100%;margin:1em 0}',
      'figure.richtext-image img.richtext-image{margin-top:0;margin-bottom:0}',
      'figure.richtext-image .richtext-image-caption{margin-top:.45em;max-width:100%;color:#6b7280;font-size:.84em;line-height:1.4;text-align:center;overflow-wrap:anywhere}',
      'figure.richtext-image:has(img.richtext-image-size-60) .richtext-image-caption{width:60%}',
      'figure.richtext-image:has(img.richtext-image-size-35) .richtext-image-caption{width:35%}',
      'figure.richtext-image:has(img.richtext-image-align-left) .richtext-image-caption{margin-left:0;margin-right:auto}',
      'figure.richtext-image:has(img.richtext-image-align-center) .richtext-image-caption{margin-left:auto;margin-right:auto}',
      'figure.richtext-image:has(img.richtext-image-align-right) .richtext-image-caption{margin-left:auto;margin-right:0}',
      'img.richtext-image-size-100{width:100%}',
      'img.richtext-image-size-60{width:60%}',
      'img.richtext-image-size-35{width:35%}',
      'img.richtext-image-align-left{margin-left:0;margin-right:auto}',
      'img.richtext-image-align-center{margin-left:auto;margin-right:auto}',
      'img.richtext-image-align-right{margin-left:auto;margin-right:0}',
      'table{width:100%;border-collapse:collapse;table-layout:fixed;margin:1em 0}',
      'th,td{border:1px solid #c9ced6;padding:7px 8px;vertical-align:top;overflow-wrap:anywhere}',
      'th{background:#f1f3f5;text-align:left}',
      'blockquote{margin:1em 0;padding-left:1em;border-left:3px solid #c9ced6;color:#4b5563}',
      'code{padding:.12em .35em;border:1px solid #d1d5db;border-radius:3px;background:#f3f4f6;font-family:ui-monospace,SFMono-Regular,Menlo,Monaco,Consolas,monospace;font-size:.9em;white-space:break-spaces}',
      'pre{padding:12px;overflow:auto;background:#f5f6f8;border-radius:4px}',
      'pre code{padding:0;border:0;background:transparent;font:inherit}',
      'hr{border:0;border-top:1px solid #c9ced6;margin:1.25em 0}',
      'hr.richtext-page-break{border:0;border-top:1px dashed #9ca3af;margin:1.5em 0;break-after:page;page-break-after:always}',
      '@media print{hr.richtext-page-break{border:0;margin:0}}',
      'ul.rich-checklist{list-style:none;padding-left:1.8em}',
      'ul.rich-checklist>li{position:relative;min-height:1.6em}',
      'ul.rich-checklist>li:before{content:"";position:absolute;left:-1.55em;top:.3em;width:.95em;height:.95em;box-sizing:border-box;border:1.5px solid #8b929c;border-radius:3px;background:#fff}',
      'ul.rich-checklist>li[data-checked="true"]:before{border-color:#2563eb;background:#2563eb}',
      'ul.rich-checklist>li[data-checked="true"]:after{content:"";position:absolute;left:-1.27em;top:.44em;width:.28em;height:.5em;border:solid #fff;border-width:0 1.5px 1.5px 0;transform:rotate(45deg)}',
      'ul.rich-checklist>li[data-checked="true"]{color:#6b7280;text-decoration:line-through}',
    ].join('');
  }

  function _isResearchDoc() { return !!docs.get(activeDocId)?.researchKind; }
  function _researchExportCss() {
    const s = '.research-doc ';
    const head = "'Inter','Segoe UI','DejaVu Sans',Arial,sans-serif";
    return [
      `.research-doc{font-family:'Source Serif 4','Source Serif Pro',Georgia,'DejaVu Serif',serif;font-size:11pt;line-height:1.6;color:#1f2328;max-width:46rem;margin:0 auto}`,
      `${s}h1,${s}h2,${s}h3,${s}h4{font-family:${head};color:#1f2328;line-height:1.25;break-after:avoid}`,
      `${s}h1{font-size:1.75em;margin:0 0 .4em}`,
      `${s}h2{font-size:1.3em;margin:1.8em 0 .55em;padding-bottom:.25em;border-bottom:1px solid #d0d7de}`,
      `${s}h3{font-size:1.08em;margin:1.4em 0 .4em}`,
      `${s}p{margin:.55em 0 .8em}${s}li{margin:.25em 0}${s}a{color:#9a2b2b;text-decoration:none}`,
      `${s}sup.cite{font-size:.7em;line-height:0;margin-left:.08em;font-family:${head}}`,
      `${s}sup.cite+sup.cite:before{content:",";color:#59636e}`,
      `${s}blockquote{margin:1.1em 0;padding:.2em 0 .2em 1em;border-left:3px solid #9a2b2b;color:#59636e;font-style:italic}`,
      `${s}.table-wrap{margin:1em 0}${s}table{width:100%;border-collapse:collapse;table-layout:auto;margin:1em 0;font-family:${head};font-size:.88em;break-inside:avoid}`,
      `${s}.table-wrap table{margin:0}`,
      `${s}th{background:#f6f8fa;font-weight:600;text-align:left;padding:6px 9px;border:0;border-bottom:2px solid #d0d7de}`,
      `${s}td{padding:6px 9px;border:0;border-bottom:1px solid #d0d7de;vertical-align:top}`,
      `${s}tbody tr:nth-child(even) td{background:#f9fafb}`,
      `${s}figure{margin:1.2em 0;break-inside:avoid}${s}img.richtext-image{border-radius:4px}`,
      `${s}figure .richtext-image-caption{color:#59636e;font-size:.82em;font-family:${head}}`,
      `${s}.mermaid-export{margin:1.2em 0;break-inside:avoid}${s}.mermaid-export svg,${s}.mermaid-export img{max-width:100%;height:auto;max-height:110mm;object-fit:contain}`,
      `${s}.lead,${s}.callout{padding:.6em 1.1em;margin:1.2em 0 1.4em;border-left:4px solid #9a2b2b;background:#f4f6f8;break-inside:avoid}`,
      `${s}.callout-uncertain{border-left-color:#c27c0e;background:#fff8e6}`,
      `${s}.callout-bottom-line{border-left-color:#2f855a;background:#eef7f0}`,
      `${s}.callout-note{border-left-color:#3b6ea8;background:#eef4fb}`,
      `${s}.lead>h2,${s}.callout>h2{border:0;margin:.35em 0 .3em;padding:0;font-size:.82em;letter-spacing:.06em;text-transform:uppercase;color:#9a2b2b}`,
      `${s}.callout-uncertain>h2{color:#c27c0e}${s}.callout-bottom-line>h2{color:#2f855a}${s}.callout-note>h2{color:#3b6ea8}`,
      `${s}.sources{font-size:.84em;color:#59636e;font-family:${head};padding-left:1.6em}${s}.sources a{color:#1f2328}`,
      `${s}.research-cover{margin:0 0 1.6em;padding-bottom:.9em;border-bottom:2px solid #1f2328}`,
      `${s}.cover-kicker{margin:0;font-family:${head};font-size:.78em;letter-spacing:.12em;text-transform:uppercase;color:#9a2b2b}`,
      `${s}.cover-title{margin:.15em 0 .2em;font-size:2em;border:0}`,
      `${s}.cover-meta{margin:0;font-family:${head};font-size:.8em;color:#59636e}`,
      `${s}.card,${s}td.card{margin:1.2em 0;padding:.75em 1.1em;border:1px solid #d0d7de;border-radius:6px;background:#f6f8fa;page-break-inside:avoid;break-inside:avoid}`,
      `${s}.card p{margin:.3em 0}`,
      `${s}.card ul,${s}.card ol{margin:.3em 0}`,
      `${s}.card-title{margin:0 0 .45em;font-family:${head};font-size:.78em;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:#59636e}`,
      `${s}.card-cols{display:flex;flex-wrap:wrap;gap:.8em 1.8em}`,
      `${s}table.card-row{margin:0;border:0;font-size:1em}`,
      `${s}table.card-row td{border:0;padding:.2em 1em .2em 0;background:transparent;vertical-align:top}`,
      `${s}.stat{flex:1 1 9em;min-width:0}`,
      `${s}.stat-value{margin:0;font-family:${head};font-size:2em;font-weight:700;line-height:1.1;color:#1f2328}`,
      `${s}.stat-label{margin:.2em 0 0;font-family:${head};font-size:.86em;line-height:1.4;color:#59636e}`,
      `${s}.card-term{margin:0 0 .25em;font-family:${head};font-size:1.05em;font-weight:700;color:#1f2328}`,
      `${s}.card-quote,${s}td.card-quote{background:transparent;border:0;border-left:3px solid #9a2b2b;border-radius:0;padding:.3em 0 .3em 1.2em}`,
      `${s}.card-quote blockquote{margin:0;padding:0;border:0;font-size:1.12em;line-height:1.5;color:#1f2328}`,
      `${s}.quote-by{margin:.45em 0 0;font-family:${head};font-size:.84em;color:#59636e}`,
      `${s}.card-note,${s}td.card-note{border:0;border-left:4px solid #59636e;border-radius:0}`,
      `${s}.card-callout,${s}td.card-callout{border:0;border-radius:0}`,
      `${s}.card.callout-bottom-line,${s}td.card.callout-bottom-line{border-left:4px solid #2f855a;background:#eef7f0}`,
      `${s}.card.callout-uncertain,${s}td.card.callout-uncertain{border-left:4px solid #c27c0e;background:#fff8e6}`,
      `${s}.callout-bottom-line .card-title{color:#2f855a}`,
      `${s}.callout-uncertain .card-title{color:#c27c0e}`,
      `${s}.card-col{flex:1 1 12em;min-width:0}`,
      `${s}.card-col-title{margin:0 0 .3em;font-family:${head};font-weight:700;color:#1f2328}`,
      `${s}.card-col ul{padding-left:1.2em}`,
      `${s}.card-timeline ul{list-style:none;margin:.3em 0 .1em .3em;padding:0 0 0 1em;border-left:2px solid #d0d7de}`,
      `${s}.card-timeline li{position:relative;margin:.5em 0}`,
      `${s}.card-timeline li:before{content:'';position:absolute;left:-1.42em;top:.5em;width:.55em;height:.55em;border-radius:50%;background:#9a2b2b}`,
      `${s}.card-timeline li>strong:first-child{font-family:${head};color:#9a2b2b;margin-right:.35em}`,
      `${s}.card-takeaways ul{list-style:none;padding-left:0}`,
      `${s}.card-takeaways li{position:relative;padding-left:1.5em;margin:.4em 0}`,
      `${s}.card-takeaways li:before{content:'';position:absolute;left:.3em;top:.3em;width:.32em;height:.62em;border:solid #2f855a;border-width:0 2px 2px 0;transform:rotate(45deg)}`,
      `${s}.card-facts ul{list-style:none;padding-left:0}`,
      `${s}.card-facts li{margin:0;padding:.35em 0;border-bottom:1px solid #d0d7de}`,
      `${s}.card-facts li:last-child{border-bottom:0}`,
      `${s}.card-facts li>strong:first-child{font-family:${head};margin-right:.25em}`,
      `@page{margin:18mm 18mm 20mm;@bottom-right{content:counter(page) " / " counter(pages);font:9pt ${head};color:#59636e}}`,
    ].join('');
  }
  function _researchCoverHtml() {
    const doc = docs.get(activeDocId);
    const title = doc?.title || 'Research';
    return `<div class="research-cover"><p class="cover-kicker">Research report</p><h1 class="cover-title">${_esc(title)}</h1></div>`;
  }

  async function exportAsHtml() {
    if (!activeDocId) return;
    const textarea = docEditor();
    if (!textarea) return;
    const lang = document.getElementById('doc-language-select')?.value || '';
    const text = textarea.value || '';
    let body;
    if (_isRichTextLang(lang)) {
      body = text;
    } else if (lang === 'markdown' && markdownModule?.mdToHtml) {
      body = markdownModule.mdToHtml(text, { shortcodes: false });
      body = await _typesetForExport(body);
    } else {
      body = '<pre style="white-space:pre-wrap;font-size:var(--text-sm);font-family:monospace;">' +
        text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;') + '</pre>';
    }
    body = await _inlineImagesForExport(body);
    const title = docs.get(activeDocId)?.title || 'document';
    const research = _isRichTextLang(lang) && _isResearchDoc();
    if (research) body = `<div class="research-doc">${_researchCoverHtml()}${body}</div>`;
    const richStyles = _isRichTextLang(lang) ? `<style>${_richTextExportCss()}${research ? _researchExportCss() : ''}</style>`
      : lang === 'markdown' ? `<style>${markdownModule.EXPORT_RENDER_CSS}</style>` : '';
    const html = `<!DOCTYPE html>\n<html><head><meta charset="utf-8"><title>${_esc(title)}</title>${richStyles}</head><body style="max-width:800px;margin:40px auto;font-family:sans-serif;line-height:1.6;padding:0 20px;background:#fff;color:#000;">\n${body}\n</body></html>`;
    const blob = new Blob([html], { type: 'text/html' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = _getExportBaseName() + '.html';
    a.click();
    URL.revokeObjectURL(a.href);
    if (uiModule) uiModule.showToast('Exported as HTML');
  }

  const EXPORT_INLINE_IMAGE_MAX_BYTES = 25 * 1024 * 1024;
  async function _inlineImagesForExport(html) {
    if (!/<img\b/i.test(html || '')) return html;
    const inert = document.implementation.createHTMLDocument('');
    const box = inert.createElement('div');
    box.innerHTML = html;
    const cache = new Map();
    const inline = async src => {
      let url;
      try { url = new URL(src, window.location.href); } catch (_) { return null; }
      if (url.origin !== window.location.origin) return null;
      const response = await fetch(url.href, { credentials: 'same-origin' });
      if (!response.ok) return null;
      const blob = await response.blob();
      if (!/^image\/(png|jpe?g|gif|webp|avif|bmp)$/i.test(blob.type) || blob.size > EXPORT_INLINE_IMAGE_MAX_BYTES) return null;
      return await new Promise(resolve => {
        const reader = new FileReader();
        reader.onload = () => resolve(typeof reader.result === 'string' ? reader.result : null);
        reader.onerror = () => resolve(null);
        reader.readAsDataURL(blob);
      });
    };
    await Promise.all(Array.from(box.querySelectorAll('img[src]')).map(async image => {
      const src = image.getAttribute('src') || '';
      if (!src || /^data:/i.test(src)) return;
      if (!cache.has(src)) cache.set(src, inline(src).catch(() => null));
      const data = await cache.get(src);
      if (data) image.setAttribute('src', data);
    }));
    return box.innerHTML;
  }

  async function _typesetForExport(html) {
    const inert = document.implementation.createHTMLDocument('');
    const box = inert.createElement('div');
    box.innerHTML = html;
    inert.body.appendChild(box);
    try { await markdownModule.renderMath(box); } catch (_) {}
    try { await markdownModule.renderDiagramsForExport(box); } catch (_) {}
    return box.innerHTML;
  }

  function _downloadBlob(blob, filename) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function exportRichAsMarkdown() {
    if (!activeDocId) return;
    saveCurrentToMap();
    const doc = docs.get(activeDocId);
    const md = htmlToMarkdown(doc?.content || docEditor()?.value || '');
    _downloadBlob(new Blob([md], { type: 'text/markdown' }), _getExportBaseName() + '.md');
    if (uiModule) uiModule.showToast('Exported as Markdown');
  }

  async function _renderedHtmlForPdf() {
    saveCurrentToMap();
    const doc = docs.get(activeDocId);
    const lang = (doc?.language || document.getElementById('doc-language-select')?.value || '').toLowerCase();
    const text = doc?.content ?? docEditor()?.value ?? '';
    let html;
    if (_isRichTextLang(lang)) html = _richTextContentToHtml(text);
    else if (lang === 'markdown' && markdownModule?.mdToHtml) html = markdownModule.mdToHtml(text, { shortcodes: false });
    else html = '<pre>' + _esc(text) + '</pre>';
    const inert = document.implementation.createHTMLDocument('');
    const box = inert.createElement('div');
    box.innerHTML = html;
    inert.body.appendChild(box);
    try { await markdownModule.renderMath(box); } catch (_) {}
    try { await markdownModule.renderDiagramsForExport(box, { raster: true }); } catch (_) {}
    return { html: box.innerHTML };
  }

  function _openServerPdfDialog() {
    if (!activeDocId) return;
    let saved = Storage.getJSON('outis.docPdfOptions', {}) || {};
    const download = async (dlg) => {
      const box = dlg.box;
      const opts = {
        page_size: box.querySelector('#doc-pdfopt-size').value,
        orientation: box.querySelector('#doc-pdfopt-orient').value,
        margin_mm: Number(box.querySelector('#doc-pdfopt-margin').value) || 20,
      };
      Storage.setJSON('outis.docPdfOptions', opts);
      const btn = box.querySelector('[data-act="download"]');
      btn.disabled = true;
      btn.textContent = 'Rendering…';
      try {
        const { html } = await _renderedHtmlForPdf();
        const r = await fetch(`${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/print-pdf`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
          body: JSON.stringify({ ...opts, html }),
        });
        await throwIfNotOk(r, 'Export failed');
        _downloadBlob(await r.blob(), _getExportBaseName() + '.pdf');
        dlg.close();
        if (uiModule) uiModule.showToast('PDF downloaded');
      } catch (err) {
        btn.disabled = false;
        btn.textContent = 'Download';
        if (uiModule) uiModule.showError(`PDF export failed: ${err.message || err}. "Print with browser" still works.`);
      }
    };
    const dlg = uiModule.styledDialog({
      id: 'doc-pdf-options-overlay', title: 'Download PDF', titleId: 'doc-pdfopt-title', closeButton: true, portal: true,
      classes: { overlay: 'modal doc-conflict-overlay', box: 'modal-content doc-conflict-box' },
      body: `
          <div class="doc-pdf-options">
            <label for="doc-pdfopt-size">Page size</label>
            <select id="doc-pdfopt-size"><option>A4</option><option>Letter</option><option>Legal</option><option>A5</option></select>
            <label for="doc-pdfopt-orient">Orientation</label>
            <select id="doc-pdfopt-orient"><option value="portrait">Portrait</option><option value="landscape">Landscape</option></select>
            <label for="doc-pdfopt-margin">Margins (mm)</label>
            <input id="doc-pdfopt-margin" type="number" min="5" max="50" step="1">
          </div>`,
      buttons: [
        { label: 'Print with browser', attrs: { 'data-act': 'print' }, onClick: (d) => { d.close(); exportAsPdf(); } },
        { label: 'Download', kind: 'primary', attrs: { 'data-act': 'download' }, onClick: download },
      ],
      focus: '[data-act="download"]',
    });
    dlg.box.style.width = 'min(420px,calc(100vw - 32px))';
    dlg.box.querySelector('#doc-pdfopt-size').value = saved.page_size || 'A4';
    dlg.box.querySelector('#doc-pdfopt-orient').value = saved.orientation || 'portrait';
    dlg.box.querySelector('#doc-pdfopt-margin').value = saved.margin_mm || 20;
  }

  // ── templates ───────────────────────────────────────────────────
  async function _saveActiveAsTemplate() {
    if (!activeDocId) return;
    await saveDocument({ silent: true });
    const doc = docs.get(activeDocId);
    const name = await uiModule.styledPrompt('Template name', {
      title: 'Save as template', defaultValue: doc?.title || '', confirmText: 'Save', maxLength: 200,
    });
    if (!name) return;
    try {
      const j = await apiJson(`${API_BASE}/api/documents/templates`, { body: { doc_id: activeDocId, title: name } });
      if (uiModule) uiModule.showToast(`Saved template "${j.title}"`);
    } catch (err) {
      if (uiModule) uiModule.showError(`Could not save the template: ${err.message || err}`);
    }
  }

  async function _openTemplatePicker() {
    const dlg = uiModule.styledDialog({
      id: 'doc-template-overlay', title: 'New from template', titleId: 'doc-tpl-title', closeButton: true, portal: true,
      classes: { overlay: 'modal doc-conflict-overlay', box: 'modal-content doc-conflict-box' },
      body: '<div class="doc-template-list"><p class="doc-conflict-msg">Loading…</p></div>',
    });
    dlg.box.style.width = 'min(520px,calc(100vw - 32px))';
    dlg.foot.remove();
    const close = () => dlg.close();
    const list = dlg.box.querySelector('.doc-template-list');
    const render = async () => {
      let templates = [];
      try {
        templates = (await apiJson(`${API_BASE}/api/documents/templates`)).templates || [];
      } catch (err) {
        list.innerHTML = '';
        const p = document.createElement('p');
        p.className = 'doc-conflict-msg';
        p.textContent = 'Could not load templates.';
        list.appendChild(p);
        return;
      }
      list.innerHTML = '';
      templates.forEach(t => {
        const row = document.createElement('div');
        row.className = 'doc-template-row';
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'doc-template-item';
        item.dataset.templateId = t.id;
        const title = document.createElement('span');
        title.className = 'doc-template-title';
        title.textContent = t.title;
        const meta = document.createElement('span');
        meta.className = 'doc-template-meta';
        meta.textContent = `${t.builtin ? 'Built-in' : 'Yours'} · ${_isRichTextLang(t.language) ? 'Rich text' : (t.language || 'text')}`;
        item.append(title, meta);
        item.addEventListener('click', async () => {
          item.disabled = true;
          try {
            const sid = (sessionModule?.getCurrentSessionId && sessionModule.getCurrentSessionId()) || _lastSessionId || '';
            const doc = await apiJson(`${API_BASE}/api/documents/from-template`, { body: { template_id: t.id, session_id: sid || null } });
            close();
            addDocToTabs(doc, doc.session_id || sid);
            _ensureDocPaneMounted();
            switchToDoc(doc.id);
            if (!isOpen) openPanel();
          } catch (err) {
            item.disabled = false;
            if (uiModule) uiModule.showError(`Could not create the document: ${err.message || err}`);
          }
        });
        row.appendChild(item);
        if (!t.builtin) {
          const del = document.createElement('button');
          del.type = 'button';
          del.className = 'doc-template-delete';
          del.title = `Delete template "${t.title}"`;
          del.setAttribute('aria-label', del.title);
          del.innerHTML = CLOSE_ICON;
          del.addEventListener('click', async () => {
            const ok = await uiModule.styledConfirm(`Delete the template "${t.title}"?`, { confirmText: 'Delete', danger: true });
            if (!ok) return;
            try {
              await apiJson(`${API_BASE}/api/documents/templates/${encodeURIComponent(t.id)}`, { method: 'DELETE' });
            } catch (err) {
              uiModule?.showError?.(`Could not delete the template: ${err.message || err}`);
            }
            render();
          });
          row.appendChild(del);
        }
        list.appendChild(row);
      });
      list.querySelector('.doc-template-item')?.focus();
    };
    render();
  }

  async function _typesetPage(html) {
    const page = new DOMParser().parseFromString(html, 'text/html');
    if (!page.querySelector('.ody-math-pending')) return html;
    await markdownModule.renderMath(page);
    const style = page.createElement('style');
    style.textContent = markdownModule.EXPORT_RENDER_CSS;
    page.head.appendChild(style);
    return '<!DOCTYPE html>\n' + page.documentElement.outerHTML;
  }

  async function exportAsVisualReport() {
    if (!activeDocId) return;
    try {
      await _saveActiveDocBeforeExport();
      const response = await fetch(`${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/visual-report`, {
        credentials: 'same-origin',
      });
      await throwIfNotOk(response, 'Request failed');
      const page = await _typesetPage(await response.text());
      const url = URL.createObjectURL(new Blob([page], { type: 'text/html' }));
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = _getExportBaseName() + '-visual-report.html';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (uiModule?.showToast) uiModule.showToast('Exported visual report');
    } catch (error) {
      if (uiModule?.showError) uiModule.showError('Visual report export failed: ' + (error.message || error));
    }
  }

  async function previewVisualReport() {
    if (!activeDocId) return;
    const preview = window.open('', '_blank');
    if (!preview) {
      if (uiModule?.showError) uiModule.showError('Preview blocked — please allow popups for this site.');
      return;
    }
    preview.document.write('<!DOCTYPE html><title>Loading visual report...</title><body style="font-family:sans-serif;padding:2rem;">Loading visual report...</body>');
    preview.document.close();
    try {
      await _saveActiveDocBeforeExport();
      const response = await fetch(`${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/visual-report`, {
        credentials: 'same-origin',
      });
      await throwIfNotOk(response, 'Request failed');
      const html = await response.text();
      preview.document.open();
      preview.document.write(html);
      preview.document.close();
    } catch (error) {
      preview.document.open();
      preview.document.write(`<title>Visual report preview failed</title><body style="font-family:sans-serif;padding:2rem;color:#b00;">${String(error.message || error).replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]))}</body>`);
      preview.document.close();
      if (uiModule?.showError) uiModule.showError('Visual report preview failed: ' + (error.message || error));
    }
  }

  async function exportAsPdf() {
    if (!activeDocId) return;
    const textarea = docEditor();
    if (!textarea) return;
    if (typeof window.print !== 'function') {
      if (uiModule) uiModule.showError('Browser printing is unavailable.');
      return;
    }
    const lang = document.getElementById('doc-language-select')?.value || '';
    const text = textarea.value || '';
    let html;
    if (_isRichTextLang(lang)) {
      html = text;
    } else if (_isDocxLang(lang)) {
      html = document.querySelector('#doc-docx-preview .doc-docx-paper')?.innerHTML ||
        '<pre style="white-space:pre-wrap">' + text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;') + '</pre>';
    } else if (lang === 'markdown' && markdownModule?.mdToHtml) {
      html = markdownModule.mdToHtml(text, { shortcodes: false });
    } else {
      html = '<pre style="white-space:pre-wrap;font-size:11px;font-family:monospace;color:#000;background:#fff;">' +
        text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;') + '</pre>';
    }
    document.getElementById('doc-browser-print-frame')?.remove();
    const frame = document.createElement('iframe');
    frame.id = 'doc-browser-print-frame';
    frame.title = 'Document print view';
    frame.setAttribute('sandbox', 'allow-same-origin allow-modals');
    frame.style.cssText = 'position:fixed;left:-10000px;top:0;width:800px;height:600px;border:0;';
    document.body.appendChild(frame);
    try {
      const printDoc = frame.contentDocument;
      printDoc.open();
      printDoc.write('<!DOCTYPE html><html><head><meta charset="utf-8"></head><body></body></html>');
      printDoc.close();
      printDoc.title = _getExportBaseName();
      const container = printDoc.createElement('div');
      container.style.cssText = 'padding:20px;font-family:sans-serif;font-size:12px;color:#000;background:#fff;line-height:1.6;';
      container.innerHTML = html;
      if (_isRichTextLang(lang)) {
        const style = printDoc.createElement('style');
        style.textContent = _richTextExportCss();
        if (_isResearchDoc()) {
          style.textContent += _researchExportCss();
          container.classList.add('research-doc');
          container.style.fontSize = '';
          container.style.fontFamily = '';
          container.insertAdjacentHTML('afterbegin', _researchCoverHtml());
        }
        container.prepend(style);
      }
      await markdownModule.renderMath(container);
      await markdownModule.renderDiagramsForExport(container);
      const styles = [];
      document.querySelectorAll('link[rel="stylesheet"]').forEach(link => {
        if (!link.href.includes('/katex/')) return;
        const copy = printDoc.createElement('link');
        copy.rel = 'stylesheet';
        copy.href = link.href;
        styles.push(new Promise((resolve, reject) => {
          copy.onload = resolve;
          copy.onerror = () => reject(new Error('Math styles could not be loaded'));
        }));
        printDoc.head.appendChild(copy);
      });
      const printStyle = printDoc.createElement('style');
      printStyle.textContent = '@page { margin: 10mm; } body { margin: 0; } img { max-width: 100%; } pre { white-space: pre-wrap; overflow-wrap: anywhere; }'
        + '.mermaid-export{margin:1em 0;text-align:center;break-inside:avoid}.mermaid-export svg{max-width:100%;height:auto}';
      printDoc.head.appendChild(printStyle);
      printDoc.body.appendChild(printDoc.importNode(container, true));
      await Promise.all(styles);
      await printDoc.fonts.ready;
      await Promise.all(Array.from(printDoc.images, img => img.decode().catch(() => {})));
      frame.contentWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } catch (error) {
      frame.remove();
      if (uiModule) uiModule.showError('Could not open browser print: ' + (error.message || error));
    }
  }

  let _exportAnchor = null;
  const _converting = new Set();
  function _startConversion(op, docId) {
    const id = `${op}-${docId}`;
    if (_converting.has(id)) {
      if (uiModule) uiModule.showToast('Still working on it; see Running');
      return null;
    }
    _converting.add(id);
    const anchor = _exportAnchor?.isConnected ? _exportAnchor : null;
    anchor?.setAttribute('aria-busy', 'true');
    const stop = anchor ? trackWork(anchor, { key: `doc_import:${id}`, kind: 'doc_import' }) : () => {};
    return () => { _converting.delete(id); stop(); anchor?.removeAttribute('aria-busy'); };
  }

  async function _openLatexDialog() {
    if (!activeDocId) return;
    await _saveActiveDocBeforeExport();
    openLatexExportDialog({ apiBase: API_BASE, docId: activeDocId, research: _isResearchDoc(),
      fileName: _getExportBaseName(), html: async () => (await _renderedHtmlForPdf()).html });
  }

  async function exportAsDocx() {
    if (!activeDocId) return;
    const end = _startConversion('export', activeDocId);
    if (!end) return;
    try {
      const body = { html: (await _renderedHtmlForPdf()).html };
      const r = await fetch(`${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/export-docx`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin',
        body: JSON.stringify(body),
      });
      await throwIfNotOk(r, 'Export failed');
      _downloadBlob(await r.blob(), _getExportBaseName() + '.docx');
      if (uiModule) uiModule.showToast('Exported as DOCX');
    } catch (err) {
      if (uiModule) uiModule.showError(`Word export failed: ${err.message || err}`);
    } finally { end(); }
  }

  async function convertOriginalDocument(target) {
    if (!activeDocId) return;
    const end = _startConversion('convert', activeDocId);
    if (!end) return;
    try {
      const response = await fetch(
        `${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/convert-original/${target}`,
        { credentials: 'same-origin' },
      );
      await throwIfNotOk(response, 'Conversion failed');
      const blob = await response.blob();
      const disposition = response.headers.get('Content-Disposition') || '';
      const match = disposition.match(/filename="?([^";]+)"?/i);
      const filename = match?.[1] || `${_getExportBaseName()}.${target}`;
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (uiModule) uiModule.showToast(`Converted original file to ${target.toUpperCase()}`);
    } catch (error) {
      if (uiModule) uiModule.showError(error.message || String(error));
    } finally { end(); }
  }

  async function convertOriginalToPdfForSigning() {
    if (!activeDocId) return;
    const end = _startConversion('convert', activeDocId);
    if (!end) return;
    try {
      const response = await fetch(
        `${API_BASE}/api/document/${encodeURIComponent(activeDocId)}/convert-original/pdf`,
        { credentials: 'same-origin' },
      );
      await throwIfNotOk(response, 'Conversion failed');
      const blob = await response.blob();
      const source = docs.get(activeDocId);
      const name = `${source?.title || 'document'}.pdf`;
      const file = new File([blob], name, { type: 'application/pdf' });
      const form = new FormData();
      form.append('file', file);
      const sessionId = (sessionModule?.getCurrentSessionId?.() || _lastSessionId || '');
      if (sessionId) form.append('session_id', sessionId);
      const payload = await apiJson(`${API_BASE}/api/documents/import-pdf`, { form, fallback: 'Could not open converted PDF' });
      const docId = payload.doc_id || payload.id;
      if (!docId) throw new Error('Converted PDF did not return a document');
      const full = await apiJson(`${API_BASE}/api/document/${encodeURIComponent(docId)}`).catch(() => payload);
      addDocToTabs(full, full.session_id || sessionId);
      switchToDoc(full.id || docId);
      if (uiModule) uiModule.showToast('PDF opened — signature and annotation tools are ready');
    } catch (error) {
      if (uiModule) uiModule.showError(error.message || String(error));
    } finally { end(); }
  }

  export async function deleteActiveDocument() {
    if (!activeDocId) return;
    const doc = docs.get(activeDocId);
    const deletedId = activeDocId;
    try {
      const { confirmDocDelete } = await import('./referenceDialog.js');
      if (!(await confirmDocDelete(deletedId))) return;
    } catch (_) { /* no check: delete as before */ }
    try {
      await apiJson(`${API_BASE}/api/document/${activeDocId}`, { method: 'DELETE' });
      clearDocLinkCache();
      const tab = document.querySelector(`.doc-tab[data-doc-id="${activeDocId}"]`);
      if (tab) tab.remove();
      docs.delete(activeDocId);
      const remaining = Array.from(docs.keys());
      if (remaining.length > 0) {
        switchToDoc(remaining[0]);
      } else {
        setActiveDocId(null);
        closePanel();
      }
      undoToast('Document moved to Trash', 'documents', deletedId, {
        onRestored: () => { clearDocLinkCache(); loadDocument(deletedId); },
      });
    } catch (e) {
      console.error('Failed to delete document:', e);
      if (uiModule) uiModule.showError(`Could not delete the document: ${e.message || e}`);
    }
  }
