import spinnerModule from '../ui/widgets/spinner.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as Modals from '../ui/window/modalManager.js';
import { state } from './state.js';
import { _esc } from './utils.js';
import { _acct, _prepareEmailWindowForDocument } from './index.js';
import { icon } from '../ui/widgets/icons.js';
import { detailText, tzHeaders, throwIfNotOk } from '../ui/boot/http.js';
import { fmtBytes } from '../ui/widgets/fmtBytes.js';

const API_BASE = window.location.origin;

function _wireAttachmentHandlers(reader, folder) {
  const useFolder = folder || state._libFolder;
  const _isMobileUA = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
  reader.querySelectorAll('.email-attachments-download-all').forEach(btn => {
    if (btn.dataset.wired === '1') return;
    btn.dataset.wired = '1';
    btn.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      if (btn.dataset.downloading === '1') return;
      const uid = btn.dataset.attUid;
      const sourceFolder = btn.dataset.attFolder || useFolder;
      const count = Number(btn.dataset.attCount || 0);
      if (!uid) return;
      const originalHtml = btn.innerHTML;
      const originalTitle = btn.title;
      btn.dataset.downloading = '1';
      btn.classList.add('is-loading');
      try {
        const sp = window.spinnerModule || (await import('../ui/widgets/spinner.js')).default;
        const wp = sp.createWhirlpool(12);
        wp.element.style.margin = '0';
        btn.textContent = '';
        btn.appendChild(wp.element);
        const label = document.createElement('span');
        label.textContent = 'All';
        btn.appendChild(label);
      } catch (_) {
        btn.textContent = 'All...';
      }
      try {
        const url = `${API_BASE}/api/email/attachments-download/${encodeURIComponent(uid)}?folder=${encodeURIComponent(sourceFolder)}${_acct()}`;
        const res = await fetch(url, { credentials: 'same-origin' });
        if (!res.ok) {
          const msg = await res.text().catch(() => '');
          console.error('attachments zip download failed', res.status, msg);
          location.href = url;
          return;
        }
        const blob = await res.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = `email-${uid}-attachments.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
        try { uiModule.showToast && uiModule.showToast(`Downloading ${count || 'all'} attachments`); } catch (_) {}
      } catch (e) {
        console.error('attachments zip download error', e);
        try { const { showError } = await import('../ui/widgets/ui.js?v=20261027b9'); showError('Could not download attachments'); } catch (_) {}
      } finally {
        delete btn.dataset.downloading;
        btn.classList.remove('is-loading');
        btn.title = originalTitle;
        btn.innerHTML = originalHtml;
      }
    });
  });
  reader.querySelectorAll('.email-attachment-calendar-open').forEach(openBtn => {
    if (openBtn.dataset.wired === '1') return;
    openBtn.dataset.wired = '1';
    openBtn.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      if (openBtn.dataset.opening === '1') return;
      const uid = openBtn.dataset.openUid;
      const index = openBtn.dataset.openIndex;
      const name = openBtn.dataset.openName || `calendar-${index}`;
      const sourceFolder = openBtn.dataset.openFolder || useFolder;
      if (!uid || index == null) return;
      openBtn.dataset.opening = '1';
      openBtn.classList.add('is-loading');
      const originalHtml = openBtn.innerHTML;
      try {
        const wp = spinnerModule.createWhirlpool(12);
        wp.element.style.margin = '0';
        openBtn.textContent = '';
        openBtn.appendChild(wp.element);
        const folderQs = encodeURIComponent(sourceFolder);
        const attachmentUrl = `${API_BASE}/api/email/attachment/${encodeURIComponent(uid)}/${encodeURIComponent(index)}?folder=${folderQs}${_acct()}`;
        const attachmentRes = await fetch(attachmentUrl, { credentials: 'same-origin' });
        await throwIfNotOk(attachmentRes);
        const blob = await attachmentRes.blob();
        const fd = new FormData();
        fd.append('file', blob, name);
        const importRes = await fetch(`${API_BASE}/api/todos/import-ics`, {
          method: 'POST', body: fd, credentials: 'same-origin',
          headers: tzHeaders(),
        });
        const result = await importRes.json().catch(() => ({}));
        if (!importRes.ok || !result.ok) {
          throw new Error(detailText(result, `HTTP ${importRes.status}`));
        }
        const added = Number(result.added || 0);
        const already = Number(result.skipped || 0);
        try {
          uiModule.showToast && uiModule.showToast(added
            ? `${added} item${added === 1 ? '' : 's'} added to the calendar`
            : (already ? 'Already on the calendar' : 'No dated events in this file'));
        } catch (_) {}
        window.dispatchEvent(new CustomEvent('calendar-refresh'));
        window.dispatchEvent(new CustomEvent('outis:todos-changed'));
      } catch (e) {
        console.error('calendar attachment import failed', e);
        try {
          const { showError } = await import('../ui/widgets/ui.js?v=20261027b9');
          showError(`Couldn't add ${name} to calendar: ${e?.message || 'Import failed'}`);
        } catch (_) {}
      } finally {
        delete openBtn.dataset.opening;
        openBtn.classList.remove('is-loading');
        openBtn.innerHTML = originalHtml;
      }
    });
  });
  reader.querySelectorAll('.email-attachment-open').forEach(openBtn => {
    if (openBtn.dataset.wired === '1') return;
    openBtn.dataset.wired = '1';
    openBtn.addEventListener('click', async (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      if (openBtn.dataset.opening === '1') return;
      const uid = openBtn.dataset.openUid;
      const index = openBtn.dataset.openIndex;
      const name = openBtn.dataset.openName || `attachment-${index}`;
      const sourceFolder = openBtn.dataset.openFolder || useFolder;
      if (!uid || index == null) return;
      openBtn.dataset.opening = '1';
      openBtn.classList.add('is-loading');
      const origHtml = openBtn.innerHTML;
      const wp = spinnerModule.createWhirlpool(12);
      wp.element.style.margin = '0';
      openBtn.textContent = '';
      openBtn.appendChild(wp.element);
      try {
        const folderQs = encodeURIComponent(sourceFolder);
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 55000);
        let res;
        try {
          res = await fetch(
            `${API_BASE}/api/email/attachment-as-doc/${encodeURIComponent(uid)}/${encodeURIComponent(index)}?folder=${folderQs}${_acct()}`,
            { method: 'POST', credentials: 'same-origin', signal: controller.signal }
          );
        } finally {
          clearTimeout(timeout);
        }
        const json = await res.json().catch(() => ({}));
        if (!res.ok || !json.doc_id) {
          const msg = (json && json.error) || `HTTP ${res.status}`;
          try { const { showError } = await import('../ui/widgets/ui.js?v=20261027b9'); showError(`Couldn't open ${name}: ${msg}`); } catch (_) { /* no toast */ }
          return;
        }
        try {
          // tab email down only when both don't fit
          const ownerModal = openBtn.closest('.modal');
          if (ownerModal && ownerModal.id && _prepareEmailWindowForDocument(ownerModal)) {
            try {
              const ok = Modals.minimize(ownerModal.id);
              if (!ok) ownerModal.classList.add('hidden');
            } catch (_) {
              ownerModal.classList.add('hidden');
            }
          }
          const docMod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('document'));
          const load = (docMod && docMod.loadDocument) || (docMod && docMod.default && docMod.default.loadDocument);
          if (typeof load === 'function') {
            await load(json.doc_id);
          } else {
            location.href = `/?doc=${encodeURIComponent(json.doc_id)}`;
          }
        } catch (e) {
          console.error('Open document failed:', e);
          try { const { showError } = await import('../ui/widgets/ui.js?v=20261027b9'); showError('Document opened but panel could not mount'); } catch (_) {}
        }
      } catch (e) {
        console.error('attachment-as-doc error', e);
        const msg = e && e.name === 'AbortError'
          ? `Opening ${name} timed out. Try downloading it instead.`
          : `Couldn't open ${name}`;
        try { const { showError } = await import('../ui/widgets/ui.js?v=20261027b9'); showError(msg); } catch (_) {}
      } finally {
        delete openBtn.dataset.opening;
        openBtn.classList.remove('is-loading');
        openBtn.innerHTML = origHtml;
      }
    });
  });

  reader.querySelectorAll('.email-attachment-download').forEach(downloadBtn => {
    if (downloadBtn.dataset.wired === '1') return;
    downloadBtn.dataset.wired = '1';
    downloadBtn.addEventListener('click', (ev) => {
      ev.stopPropagation();
      ev.preventDefault();
      const chip = downloadBtn.closest('.email-attachment-chip');
      if (!chip) return;
      chip.classList.add('is-expanded');
      chip.dataset.downloadTrigger = 'button';
      chip.click();
    });
    downloadBtn.addEventListener('keydown', (ev) => {
      if (ev.key !== 'Enter' && ev.key !== ' ') return;
      ev.preventDefault();
      downloadBtn.click();
    });
  });

  reader.querySelectorAll('.email-attachment-chip').forEach(chip => {
    if (chip.dataset.wired === '1') return;
    chip.dataset.wired = '1';
    chip.addEventListener('click', async (ev) => {
      if (ev.target.closest('.email-attachment-open, .email-attachment-calendar-open, .email-attachment-download')) return;
      ev.stopPropagation();
      ev.preventDefault();
      const uid = chip.dataset.attUid;
      const index = chip.dataset.attIndex;
      const name = chip.dataset.attName || `attachment-${index}`;
      const sourceFolder = chip.dataset.attFolder || useFolder;
      if (!uid || index == null) return;
      if (!chip.classList.contains('is-expanded')) {
        reader.querySelectorAll('.email-attachment-chip.is-expanded').forEach(other => {
          if (other !== chip) other.classList.remove('is-expanded');
        });
        chip.classList.add('is-expanded');
        return;
      }
      const url = `${API_BASE}/api/email/attachment/${encodeURIComponent(uid)}/${encodeURIComponent(index)}?folder=${encodeURIComponent(sourceFolder)}${_acct()}`;
      if (_isMobileUA) {
        delete chip.dataset.downloadTrigger;
        window.open(url, '_blank');
        return;
      }
      const buttonTriggered = chip.dataset.downloadTrigger === 'button';
      const iconSvg = buttonTriggered
        ? chip.querySelector('.email-attachment-download > svg')
        : chip.querySelector(':scope > svg');
      const origIconHtml = iconSvg ? iconSvg.outerHTML : '';
      let _wp = null;
      let _spinnerHost = null;
      try {
        const sp = window.spinnerModule || (await import('../ui/widgets/spinner.js')).default;
        _wp = sp.createWhirlpool(12);
        _spinnerHost = document.createElement('span');
        _spinnerHost.className = 'email-attachment-spinner';
        _spinnerHost.style.cssText = 'display:inline-flex;width:12px;height:12px;align-items:center;justify-content:center;flex-shrink:0;position:relative;top:-2px;';
        _spinnerHost.appendChild(_wp.element);
        if (iconSvg) iconSvg.replaceWith(_spinnerHost);
      } catch (_) {}
      const origOpacity = chip.style.opacity;
      chip.style.opacity = '0.85';
      try {
        const res = await fetch(url, { credentials: 'same-origin' });
        if (!res.ok) {
          console.error('attachment download failed', res.status, await res.text().catch(() => ''));
          location.href = url;
          return;
        }
        const blob = await res.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = name;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
      } catch (e) {
        console.error('attachment download error', e);
        location.href = url;
      } finally {
        delete chip.dataset.downloadTrigger;
        chip.style.opacity = origOpacity;
        if (_spinnerHost && _spinnerHost.parentNode && origIconHtml) {
          const tmp = document.createElement('div');
          tmp.innerHTML = origIconHtml;
          const restored = tmp.firstChild;
          if (restored) _spinnerHost.replaceWith(restored);
        }
        if (_wp) { try { _wp.destroy(); } catch (_) {} }
      }
    });
  });
}

