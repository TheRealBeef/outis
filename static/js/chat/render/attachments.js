import { mediaSetOf } from '../../ui/widgets/mediaRefs.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../../ui/widgets/spinner.js';
import { registerEscapeLayer } from '../../ui/window/escMenuStack.js';
import { kindLabel } from '../chipKinds.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { fmtBytes as _formatSize } from '../../ui/widgets/fmtBytes.js';
import { apiJson, throwIfNotOk } from '../../ui/boot/http.js';
import { CHECK_ICON, COPY_ICON, PAPERCLIP_ICON, _importRetry, _lazy } from './shared.js';
import { safeDisplayImageSrc } from './toolCards.js';
import { getImageCost } from './models.js';
import { imageSourceLabel, webpIsAnimated, svgIsAnimated } from '../../ui/widgets/imageLabel.js';

export function _makeActionBtn(className, title, text, handler) {
  const btn = document.createElement('button');
  btn.className = className;
  btn.type = 'button';
  btn.title = title;
  btn.textContent = text;
  btn.addEventListener('click', handler);
  return btn;
}

function _attachIcon(mimeOrName) {
  const s = (mimeOrName || '').toLowerCase();
  if (s.startsWith('image/') || /\.(png|jpg|jpeg|gif|webp|svg)$/i.test(s))
    return svgIcon('images', { cls: 'attach-card-icon' });
  if (s.startsWith('audio/') || /\.(mp3|wav|ogg|m4a|webm)$/i.test(s))
    return svgIcon('music', { cls: 'attach-card-icon' });
  if (s === 'application/pdf' || /\.pdf$/i.test(s))
    return svgIcon('file-text', { cls: 'attach-card-icon' });
  return svgIcon('file-text', { cls: 'attach-card-icon' });
}

export function buildAttachCards(attachments) {
  const attachWrap = document.createElement('div');
  attachWrap.className = 'attach-cards';
  for (const att of attachments) {
    const isImage = (att.mime || '').startsWith('image/') || /\.(png|jpg|jpeg|gif|webp|svg|bmp)$/i.test(att.name || '');
    if (isImage) {
      const imgWrap = document.createElement('div');
      imgWrap.className = 'attach-image-preview';
      imgWrap.dataset.kind = 'image';
      imgWrap.style.cursor = att.id ? 'zoom-in' : 'default';
      if (att.id) imgWrap.dataset.fileId = att.id;
      if (att.id) {
        imgWrap.addEventListener('click', (e) => {
          if (e.target.closest('.attach-ocr-btn')) return;
          _openImageLightbox(att);
        });
      }

      let skel = null;
      let sp = null;
      if (!att.previewUrl) {
        skel = document.createElement('div');
        skel.className = 'attach-image-skeleton';
        if (att.width && att.height) {
          skel.style.aspectRatio = att.width + ' / ' + att.height;
          skel.style.width = 'auto';
          skel.style.height = 'auto';
          skel.style.maxWidth = '300px';
          skel.style.maxHeight = '200px';
          skel.style.minWidth = '80px';
        }
        sp = spinnerModule.createWhirlpool(20);
        skel.appendChild(sp.element);
        imgWrap.appendChild(skel);
      }

      if (att.id || att.previewUrl) {
        const img = document.createElement('img');
        img.alt = att.name || 'Image';
        img.loading = 'lazy';
        // 1px stand-in while loading, not display:none (lazy never loads a box-less image).
        const HIDDEN = 'position:absolute;width:1px;height:1px;opacity:0;pointer-events:none;';
        img.style.cssText = 'max-width:300px;max-height:200px;border-radius:6px;' + (att.previewUrl ? 'display:block;' : HIDDEN);
        let _revealed = false;
        let _revealTimer = null;
        const _reveal = () => {
          if (_revealed) return;
          _revealed = true;
          if (_revealTimer) { clearTimeout(_revealTimer); _revealTimer = null; }
          for (const k of ['position', 'width', 'height', 'opacity', 'pointer-events']) img.style.removeProperty(k);
          img.style.display = 'block';
          try { sp && sp.stop(); } catch {}
          if (skel) skel.remove();
        };
        img.addEventListener('load', _reveal);
        img.addEventListener('error', _reveal);
        img.src = att.previewUrl || `/api/upload/${att.id}?thumb=1`;
        if (img.complete && img.naturalWidth) _reveal();
        if (!att.previewUrl) _revealTimer = setTimeout(_reveal, 8000);
        imgWrap.appendChild(img);

        if (att.id) {
          const ocrBtn = document.createElement('button');
          ocrBtn.type = 'button';
          ocrBtn.className = 'attach-ocr-btn';
          ocrBtn.title = 'View / edit OCR text';
          ocrBtn.innerHTML = svgIcon('square-pen', { size: 12 }) + '<span class="attach-ocr-label">Caption</span>';
          ocrBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            _openVisionEditor(att, ocrBtn.closest('.msg'));
          });
          imgWrap.appendChild(ocrBtn);
        }
      }

      if (att.vision_model) {
        const visionLabel = document.createElement('div');
        visionLabel.className = 'attach-vision-model';
        visionLabel.textContent = 'Vision: ' + String(att.vision_model).split('/').pop();
        imgWrap.appendChild(visionLabel);
      }
      if (att.name) {
        const label = document.createElement('div');
        label.className = 'attach-image-name';
        label.textContent = att.name;
        imgWrap.appendChild(label);
      }
      attachWrap.appendChild(imgWrap);
    } else {
      const card = document.createElement('div');
      card.className = 'attach-card';
      card.dataset.name = att.name;
      if (att.id) {
        card.dataset.fileId = att.id;
        card.style.cursor = 'pointer';
        card.addEventListener('click', () => {
          if ((att.mime || '').startsWith('video/') || /\.(mp4|webm|mov|m4v)$/i.test(att.name || '')) {
            _openViewer({ url: `/api/upload/${att.id}`, name: att.name || 'Video', mime: att.mime || '',
              source: `upload:${att.id}`, origin: 'chat' });
          } else if (window.chatModule?.openAttachment) window.chatModule.openAttachment(att, false);
          else window.open(`/api/upload/${att.id}`, '_blank');
        });
      }
      const icon = _attachIcon(att.mime || att.name);
      const nameSpan = document.createElement('span');
      nameSpan.className = 'attach-card-name';
      nameSpan.textContent = att.name;
      card.innerHTML = icon;
      card.dataset.kind = 'upload';
      card.setAttribute('aria-label', `${kindLabel('upload')}: ${att.name || ''}`);
      const kindSpan = document.createElement('span');
      kindSpan.className = 'context-ref-kind';
      kindSpan.textContent = kindLabel('upload');
      card.appendChild(kindSpan);
      card.appendChild(nameSpan);
      if (att.size) {
        const sizeSpan = document.createElement('span');
        sizeSpan.className = 'attach-card-size';
        sizeSpan.textContent = _formatSize(att.size);
        card.appendChild(sizeSpan);
      }
      attachWrap.appendChild(card);
    }
  }
  return attachWrap;
}

