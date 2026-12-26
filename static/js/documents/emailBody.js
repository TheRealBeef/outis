/** Document editor: email draft body: header parsing, local drafts, rich body editor, streaming and focus. */

import markdownModule from '../ui/widgets/markdown.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { dropZone } from '../ui/widgets/dropZone.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';
import { autoTitleFromContent } from './crud.js';
import { _appendRichTableRow, _applyRichImageAction, _currentBlockTag, _normalizeRichLinkUrl, _richLinkAtRange, _richSelectionCell, applyMdFormat } from './richFormat.js';
import { _activeRichImage, _clearRichImageSelection, _isMarkdownImageFile, _normalizeRichTextImages, _selectRichImage, _selectedRichImage, _uploadMarkdownImages } from './richImages.js';
import { _applyRichBlockInputRule, _chooseRichSlashCommand, _cleanRichTextPasteHtml, _followRichSelectionToolbarLayout, _handleRichChecklistEnter, _handleRichHeadingEnter, _hideRichSelectionToolbar, _hideRichSlashMenu, _insertSmartRichPasteLink, _isRichInlineCodeMarker, _normalizeRichChecklists, _normalizeRichInlineCode, _renderRichSlashMenu, _richSelectedSpacingBlockIndexes, _richSelectionChecklistItem, _richSelectionInlineCode, _richSelectionToolbar, _richSlashContext, _richSlashMenu, _richSpacingBlocks, _scheduleRichSelectionToolbar, _setRichChecklistItemChecked, _syncRichSlashMenu } from './richTools.js';
import { _dropVersionPreview, saveDocument } from './save.js';
import { _selections, clearSelection, updateRichSelectionState } from './selection.js';
import { syncHighlighting } from './sourceView.js';
import { _emailStreamAnimFrame, _emailStreamRenderedBody, _emailStreamTargetBody, _isRichTextLang, _richInlineCodeTypingArmed, _richSlashActiveIndex, _setEmailStreamAnimFrame, _setEmailStreamRenderedBody, _setEmailStreamTargetBody, _setRichImageInsertRange, _setRichInlineCodeTypingArmed, _setRichSlashActiveIndex, activeDocId, docs } from './state.js';
import { _markDocumentDirty, _refreshDocumentOutline, _scheduleDocumentHistoryControls, _scheduleDocumentStats } from './status.js';
import { _RICH_FONT_SIZE_PX, _richDropdownCurrentActions } from './toolbar.js';
  let _emailHeaderManualExpandUntil = 0;

  let _emailLocalDraftDebounce = null;
  export let _emailRichbodySaveDebounce = null;
  const _EMAIL_LOCAL_DRAFT_PREFIX = 'outis.email.replyDraft.v1:';


  function _unfoldEmailHeaderLines(header) {
    const lines = [];
    for (const rawLine of String(header || '').replace(/\r\n/g, '\n').split('\n')) {
      if (/^[ \t]/.test(rawLine) && lines.length) {
        lines[lines.length - 1] += ' ' + rawLine.trim();
      } else {
        lines.push(rawLine);
      }
    }
    return lines;
  }

  export function _parseEmailHeader(content) {
    const empty = { to: '', cc: '', bcc: '', subject: '', inReplyTo: '', references: '', sourceUid: '', sourceFolder: '', forwardAttachments: false, attachments: [], body: content || '' };
    if (!content) return empty;
    const parts = content.split(/\n---\n/);
    if (parts.length < 2) return empty;
    const header = parts[0];
    const body = parts.slice(1).join('\n---\n');
    const fields = { to: '', cc: '', bcc: '', subject: '', inReplyTo: '', references: '', sourceUid: '', sourceFolder: '', forwardAttachments: false, attachments: [], body: body };
    for (const line of _unfoldEmailHeaderLines(header)) {
      const m = line.match(/^(To|Cc|Bcc|Subject|In-Reply-To|References|X-Source-UID|X-Source-Folder|X-Forward-Attachments|X-Attachments):\s*(.*)$/i);
      if (m) {
        let key = m[1].toLowerCase();
        if (key === 'in-reply-to') key = 'inReplyTo';
        else if (key === 'x-source-uid') key = 'sourceUid';
        else if (key === 'x-source-folder') key = 'sourceFolder';
        else if (key === 'x-forward-attachments') {
          fields.forwardAttachments = /^(1|true|yes)$/i.test((m[2] || '').trim());
          continue;
        }
        else if (key === 'x-attachments') {
          fields.attachments = m[2].trim().split('|').map(a => {
            const [index, filename, size] = a.split(':');
            return { index: parseInt(index), filename, size: parseInt(size) };
          });
          continue;
        }
        fields[key] = m[2].trim();
      }
    }
    return fields;
  }

  export function _buildEmailContent(to, subject, inReplyTo, references, body, sourceUid, sourceFolder, cc, bcc) {
    let header = `To: ${to}`;
    if (cc) header += `\nCc: ${cc}`;
    if (bcc) header += `\nBcc: ${bcc}`;
    header += `\nSubject: ${subject}`;
    if (inReplyTo) header += `\nIn-Reply-To: ${inReplyTo}`;
    if (references) header += `\nReferences: ${references}`;
    if (sourceUid) header += `\nX-Source-UID: ${sourceUid}`;
    if (sourceFolder) header += `\nX-Source-Folder: ${sourceFolder}`;
    return header + '\n---\n' + body;
  }

  function _looksLikeWrappedEmailContent(text) {
    const t = String(text || '').replace(/\r\n/g, '\n').trim();
    return /\n---\n/.test(t) && /^(To|Cc|Bcc|Subject|In-Reply-To|References|X-Source-UID|X-Source-Folder):\s*/im.test(t);
  }

  function _decodeBase64EmailWrapper(block) {
    const compact = String(block || '').replace(/\s+/g, '');
    if (compact.length < 24 || compact.length % 4 !== 0 || !/^[A-Za-z0-9+/]+={0,2}$/.test(compact)) return null;
    try {
      const bin = atob(compact);
      let decoded = '';
      if (typeof TextDecoder !== 'undefined') {
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
        decoded = new TextDecoder('utf-8', { fatal: false }).decode(bytes);
      } else {
        decoded = decodeURIComponent(escape(bin));
      }
      decoded = decoded.replace(/\r\n/g, '\n');
      return _looksLikeWrappedEmailContent(decoded) ? decoded : null;
    } catch (_) {
      return null;
    }
  }

  export function _sanitizeOutgoingEmailBody(raw) {
    let text = String(raw || '').replace(/\r\n/g, '\n');
    const trimmed = text.trim();
    const decodedWhole = _decodeBase64EmailWrapper(trimmed);
    if (decodedWhole) text = _parseEmailHeader(decodedWhole).body || '';
    else if (_looksLikeWrappedEmailContent(trimmed)) text = _parseEmailHeader(trimmed).body || '';

    const parts = text.split(/(\n{2,})/);
    let changed = false;
    const clean = parts.map(part => {
      if (/^\n+$/.test(part)) return part;
      const decoded = _decodeBase64EmailWrapper(part);
      if (!decoded) return part;
      changed = true;
      return _parseEmailHeader(decoded).body || '';
    }).join('');

    if (!changed && /<[^>]+>/.test(text) && typeof document !== 'undefined') {
      const probe = document.createElement('template');
      probe.innerHTML = text;
      const plain = (probe.content.textContent || '').trim();
      const plainClean = plain ? _sanitizeOutgoingEmailBody(plain) : plain;
      if (plainClean !== plain) return plainClean;
    }

    return (changed ? clean : text)
      .replace(/\n{3,}/g, '\n\n')
      .trim();
  }

  function _emailLocalDraftKey(sourceUid, sourceFolder, inReplyTo) {
    const uid = String(sourceUid || '').trim();
    if (!uid) return '';
    const folder = String(sourceFolder || 'INBOX').trim() || 'INBOX';
    const msg = String(inReplyTo || '').trim();
    return _EMAIL_LOCAL_DRAFT_PREFIX + encodeURIComponent(`${folder}|${uid}|${msg}`);
  }

  function _loadEmailLocalDraft(fields) {
    const key = _emailLocalDraftKey(fields?.sourceUid, fields?.sourceFolder, fields?.inReplyTo);
    if (!key) return null;
    try {
      const raw = Storage.get(key);
      if (!raw) return null;
      const draft = JSON.parse(raw);
      if (!draft || typeof draft !== 'object') return null;
      const updatedAt = Number(draft.updatedAt || 0);
      if (updatedAt && Date.now() - updatedAt > 45 * 24 * 60 * 60 * 1000) {
        Storage.remove(key);
        return null;
      }
      return draft;
    } catch (_) {
      return null;
    }
  }

  export function _emailFieldsWithLocalDraft(fields) {
    const draft = _loadEmailLocalDraft(fields);
    if (!draft) return fields;
    const keepRealField = (draftValue, fieldValue) => {
      const d = draftValue == null ? '' : String(draftValue);
      return d.trim() ? d : (fieldValue || '');
    };
    return {
      ...fields,
      to: keepRealField(draft.to, fields.to),
      cc: keepRealField(draft.cc, fields.cc),
      bcc: keepRealField(draft.bcc, fields.bcc),
      subject: keepRealField(draft.subject, fields.subject),
      inReplyTo: keepRealField(draft.inReplyTo, fields.inReplyTo),
      references: keepRealField(draft.references, fields.references),
      sourceUid: keepRealField(draft.sourceUid, fields.sourceUid),
      sourceFolder: keepRealField(draft.sourceFolder, fields.sourceFolder),
      body: _sanitizeOutgoingEmailBody(draft.body ?? fields.body),
    };
  }

  function _persistEmailLocalDraftNow() {
    const doc = activeDocId && docs.get(activeDocId);
    if (!doc || doc.language !== 'email') return;
    const sourceUid = document.getElementById('doc-email-source-uid')?.value || '';
    const sourceFolder = document.getElementById('doc-email-source-folder')?.value || 'INBOX';
    const inReplyTo = document.getElementById('doc-email-in-reply-to')?.value || '';
    const key = _emailLocalDraftKey(sourceUid, sourceFolder, inReplyTo);
    if (!key) return;
    const rich = document.getElementById('doc-email-richbody');
    const textarea = document.getElementById('doc-editor-textarea');
    const body = (rich && rich.style.display !== 'none') ? rich.innerHTML : (textarea?.value || '');
    const payload = {
      to: document.getElementById('doc-email-to')?.value || '',
      cc: document.getElementById('doc-email-cc')?.value || '',
      bcc: document.getElementById('doc-email-bcc')?.value || '',
      subject: document.getElementById('doc-email-subject')?.value || '',
      inReplyTo,
      references: document.getElementById('doc-email-references')?.value || '',
      sourceUid,
      sourceFolder,
      body,
      updatedAt: Date.now(),
    };
    Storage.setJSON(key, payload);
  }

  export function _persistEmailLocalDraftSoon() {
    clearTimeout(_emailLocalDraftDebounce);
    _emailLocalDraftDebounce = setTimeout(_persistEmailLocalDraftNow, 800);
  }

  export function _clearEmailLocalDraft(sourceUid, sourceFolder, inReplyTo) {
    const key = _emailLocalDraftKey(sourceUid, sourceFolder, inReplyTo);
    if (!key) return;
    Storage.remove(key);
  }

  export function _clearCurrentEmailLocalDraft() {
    _clearEmailLocalDraft(
      document.getElementById('doc-email-source-uid')?.value || '',
      document.getElementById('doc-email-source-folder')?.value || 'INBOX',
      document.getElementById('doc-email-in-reply-to')?.value || '',
    );
  }

  function _emailPlainTextToHtml(text) {
    return _esc(text).replace(/\n/g, '<br>');
  }

  function _emailHtmlToPlainText(html) {
    if (typeof document === 'undefined') return String(html || '');
    const d = document.createElement('template');
    d.innerHTML = String(html || '');
    return d.content.textContent || '';
  }

  export function _sanitizedRichTextHtml(rich) {
    if (!rich) return '';
    const text = (rich.textContent || '').replace(/\u00a0/g, ' ').trim();
    if (!text && !rich.querySelector('img, hr, table')) return '';
    const html = rich.innerHTML || '';
    const sanitized = markdownModule.sanitizeAllowedHtml
      ? markdownModule.sanitizeAllowedHtml(html)
      : html;
    const tpl = document.createElement('template');
    tpl.innerHTML = sanitized;
    tpl.content.querySelectorAll('a[href]').forEach(link => {
      const safeUrl = _normalizeRichLinkUrl(link.getAttribute('href'));
      if (!safeUrl) {
        link.replaceWith(...Array.from(link.childNodes));
        return;
      }
      link.setAttribute('href', safeUrl);
      link.setAttribute('rel', 'noopener noreferrer');
    });
    tpl.content.querySelectorAll('span').forEach(span => {
      if (!_isRichInlineCodeMarker(span)) return;
      const code = document.createElement('code');
      code.innerHTML = span.innerHTML;
      const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT);
      let node;
      while ((node = walker.nextNode())) node.nodeValue = node.nodeValue.replace(/\u200b/g, '');
      span.replaceWith(code);
    });
    return tpl.innerHTML
      .replace(/\sdata-editor-(?:table|checklist|image|inline-code|link)-token="[^"]*"/gi, '')
      .replace(/\sdata-editor-image-selected(?:="[^"]*")?/gi, '');
  }

  export function _richTextContentToHtml(content) {
    const raw = String(content || '');
    if (!raw.trim()) return '';
    if (/<\/?[a-z][^>]*>/i.test(raw)) {
      return markdownModule.sanitizeAllowedHtml
        ? markdownModule.sanitizeAllowedHtml(raw)
        : raw;
    }
    try { return markdownModule.mdToHtml(raw, { shortcodes: false }); }
    catch (_) { return _emailPlainTextToHtml(raw); }
  }

  function _emailQuoteMarkerMatch(text) {
    const raw = String(text || '');
    return raw.match(/(?:<p[^>]*>\s*)?-{5,}\s*Previous message\s*-{5,}(?:\s*<\/p>)?/i)
      || raw.match(/-{5,}\s*Previous message\s*-{5,}/i);
  }

  function _emailBodyFragmentToHtml(text) {
    const t = (text || '').trim();
    if (!t) return '';
    if (/<\/?(b|i|u|s|strong|em|del|strike|a|p|div|br|ul|ol|li|h[1-3]|blockquote|span|code|pre)\b[^>]*>/i.test(t)) {
      return markdownModule.sanitizeAllowedHtml
        ? markdownModule.sanitizeAllowedHtml(t)
        : _emailPlainTextToHtml(t);
    }
    try { return markdownModule.mdToHtml(text, { shortcodes: false }); }
    catch (_) { return _emailPlainTextToHtml(text); }
  }

  export function _emailBodyToHtml(text) {
    const raw = String(text || '');
    const marker = _emailQuoteMarkerMatch(raw);
    if (!marker) {
      const t = raw.trim();
      if (/<\/?(b|i|u|s|strong|em|del|strike|a|p|div|br|ul|ol|li|h[1-3]|blockquote|span|code|pre)\b[^>]*>/i.test(t)) {
        return markdownModule.sanitizeAllowedHtml
          ? markdownModule.sanitizeAllowedHtml(t)
          : _emailPlainTextToHtml(t);
      }
      return _emailBodyFragmentToHtml(raw);
    }
    const replyPart = raw.slice(0, marker.index);
    const quotedPart = raw.slice(marker.index);
    const quotedText = _emailHtmlToPlainText(quotedPart)
      .replace(/\u00a0/g, ' ')
      .replace(/[ \t]+\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
    const replyHtml = _emailBodyFragmentToHtml(replyPart);
    if (!quotedText) return replyHtml;
    const firstQuoted = quotedText
      .split(/\n\s*-{5,}\s*Previous message\s*-{5,}\s*\n/i)[0]
      .trim();
    const truncatedQuote = firstQuoted.length > 1800
      ? `${firstQuoted.slice(0, 1800).replace(/\s+\S*$/, '').trim()}\n\n[Quoted thread truncated]`
      : firstQuoted;
    return `${replyHtml}<div class="email-quoted-history" contenteditable="false">${_emailPlainTextToHtml(truncatedQuote)}</div>`;
  }
  export function _syncEmailRichbody(rich) {
    const ta = document.getElementById('doc-editor-textarea');
    if (!ta) return;
    const doc = activeDocId && docs.get(activeDocId);
    if (doc && _isRichTextLang(doc.language)) {
      const html = _sanitizedRichTextHtml(rich);
      ta.value = html;
      doc.content = html;
      _syncRichEmptyImport(rich);
      return;
    }
    ta.value = rich.innerText;
    if (doc && doc.language === 'email') {
      const fields = _parseEmailHeader(doc.content || '');
      doc.content = _buildEmailContent(
        document.getElementById('doc-email-to')?.value || fields.to || '',
        document.getElementById('doc-email-subject')?.value || fields.subject || '',
        document.getElementById('doc-email-in-reply-to')?.value || fields.inReplyTo || '',
        document.getElementById('doc-email-references')?.value || fields.references || '',
        rich.innerHTML,
        document.getElementById('doc-email-source-uid')?.value || fields.sourceUid || '',
        document.getElementById('doc-email-source-folder')?.value || fields.sourceFolder || '',
        document.getElementById('doc-email-cc')?.value || fields.cc || '',
        document.getElementById('doc-email-bcc')?.value || fields.bcc || '',
      );
    }
  }

  export function _syncRichEmptyImport(rich = document.getElementById('doc-email-richbody')) {
    const action = document.getElementById('doc-rich-empty-import');
    if (!action) return;
    const doc = activeDocId && docs.get(activeDocId);
    const empty = !!(
      rich &&
      rich.style.display !== 'none' &&
      doc && _isRichTextLang(doc.language) &&
      !rich.textContent.trim() &&
      !rich.querySelector('img, table, hr, iframe')
    );
    action.style.display = empty ? 'flex' : 'none';
  }
  export function _scheduleEmailRichbodySave() {
    const doc = activeDocId && docs.get(activeDocId);
    if (doc && _isRichTextLang(doc.language)) _markDocumentDirty(activeDocId);
    _persistEmailLocalDraftSoon();
    clearTimeout(_emailRichbodySaveDebounce);
    _emailRichbodySaveDebounce = setTimeout(() => { saveDocument({ silent: true }); }, 2500);
  }

  export function _wireEmailRichbody(rich) {
    if (rich._wired) { _syncEmailRichbody(rich); return; }
    rich._wired = true;
    rich.addEventListener('input', () => {
      if (_richInlineCodeTypingArmed) {
        document.execCommand('styleWithCSS', false, false);
        _setRichInlineCodeTypingArmed(false);
      }
      if (_activeRichImage && !_activeRichImage.isConnected) _clearRichImageSelection();
      _normalizeRichTextImages(rich);
      _normalizeRichChecklists(rich);
      _normalizeRichInlineCode(rich);
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
      if (_selections.length) clearSelection({ preserveCaret: true });
      const findBar = document.getElementById('doc-find-bar');
      const findInput = document.getElementById('doc-find-input');
      if (findBar?.style.display !== 'none' && findInput?.value) {
        findInput.dispatchEvent(new Event('input', { bubbles: true }));
      }
      const doc = activeDocId && docs.get(activeDocId);
      if (doc && _isRichTextLang(doc.language) && !(doc.title || '').trim()) {
        clearTimeout(rich._autoTitleTimer);
        rich._autoTitleTimer = setTimeout(() => autoTitleFromContent(rich.innerText || ''), 500);
      }
      _scheduleDocumentStats();
      _refreshDocumentOutline();
      _scheduleRichSelectionToolbar(rich);
      _syncRichSlashMenu(rich);
      _scheduleDocumentHistoryControls();
    });
    let syncActiveFrame = 0;
    const syncActiveNow = () => {
      syncActiveFrame = 0;
      if (!rich.isConnected || rich.style.display === 'none') return;
      if (!rich.contains(document.activeElement) && document.activeElement !== rich) return;
      const tb = document.getElementById('doc-md-toolbar');
      if (!tb) return;
      const set = (sel, on) => { const b = tb.querySelector(sel); if (b) b.classList.toggle('is-active', !!on); };
      try {
        set('[data-md="bold"]',   document.queryCommandState('bold'));
        set('[data-md="italic"]', document.queryCommandState('italic'));
        set('[data-md="strike"]', document.queryCommandState('strikeThrough'));
        set('[data-md="underline"]', document.queryCommandState('underline'));
        set('[data-md="superscript"]', document.queryCommandState('superscript'));
        set('[data-md="subscript"]', document.queryCommandState('subscript'));
        const sizeValue = String(document.queryCommandValue('fontSize') || '3');
        const sizeIcon = tb.querySelector('.rich-font-size-icon');
        if (sizeIcon) sizeIcon.textContent = String(_RICH_FONT_SIZE_PX[sizeValue] || 16);
      } catch (_) {}
      const cur = _currentBlockTag(rich);
      const hBtn = tb.querySelector('[data-dd="heading"]');
      if (hBtn) hBtn.classList.toggle('is-active', /^h[1-6]$/.test(cur));
      try {
        const inList = document.queryCommandState('insertOrderedList') || document.queryCommandState('insertUnorderedList');
        const lBtn = tb.querySelector('[data-dd="list"]');
        if (lBtn) lBtn.classList.toggle('is-active', !!inList);
        const alignActions = _richDropdownCurrentActions('align', rich, null, null);
        const aBtn = tb.querySelector('[data-dd="align"]');
        const selection = window.getSelection();
        const node = selection?.anchorNode;
        const element = node?.nodeType === Node.TEXT_NODE ? node.parentElement : node;
        const selectedBlock = element?.closest?.('p,div,li,h1,h2,h3,h4,h5,h6,blockquote,pre');
        const hasExplicitAlignment = !!selectedBlock?.style?.textAlign;
        if (aBtn) aBtn.classList.toggle('is-active', hasExplicitAlignment || !alignActions.has('alignleft'));
      } catch (_) {}
      const tableBtn = tb.querySelector('[data-dd="table"]');
      if (tableBtn) tableBtn.classList.toggle('is-active', !!_richSelectionCell(rich));
      const imageBtn = tb.querySelector('[data-dd="image"]');
      if (imageBtn) imageBtn.classList.toggle('is-active', !!_selectedRichImage(rich));
      const codeBtn = tb.querySelector('[data-dd="code"]');
      if (codeBtn) codeBtn.classList.toggle('is-active', cur === 'pre' || _richInlineCodeTypingArmed || !!_richSelectionInlineCode(rich));
      const selection = window.getSelection();
      const selectionRange = selection?.rangeCount ? selection.getRangeAt(0) : null;
      const currentLink = _richLinkAtRange(rich, selectionRange);
      set('[data-md="link"]', !!currentLink);
      const spacingBtn = tb.querySelector('[data-dd="spacing"]');
      if (spacingBtn) {
        const blocks = _richSpacingBlocks(rich);
        const indexes = _richSelectedSpacingBlockIndexes(rich);
        spacingBtn.classList.toggle('is-active', indexes.some(index => !!blocks[index]?.style.lineHeight));
      }
      const dropdownActive = (selector, kind, defaultAction) => {
        const button = tb.querySelector(selector);
        if (!button) return;
        const actions = _richDropdownCurrentActions(kind, rich, null, null);
        const active = actions.size > 0 && !(defaultAction && actions.size === 1 && actions.has(defaultAction));
        button.classList.toggle('is-active', active);
      };
      dropdownActive('[data-dd="textsize"]', 'textsize', 'fontsize:3');
      dropdownActive('[data-dd="color"]', 'color', 'forecolor:default');
      dropdownActive('[data-dd="highlight"]', 'highlight', 'highlight:transparent');
      dropdownActive('[data-dd="spacing"]', 'spacing');
    };
    const syncActive = () => {
      if (syncActiveFrame) return;
      syncActiveFrame = requestAnimationFrame(syncActiveNow);
    };
    rich.addEventListener('keyup',    syncActive);
    rich.addEventListener('mouseup',  syncActive);
    rich.addEventListener('focus',    syncActive);
    rich.addEventListener('focus', _scheduleDocumentHistoryControls);
    rich.addEventListener('mouseup', () => {
      setTimeout(() => {
        updateRichSelectionState(rich);
        _scheduleRichSelectionToolbar(rich);
      }, 50);
    });
    rich.addEventListener('keyup', (e) => {
      if (e.shiftKey) updateRichSelectionState(rich);
      _scheduleRichSelectionToolbar(rich);
    });
    rich.addEventListener('scroll', () => _scheduleRichSelectionToolbar(rich), { passive: true });
    rich.addEventListener('cut', () => {
      const selection = window.getSelection?.();
      const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
      if (!range || range.collapsed || !rich.contains(range.commonAncestorContainer)) return;
      const caretRange = range.cloneRange();
      caretRange.collapse(true);
      setTimeout(() => {
        try {
          rich.focus();
          const current = window.getSelection?.();
          current?.removeAllRanges();
          current?.addRange(caretRange);
        } catch (_) {}
      }, 0);
    });
    rich.addEventListener('paste', (e) => {
      const doc = activeDocId && docs.get(activeDocId);
      if (!doc || !_isRichTextLang(doc.language)) return;
      const images = Array.from(e.clipboardData?.files || []).filter(_isMarkdownImageFile);
      if (images.length) {
        e.preventDefault();
        e.stopPropagation();
        const selection = window.getSelection();
        if (selection?.rangeCount && rich.contains(selection.getRangeAt(0).commonAncestorContainer)) {
          _setRichImageInsertRange(selection.getRangeAt(0).cloneRange());
        }
        _uploadMarkdownImages(images);
        return;
      }

      const html = e.clipboardData?.getData('text/html') || '';
      const text = e.clipboardData?.getData('text/plain') || '';
      if (!html && !text) return;
      e.preventDefault();
      rich.focus();
      if (!html && _insertSmartRichPasteLink(rich, text)) {
      } else if (html) document.execCommand('insertHTML', false, _cleanRichTextPasteHtml(html));
      else document.execCommand('insertText', false, text);
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
      e.stopPropagation();
    });
    dropZone(rich, {
      enabled: () => { const doc = activeDocId && docs.get(activeDocId); return !!doc && _isRichTextLang(doc.language); },
      accept: _isMarkdownImageFile, stop: true,
      onFiles: (images, { event }) => {
        const range = document.caretRangeFromPoint?.(event.clientX, event.clientY);
        _setRichImageInsertRange(range && rich.contains(range.commonAncestorContainer) ? range.cloneRange() : null);
        _uploadMarkdownImages(images);
      },
    });
    rich.addEventListener('pointerdown', (e) => {
      const image = e.target?.closest?.('img');
      if (image && rich.contains(image)) {
        e.preventDefault();
        _selectRichImage(rich, image);
        return;
      }
      if (_activeRichImage) _clearRichImageSelection();
      const item = e.target?.closest?.('ul.rich-checklist > li');
      if (!item || !rich.contains(item)) return;
      const rect = item.getBoundingClientRect();
      if (e.clientX < rect.left - 30 || e.clientX > rect.left + 4) return;
      e.preventDefault();
      _setRichChecklistItemChecked(rich, item, item.dataset.checked !== 'true');
    });
    rich.addEventListener('keydown', (e) => {
      if (_richSlashMenu) {
        const commandCount = _richSlashMenu._commands?.length || 0;
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Home' || e.key === 'End') {
          e.preventDefault();
          e.stopPropagation();
          if (!commandCount) _setRichSlashActiveIndex(0);
          else if (e.key === 'Home') _setRichSlashActiveIndex(0);
          else if (e.key === 'End') _setRichSlashActiveIndex(commandCount - 1);
          else {
            const delta = e.key === 'ArrowDown' ? 1 : -1;
            _setRichSlashActiveIndex((_richSlashActiveIndex + delta + commandCount) % commandCount);
          }
          const context = _richSlashContext(rich);
          if (context) _renderRichSlashMenu(rich, context);
          return;
        }
        if (e.key === 'Enter' && commandCount) {
          e.preventDefault();
          e.stopPropagation();
          _chooseRichSlashCommand(rich);
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          e.stopPropagation();
          _hideRichSlashMenu();
          return;
        }
      }
      if (e.key === ' ' && !e.ctrlKey && !e.metaKey && !e.altKey && _applyRichBlockInputRule(rich)) {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      const liveSelection = window.getSelection?.();
      if (e.key === 'Escape' && _richSelectionToolbar && liveSelection && !liveSelection.isCollapsed) {
        e.preventDefault();
        e.stopPropagation();
        liveSelection.collapseToEnd();
        _hideRichSelectionToolbar();
        return;
      }
      if (_activeRichImage && (e.key === 'Delete' || e.key === 'Backspace')) {
        e.preventDefault();
        _applyRichImageAction(rich, 'image:delete');
        return;
      }
      if (_activeRichImage && e.key === 'Escape') {
        e.preventDefault();
        _clearRichImageSelection();
        return;
      }
      const mod = e.ctrlKey || e.metaKey;
      const key = String(e.key || '').toLowerCase();
      if (mod && key === 'enter') {
        const item = _richSelectionChecklistItem(rich);
        if (item) {
          e.preventDefault();
          _setRichChecklistItemChecked(rich, item, item.dataset.checked !== 'true');
          return;
        }
      }
      if (e.key === 'Enter' && !mod && !e.shiftKey && !e.altKey && _handleRichChecklistEnter(rich)) {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      if (e.key === 'Enter' && !mod && !e.shiftKey && !e.altKey && _handleRichHeadingEnter(rich)) {
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      let action = '';
      if (mod && e.altKey && !e.shiftKey && /^[0-6]$/.test(key)) action = key === '0' ? 'paragraph' : `h${key}`;
      else if (mod && !e.altKey && key === 'b') action = 'bold';
      else if (mod && !e.altKey && key === 'i') action = 'italic';
      else if (mod && !e.altKey && key === 'u') action = 'underline';
      else if (mod && !e.altKey && key === 'k') action = 'link';
      else if (mod && e.shiftKey && key === 'x') action = 'strike';
      else if (mod && e.shiftKey && key === '5') action = 'strike';
      else if (mod && e.shiftKey && key === '7') action = 'ol';
      else if (mod && e.shiftKey && key === '8') action = 'ul';
      else if (mod && e.shiftKey && !e.altKey && key === 'l') action = 'alignleft';
      else if (mod && e.shiftKey && !e.altKey && key === 'e') action = 'aligncenter';
      else if (mod && e.shiftKey && !e.altKey && key === 'j') action = 'alignjustify';
      else if (mod && !e.altKey && key === '[') action = 'outdent';
      else if (mod && !e.altKey && key === ']') action = 'indent';
      else if (mod && !e.altKey && key === '.') action = 'superscript';
      else if (mod && !e.altKey && key === ',') action = 'subscript';
      else if (mod && !e.altKey && key === '\\') action = 'removeformat';
      else if (mod && e.shiftKey && key === '`') action = 'codeblock';
      else if (mod && !e.altKey && key === '`') action = 'code';
      if (action) {
        e.preventDefault();
        applyMdFormat(action);
        return;
      }
      if (e.key === 'Tab') {
        const selection = window.getSelection();
        const anchor = selection?.anchorNode;
        const anchorEl = anchor?.nodeType === Node.ELEMENT_NODE ? anchor : anchor?.parentElement;
        const cell = anchorEl?.closest?.('td, th');
        if (cell && rich.contains(cell)) {
          e.preventDefault();
          const table = cell.closest('table');
          let cells = Array.from(table.querySelectorAll('th, td'));
          let index = cells.indexOf(cell) + (e.shiftKey ? -1 : 1);
          if (index >= cells.length && !e.shiftKey) {
            if (_appendRichTableRow(rich, table)) {
              _syncEmailRichbody(rich);
              _scheduleEmailRichbodySave();
              _scheduleDocumentHistoryControls();
            }
            return;
          }
          const target = cells[Math.max(0, index)];
          if (target) {
            const range = document.createRange();
            range.selectNodeContents(target);
            range.collapse(true);
            selection.removeAllRanges();
            selection.addRange(range);
          }
          return;
        }
        let inList = false;
        try { inList = document.queryCommandState('insertOrderedList') || document.queryCommandState('insertUnorderedList'); } catch (_) {}
        if (inList) {
          e.preventDefault();
          applyMdFormat(e.shiftKey ? 'outdent' : 'indent');
        }
      }
    });
    document.addEventListener('selectionchange', () => {
      const sel = window.getSelection();
      if (sel && sel.rangeCount && rich.contains(sel.anchorNode)) {
        syncActive();
        _scheduleDocumentStats();
        _scheduleRichSelectionToolbar(rich);
      } else if (_richSelectionToolbar) {
        _hideRichSelectionToolbar();
      }
      if (!sel || !sel.rangeCount || !rich.contains(sel.anchorNode)) _hideRichSlashMenu();
    });
    window.addEventListener('resize', () => {
      _scheduleRichSelectionToolbar(rich);
      _followRichSelectionToolbarLayout(rich);
    }, { passive: true });
    window.visualViewport?.addEventListener('resize', () => {
      _scheduleRichSelectionToolbar(rich);
      _followRichSelectionToolbarLayout(rich);
    }, { passive: true });
    rich._syncActive = syncActive;
  }
  export function _emailRichbodyActive() {
    const r = document.getElementById('doc-email-richbody');
    return r && r.style.display !== 'none' ? r : null;
  }

  export function _showRichTextEditor(doc) {
    const rich = document.getElementById('doc-email-richbody');
    const source = document.getElementById('doc-editor-wrap');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!rich || !source) return;
    _dropVersionPreview();

    _clearRichImageSelection();
    _setRichInlineCodeTypingArmed(false);
    document.execCommand('styleWithCSS', false, false);
    source.style.display = 'none';
    rich.style.display = '';
    if (textarea) textarea.style.display = 'none';
    rich.classList.add('richtext-mode');
    rich.classList.toggle('research-doc', !!doc?.researchKind);
    rich.spellcheck = false;
    rich.setAttribute('aria-label', 'Rich text document');
    rich.innerHTML = _richTextContentToHtml(doc?.content || '');
    _normalizeRichTextImages(rich);
    _normalizeRichChecklists(rich);
    _normalizeRichInlineCode(rich);
    _wireEmailRichbody(rich);
    _syncEmailRichbody(rich);
    _syncRichEmptyImport(rich);
    if (textarea) textarea.spellcheck = true;
    // read-only research draft draws mermaid charts; never saved back.
    if (doc?.readOnly && rich.querySelector('pre.mermaid')) {
      rich.querySelectorAll('pre.mermaid').forEach((n) => n.setAttribute('contenteditable', 'false'));
      markdownModule?.renderMermaid?.(rich);
    }
  }

  export function _captureEmailBodyFocusState() {
    const rich = _emailRichbodyActive();
    const ta = document.getElementById('doc-editor-textarea');
    const active = document.activeElement;
    if (rich && (active === rich || rich.contains(active))) {
      const sel = window.getSelection();
      const range = sel && sel.rangeCount ? sel.getRangeAt(0) : null;
      return {
        type: 'rich',
        range: range && rich.contains(range.commonAncestorContainer) ? range.cloneRange() : null,
      };
    }
    if (ta && active === ta) {
      return {
        type: 'textarea',
        start: ta.selectionStart,
        end: ta.selectionEnd,
      };
    }
    return null;
  }

  export function _restoreEmailBodyFocusState(state) {
    if (!state) return;
    requestAnimationFrame(() => {
      if (state.type === 'rich') {
        const rich = _emailRichbodyActive();
        if (!rich) return;
        rich.focus({ preventScroll: true });
        if (state.range) {
          const sel = window.getSelection();
          if (sel) {
            sel.removeAllRanges();
            sel.addRange(state.range);
          }
        }
      } else if (state.type === 'textarea') {
        const ta = document.getElementById('doc-editor-textarea');
        if (!ta) return;
        ta.focus({ preventScroll: true });
        if (Number.isFinite(state.start) && Number.isFinite(state.end)) {
          try { ta.setSelectionRange(state.start, state.end); } catch (_) {}
        }
      }
    });
  }

  export function _renderStreamingEmailBody(body, { immediate = false } = {}) {
    const rich = document.getElementById('doc-email-richbody');
    const textarea = document.getElementById('doc-editor-textarea');
    if (!rich) return;

    _setEmailStreamTargetBody(body || '');
    if (!_emailStreamRenderedBody && textarea && textarea.value) {
      _setEmailStreamRenderedBody(textarea.value);
    }

    const applyBody = (value) => {
      if (textarea) {
        textarea.value = value;
        textarea.scrollTop = textarea.scrollHeight;
      }
      rich.innerHTML = _emailBodyToHtml(value);
      rich.scrollTop = rich.scrollHeight;
    };

    if (immediate) {
      if (_emailStreamAnimFrame) cancelAnimationFrame(_emailStreamAnimFrame);
      _setEmailStreamAnimFrame(null);
      _setEmailStreamRenderedBody(_emailStreamTargetBody);
      applyBody(_emailStreamRenderedBody);
      return;
    }

    if (_emailStreamTargetBody.length < _emailStreamRenderedBody.length ||
        !_emailStreamTargetBody.startsWith(_emailStreamRenderedBody)) {
      _setEmailStreamRenderedBody('');
    }

    if (_emailStreamAnimFrame) return;
    const tick = () => {
      const remaining = _emailStreamTargetBody.length - _emailStreamRenderedBody.length;
      if (remaining <= 0) {
        _setEmailStreamAnimFrame(null);
        return;
      }
      const step = clamp(Math.ceil(remaining / 18), 1, 8);
      _setEmailStreamRenderedBody(_emailStreamTargetBody.slice(0, _emailStreamRenderedBody.length + step));
      applyBody(_emailStreamRenderedBody);
      _setEmailStreamAnimFrame(requestAnimationFrame(tick));
    };
    _setEmailStreamAnimFrame(requestAnimationFrame(tick));
  }

  function _emailQuoteStartIndex(lines) {
    for (let i = 0; i < lines.length; i++) {
      const line = String(lines[i] || '').trim();
      if (
        /^[-_=–—\s]{3,}(previous|original|forwarded)\s+(message|email|mail)[-_=–—\s]{3,}$/i.test(line)
        || /^On .+ wrote:\s*$/i.test(line)
        || /^-{2,}\s*Original Message\s*-{2,}$/i.test(line)
      ) {
        return i;
      }
      if (/^From:\s+\S/i.test(line)) {
        const nearby = lines.slice(i + 1, i + 8).map(l => String(l || '').trim());
        if (nearby.some(l => /^To:\s+/i.test(l)) || nearby.some(l => /^Subject:\s+/i.test(l))) {
          return i;
        }
      }
    }
    return -1;
  }

  function _emailQuoteStartOffset(text) {
    const original = String(text || '');
    if (!original) return -1;
    const boundary = String.raw`(?:^|\n|<br\s*\/?>|<\/(?:p|div|blockquote|li|tr|h[1-6])>)`;
    const patterns = [
      new RegExp(`${boundary}\\s*(?:[-_=–—\\s]|&nbsp;){3,}(?:previous|original|forwarded)\\s+(?:message|email|mail)(?:[-_=–—\\s]|&nbsp;){3,}`, 'i'),
      new RegExp(`${boundary}\\s*On\\s+.{1,700}?\\s+wrote:\\s*`, 'i'),
      new RegExp(`${boundary}\\s*-{2,}\\s*Original Message\\s*-{2,}`, 'i'),
    ];
    let best = -1;
    for (const re of patterns) {
      const m = re.exec(original);
      if (!m) continue;
      let idx = m.index;
      const prefix = m[0].match(/^(?:\n|<br\s*\/?>|<\/(?:p|div|blockquote|li|tr|h[1-6])>)/i);
      if (prefix) idx += prefix[0].length;
      if (best < 0 || idx < best) best = idx;
    }
    const fromRe = new RegExp(`${boundary}\\s*From:\\s*\\S`, 'i');
    const fromMatch = fromRe.exec(original);
    if (fromMatch) {
      let idx = fromMatch.index;
      const prefix = fromMatch[0].match(/^(?:\n|<br\s*\/?>|<\/(?:p|div|blockquote|li|tr|h[1-6])>)/i);
      if (prefix) idx += prefix[0].length;
      const nearby = original.slice(idx, idx + 1200);
      if (/(?:^|\n|<br\s*\/?>|<\/(?:p|div|blockquote|li|tr|h[1-6])>)\s*(?:To|Subject):\s*/i.test(nearby)) {
        if (best < 0 || idx < best) best = idx;
      }
    }
    return best;
  }

  export function _splitEmailReplyQuote(text) {
    const original = String(text || '');
    if (!original) return { body: '', quote: '', stripped: false };
    const literal = '---------- Previous message ----------';
    const literalIdx = original.indexOf(literal);
    if (literalIdx >= 0) {
      return {
        body: original.slice(0, literalIdx).trim(),
        quote: original.slice(literalIdx).trim(),
        stripped: true,
      };
    }
    const htmlQuoteOffset = _emailQuoteStartOffset(original);
    if (htmlQuoteOffset >= 0) {
      const body = original.slice(0, htmlQuoteOffset).trim();
      const quote = original.slice(htmlQuoteOffset).trim();
      return { body, quote, stripped: true };
    }
    const lines = original.split('\n');
    const quoteIdx = _emailQuoteStartIndex(lines);
    if (quoteIdx < 0) return { body: original.trim(), quote: '', stripped: false };
    const body = lines.slice(0, quoteIdx).join('\n').trim();
    const quote = lines.slice(quoteIdx).join('\n').trim();
    return { body, quote, stripped: true };
  }

  function _stripEmailReplyQuoteText(text) {
    const split = _splitEmailReplyQuote(text);
    return { body: split.body, stripped: split.stripped };
  }

  export function _emailReplyOwnText(text) {
    return _stripEmailReplyQuoteText(text).body;
  }

  export function _setEmailBodyText(textarea, value) {
    if (!textarea) return;
    textarea.value = value || '';
    syncHighlighting();
    const rich = _emailRichbodyActive();
    if (rich) rich.innerHTML = _emailBodyToHtml(textarea.value);
    _persistEmailLocalDraftSoon();
  }

  async function _streamEmailBodyText(textarea, value) {
    if (!textarea) return;
    const finalText = String(value || '');
    const maxFrames = 90;
    const chunk = Math.max(8, Math.ceil(finalText.length / maxFrames));
    textarea.value = '';
    const rich = _emailRichbodyActive();
    if (rich) rich.innerHTML = '';
    for (let i = 0; i < finalText.length; i += chunk) {
      const next = finalText.slice(0, i + chunk);
      textarea.value = next;
      if (rich) rich.innerHTML = _emailBodyToHtml(next);
      _persistEmailLocalDraftSoon();
      await new Promise(resolve => requestAnimationFrame(resolve));
    }
    _setEmailBodyText(textarea, finalText);
  }

  export function _focusEmailBodyEnd() {
    const target = _emailRichbodyActive() || document.getElementById('doc-editor-textarea');
    if (!target) return;
    target.focus();
    if (target.isContentEditable) {
      const range = document.createRange();
      const quote = target.querySelector('.email-quoted-history');
      if (quote) {
        let slot = quote.previousElementSibling;
        if (!slot || slot.classList.contains('email-quoted-history')) {
          slot = document.createElement('div');
          slot.className = 'email-reply-edit-slot';
          slot.innerHTML = '<br>';
          target.insertBefore(slot, quote);
        }
        range.selectNodeContents(slot);
        range.collapse(false);
      } else {
        range.selectNodeContents(target);
        range.collapse(false);
      }
      const sel = window.getSelection();
      if (sel) {
        sel.removeAllRanges();
        sel.addRange(range);
      }
    } else if (typeof target.setSelectionRange === 'function') {
      const len = target.value.length;
      target.setSelectionRange(len, len);
    }
  }

  export function focusEmailReplyBody() {
    if (window.innerWidth > 768) return false;
    const rich = _emailRichbodyActive();
    if (!rich) return false;
    const quote = rich.querySelector('.email-quoted-history');
    const replyBlock = quote?.previousElementSibling || rich.firstElementChild || rich;
    try { rich.focus({ preventScroll: true }); } catch (_) { rich.focus(); }
    const range = document.createRange();
    if (replyBlock && replyBlock !== quote) range.selectNodeContents(replyBlock);
    else range.selectNodeContents(rich);
    range.collapse(true);
    const selection = window.getSelection();
    if (selection) {
      selection.removeAllRanges();
      selection.addRange(range);
    }
    rich.scrollTop = 0;
    return true;
  }

  export function _syncEmailHeaderSummary() {
    const to = document.getElementById('doc-email-to')?.value?.trim() || 'No recipient';
    const subject = document.getElementById('doc-email-subject')?.value?.trim() || 'No subject';
    const cc = document.getElementById('doc-email-cc')?.value?.trim() || '';
    const bcc = document.getElementById('doc-email-bcc')?.value?.trim() || '';
    const summary = document.getElementById('doc-email-collapse-summary');
    if (!summary) return;
    const extras = [];
    if (cc) extras.push('Cc');
    if (bcc) extras.push('Bcc');
    summary.textContent = `${to} · ${subject}${extras.length ? ` · ${extras.join('/')}` : ''}`;
    summary.title = summary.textContent;
  }

  export function _setEmailHeaderInputValue(id, value, { preserveFocused = true, preserveNonEmpty = false } = {}) {
    const el = document.getElementById(id);
    if (!el) return;
    const next = value || '';
    if (preserveFocused && document.activeElement === el) return;
    if (preserveNonEmpty && !next && el.value) return;
    if (el.value !== next) el.value = next;
  }

  export function _setEmailHeaderCollapsed(collapsed, { manual = true } = {}) {
    const header = document.getElementById('doc-email-header');
    const btn = document.getElementById('doc-email-collapse-btn');
    if (!header) return;
    if (window.innerWidth > 768) collapsed = false;
    header.classList.toggle('doc-email-header-collapsed', !!collapsed);
    if (btn) {
      btn.setAttribute('aria-expanded', String(!collapsed));
      btn.title = collapsed ? 'Show email fields' : 'Hide email fields';
    }
    const doc = activeDocId && docs.get(activeDocId);
    if (doc && manual) doc._emailHeaderCollapsed = !!collapsed;
    if (manual && !collapsed) _emailHeaderManualExpandUntil = Date.now() + 1400;
    _syncEmailHeaderSummary();
  }

  function _shouldAutoCollapseEmailHeader() {
    return window.innerWidth <= 768;
  }

  export function _maybeAutoCollapseEmailHeader() {
    const doc = activeDocId && docs.get(activeDocId);
    if (!doc || doc.language !== 'email') return;
    if (Date.now() < _emailHeaderManualExpandUntil) return;
    if (document.activeElement?.closest?.('#doc-email-fields')) return;
    if (_shouldAutoCollapseEmailHeader()) _setEmailHeaderCollapsed(true, { manual: false });
  }