function _isLikelySignatureImage(a) {
  if (!a || !a.filename) return false;
  const name = String(a.filename).toLowerCase();
  const isImage = /\.(png|jpe?g|gif|bmp|svg|webp)$/i.test(name);
  if (!isImage) return false;
  const size = Number(a.size) || 0;
  if (/^image\d{3,}\.(png|jpe?g|gif)$/i.test(name)) return true;
  if (/^(signature|logo|sig|footer|banner)[-_\d]*\.(png|jpe?g|gif|svg)$/i.test(name)) return true;
  if (size > 0 && size < 30 * 1024) return true;
  return false;
}

const _attSize = (bytes) => fmtBytes(Number(bytes) || 0);

export function _buildAttsHtmlFor(uid, data) {
  if (!data) return '';
  const _OPENABLE_RE = /\.(pdf|docx|txt|md|markdown|eml)$/i;
  const _CALENDAR_RE = /\.(calendar|ics|ical)$/i;
  const currentAttachments = Array.isArray(data.attachments) ? data.attachments : [];
  const relatedAttachments = Array.isArray(data.related_attachments) ? data.related_attachments : [];
  if (!currentAttachments.length && !relatedAttachments.length) return '';
  const visible = currentAttachments.filter(a => !_isLikelySignatureImage(a));
  const hidden = currentAttachments.filter(a => _isLikelySignatureImage(a));
  const related = relatedAttachments.filter(a => !_isLikelySignatureImage(a));
  if (!visible.length && !related.length && state._libViewInlineImages === false) return '';
  const renderChip = (a, extraClass = '') => {
    const calendarAttachment = _CALENDAR_RE.test(a.filename || '');
    const openable = _OPENABLE_RE.test(a.filename || '');
    const chipUid = a.source_uid || a.uid || uid;
    const chipFolder = a.source_folder || data.folder || state._libFolder || 'INBOX';
    const openBtn = calendarAttachment
      ? `<span class="email-attachment-calendar-open" role="button" tabindex="0" aria-label="Add to calendar" title="Add to calendar" data-open-uid="${_esc(chipUid)}" data-open-index="${a.index}" data-open-name="${_esc(a.filename)}" data-open-folder="${_esc(chipFolder)}">${icon('calendar-days', { size: 12 })}</span>`
      : openable
      ? `<span class="email-attachment-open" role="button" tabindex="0" aria-label="Open in document editor" title="Open in document editor" data-open-uid="${_esc(chipUid)}" data-open-index="${a.index}" data-open-name="${_esc(a.filename)}" data-open-folder="${_esc(chipFolder)}">${icon('file-text', { size: 12 })}</span>`
      : '';
    const downloadBtn = `<span class="email-attachment-download" role="button" tabindex="0" aria-label="Download attachment" title="Download attachment">${icon('download', { size: 12 })}</span>`;
    return `<button type="button" class="email-attachment-chip${extraClass}" data-att-uid="${_esc(chipUid)}" data-att-index="${a.index}" data-att-name="${_esc(a.filename)}" data-att-folder="${_esc(chipFolder)}">${icon('paperclip', { size: 12 })}<span>${_esc(a.filename)}</span><span class="att-size">${_attSize(a.size)}</span>${openBtn}${downloadBtn}</button>`;
  };
  const chips = visible.map(a => renderChip(a)).join('');
  const hiddenChips = hidden.map(a => renderChip(a, ' email-attachment-chip-muted')).join('');
  const relatedChips = related.map(a => renderChip(a, ' email-attachment-chip-related')).join('');
  const visibleSection = visible.length
    ? '<div class="email-reader-atts">' + chips + '</div>'
    : '';
  const relatedSection = related.length
    ? '<div class="email-reader-atts-hidden-note">From earlier in this thread</div><div class="email-reader-atts email-reader-atts-related">' + relatedChips + '</div>'
    : '';
  const hiddenSection = hidden.length && state._libViewInlineImages !== false
    ? '<div class="email-reader-atts-hidden-note">Filtered inline images / signature files</div><div class="email-reader-atts email-reader-atts-hidden">' + hiddenChips + '</div>'
    : '';
  const label = visible.length
    ? `Attachments (${visible.length + related.length})`
    : related.length
      ? `Thread attachments (${related.length})`
      : state._libViewInlineImages === false
        ? 'Attachments'
        : `Hidden inline attachments (${hidden.length})`;
  const startCollapsed = !visible.length && !related.length;
  const downloadAllBtn = visible.length > 4
    ? `<button type="button" class="email-attachments-download-all" title="Download all attachments" data-att-uid="${_esc(uid)}" data-att-folder="${_esc(data.folder || state._libFolder || 'INBOX')}" data-att-count="${visible.length}">${icon('download', { size: 11 })}<span>All</span></button>`
    : '';
  return (
    `<div class="email-reader-atts-wrap${startCollapsed ? ' collapsed' : ''}">`
    +   '<div class="email-reader-atts-header email-summary-toggle" role="button" tabindex="0">'
    +     icon('paperclip', { size: 11 })
    +     `<span>${label}</span>`
    +     downloadAllBtn
    +     icon('chevron-down', { size: 10, cls: 'email-summary-chevron', attrs: 'style="margin-left:auto;transition:transform .15s ease;"' })
    +   '</div>'
    +   visibleSection
    +   relatedSection
    +   hiddenSection
    + '</div>'
  );
}