export function updateMessageAttachments(msgWrap, attachments) {
  if (!msgWrap || !attachments?.length) return;
  const body = msgWrap.querySelector('.body') || msgWrap;
  const existing = body.querySelector('.attach-cards');
  const fresh = buildAttachCards(attachments);
  if (existing) existing.replaceWith(fresh);
  else body.appendChild(fresh);
}

function _openImageLightbox(att) {
  if (!att?.id) return;
  _openViewer({ url: `/api/upload/${att.id}`, name: att.name || 'Image', mime: att.mime || '',
    source: `upload:${att.id}`, origin: 'chat' });
}

/** The shared media viewer on a chat picture (lazy). */
export function _openViewer(item, set) {
  _importRetry(new URL('../../gallery/mediaViewer.js', import.meta.url).href)
    .then(m => m.openMediaViewer(item, set))
    .catch(err => uiModule.showError?.('Could not open the viewer: ' + (err?.message || err)));
}

if (typeof document !== 'undefined') {
  document.addEventListener('click', (e) => {
    const hit = e.target instanceof Element ? e.target.closest('button.chat-media-item') : null;
    if (!hit) return;
    e.preventDefault();
    const set = mediaSetOf(hit);
    _openViewer(set.items[set.index], set);
  });
}

let _visionEditorEl = null;
let _visionEditorEsc = null;
function _closeVisionEditor() {
  if (_visionEditorEsc) { _visionEditorEsc(); _visionEditorEsc = null; }
  if (_visionEditorEl) { _visionEditorEl.remove(); _visionEditorEl = null; }
}
function _openVisionEditor(att, userMsgEl) {
  if (!att?.id) return;
  _closeVisionEditor();
  const overlay = document.createElement('div');
  overlay.className = 'vision-editor-overlay';
  overlay.addEventListener('click', (e) => { if (e.target === overlay) _closeVisionEditor(); });
  const panel = document.createElement('div');
  panel.className = 'vision-editor-panel';
  const title = document.createElement('div');
  title.className = 'vision-editor-title';
  title.innerHTML = svgIcon('eye', { size: 14, attrs: 'style="opacity:0.7;flex-shrink:0"' }) + '<span>Vision text</span>';
  panel.appendChild(title);
  const desc = document.createElement('div');
  desc.className = 'vision-editor-desc';
  desc.textContent = 'Edit text and save, new chats will have the new context. Regenerate or continue from there.';
  panel.appendChild(desc);
  const ta = document.createElement('textarea');
  ta.className = 'vision-editor-text';
  ta.rows = 10;
  ta.placeholder = 'Loading…';
  ta.disabled = true;
  panel.appendChild(ta);
  const actions = document.createElement('div');
  actions.className = 'vision-editor-actions';
  const closeBtn = document.createElement('button');
  closeBtn.type = 'button';
  closeBtn.className = 'vision-editor-btn';
  closeBtn.innerHTML = '<span class="vision-btn-label">Close</span>';
  closeBtn.addEventListener('click', _closeVisionEditor);
  const _saveVisionText = async () => {
    await apiJson(`/api/upload/${att.id}/vision`, { method: 'PUT', body: { text: ta.value }, fallback: 'save failed' });
  };
  const saveBtn = document.createElement('button');
  saveBtn.type = 'button';
  saveBtn.className = 'vision-editor-btn vision-editor-btn-primary';
  saveBtn.innerHTML = '<span class="vision-btn-label">Save</span>';
  saveBtn.disabled = true;
  saveBtn.addEventListener('click', async () => {
    saveBtn.disabled = true;
    saveBtn.innerHTML = '<span class="vision-btn-label">Saving…</span>';
    try {
      await _saveVisionText();
      if (uiModule?.showToast) uiModule.showToast('Saved');
      _closeVisionEditor();
    } catch (e) {
      saveBtn.disabled = false;
      saveBtn.innerHTML = '<span class="vision-btn-label">Save</span>';
      if (uiModule?.showError) uiModule.showError('Failed to save OCR text');
    }
  });
  const regenBtn = document.createElement('button');
  regenBtn.type = 'button';
  regenBtn.className = 'vision-editor-btn vision-editor-btn-primary';
  regenBtn.title = 'Save and regenerate the message';
  regenBtn.innerHTML = svgIcon('rotate-cw', { size: 12 }) + '<span class="vision-btn-label">Regenerate message</span>';
  regenBtn.disabled = true;
  regenBtn.addEventListener('click', async () => {
    regenBtn.disabled = true;
    saveBtn.disabled = true;
    try {
      await _saveVisionText();
      _closeVisionEditor();
      if (userMsgEl && window.chatModule?.resendUserMessage) {
        window.chatModule.resendUserMessage(userMsgEl, { replaceFromHere: true });
      } else if (uiModule?.showToast) {
        uiModule.showToast('Saved');
      }
    } catch (e) {
      regenBtn.disabled = false;
      saveBtn.disabled = false;
      if (uiModule?.showError) uiModule.showError('Failed to save OCR text');
    }
  });
  actions.appendChild(closeBtn);
  actions.appendChild(saveBtn);
  actions.appendChild(regenBtn);
  panel.appendChild(actions);
  overlay.appendChild(panel);
  document.body.appendChild(overlay);
  _visionEditorEl = overlay;

  // Escape layer (runs before the text-field guard).
  _visionEditorEsc = registerEscapeLayer(() => { _visionEditorEsc = null; _closeVisionEditor(); }, () => !!_visionEditorEl);

  apiJson(`/api/upload/${att.id}/vision`)
    .then(data => {
      ta.value = data.text || '';
      ta.placeholder = '';
      ta.disabled = false;
      saveBtn.disabled = false;
      regenBtn.disabled = !userMsgEl;
      ta.focus();
    })
    .catch(() => {
      ta.value = '';
      ta.placeholder = 'Could not load OCR text — type your correction and save.';
      ta.disabled = false;
      saveBtn.disabled = false;
      regenBtn.disabled = !userMsgEl;
    });
}

