/** Document editor: images in rich-text and Markdown documents (toolbar, swap, insert, upload). */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _escHtml } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { placeNear } from '../ui/widgets/placement.js';
import { _emailRichbodyActive, _scheduleEmailRichbodySave, _syncEmailRichbody } from './emailBody.js';
import { _attachMenuOutsideClick, _attachSelectedOutisItems, _closeOutisAttachMenu, _loadOutisAttachItems, _positionOutisAttachMenu } from './emailCompose.js';
import { _richSelectionElement } from './richTools.js';
import { saveDocument } from './save.js';
import { API_BASE, _attachMenuEscUnreg, _autoSaveDebounce, _isRichTextLang, _outisAttachMenu, _richImageInsertRange, _setAttachMenuEscUnreg, _setAutoSaveDebounce, _setOutisAttachMenu, _setRichImageInsertRange, activeDocId, docs } from './state.js';
import { _refreshMarkdownPreviewIfVisible } from './stream.js';
import { _showMdDropdown } from './toolbar.js';
import { docEditor } from './editorPort.js';
  export let _activeRichImage = null;
  let _richImageToolbar = null;

  function _hideRichImageToolbar() {
    if (_richImageToolbar) _richImageToolbar.remove();
    _richImageToolbar = null;
    _closeRichImageSwapMenu();
  }

  const _RESEARCH_IMAGE_SRC_RE = /^(.*?)\/api\/research\/projects\/([A-Za-z0-9-]{1,128})\/images\/([0-9a-f]{32}\.(?:jpg|png|webp))$/;

  function _researchImageRef(image) {
    const match = _RESEARCH_IMAGE_SRC_RE.exec(String(image?.getAttribute?.('src') || '').split(/[?#]/)[0]);
    return match ? { prefix: match[1], projectId: match[2], name: match[3] } : null;
  }

  function _closeRichImageSwapMenu() {
    document.querySelector('.doc-rich-image-swap-menu')?.remove();
  }

  function _researchImageCaption(item) {
    return String(item?.caption || item?.shows || item?.alt || '').replace(/\s+/g, ' ').trim();
  }

  function _swapRichResearchImage(rich, image, ref, item) {
    if (!image?.isConnected || !item?.url) return null;
    const caption = _researchImageCaption(item);
    const replacementImage = image.cloneNode(true);
    replacementImage.removeAttribute('data-editor-image-selected');
    replacementImage.setAttribute('src', `${ref.prefix}${item.url}`);
    replacementImage.alt = caption || item.host || 'Source image';
    const existingFigure = image.closest('figure.richtext-image');
    const figure = existingFigure?.cloneNode(true) || document.createElement('figure');
    figure.classList.add('richtext-image');
    const clonedImage = figure.querySelector('img');
    if (clonedImage) clonedImage.replaceWith(replacementImage);
    else figure.prepend(replacementImage);
    figure.querySelectorAll(':scope > .richtext-image-caption, :scope > figcaption').forEach(node => node.remove());
    const page = safeUrl(item.page, { allow: WEB });
    if (caption || page) {
      const captionElement = document.createElement('div');
      captionElement.className = 'richtext-image-caption';
      captionElement.setAttribute('role', 'note');
      captionElement.setAttribute('aria-label', 'Image caption');
      captionElement.setAttribute('contenteditable', 'false');
      if (caption) captionElement.append(document.createTextNode(caption));
      if (page) {
        const link = document.createElement('a');
        link.href = page;
        link.textContent = item.host || page;
        if (caption) captionElement.append(document.createTextNode(' ('), link, document.createTextNode(')'));
        else captionElement.append(link);
      }
      figure.appendChild(captionElement);
    }
    const inserted = _replaceRichImageFigure(rich, image, figure);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
    return inserted;
  }

  function _richImageSwapItem(item, onPick) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'doc-rich-gallery-item';
    button.dataset.imageName = item.name || '';
    const thumb = document.createElement('span');
    thumb.className = 'doc-rich-gallery-thumb';
    thumb.style.backgroundImage = `url("${API_BASE}${item.url}")`;
    const text = document.createElement('span');
    text.className = 'doc-rich-gallery-text';
    const label = document.createElement('span');
    label.textContent = _researchImageCaption(item) || 'Source image';
    const meta = document.createElement('span');
    meta.className = 'doc-rich-gallery-meta';
    meta.textContent = [item.host, item.kind, item.verified ? '' : 'not seen by the image reader']
      .filter(Boolean).join(' · ');
    const shows = item.shows && item.shows !== label.textContent ? item.shows : '';
    button.title = [label.textContent, shows, item.host].filter(Boolean).join('\n');
    text.append(label);
    if (meta.textContent) text.append(meta);
    button.append(thumb, text);
    button.addEventListener('click', () => onPick(item));
    return button;
  }

  async function _showRichImageSwapMenu(rich, anchor) {
    _closeRichImageSwapMenu();
    const image = _activeRichImage;
    const ref = _researchImageRef(image);
    if (!image?.isConnected || !ref) return;
    const menu = document.createElement('div');
    menu.className = 'doc-rich-image-source-menu doc-rich-image-swap-menu';
    menu.setAttribute('role', 'dialog');
    menu.setAttribute('aria-label', 'Swap image');
    menu.innerHTML = '<div class="doc-rich-image-source-title">Swap image</div><div class="doc-rich-gallery-list">Loading…</div>';
    menu.addEventListener('pointerdown', event => event.preventDefault());
    document.body.appendChild(menu);
    const place = () => {
      placeNear(anchor?.getBoundingClientRect ? anchor : image, menu, { align: 'end', gap: 5 });
    };
    place();
    const close = event => {
      if (!menu.isConnected) { document.removeEventListener('click', close, true); return; }
      if (!menu.contains(event.target) && !anchor?.contains?.(event.target)) {
        menu.remove();
        document.removeEventListener('click', close, true);
      }
    };
    setTimeout(() => document.addEventListener('click', close, true), 0);
    const list = menu.querySelector('.doc-rich-gallery-list');
    try {
      const data = await apiJson(`${API_BASE}/api/research/projects/${encodeURIComponent(ref.projectId)}/images/${encodeURIComponent(ref.name)}/choices`);
      if (!menu.isConnected) return;
      const alternates = Array.isArray(data?.alternates) ? data.alternates : [];
      const altNames = new Set(alternates.map(item => item.name));
      const others = (Array.isArray(data?.images) ? data.images : []).filter(item => !altNames.has(item.name));
      const pick = item => {
        menu.remove();
        document.removeEventListener('click', close, true);
        _swapRichResearchImage(rich, image, ref, item);
      };
      const nodes = [];
      const group = (title, items) => {
        if (!items.length) return;
        const heading = document.createElement('div');
        heading.className = 'doc-rich-image-source-title doc-rich-image-swap-group';
        heading.textContent = title;
        nodes.push(heading, ...items.map(item => _richImageSwapItem(item, pick)));
      };
      group('Alternates', alternates);
      group('Other images from this topic', others);
      if (!nodes.length) list.textContent = 'No other images stored for this topic';
      else list.replaceChildren(...nodes);
      place();
    } catch (error) {
      if (menu.isConnected) list.textContent = 'Could not load images';
      console.warn('Failed to load research image choices:', error);
    }
  }

  function _ensureRichImageToolbar(rich) {
    if (_richImageToolbar?.isConnected) return _richImageToolbar;
    const toolbar = document.createElement('div');
    toolbar.className = 'doc-rich-image-toolbar';
    toolbar.setAttribute('role', 'toolbar');
    toolbar.setAttribute('aria-label', 'Image actions');
    toolbar.innerHTML = `
      <button type="button" class="doc-rich-image-edit" title="Edit image" aria-label="Edit image">
        ${svgIcon('square-pen', { size: 13 })}
      </button>
      ${_researchImageRef(_activeRichImage) ? `<button type="button" class="doc-rich-image-swap" title="Swap image" aria-label="Swap image">
        ${svgIcon('repeat', { size: 13 })}
      </button>` : ''}
      <button type="button" class="doc-rich-image-remove" title="Remove image" aria-label="Remove image">
        ${svgIcon('x', { size: 13 })}
      </button>`;
    const position = () => {
      if (!_activeRichImage?.isConnected) return _hideRichImageToolbar();
      placeNear(_activeRichImage, toolbar, { side: 'above', align: 'end', gap: 6, flip: false });
    };
    toolbar.addEventListener('pointerdown', event => event.preventDefault());
    toolbar.querySelector('.doc-rich-image-edit').addEventListener('click', event => {
      event.preventDefault();
      const imageButton = document.querySelector('[data-dd="image"]');
      if (imageButton) {
        imageButton.style.display = '';
        _showMdDropdown(imageButton);
        requestAnimationFrame(() => {
          const menu = document.querySelector('#doc-md-dd-menu[data-dd="image"]');
          if (!menu || !_activeRichImage?.isConnected) return;
          placeNear(_activeRichImage, menu, { side: 'above', gap: 6, flip: false });
        });
      }
    });
    toolbar.querySelector('.doc-rich-image-swap')?.addEventListener('click', event => {
      event.preventDefault();
      if (document.querySelector('.doc-rich-image-swap-menu')) _closeRichImageSwapMenu();
      else _showRichImageSwapMenu(rich, event.currentTarget);
    });
    toolbar.querySelector('.doc-rich-image-remove').addEventListener('click', event => {
      event.preventDefault();
      if (_activeRichImage?.isConnected) _deleteRichImage(rich, _activeRichImage);
    });
    document.body.appendChild(toolbar);
    _richImageToolbar = toolbar;
    requestAnimationFrame(position);
    return toolbar;
  }

  function _insertRichGalleryImage(rich, item) {
    const source = item?.url || item?.src || '';
    if (!rich || !source) return;
    const image = document.createElement('img');
    image.className = 'richtext-image';
    image.src = source.startsWith('http') ? source : `${API_BASE}${source}`;
    image.alt = _markdownImageAlt(item.filename || item.name || item.caption || 'Gallery image');
    let range = _richImageInsertRange;
    if (!range || !rich.contains(range.commonAncestorContainer)) {
      range = document.createRange();
      range.selectNodeContents(rich);
      range.collapse(false);
    }
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    const token = `doc-gallery-image-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    image.dataset.editorImageToken = token;
    document.execCommand('insertHTML', false, `${image.outerHTML}<br><br>`);
    const inserted = rich.querySelector(`[data-editor-image-token="${token}"]`);
    if (inserted) {
      inserted.removeAttribute('data-editor-image-token');
      _selectRichImage(rich, inserted);
    }
    _setRichImageInsertRange(null);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
  }

  export function _showRichImageSourceMenu(anchor) {
    document.querySelector('.doc-rich-image-source-menu')?.remove();
    const rich = _emailRichbodyActive();
    if (!rich) return;
    const selection = window.getSelection();
    _setRichImageInsertRange(null);
    if (selection?.rangeCount && rich.contains(selection.getRangeAt(0).commonAncestorContainer)) {
      _setRichImageInsertRange(selection.getRangeAt(0).cloneRange());
    }
    const menu = document.createElement('div');
    menu.className = 'doc-rich-image-source-menu';
    menu.innerHTML = `
      <div class="doc-rich-image-source-title">Add image</div>
      <button type="button" data-image-source="computer"><span aria-hidden="true">↑</span> Upload from computer</button>
      <button type="button" data-image-source="gallery"><span aria-hidden="true">▧</span> Choose from Gallery</button>`;
    document.body.appendChild(menu);
    const rect = anchor?.getBoundingClientRect?.() || { left: 12, top: 40, bottom: 40 };
    placeNear(rect, menu, { gap: 5 });
    menu.querySelector('[data-image-source="computer"]').addEventListener('click', () => {
      menu.remove();
      document.getElementById('doc-md-image-input')?.click();
    });
    menu.querySelector('[data-image-source="gallery"]').addEventListener('click', async () => {
      menu.innerHTML = '<div class="doc-rich-image-source-title">Choose from Gallery</div><div class="doc-rich-gallery-list">Loading…</div>';
      try {
        const data = await apiJson(`${API_BASE}/api/gallery/library?sort=recent&limit=30`);
        const items = Array.isArray(data?.items) ? data.items : Array.isArray(data?.images) ? data.images : [];
        const list = menu.querySelector('.doc-rich-gallery-list');
        if (!items.length) { list.textContent = 'No gallery images'; return; }
        list.replaceChildren(...items.map(item => {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'doc-rich-gallery-item';
          button.innerHTML = `<span class="doc-rich-gallery-thumb"></span><span>${_escHtml(item.caption || item.filename || item.name || 'Gallery image')}</span>`;
          const thumb = button.querySelector('.doc-rich-gallery-thumb');
          const src = item.url || item.src || '';
          if (src) thumb.style.backgroundImage = `url("${src.startsWith('http') ? src : `${API_BASE}${src}`}" )`;
          button.addEventListener('click', () => { menu.remove(); _insertRichGalleryImage(rich, item); });
          return button;
        }));
        placeNear(rect, menu, { gap: 5 });
      } catch (error) {
        menu.querySelector('.doc-rich-gallery-list').textContent = 'Could not load gallery';
        console.warn('Failed to load gallery images:', error);
      }
    });
    setTimeout(() => {
      const close = event => {
        if (!menu.contains(event.target) && event.target !== anchor) {
          menu.remove();
          document.removeEventListener('click', close, true);
        }
      };
      document.addEventListener('click', close, true);
    }, 0);
  }

  export function _showComposeAttachMenu(anchor) {
    const activeLanguage = _activeDocLanguage();
    if (_isRichTextLang(activeLanguage)) {
      _showRichImageSourceMenu(anchor);
      return;
    }
    if (activeLanguage !== 'email') {
      document.getElementById('doc-md-image-input')?.click();
      return;
    }
    _closeOutisAttachMenu();
    const menu = document.createElement('div');
    menu.className = 'email-outis-attach-menu';
    menu.innerHTML = `
      <button type="button" class="email-outis-attach-local">
        ${svgIcon('upload', { size: 13 })}
        Upload from computer
      </button>
      <div class="email-outis-attach-tabs">
        <button type="button" data-ody-attach-kind="document" class="active">
          ${svgIcon('file-text', { size: 13 })}
          <span>Documents</span>
        </button>
        <button type="button" data-ody-attach-kind="gallery">
          ${svgIcon('images', { size: 13 })}
          <span>Gallery images</span>
        </button>
      </div>
      <label class="email-outis-attach-search-wrap">
        ${svgIcon('search', { size: 13 })}
        <input type="search" class="email-outis-attach-search" placeholder="Search documents or images">
      </label>
      <div class="email-outis-attach-list"></div>
      <div class="email-outis-attach-actions">
        <span class="email-outis-attach-count"></span>
        <button type="button" class="email-outis-attach-selected" disabled>
          ${svgIcon('paperclip', { size: 13 })}
          <span>Attach</span>
        </button>
      </div>
    `;
    document.body.appendChild(menu);
    _setOutisAttachMenu(menu);
    _positionOutisAttachMenu(anchor, menu);
    menu.querySelector('.email-outis-attach-local')?.addEventListener('click', () => {
      _closeOutisAttachMenu();
      document.getElementById('doc-email-file-input')?.click();
    });
    menu.querySelectorAll('[data-ody-attach-kind]').forEach(btn => {
      btn.addEventListener('click', () => _loadOutisAttachItems(menu, btn.dataset.odyAttachKind));
    });
    let attachSearchTimer = null;
    menu.querySelector('.email-outis-attach-search')?.addEventListener('input', () => {
      clearTimeout(attachSearchTimer);
      attachSearchTimer = setTimeout(() => {
        _loadOutisAttachItems(menu, menu.dataset.odyAttachKind || 'document');
      }, 220);
    });
    menu.querySelector('.email-outis-attach-selected')?.addEventListener('click', () => _attachSelectedOutisItems(menu));
    setTimeout(() => {
      document.addEventListener('click', _attachMenuOutsideClick, true);
      if (_attachMenuEscUnreg) _attachMenuEscUnreg();
      _setAttachMenuEscUnreg(registerEscapeLayer(() => { _setAttachMenuEscUnreg(null); _closeOutisAttachMenu(); }, () => !!_outisAttachMenu));
    }, 0);
    _loadOutisAttachItems(menu, 'document');
  }

  export function _isMarkdownImageFile(file) {
    if (!file) return false;
    if ((file.type || '').toLowerCase().startsWith('image/')) return true;
    return /\.(avif|bmp|gif|jpe?g|png|svg|webp)$/i.test(file.name || '');
  }

  function _markdownImageAlt(name) {
    const base = String(name || 'image').replace(/\.[^.]+$/, '').trim() || 'image';
    return base.replace(/[\[\]\n\r]/g, ' ').replace(/\s+/g, ' ').trim() || 'image';
  }

  export function _activeDocLanguage() {
    const doc = activeDocId && docs.get(activeDocId);
    return ((doc && doc.language) || document.getElementById('doc-language-select')?.value || '').toLowerCase();
  }

  function _insertMarkdownImages(uploadedFiles) {
    const ta = docEditor();
    if (!ta) return;
    const files = Array.isArray(uploadedFiles) ? uploadedFiles : [];
    if (!files.length) return;

    const start = ta.selectionStart || 0;
    const end = ta.selectionEnd || start;
    const before = ta.value.slice(0, start);
    const after = ta.value.slice(end);
    const lines = files.map(file => {
      const id = encodeURIComponent(file.id || file.file_id || '');
      const alt = _markdownImageAlt(file.name || file.filename);
      return id ? `![${alt}](/api/upload/${id})` : '';
    }).filter(Boolean);
    if (!lines.length) return;

    const prefix = before && !before.endsWith('\n') ? '\n' : '';
    const suffix = after && !after.startsWith('\n') ? '\n' : '';
    const insert = `${prefix}${lines.join('\n\n')}${suffix}`;
    ta.replaceRange(start, end, insert);
    const caret = start + insert.length;
    ta.selectionStart = caret;
    ta.selectionEnd = caret;
    ta.focus();
    clearTimeout(_autoSaveDebounce);
    _setAutoSaveDebounce(setTimeout(() => { saveDocument({ silent: true }); }, 800));
    _refreshMarkdownPreviewIfVisible(activeDocId, ta.value);
  }

  function _insertRichTextImages(uploadedFiles) {
    const rich = _emailRichbodyActive();
    const files = Array.isArray(uploadedFiles) ? uploadedFiles : [];
    if (!rich || !files.length) return;

    const images = [];
    for (const file of files) {
      const id = encodeURIComponent(file.id || file.file_id || '');
      if (!id) continue;
      const img = document.createElement('img');
      img.className = 'richtext-image';
      img.src = `/api/upload/${id}`;
      img.alt = _markdownImageAlt(file.name || file.filename);
      images.push(img);
    }
    if (!images.length) return;

    let range = _richImageInsertRange;
    if (!range || !rich.contains(range.commonAncestorContainer)) {
      range = document.createRange();
      range.selectNodeContents(rich);
      range.collapse(false);
    }
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    const token = `doc-image-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    images[images.length - 1].dataset.editorImageToken = token;
    document.execCommand('insertHTML', false, `${images.map(image => image.outerHTML).join('<br>')}<br><br>`);
    const inserted = rich.querySelector(`[data-editor-image-token="${token}"]`);
    if (inserted) {
      inserted.removeAttribute('data-editor-image-token');
      _selectRichImage(rich, inserted);
    }
    _setRichImageInsertRange(null);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
  }

  export function _normalizeRichTextImages(root) {
    root.querySelectorAll('figure.richtext-image').forEach(figure => {
      const image = figure.querySelector('img');
      if (!image) return;
      image.classList.add('richtext-image');
      const legacyCaption = figure.querySelector(':scope > figcaption');
      if (legacyCaption) {
        const caption = document.createElement('div');
        caption.className = 'richtext-image-caption';
        caption.setAttribute('role', 'note');
        caption.setAttribute('aria-label', 'Image caption');
        caption.setAttribute('contenteditable', 'false');
        caption.innerHTML = legacyCaption.innerHTML;
        legacyCaption.replaceWith(caption);
      }
      const caption = figure.querySelector(':scope > .richtext-image-caption');
      if (caption) {
        caption.setAttribute('role', 'note');
        caption.setAttribute('aria-label', 'Image caption');
        caption.setAttribute('contenteditable', 'false');
      }
      Array.from(figure.classList).forEach(name => {
        if (name.startsWith('richtext-image-size-') || name.startsWith('richtext-image-align-')) {
          image.classList.add(name);
          figure.classList.remove(name);
        }
      });
      if (figure.hasAttribute('data-editor-image-selected')) {
        figure.removeAttribute('data-editor-image-selected');
        image.dataset.editorImageSelected = 'true';
      }
    });
  }

  export function _clearRichImageSelection() {
    _hideRichImageToolbar();
    if (_activeRichImage?.isConnected) {
      _activeRichImage.removeAttribute('data-editor-image-selected');
    }
    document.querySelectorAll('#doc-email-richbody [data-editor-image-selected]').forEach(image => {
      image.removeAttribute('data-editor-image-selected');
    });
    _activeRichImage = null;
    const imageButton = document.querySelector('[data-dd="image"]');
    if (imageButton) {
      imageButton.style.display = 'none';
      imageButton.classList.remove('is-active');
      imageButton.disabled = true;
      imageButton.setAttribute('aria-disabled', 'true');
    }
  }

  export function _selectRichImage(rich, image) {
    if (!image || !rich.contains(image)) {
      _clearRichImageSelection();
      return;
    }
    _clearRichImageSelection();
    _activeRichImage = image;
    image.dataset.editorImageSelected = 'true';
    const imageButton = document.querySelector('[data-dd="image"]');
    if (imageButton) {
      imageButton.style.display = '';
      imageButton.classList.add('is-active');
      imageButton.disabled = false;
      imageButton.setAttribute('aria-disabled', 'false');
    }
    _ensureRichImageToolbar(rich);
    requestAnimationFrame(() => {
      if (!_richImageToolbar?.isConnected || !_activeRichImage?.isConnected) return;
      placeNear(_activeRichImage, _richImageToolbar, { side: 'above', align: 'end', gap: 6, flip: false });
    });
    rich.focus({ preventScroll: true });
    const range = document.createRange();
    range.selectNode(image);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  export function _selectedRichImage(rich) {
    if (_activeRichImage?.isConnected && rich.contains(_activeRichImage)) {
      return _activeRichImage;
    }
    const element = _richSelectionElement(rich);
    const image = element?.closest?.('img');
    return image && rich.contains(image) ? image : null;
  }

  export function _replaceRichImage(rich, original, replacement) {
    const figure = original.closest('figure.richtext-image');
    if (figure) {
      const figureClone = figure.cloneNode(true);
      const clonedImage = figureClone.querySelector('img.richtext-image, img');
      if (!clonedImage) return null;
      clonedImage.replaceWith(replacement);
      return _replaceRichImageFigure(rich, original, figureClone);
    }
    const token = `doc-image-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    replacement.dataset.editorImageToken = token;
    replacement.removeAttribute('data-editor-image-selected');
    const range = document.createRange();
    range.selectNode(original);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    document.execCommand('insertHTML', false, replacement.outerHTML);
    const inserted = rich.querySelector(`[data-editor-image-token="${token}"]`);
    if (!inserted) return null;
    inserted.removeAttribute('data-editor-image-token');
    _selectRichImage(rich, inserted);
    return inserted;
  }

  export function _replaceRichImageFigure(rich, image, replacement) {
    const original = image.closest('figure.richtext-image') || image;
    const token = `doc-image-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    replacement.dataset.editorImageToken = token;
    replacement.removeAttribute('data-editor-image-selected');
    replacement.querySelectorAll?.('[data-editor-image-selected]').forEach(item => {
      item.removeAttribute('data-editor-image-selected');
    });
    const range = document.createRange();
    range.selectNode(original);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    if (!document.execCommand('insertHTML', false, replacement.outerHTML)) return null;
    const inserted = rich.querySelector(`[data-editor-image-token="${token}"]`);
    if (!inserted) return null;
    inserted.removeAttribute('data-editor-image-token');
    const insertedImage = inserted.matches('img') ? inserted : inserted.querySelector('img.richtext-image, img');
    if (insertedImage) _selectRichImage(rich, insertedImage);
    return insertedImage;
  }

  export function _deleteRichImage(rich, image) {
    const range = document.createRange();
    range.selectNode(image);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    document.execCommand('delete');
    _clearRichImageSelection();
    rich.focus();
  }

  export async function _uploadMarkdownImages(files) {
    const images = Array.from(files || []).filter(_isMarkdownImageFile);
    if (!images.length) {
      if (uiModule) uiModule.showError('Choose an image file');
      return;
    }
    const language = _activeDocLanguage();
    const emailRichBody = language === 'email' && _emailRichbodyActive();
    if (language !== 'markdown' && !_isRichTextLang(language) && !emailRichBody) {
      if (uiModule) uiModule.showError('Switch the document to Markdown or Rich Text before inserting images');
      return;
    }

    const fd = new FormData();
    images.forEach(file => fd.append('files', file));
    try {
      const data = await apiJson(`${API_BASE}/api/upload`, { form: fd });
      const uploaded = Array.isArray(data?.files) ? data.files : [];
      if (!uploaded.length) throw new Error('No uploaded files returned');
      if (_isRichTextLang(language) || emailRichBody) _insertRichTextImages(uploaded);
      else _insertMarkdownImages(uploaded);
      if (uiModule) uiModule.showToast(images.length === 1 ? 'Image inserted' : 'Images inserted');
    } catch (err) {
      console.error('Failed to insert markdown image:', err);
      if (uiModule) uiModule.showError('Failed to insert image');
    }
  }

  export async function _handleMarkdownImageUpload(e) {
    const files = Array.from(e.target.files || []);  // clearing the input empties the live list
    e.target.value = '';
    await _uploadMarkdownImages(files);
  }

  export function _renderComposeAttachments() {
    const container = document.getElementById('doc-email-compose-atts');
    if (!container) return;
    const doc = docs.get(activeDocId);
    const atts = doc?._composeAtts || [];
    if (atts.length === 0) {
      container.style.display = 'none';
      container.innerHTML = '';
      return;
    }
    container.style.display = '';
    container.innerHTML = '';
    for (const att of atts) {
      const chip = document.createElement('span');
      chip.className = 'email-compose-chip';
      const sizeKb = att.size > 0 ? `${Math.round(att.size / 1024)} KB` : '';
      chip.innerHTML = `
        ${svgIcon('paperclip', { size: 11 })}
        <span class="compose-chip-name">${_escHtml(att.filename)}</span>
        <span class="att-size">${sizeKb}</span>
        <button class="compose-chip-remove" title="Remove">${CLOSE_ICON}</button>
      `;
      chip.querySelector('.compose-chip-remove').addEventListener('click', async (e) => {
        e.stopPropagation();
        try {
          await fetch(`${API_BASE}/api/email/compose-upload/${encodeURIComponent(att.token)}`, { method: 'DELETE' });
        } catch (_) {}
        const d = docs.get(activeDocId);
        if (d) d._composeAtts = d._composeAtts.filter(a => a.token !== att.token);
        _renderComposeAttachments();
      });
      container.appendChild(chip);
    }
  }