async function _ensureEmailAttachmentData(uid, folder, data, knownHasAttachments = false) {
  if (!data) return data;
  const current = Array.isArray(data.attachments) ? data.attachments : [];
  const related = Array.isArray(data.related_attachments) ? data.related_attachments : [];
  const shouldFetch = data.attachments_deferred || (knownHasAttachments && !current.length && !related.length);
  if (!shouldFetch) return data;
  try {
    const metaRes = await fetch(`${API_BASE}/api/email/attachments/${encodeURIComponent(uid)}?folder=${encodeURIComponent(folder || 'INBOX')}${_acct()}`);
    const meta = await metaRes.json().catch(() => ({}));
    if (metaRes.ok && Array.isArray(meta.attachments)) {
      return {
        ...data,
        attachments: meta.attachments,
        related_attachments: related,
        attachments_deferred: false,
      };
    }
  } catch (_) {}
  return data;
}

export function _wireEmailAttachmentWrap(reader, folder) {
  if (!reader) return;
  const attsWrap = reader.querySelector('.email-reader-atts-wrap');
  if (attsWrap && !attsWrap.dataset.wired) {
    attsWrap.dataset.wired = '1';
    const attsToggle = attsWrap.querySelector('.email-reader-atts-header');
    if (attsToggle) {
      attsToggle.addEventListener('click', (ev) => {
        ev.stopPropagation();
        attsWrap.classList.toggle('collapsed');
      });
      attsToggle.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter' || ev.key === ' ') {
          ev.preventDefault();
          attsWrap.classList.toggle('collapsed');
        }
      });
    }
  }
  try { _wireAttachmentHandlers(reader, folder); } catch {}
}