export async function _downloadImage(url, prompt) {
  const resp = await fetch(url, { credentials: 'same-origin' });
  await throwIfNotOk(resp, 'Download failed');
  const blob = await resp.blob();
  const type = blob.type || '';
  const ext = type.includes('jpeg') ? 'jpg' : type.includes('webp') ? 'webp' : type.includes('gif') ? 'gif'
    : type.includes('svg') ? 'svg' : 'png';
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = ((prompt || 'image').slice(0, 40).replace(/[^a-zA-Z0-9 ]/g, '').trim() || 'image') + '.' + ext;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 0);
}

export const _IMG_OPEN_ICON = svgIcon('external-link', { size: 14 });
export const _IMG_DOWNLOAD_ICON = svgIcon('download', { size: 14 });

export const _REF_ICON = svgIcon('book-open-text', { size: 14 });
export const _IMG_ALBUM_ICON = svgIcon('folder-plus', { size: 14 });
export const _IMG_ADJUST_ICON = svgIcon('sliders-horizontal', { size: 14 });

function _animToggle(body, img, url) {
  if (body.querySelector('.gallery-anim-toggle')) return;
  let path = '';
  try { path = new URL(url, window.location.href).pathname; } catch { return; }
  if (path !== '/api/vault/file') return;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'gallery-card-play gallery-anim-toggle generated-image-anim-toggle';
  img.dataset.animSrc = url;
  const set = (on) => {
    const cur = img.getAttribute('src') || '';
    if (cur && !cur.endsWith('&thumb=1')) img.dataset.animSrc = cur;
    const src = img.dataset.animSrc;
    const want = on ? src : `${src}&thumb=1`;
    if (cur !== want) img.setAttribute('src', want);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.title = on ? 'Pause animation' : 'Play animation';
    btn.setAttribute('aria-label', btn.title);
    btn.innerHTML = svgIcon(on ? 'pause' : 'play-filled', { size: 14 });
  };
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    set(btn.getAttribute('aria-pressed') !== 'true');
  });
  const again = document.createElement('button');
  again.type = 'button';
  again.className = 'gallery-card-play generated-image-replay';
  again.title = 'Replay from the start';
  again.setAttribute('aria-label', again.title);
  again.innerHTML = svgIcon('rotate-ccw', { size: 14 });
  let n = 0;
  again.addEventListener('click', (e) => {
    e.stopPropagation();
    const base = String(img.dataset.animSrc || url).replace(/&replay=\d+$/, '');
    img.setAttribute('src', `${base}&replay=${++n}`);
    set(true);
  });
  const frame = document.createElement('span');
  frame.className = 'generated-image-frame';
  img.replaceWith(frame);
  frame.append(img, again, btn);
  body.classList.add('generated-image-animated');
  const reduce = !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  set(!reduce);
}

