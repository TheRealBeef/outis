/** Document editor: email compose fields, recipients and attachments. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { searchPeople } from '../mail/shared.js';
import { langIcon } from '../ui/widgets/langIcons.js?v=20260831richtexttools91';
import spinnerModule from '../ui/widgets/spinner.js';
import { errorHtml, emptyHtml } from '../ui/widgets/panelStates.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _escHtml } from '../ui/widgets/escape.js';
import { detailText, apiJson, throwIfNotOk } from '../ui/boot/http.js';
import { placeNear } from '../ui/widgets/placement.js';
import { loadDocument } from './crud.js';
import { _emailBodyToHtml, _emailFieldsWithLocalDraft, _focusEmailBodyEnd, _parseEmailHeader, _renderStreamingEmailBody, _setEmailHeaderCollapsed, _setEmailHeaderInputValue, _syncEmailHeaderSummary, _wireEmailRichbody } from './emailBody.js';
import { _renderComposeAttachments } from './richImages.js';
import { _hideRichSelectionToolbar, _hideRichSlashMenu } from './richTools.js';
import { saveDocument } from './save.js';
import { syncHighlighting } from './sourceView.js';
import { API_BASE, _attachMenuEscUnreg, _autoSaveDebounce, _emailStreamAnimFrame, _outisAttachMenu, _setAttachMenuEscUnreg, _setAutoSaveDebounce, _setEmailStreamAnimFrame, _setEmailStreamRenderedBody, _setEmailStreamTargetBody, _setOutisAttachMenu, activeDocId, docs } from './state.js';

  export function _showEmailFields(doc, { applyLocalDraft = true, forceHeaderFields = false } = {}) {
    const emailHeader = document.getElementById('doc-email-header');
    const emailActions = document.getElementById('doc-email-actions');
    document.getElementById('doc-email-richbody')?.classList.remove('richtext-mode', 'research-doc');
    const mdToolbar = document.getElementById('doc-md-toolbar');
    if (mdToolbar) {
      mdToolbar.style.display = '';
      if (mdToolbar._syncOverflow) requestAnimationFrame(mdToolbar._syncOverflow);
    }
    document.querySelectorAll('.md-toolbar-email-hide').forEach(el => { el.style.display = 'none'; });
    document.querySelectorAll('.md-toolbar-email-only').forEach(el => { el.style.display = 'inline-flex'; });
    if (emailHeader) emailHeader.style.display = '';
    if (emailActions) emailActions.style.display = '';
    const docActions = document.getElementById('doc-editor-actions');
    if (docActions) docActions.style.display = 'none';
    const docFooter = document.getElementById('doc-actions-footer');
    if (docFooter) docFooter.style.display = 'none';
    if (emailActions) {
      const _lang = document.getElementById('doc-language-select');
      const _langPicker = document.getElementById('doc-langpicker-trigger');
      const _sendSplit = emailActions.querySelector('.email-send-split');
      if (_lang && _sendSplit) emailActions.insertBefore(_lang, _sendSplit);
      if (_langPicker && _sendSplit) {
        _langPicker.classList.add('doc-langpicker-email-compact');
        _langPicker.title = 'Change document type';
        emailActions.insertBefore(_langPicker, _sendSplit);
      }
    }
    document.getElementById('doc-editor-textarea')?.classList.add('email-mode');
    document.getElementById('doc-editor-code')?.classList.add('email-mode');
    document.getElementById('doc-editor-highlight')?.classList.add('email-mode');
    let fields = _parseEmailHeader(doc.content || '');
    if (applyLocalDraft) fields = _emailFieldsWithLocalDraft(fields);
    const preserveEmailHeader = !!(fields.sourceUid || fields.inReplyTo || fields.references);
    const subjectInput = document.getElementById('doc-email-subject');
    const textarea = document.getElementById('doc-editor-textarea');
    _setEmailHeaderInputValue('doc-email-to', fields.to, { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    _setEmailHeaderInputValue('doc-email-subject', fields.subject, { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    _setEmailHeaderCollapsed(!!(doc && doc._emailHeaderCollapsed), { manual: false });
    if (subjectInput && !subjectInput._emailTabBodyBound) {
      subjectInput._emailTabBodyBound = true;
      subjectInput.addEventListener('keydown', (e) => {
        if (e.key === 'Tab' && !e.shiftKey) {
          e.preventDefault();
          _focusEmailBodyEnd();
        }
      });
    }
    _setEmailHeaderInputValue('doc-email-in-reply-to', fields.inReplyTo, { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    _setEmailHeaderInputValue('doc-email-references', fields.references, { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    _setEmailHeaderInputValue('doc-email-source-uid', fields.sourceUid || '', { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    _setEmailHeaderInputValue('doc-email-source-folder', fields.sourceFolder || '', { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    const unreadBtn = document.getElementById('doc-email-unread-btn');
    if (unreadBtn) unreadBtn.style.display = fields.sourceUid ? '' : 'none';
    const attDiv = document.getElementById('doc-email-attachments');
    if (attDiv) {
      attDiv.innerHTML = '';
      if (fields.attachments && fields.attachments.length > 0 && fields.sourceUid) {
        attDiv.style.display = '';
        for (const att of fields.attachments) {
          const isPdf = (att.filename || '').toLowerCase().endsWith('.pdf');
          const sizeKb = att.size > 0 ? `${Math.round(att.size / 1024)} KB` : '';
          const chipHtml = `${svgIcon('paperclip', { size: 12 })}<span>${_escHtml(att.filename)}</span><span class="att-size">${sizeKb}</span>`;
          const _withSpinner = async (chip, fn) => {
            if (chip.dataset.loading === '1') return;
            chip.dataset.loading = '1';
            const orig = chip.innerHTML;
            chip.innerHTML = '';
            const sp = spinnerModule.createWhirlpool(14);
            sp.style.marginRight = '6px';
            chip.appendChild(sp);
            const lbl = document.createElement('span');
            lbl.textContent = att.filename;
            chip.appendChild(lbl);
            try { await fn(); }
            finally { chip.dataset.loading = ''; chip.innerHTML = orig; }
          };
          if (isPdf) {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'email-attachment-chip email-attachment-chip-pdf';
            chip.title = att.filename;
            chip.innerHTML = chipHtml;
            chip.addEventListener('click', () => _withSpinner(chip, async () => {
              try {
                const folderQs = encodeURIComponent(fields.sourceFolder || 'INBOX');
                const res = await fetch(`${API_BASE}/api/email/attachment-as-doc/${encodeURIComponent(fields.sourceUid)}/${att.index}?folder=${folderQs}`, { method: 'POST' });
                const data = await res.json();
                if (data.doc_id) {
                  await loadDocument(data.doc_id);
                } else if (uiModule) {
                  uiModule.showError(data.error || 'Failed to open PDF');
                  window.open(`${API_BASE}/api/email/attachment/${encodeURIComponent(fields.sourceUid)}/${att.index}?folder=${folderQs}`, '_blank');
                }
              } catch (e) {
                console.error('Open PDF attachment failed:', e);
                if (uiModule) uiModule.showError('Failed to open PDF');
              }
            }));
            attDiv.appendChild(chip);
          } else {
            const chip = document.createElement('button');
            chip.type = 'button';
            chip.className = 'email-attachment-chip';
            chip.title = `Download ${att.filename}`;
            chip.innerHTML = chipHtml;
            chip.addEventListener('click', () => _withSpinner(chip, async () => {
              try {
                const folderQs = encodeURIComponent(fields.sourceFolder || 'INBOX');
                const res = await fetch(`${API_BASE}/api/email/attachment/${encodeURIComponent(fields.sourceUid)}/${att.index}?folder=${folderQs}`);
                await throwIfNotOk(res, 'Download failed');
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url; a.download = att.filename;
                document.body.appendChild(a);
                a.click();
                a.remove();
                setTimeout(() => URL.revokeObjectURL(url), 1000);
              } catch (e) {
                console.error('Download attachment failed:', e);
                if (uiModule) uiModule.showError('Download failed: ' + e.message);
              }
            }));
            attDiv.appendChild(chip);
          }
        }
      } else {
        attDiv.style.display = 'none';
      }
    }
    if (textarea) {
      textarea.value = fields.body;
      textarea.style.display = 'none';
      if (doc) doc._originalBody = fields.body;
      syncHighlighting();
    }
    const _rich = document.getElementById('doc-email-richbody');
    const _srcWrap = document.getElementById('doc-editor-wrap');
    if (_rich && _srcWrap) {
      _srcWrap.style.display = 'none';
      if (textarea) textarea.style.display = 'none';
      _rich.style.display = '';
      if (_emailStreamAnimFrame) cancelAnimationFrame(_emailStreamAnimFrame);
      _setEmailStreamAnimFrame(null);
      _setEmailStreamRenderedBody(fields.body || '');
      _setEmailStreamTargetBody(fields.body || '');
      _rich.innerHTML = _emailBodyToHtml(fields.body);
      _wireEmailRichbody(_rich);
      setTimeout(() => {
        try {
          const _isTouch = ('ontouchstart' in window) || (navigator.maxTouchPoints || 0) > 0;
          if (!_isTouch) _focusEmailBodyEnd();
          _rich.scrollTop = 0;
        } catch (_) {}
      }, 50);
    }
    _renderComposeAttachments();
    const ccRow = document.getElementById('doc-email-cc-row');
    const bccRow = document.getElementById('doc-email-bcc-row');
    const ccToggle = document.getElementById('doc-email-show-cc');
    _setEmailHeaderInputValue('doc-email-cc', fields.cc || '', { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    _setEmailHeaderInputValue('doc-email-bcc', fields.bcc || '', { preserveFocused: !forceHeaderFields, preserveNonEmpty: preserveEmailHeader && !forceHeaderFields });
    const hasCcBcc = !!(
      fields.cc ||
      fields.bcc ||
      document.getElementById('doc-email-cc')?.value ||
      document.getElementById('doc-email-bcc')?.value
    );
    if (ccRow) ccRow.style.display = hasCcBcc ? '' : 'none';
    if (bccRow) bccRow.style.display = hasCcBcc ? '' : 'none';
    if (ccToggle) ccToggle.style.display = hasCcBcc ? 'none' : '';
    _syncEmailHeaderSummary();
    _stageForwardedSourceAttachments(fields).catch(err => console.error('Forward attachment staging failed:', err));
  }

  export function _syncStreamingEmailFields(doc) {
    if (!doc) return;
    const fields = _parseEmailHeader(doc.content || '');
    const rich = document.getElementById('doc-email-richbody');
    const srcWrap = document.getElementById('doc-editor-wrap');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!rich || rich.style.display === 'none') {
      _showEmailFields(doc);
      return;
    }

    _setEmailHeaderInputValue('doc-email-to', fields.to, { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-subject', fields.subject, { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-in-reply-to', fields.inReplyTo, { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-references', fields.references, { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-source-uid', fields.sourceUid || '', { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-source-folder', fields.sourceFolder || '', { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-cc', fields.cc || '', { preserveNonEmpty: true });
    _setEmailHeaderInputValue('doc-email-bcc', fields.bcc || '', { preserveNonEmpty: true });

    const unreadBtn = document.getElementById('doc-email-unread-btn');
    if (unreadBtn) unreadBtn.style.display = fields.sourceUid ? '' : 'none';
    const ccRow = document.getElementById('doc-email-cc-row');
    const bccRow = document.getElementById('doc-email-bcc-row');
    const ccToggle = document.getElementById('doc-email-show-cc');
    const hasCcBcc = !!(fields.cc || fields.bcc);
    if (ccRow) ccRow.style.display = hasCcBcc ? '' : 'none';
    if (bccRow) bccRow.style.display = hasCcBcc ? '' : 'none';
    if (ccToggle) ccToggle.style.display = hasCcBcc ? 'none' : '';

    if (srcWrap) srcWrap.style.display = 'none';
    rich.style.display = '';
    _renderStreamingEmailBody(fields.body || '');
    if (doc._originalBody == null) doc._originalBody = fields.body || '';
    _syncEmailHeaderSummary();
  }

  export async function _uploadComposeFiles(files) {
    const list = Array.from(files || []);
    if (list.length === 0) return;
    const doc = docs.get(activeDocId);
    if (!doc) return;
    if (doc.language !== 'email') return;
    if (!doc._composeAtts) doc._composeAtts = [];

    for (const file of list) {
      try {
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch(`${API_BASE}/api/email/compose-upload`, {
          method: 'POST',
          body: fd,
        });
        const data = await res.json();
        if (data.success) {
          doc._composeAtts.push({
            token: data.token,
            filename: data.filename,
            size: data.size,
          });
        } else {
          if (uiModule) uiModule.showError(`Failed to upload ${file.name}: ${data.error || ''}`);
        }
      } catch (err) {
        if (uiModule) uiModule.showError(`Failed to upload ${file.name}`);
      }
    }
    _renderComposeAttachments();
  }

  async function _stageForwardedSourceAttachments(fields) {
    const doc = docs.get(activeDocId);
    if (!doc || doc.language !== 'email') return;
    if (!fields?.forwardAttachments || !fields.sourceUid || !Array.isArray(fields.attachments) || fields.attachments.length === 0) return;
    const sourceKey = `${fields.sourceFolder || 'INBOX'}:${fields.sourceUid}:${fields.attachments.map(a => a.index).join(',')}`;
    if (doc._forwardedAttachmentSourceKey === sourceKey) return;
    doc._forwardedAttachmentSourceKey = sourceKey;
    if (!doc._composeAtts) doc._composeAtts = [];
    const existingForwarded = new Set(doc._composeAtts.filter(a => a.forwardedSourceKey === sourceKey).map(a => String(a.sourceIndex)));
    let added = 0;
    for (const att of fields.attachments) {
      const sourceIndex = String(att.index);
      if (existingForwarded.has(sourceIndex)) continue;
      try {
        const folderQs = encodeURIComponent(fields.sourceFolder || 'INBOX');
        const res = await fetch(`${API_BASE}/api/email/compose-from-attachment/${encodeURIComponent(fields.sourceUid)}/${encodeURIComponent(att.index)}?folder=${folderQs}`, {
          method: 'POST',
          credentials: 'same-origin',
        });
        const data = await res.json();
        if (!data.success) throw new Error(data.error || 'failed');
        doc._composeAtts.push({
          token: data.token,
          filename: data.filename || att.filename,
          size: data.size || att.size || 0,
          forwardedSourceKey: sourceKey,
          sourceIndex,
        });
        added += 1;
      } catch (err) {
        console.error('Failed to stage forwarded attachment:', err);
        if (uiModule) uiModule.showError(`Forward attachment failed: ${att.filename || 'attachment'}`);
      }
    }
    if (added) {
      _renderComposeAttachments();
      clearTimeout(_autoSaveDebounce);
      _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
    }
  }

  export async function _handleAttachUpload(e) {
    const files = Array.from(e.target.files || []);  // clearing the input empties the live list
    e.target.value = '';
    await _uploadComposeFiles(files);
  }

  export function _closeOutisAttachMenu() {
    if (_outisAttachMenu) {
      _outisAttachMenu.remove();
      _setOutisAttachMenu(null);
    }
    document.removeEventListener('click', _attachMenuOutsideClick, true);
    if (_attachMenuEscUnreg) { _attachMenuEscUnreg(); _setAttachMenuEscUnreg(null); }
  }

  export function _attachMenuOutsideClick(e) {
    if (_outisAttachMenu && !_outisAttachMenu.contains(e.target)) _closeOutisAttachMenu();
  }

  export function _positionOutisAttachMenu(anchor, menu) {
    if (!anchor?.getBoundingClientRect) return;
    placeNear(anchor, menu, { gap: 6 });
    requestAnimationFrame(() => placeNear(anchor, menu, { gap: 6 }));
  }

  function _outisAttachLabel(item, kind) {
    if (kind === 'gallery') {
      return item.caption || item.prompt || item.filename || 'Gallery image';
    }
    return item.title || 'Untitled document';
  }

  async function _stageOutisAttachment(kind, id) {
    const doc = docs.get(activeDocId);
    if (!doc || doc.language !== 'email') return null;
    if (!doc._composeAtts) doc._composeAtts = [];
    const data = await apiJson(`${API_BASE}/api/email/compose-from-outis`, { body: { kind, id } });
    if (!data?.success) throw new Error(detailText(data, 'Not attached'));
    doc._composeAtts.push({
      token: data.token,
      filename: data.filename,
      size: data.size || 0,
    });
    return data;
  }

  async function _stageOutisZip(items) {
    const doc = docs.get(activeDocId);
    if (!doc || doc.language !== 'email') return null;
    if (!doc._composeAtts) doc._composeAtts = [];
    const data = await apiJson(`${API_BASE}/api/email/compose-from-outis-zip`, { body: { items } });
    if (!data?.success) throw new Error(detailText(data, 'Not attached'));
    doc._composeAtts.push({
      token: data.token,
      filename: data.filename,
      size: data.size || 0,
    });
    return data;
  }

  function _afterOutisAttachmentsAdded(count, label) {
    _renderComposeAttachments();
    clearTimeout(_autoSaveDebounce);
    _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
    if (uiModule) uiModule.showToast(count > 1 ? `Attached ${count} items` : `Attached ${label || 'item'}`);
  }

  async function _attachOutisItem(kind, id, label, opts = {}) {
    try {
      const data = await _stageOutisAttachment(kind, id);
      if (!data) return;
      _afterOutisAttachmentsAdded(1, label || data.filename);
      if (!opts.keepOpen) _closeOutisAttachMenu();
    } catch (err) {
      console.error('Failed to attach Outis item:', err);
      if (uiModule) uiModule.showError('Failed to attach from Outis');
    }
  }

  function _selectedOutisAttachRows(menu) {
    return Array.from(menu?.querySelectorAll?.('.email-outis-attach-row.is-selected') || []);
  }

  function _syncOutisAttachSelection(menu) {
    const selected = _selectedOutisAttachRows(menu);
    const bar = menu?.querySelector?.('.email-outis-attach-actions');
    const count = menu?.querySelector?.('.email-outis-attach-count');
    const attachBtn = menu?.querySelector?.('.email-outis-attach-selected');
    if (bar) bar.style.display = '';
    if (count) count.textContent = selected.length ? `${selected.length} selected` : 'Select items to attach';
    if (attachBtn) attachBtn.disabled = selected.length === 0;
  }

  export async function _attachSelectedOutisItems(menu) {
    const rows = _selectedOutisAttachRows(menu);
    if (!rows.length) return;
    const btn = menu.querySelector('.email-outis-attach-selected');
    if (btn) {
      btn.disabled = true;
      btn.classList.add('is-loading');
    }
    let added = 0;
    try {
      const items = rows.map(row => ({ kind: row.dataset.kind, id: row.dataset.id })).filter(x => x.kind && x.id);
      let zip = false;
      if (items.length > 5) {
        zip = await uiModule.styledConfirm(`Attach ${items.length} files as one zip?`, { confirmText: 'Zip', cancelText: 'Separate' });
      }
      if (zip) {
        await _stageOutisZip(items);
        added = 1;
      } else {
        for (const item of items) {
          await _stageOutisAttachment(item.kind, item.id);
          added += 1;
        }
      }
      _afterOutisAttachmentsAdded(added, zip ? 'outis-attachments.zip' : undefined);
      _closeOutisAttachMenu();
    } catch (err) {
      console.error('Failed to attach selected Outis items:', err);
      if (uiModule) uiModule.showError(added ? `Attached ${added}, then failed` : 'Failed to attach from Outis');
      _renderComposeAttachments();
    } finally {
      if (btn) {
        btn.classList.remove('is-loading');
        btn.disabled = false;
      }
    }
  }

  export async function _loadOutisAttachItems(menu, kind) {
    const list = menu.querySelector('.email-outis-attach-list');
    if (!list) return;
    menu.dataset.odyAttachKind = kind;
    list.replaceChildren(spinnerModule.createLoadingRow('Loading…', 14));
    menu.querySelectorAll('[data-ody-attach-kind]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.odyAttachKind === kind);
    });
    const q = (menu.querySelector('.email-outis-attach-search')?.value || '').trim();
    try {
      const params = new URLSearchParams({ sort: 'recent', limit: '20' });
      if (q) params.set('search', q);
      const endpoint = kind === 'gallery'
        ? `${API_BASE}/api/gallery/library?${params}`
        : `${API_BASE}/api/documents/library?${params}`;
      const data = await apiJson(endpoint);
      const items = kind === 'gallery'
        ? (Array.isArray(data?.items) ? data.items : Array.isArray(data?.images) ? data.images : [])
        : (Array.isArray(data?.documents) ? data.documents : Array.isArray(data?.items) ? data.items : []);
      if (!items.length) {
        list.innerHTML = emptyHtml({ text: q ? 'No matches.' : `No ${kind === 'gallery' ? 'images' : 'documents'} yet.`, compact: true });
        _syncOutisAttachSelection(menu);
        return;
      }
      list.innerHTML = '';
      for (const item of items) {
        const label = _outisAttachLabel(item, kind);
        const row = document.createElement('button');
        row.type = 'button';
        row.className = `email-outis-attach-row ${kind === 'gallery' ? 'is-gallery' : ''}`;
        row.dataset.id = item.id || '';
        row.dataset.kind = kind;
        if (kind === 'gallery') {
          row.innerHTML = `
            <span class="email-outis-attach-dot" aria-hidden="true"></span>
            <span class="email-outis-attach-thumb"></span>
            <span class="email-outis-attach-main">
              <span class="email-outis-attach-title">${_escHtml(label)}</span>
              <span class="email-outis-attach-meta">${_escHtml(item.filename || 'image')}</span>
            </span>
          `;
          if (item.url) {
            const img = document.createElement('img');
            img.alt = '';
            img.src = `${API_BASE}${item.url}`;
            row.querySelector('.email-outis-attach-thumb').appendChild(img);
          }
        } else {
          row.innerHTML = `
            <span class="email-outis-attach-dot" aria-hidden="true"></span>
            <span class="email-outis-attach-icon">${langIcon(item.language || 'text', 14, { style: 'opacity:0.8;' })}</span>
            <span class="email-outis-attach-main">
              <span class="email-outis-attach-title">${_escHtml(label)}</span>
              <span class="email-outis-attach-meta">${_escHtml(item.language || 'text')}</span>
            </span>
          `;
        }
        row.addEventListener('click', (ev) => {
          ev.preventDefault();
          row.classList.toggle('is-selected');
          _syncOutisAttachSelection(menu);
        });
        row.addEventListener('dblclick', () => _attachOutisItem(kind, item.id, label, { keepOpen: false }));
        list.appendChild(row);
      }
      _syncOutisAttachSelection(menu);
    } catch (err) {
      console.error('Failed to load Outis attach items:', err);
      list.innerHTML = errorHtml({ text: 'The list could not be loaded.', compact: true });
    }
  }

  function _splitRecipientsAndFragment(rawValue) {
    const cut = (rawValue || '').lastIndexOf(',');
    if (cut < 0) return { confirmed: '', fragment: (rawValue || '').trimStart() };
    return {
      confirmed: rawValue.slice(0, cut + 1).trimStart(),
      fragment: rawValue.slice(cut + 1).trimStart(),
    };
  }

  function _commitRecipient(input, sugg, email) {
    if (!input) return;
    const { confirmed } = _splitRecipientsAndFragment(input.value);
    const head = confirmed ? confirmed.replace(/\s+$/, '') + ' ' : '';
    input.value = head + email + ', ';
    if (sugg) sugg.style.display = 'none';
    input.focus();
    const end = input.value.length;
    try { input.setSelectionRange(end, end); } catch (_) {}
  }

  function _showContactSearchStatus(sugg, message, state = '') {
    sugg.innerHTML = '';
    const notice = document.createElement('div');
    notice.className = `contact-suggestion-status${state ? ` is-${state}` : ''}`;
    notice.setAttribute('role', 'status');
    notice.textContent = message;
    sugg.appendChild(notice);
    sugg.style.display = '';
  }

  async function _searchContacts(input, sugg) {
    if (!input || !sugg) return;
    const { fragment } = _splitRecipientsAndFragment(input.value);
    if (!fragment || fragment.length < 1) { sugg.style.display = 'none'; return; }
    const searchedFragment = fragment;
    _showContactSearchStatus(sugg, 'Searching contacts...', 'loading');
    try {
      const results = (await searchPeople(fragment)).slice(0, 10);
      if (_splitRecipientsAndFragment(input.value).fragment !== searchedFragment) return;
      if (results.length === 0) {
        sugg.style.display = 'none';
        return;
      }
      const already = new Set(
        (input.value || '').split(',').map(s => {
          const m = s.match(/<([^>]+)>/);
          return (m ? m[1] : s).trim().toLowerCase();
        }).filter(Boolean)
      );
      sugg.innerHTML = '';
      sugg.dataset.navStarted = '0';
      let count = 0;
      for (const c of results) {
        for (const em of (c.emails || [])) {
          if (already.has(em.toLowerCase())) continue;
          const item = document.createElement('div');
          item.className = 'contact-suggestion';
          item.setAttribute('role', 'option');
          item.setAttribute('aria-selected', 'false');
          item.innerHTML = `<span class="contact-name">${_escHtml(c.name)}</span><span class="contact-email">${_escHtml(em)}</span>`;
          item.addEventListener('mouseenter', () => {
            sugg.dataset.navStarted = '1';
            sugg.querySelectorAll('.contact-suggestion').forEach(it => {
              it.classList.toggle('active', it === item);
              it.setAttribute('aria-selected', it === item ? 'true' : 'false');
            });
          });
          item.addEventListener('mousedown', (e) => { e.preventDefault(); _commitRecipient(input, sugg, em); });
          item.addEventListener('click', (e) => { e.preventDefault(); _commitRecipient(input, sugg, em); });
          sugg.appendChild(item);
          count += 1;
        }
      }
      if (count === 0) { sugg.style.display = 'none'; return; }
      sugg.style.display = '';
    } catch (e) {
      if (_splitRecipientsAndFragment(input.value).fragment !== searchedFragment) return;
      _showContactSearchStatus(sugg, 'Unable to search contacts.', 'unavailable');
    }
  }

  export function _wireRecipientAutocomplete(inputId, suggId) {
    const input = document.getElementById(inputId);
    const sugg = document.getElementById(suggId);
    if (!input || !sugg) return;
    let timer = null;
    input.addEventListener('input', () => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => _searchContacts(input, sugg), 150);
    });
    input.addEventListener('blur', () => {
      setTimeout(() => { sugg.style.display = 'none'; }, 200);
    });
    input.addEventListener('keydown', (e) => {
      const open = sugg.style.display !== 'none';
      const items = open ? sugg.querySelectorAll('.contact-suggestion') : [];
      const active = open ? sugg.querySelector('.contact-suggestion.active') : null;
      let idx = active ? Array.from(items).indexOf(active) : -1;
      const setActive = (nextIdx) => {
        items.forEach((it, i) => {
          const on = i === nextIdx;
          it.classList.toggle('active', on);
          it.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        if (items[nextIdx]) {
          items[nextIdx].scrollIntoView({ block: 'nearest' });
        }
      };
      if (open && e.key === 'ArrowDown') {
        e.preventDefault();
        if (!items.length) return;
        if (sugg.dataset.navStarted !== '1') {
          idx = Math.max(0, idx);
          sugg.dataset.navStarted = '1';
        } else {
          idx = Math.min(items.length - 1, idx + 1);
        }
        setActive(idx);
      } else if (open && e.key === 'ArrowUp') {
        e.preventDefault();
        if (!items.length) return;
        sugg.dataset.navStarted = '1';
        idx = Math.max(0, idx - 1);
        setActive(idx);
      } else if (e.key === 'Enter') {
        if (active) {
          e.preventDefault();
          const em = active.querySelector('.contact-email')?.textContent?.trim();
          if (em) _commitRecipient(input, sugg, em);
        } else {
          const { fragment } = _splitRecipientsAndFragment(input.value);
          if (/^[^@\s,]+@[^@\s,]+\.[^@\s,]+$/.test(fragment.trim())) {
            e.preventDefault();
            _commitRecipient(input, sugg, fragment.trim());
          }
        }
      } else if (e.key === 'Tab' && active) {
        e.preventDefault();
        const em = active.querySelector('.contact-email')?.textContent?.trim();
        if (em) _commitRecipient(input, sugg, em);
      } else if (e.key === 'Escape') {
        if (sugg.style.display !== 'none') e.preventDefault();
        sugg.style.display = 'none';
      } else if (e.key === ',' || (e.key === ' ' && input.value.trim().endsWith(','))) {
        if (active) {
          e.preventDefault();
          const em = active.querySelector('.contact-email')?.textContent?.trim();
          if (em) _commitRecipient(input, sugg, em);
        }
      }
    });
  }

  export function _hideEmailFields() {
    _hideRichSelectionToolbar();
    _hideRichSlashMenu();
    const emailHeader = document.getElementById('doc-email-header');
    const emailActions = document.getElementById('doc-email-actions');
    if (emailHeader) emailHeader.style.display = 'none';
    if (emailActions) emailActions.style.display = 'none';
    document.querySelectorAll('.md-toolbar-email-hide').forEach(el => { el.style.display = ''; });
    document.querySelectorAll('.md-toolbar-email-only').forEach(el => { el.style.display = 'none'; });
    const docActions = document.getElementById('doc-editor-actions');
    if (docActions) docActions.style.display = '';
    const docFooter = document.getElementById('doc-actions-footer');
    if (docFooter) docFooter.style.display = '';
    if (docFooter) {
      const _lang = document.getElementById('doc-language-select');
      const _langPicker = document.getElementById('doc-langpicker-trigger');
      const _split = docFooter.querySelector('#doc-copy-export-split');
      if (_lang && _split) docFooter.insertBefore(_lang, _split);
      if (_langPicker && _split) {
        _langPicker.classList.remove('doc-langpicker-email-compact');
        _langPicker.title = 'Change document type';
        docFooter.insertBefore(_langPicker, _split);
      }
    }
    const _rich = document.getElementById('doc-email-richbody');
    if (_rich) {
      _rich.style.display = 'none';
      _rich.classList.remove('richtext-mode', 'research-doc');
      _rich.setAttribute('aria-label', 'Email body');
    }
    const _srcWrap = document.getElementById('doc-editor-wrap');
    if (_srcWrap) _srcWrap.style.display = '';
    document.getElementById('doc-editor-textarea')?.style.removeProperty('display');
    document.getElementById('doc-editor-textarea')?.classList.remove('email-mode');
    document.getElementById('doc-editor-code')?.classList.remove('email-mode');
    document.getElementById('doc-editor-highlight')?.classList.remove('email-mode');
  }
