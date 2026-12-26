/** Document editor: the type (language) select, its icon picker and the type change. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { langIcon } from '../ui/widgets/langIcons.js?v=20260831richtexttools91';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { placeNear } from '../ui/widgets/placement.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { _syncHeaderActions } from './chrome.js';
import { updateLanguage } from './crud.js';
import { _emailRichbodyActive, _parseEmailHeader, _showRichTextEditor, _syncEmailRichbody, _syncRichEmptyImport } from './emailBody.js';
import { _hideEmailFields, _showEmailFields } from './emailCompose.js';
import { _setPdfViewActive } from './pdfPane.js';
import { _setDocxPreviewActive, _setMarkdownPreviewActive, exitHtmlPreview } from './previews.js';
import { saveDocument } from './save.js';
import { syncHighlighting } from './sourceView.js';
import { _autoSaveDebounce, _isDocxLang, _isRenderLang, _isRichTextLang, _setAutoSaveDebounce, activeDocId, docs } from './state.js';
import { _syncEditorPlaceholder } from './status.js';
import { _isFormBackedDoc } from './tabs.js';
import { docEditor, editorDocText } from './editorPort.js';

  /** Icon picker over `#doc-language-select`; the select stays the source of truth. */
  export function _wireLanguageSelect() {
    const ctx = { syncPicker: () => {} };
    _interceptLangSelectValue(ctx);

    _initLangPicker(ctx);
    document.getElementById('doc-language-select').addEventListener('change', () => _onLanguageChange(ctx));
  }

  function _syncLangIcon() {
    const iconEl = document.getElementById('doc-language-icon');
    const v = document.getElementById('doc-language-select')?.value || '';
    if (iconEl) iconEl.innerHTML = v ? langIcon(v, 14, { style: 'opacity:0.75;' }) : '';
    _syncEditorPlaceholder();
  }

  function _interceptLangSelectValue(ctx) {
    const ls = document.getElementById('doc-language-select');
    if (!ls) return;
    const desc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value');
    if (!desc || !desc.set) return;
    Object.defineProperty(ls, 'value', {
      configurable: true,
      get() { return desc.get.call(this); },
      set(v) { desc.set.call(this, v); _syncLangIcon(); ctx.syncPicker(); },
    });
    _syncLangIcon();
  }

  function _initLangPicker(ctx) {
    const ls = document.getElementById('doc-language-select');
    if (!ls || ls.dataset.pickerWired === '1') return;
    ls.dataset.pickerWired = '1';

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.id = 'doc-langpicker-trigger';
    trigger.className = 'doc-langpicker-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');

    const menu = document.createElement('div');
    menu.id = 'doc-langpicker-menu';
    menu.className = 'doc-langpicker-menu';
    menu.setAttribute('role', 'listbox');
    menu.style.display = 'none';

    _fillLangMenu(menu, ls, () => _close());

    ctx.syncPicker = () => {
      const v = ls.value || '';
      const sel = Array.from(ls.options).find(o => o.value === v) || ls.options[0];
      const ic = v
        ? langIcon(v, 14, { style: 'opacity:0.85;flex-shrink:0;' })
        : svgIcon('dot', { size: 14, attrs: 'style="opacity:0.5;flex-shrink:0;"' });
      trigger.innerHTML = ic +
        `<span class="doc-langpicker-label">${uiModule.esc(sel?.textContent || 'type')}</span>` +
        svgIcon('chevron-down', { size: 10, attrs: 'style="margin-left:4px;opacity:0.6;"' });
      menu.querySelectorAll('.doc-langpicker-item').forEach(r => {
        r.classList.toggle('is-selected', r.dataset.value === v);
      });
    };

    const _close = () => {
      menu.style.display = 'none';
      trigger.setAttribute('aria-expanded', 'false');
      document.removeEventListener('click', _outsideClick, true);
    };
    const _outsideClick = (e) => {
      if (!menu.contains(e.target) && !trigger.contains(e.target)) _close();
    };
    const _armEsc = toggledEscapeLayer(_close, () => menu.style.display !== 'none');

    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      const open = menu.style.display !== 'none';
      if (open) { _close(); return; }
      const r = trigger.getBoundingClientRect();
      menu.style.display = 'block';
      menu.style.visibility = 'hidden';
      menu.style.position = 'fixed';
      menu.style.zIndex = String(topPortalZ());
      menu.style.minWidth = r.width + 'px';
      menu.style.maxWidth = 'calc(100vw - 16px)';
      menu.style.maxHeight = 'min(60vh, calc(100dvh - 16px))';
      placeNear(r, menu);
      requestAnimationFrame(() => {
        placeNear(r, menu);
        menu.style.visibility = 'visible';
      });
      trigger.setAttribute('aria-expanded', 'true');
      document.addEventListener('click', _outsideClick, true);
      _armEsc();
    });

    ls.classList.add('doc-langpicker-native-hidden');
    const iconSpan = document.getElementById('doc-language-icon');
    if (iconSpan) iconSpan.remove();
    ls.parentNode.insertBefore(trigger, ls);
    document.body.appendChild(menu);

    ctx.syncPicker();
  }

  function _fillLangMenu(menu, ls, close) {
    menu.innerHTML = '';
    const options = Array.from(ls.options);
    const byValue = new Map(options.map(opt => [opt.value, opt]));
    const groups = [
      { label: 'Documents', values: ['richtext', 'markdown', 'docx', 'pdf'] },
      { label: 'Email & data', values: ['email', 'csv'] },
      {
        label: 'Code',
        values: options
          .map(opt => opt.value)
          .filter(value => !['richtext', 'markdown', 'docx', 'pdf', 'email', 'csv'].includes(value))
          .sort((a, b) => a.localeCompare(b)),
      },
    ];
    groups.forEach((group, groupIndex) => {
      const groupOptions = group.values.map(value => byValue.get(value)).filter(Boolean);
      if (!groupOptions.length) return;
      if (groupIndex) {
        const divider = document.createElement('div');
        divider.className = 'doc-langpicker-divider';
        divider.setAttribute('role', 'separator');
        menu.appendChild(divider);
      }
      const heading = document.createElement('div');
      heading.className = 'doc-langpicker-group';
      heading.textContent = group.label;
      heading.setAttribute('aria-hidden', 'true');
      menu.appendChild(heading);
      groupOptions.forEach(opt => {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'doc-langpicker-item';
      row.dataset.value = opt.value;
      row.setAttribute('role', 'option');
      const ic = opt.value
        ? langIcon(opt.value, 14, { style: 'opacity:0.85;' })
        : svgIcon('dot', { size: 14, attrs: 'style="opacity:0.5;"' });
      row.innerHTML = ic +
                      `<span class="doc-langpicker-label">${uiModule.esc(opt.textContent || opt.value)}</span>`;
      row.addEventListener('click', (e) => {
        e.stopPropagation();
        if (ls.value !== opt.value) {
          ls.value = opt.value;
          ls.dispatchEvent(new Event('change', { bubbles: true }));
        }
        close();
      });
      menu.appendChild(row);
      });
    });
  }

  function _onLanguageChange(ctx) {
    const staleRunOutput = document.getElementById('doc-run-output');
    if (staleRunOutput) {
      staleRunOutput.style.display = 'none';
      staleRunOutput.innerHTML = '';
    }
    const changingDoc = activeDocId && docs.get(activeDocId);
    const previousLanguage = changingDoc?.language || '';
    if (_isRichTextLang(previousLanguage)) {
      const rich = _emailRichbodyActive();
      if (rich) _syncEmailRichbody(rich);
    } else if (changingDoc && previousLanguage === 'email') {
      const rich = _emailRichbodyActive();
      const fields = _parseEmailHeader(changingDoc.content || '');
      changingDoc.content = rich ? rich.innerHTML : (fields.body || '');
    } else if (changingDoc && previousLanguage !== 'email') {
      changingDoc.content = editorDocText() || changingDoc.content || '';
    }
    _syncLangIcon();
    ctx.syncPicker();
    const val = document.getElementById('doc-language-select').value;
    const live = docEditor()?.value
      || docs.get(activeDocId)?.content || '';
    if (_isFormBackedDoc(live) && (val === 'pdf' || val === 'markdown')) {
      _setPdfViewActive(val === 'pdf');
      return;
    }
    if (activeDocId && docs.has(activeDocId)) {
      docs.get(activeDocId).userSetLanguage = (val !== '');
    }
    updateLanguage();
    syncHighlighting();
    const lang = document.getElementById('doc-language-select').value;
    const mdToolbar = document.getElementById('doc-md-toolbar');
    if (mdToolbar) {
      mdToolbar.style.display = '';
      if (mdToolbar._syncOverflow) requestAnimationFrame(mdToolbar._syncOverflow);
    }
    if (lang !== 'markdown') {
      _setMarkdownPreviewActive(false);
    }
    if (_isDocxLang(lang)) {
      _setDocxPreviewActive(true);
    } else {
      _setDocxPreviewActive(false);
    }
    if (lang !== 'csv') {
      const csvPreview = document.getElementById('doc-csv-preview');
      const wrap2 = document.getElementById('doc-editor-wrap');
      if (csvPreview) csvPreview.style.display = 'none';
      if (wrap2) wrap2.style.display = '';
    }
    if (!_isRenderLang(lang)) exitHtmlPreview();
    if (lang === 'email') {
      const doc = activeDocId && docs.get(activeDocId);
      if (doc) _showEmailFields(doc);
    } else if (_isRichTextLang(lang)) {
      _hideEmailFields();
      const doc = activeDocId && docs.get(activeDocId);
      if (doc) {
        doc.language = lang;
        _showRichTextEditor(doc);
        clearTimeout(_autoSaveDebounce);
        _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 300));
      }
    } else {
      _hideEmailFields();
    }
    _syncRichEmptyImport();
    _syncHeaderActions();
  }