/** Build generated-image bubble. ``opts.record`` = a picture kept with a record (a Message): no Adjust, Render
 * final, Edit in image editor, Delete image or chat-turn header (caption, play / pause, Open in Studio, copy /
 * download / attach, the source + size line stay). */
export function buildImageBubble(imageUrl, prompt, model, size, quality, imageId, draft = false, opts = {}) {
  const record = !!opts?.record;
  var esc = uiModule.esc;
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-ai generated-image-wrap';
  wrap.dataset.imageUrl = imageUrl || '';
  wrap.dataset.imageKey = String(imageId || imageUrl || '');
  if (imageId) wrap.dataset.imageId = imageId;
  if (record) wrap.dataset.record = '1';
  if (imageId && String(model || '').startsWith('make_visual')) {
    wrap.dataset.visual = '1';
    _importRetry(new URL('../../vault/blockEdit.js', import.meta.url).href).catch(() => {});
  }

  const role = document.createElement('div');
  role.className = 'role';
  role.textContent = imageSourceLabel(model) || 'Image';
  if (!record) wrap.appendChild(role);

  const body = document.createElement('div');
  body.className = 'body';

  const safeImageUrl = safeDisplayImageSrc(imageUrl);
  if (!safeImageUrl) {
    body.textContent = '[Image unavailable]';
    wrap.appendChild(body);
    return wrap;
  }

  const img = document.createElement('img');
  img.className = 'generated-image';
  img.alt = prompt || 'Generated image';
  img.title = prompt || 'Generated image';
  img.src = safeImageUrl;
  img.addEventListener('click', () => {
    _openViewer({ url: img.dataset.animSrc || safeImageUrl, name: prompt || imageSourceLabel(model) || 'Image',
      source: imageId ? `gallery:${imageId}` : '', origin: 'chat' });
  });
  body.appendChild(img);

  if (prompt) {
    const caption = document.createElement('div');
    caption.className = 'generated-image-caption';
    caption.textContent = prompt;
    body.appendChild(caption);
  }

  wrap.appendChild(body);

  const footer = document.createElement('div');
  footer.className = 'msg-footer';

  const actions = document.createElement('span');
  actions.className = 'msg-actions';

  const copyBtn = document.createElement('button');
  copyBtn.className = 'footer-copy-btn';
  copyBtn.type = 'button';
  copyBtn.title = record ? 'Copy caption' : 'Copy prompt';
  copyBtn.innerHTML = COPY_ICON;
  copyBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    uiModule.copyToClipboard(prompt || '');
    copyBtn.innerHTML = CHECK_ICON;
    setTimeout(() => { copyBtn.innerHTML = COPY_ICON; }, 1500);
  });
  actions.appendChild(copyBtn);

  const dlBtn = document.createElement('button');
  dlBtn.className = 'footer-copy-btn';
  dlBtn.type = 'button';
  dlBtn.title = 'Download image';
  dlBtn.textContent = '\u2913';
  dlBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    try {
      await _downloadImage(safeImageUrl, prompt);
      dlBtn.textContent = '\u2713';
      setTimeout(() => { dlBtn.textContent = '\u2913'; }, 1500);
    } catch { dlBtn.textContent = '\u2717'; setTimeout(() => { dlBtn.textContent = '\u2913'; }, 1500); }
  });
  actions.appendChild(dlBtn);

  if (wrap.dataset.visual && !record) {
    const frames = String(model || '') === 'make_visual:frames';
    const adjBtn = document.createElement('button');
    adjBtn.className = 'memory-toolbar-btn vadj-card-btn';
    adjBtn.type = 'button';
    adjBtn.dataset.adjust = frames ? 'storyboard' : 'adjust';
    adjBtn.title = frames ? 'Open these frames in the chat storyboard' : 'Change its look, text and colours here; the card previews it';
    adjBtn.innerHTML = `${svgIcon(frames ? 'layout-template' : 'sliders-horizontal', { size: 12 })} ${frames ? 'Open in storyboard' : 'Adjust'}`;
    adjBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _importRetry(new URL('../../storyboard/editor.js', import.meta.url).href)
        .then(m => (frames ? m.openFramesEditor(wrap) : m.openVisualEditor(wrap)))
        .catch(err => uiModule.showError?.('Adjust failed: ' + (err.message || err)));
    });
    actions.appendChild(adjBtn);
    if (draft) {
      _importRetry(new URL('../../gallery/renderFinal.js', import.meta.url).href)
        .then(m => m.addDraftControls(wrap, imageId)).catch(() => {});
    }
  }

  const reuseBtn = document.createElement('button');
  reuseBtn.className = 'footer-copy-btn';
  reuseBtn.type = 'button';
  reuseBtn.title = 'Attach image to new prompt';
  reuseBtn.innerHTML = PAPERCLIP_ICON;
  reuseBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    reuseBtn.disabled = true;
    try {
      const resp = await fetch(safeImageUrl, { credentials: 'same-origin' });
      await throwIfNotOk(resp);
      const blob = await resp.blob();
      const ext = (blob.type || '').includes('jpeg') ? 'jpg'
        : (blob.type || '').includes('webp') ? 'webp'
        : (blob.type || '').includes('gif') ? 'gif'
        : 'png';
      const base = (prompt || 'generated-image').slice(0, 36).replace(/[^a-zA-Z0-9_-]+/g, '-').replace(/^-+|-+$/g, '') || 'generated-image';
      const file = new File([blob], `${base}.${ext}`, { type: blob.type || 'image/png', lastModified: Date.now() });
      const mod = await import('../fileHandler.js?v=20261027b9');
      const addFiles = mod.addFiles || (mod.default && mod.default.addFiles);
      if (!addFiles) throw new Error('attachment handler unavailable');
      await addFiles([file], { skipCrop: true });
      const input = document.getElementById('message');
      if (input) input.focus();
      reuseBtn.innerHTML = CHECK_ICON;
      uiModule.showToast('Image attached');
      setTimeout(() => { reuseBtn.innerHTML = PAPERCLIP_ICON; reuseBtn.disabled = false; }, 1400);
    } catch (err) {
      console.warn('Attach generated image failed', err);
      reuseBtn.textContent = '\u2717';
      uiModule.showError('Could not attach image');
      setTimeout(() => { reuseBtn.innerHTML = PAPERCLIP_ICON; reuseBtn.disabled = false; }, 1600);
    }
  });
  actions.appendChild(reuseBtn);

  const editBtn = document.createElement('button');
  editBtn.className = 'footer-copy-btn';
  editBtn.type = 'button';
  editBtn.title = 'Edit in image editor';
  editBtn.innerHTML = svgIcon('square-pen', { size: 12 });
  editBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    try {
      const galleryMod = await _lazy('gallery');
      const label = (prompt || '').trim().slice(0, 60) || 'Generated image';
      await galleryMod.openInEditor(imageUrl, null, label);
    } catch (err) {
      console.error('[chat] open in editor failed', err);
    }
  });
  if (!record) actions.appendChild(editBtn);

  if (imageId) {
    const galleryBtn = document.createElement('button');
    galleryBtn.className = 'footer-copy-btn footer-open-gallery-btn';
    galleryBtn.type = 'button';
    const inStudio = !!wrap.dataset.visual;
    galleryBtn.title = inStudio ? 'Open in Studio' : 'Open in gallery';
    galleryBtn.innerHTML = svgIcon('images', { size: 12 }) + (inStudio ? '<span>Open in Studio</span>' : '<span>Open in gallery</span>');
    galleryBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      try {
        const mod = await _lazy('gallery');
        if (inStudio) { await mod.openInStudio(imageId); return; }
        const open = mod.openGalleryImage || (mod.default && mod.default.openGalleryImage);
        if (open) open(imageId);
      } catch (err) {
        console.error('[chat] open in gallery failed', err);
      }
    });
    actions.appendChild(galleryBtn);
  }

  const delBtn = document.createElement('button');
  delBtn.className = 'footer-copy-btn footer-delete-btn';
  delBtn.type = 'button';
  delBtn.title = 'Delete image';
  delBtn.innerHTML = svgIcon('trash-2', { size: 12 });
  delBtn.addEventListener('click', async (e) => {
    e.stopPropagation();
    const ok = await uiModule.styledConfirm('Delete this image?', {
      confirmText: 'Delete',
      cancelText: 'Cancel',
      danger: true,
    });
    if (!ok) return;
    if (imageId) {
      try {
        const res = await fetch(`/api/gallery/${encodeURIComponent(imageId)}`, {
          method: 'DELETE', credentials: 'same-origin',
        });
        if (!res.ok && res.status !== 404) {
          uiModule.showToast?.('Delete failed', 4000);
          return;
        }
        window.dispatchEvent(new CustomEvent('gallery-refresh'));
        const data = res.ok ? await res.json().catch(() => ({})) : {};
        if (data.trash_token) {
          import('../../data/trash.js').then(({ undoToast }) => undoToast('Image moved to Trash', 'wiki_images',
            data.trash_token,
            { onRestored: () => window.dispatchEvent(new CustomEvent('gallery-refresh')) })).catch(() => {});
        }
      } catch (_) {
        uiModule.showToast?.('Delete failed', 4000);
        return;
      }
    }
    wrap.remove();
  });
  if (!record) actions.appendChild(delBtn);

  footer.appendChild(actions);

  const metrics = document.createElement('span');
  metrics.className = 'response-metrics';
  const parts = [];
  if (model) parts.push(imageSourceLabel(model));
  if (size) parts.push(size);
  if (quality) parts.push(quality);
  const cost = getImageCost(model, quality, size);
  if (cost !== null) parts.push('$' + (cost < 0.01 ? cost.toFixed(4) : cost.toFixed(3)));
  metrics.textContent = parts.join(' \u00B7 ');
  footer.appendChild(metrics);
  if (/^make_visual:/.test(String(model || ''))) {
    fetch(safeImageUrl, { credentials: 'same-origin', headers: { Range: 'bytes=0-255' } })
      .then(r => (r.ok ? r.arrayBuffer() : null))
      .then((buf) => {
        const head = buf ? new Uint8Array(buf) : null;
        if (!head || !(webpIsAnimated(head.slice(0, 32)) || svgIsAnimated(head))) return;
        if (/^make_visual:(scene|svg)$/.test(String(model || ''))) {
          const label = imageSourceLabel(model, { animated: true });
          role.textContent = label;
          metrics.textContent = metrics.textContent.replace(imageSourceLabel(model), label);
        }
        _animToggle(body, img, safeImageUrl);
      })
      .catch(() => {});
  }

  wrap.appendChild(footer);
  return wrap;
}