export function _loadDeferredAttachmentsIntoReader(reader, uid, folder, data, knownHasAttachments = false) {
  if (!reader || !uid || !data) return;
  const current = Array.isArray(data.attachments) ? data.attachments : [];
  const related = Array.isArray(data.related_attachments) ? data.related_attachments : [];
  if (!data.attachments_deferred && !(knownHasAttachments && !current.length && !related.length)) return;
  const body = reader.querySelector('.email-reader-body');
  if (!body) return;
  const loading = document.createElement('div');
  loading.className = 'email-reader-atts-wrap email-reader-atts-loading';
  loading.style.cssText = 'min-height:34px;display:flex;flex-direction:row;align-items:center;gap:7px;padding:6px 14px;color:var(--fg);font-size:calc(10px * var(--font-scale));font-weight:600;text-transform:uppercase;letter-spacing:.4px;opacity:.7;';
  const loadingSpinner = spinnerModule.createWhirlpool(12);
  loadingSpinner.element.style.margin = '0';
  loading.appendChild(loadingSpinner.element);
  loading.appendChild(document.createTextNode('Loading attachments…'));
  const existingWrap = reader.querySelector('.email-reader-atts-wrap');
  if (existingWrap) existingWrap.replaceWith(loading);
  else body.insertAdjacentElement('beforebegin', loading);
  _ensureEmailAttachmentData(uid, folder, data, knownHasAttachments).then(fullData => {
    if (!reader.isConnected || !fullData) return;
    loading.remove();
    try { loadingSpinner.destroy(); } catch (_) {}
    const visibleCurrent = (fullData.attachments || []).filter(a => !_isLikelySignatureImage(a));
    const matchingEmail = (state._libEmails || []).find(em => (
      String(em.uid) === String(uid)
      && String(em.account_id || state._libAccountId || '') === String(reader.closest('[data-email-account]')?.dataset.emailAccount || state._libAccountId || '')
    ));
    if (matchingEmail) matchingEmail.has_attachments = visibleCurrent.length > 0;
    if (!visibleCurrent.length) {
      reader.closest('.doclib-card')?.querySelector('.email-card-attachment')?.remove();
    }
    const attsHtml = _buildAttsHtmlFor(uid, fullData);
    if (!attsHtml) return;
    const oldWrap = reader.querySelector('.email-reader-atts-wrap');
    if (oldWrap) {
      const tmp = document.createElement('div');
      tmp.innerHTML = attsHtml;
      oldWrap.replaceWith(tmp.firstElementChild);
    } else {
      body.insertAdjacentHTML('beforebegin', attsHtml);
    }
    _wireEmailAttachmentWrap(reader, folder);
  }).catch(() => {
    loading.remove();
    try { loadingSpinner.destroy(); } catch (_) {}
  });
}
