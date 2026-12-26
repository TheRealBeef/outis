/**
 * Paste and drag-and-drop image import as new layer. Inert when editor closed.
 * @param {{
 *   container:            HTMLElement,
 *   saveState:            (label?: string) => void,
 *   createLayer:          (name: string, w: number, h: number) => object,
 *   renderLayerPanel:     () => void,
 *   composite:            () => void,
 *   handleImportedImage:  (img: HTMLImageElement, sourceName?: string) => void,
 *   uiModule:             object,
 * }} deps
 */
import { state } from './state.js';
import { dropZone } from '../../ui/widgets/dropZone.js';
import { createPlacedData, renderPlacedLayer } from './placed-layer.js';

let clipboardBindings;

export function wireClipboardAndDrop({
  container, saveState, createLayer, renderLayerPanel, composite,
  handleImportedImage, uiModule,
}) {
  clipboardBindings?.abort();
  clipboardBindings = new AbortController();
  const { signal } = clipboardBindings;
  window.addEventListener('paste', (e) => {
    if (!state.editorOpen || state.container !== container) return;
    if (e.target?.isContentEditable || e.target?.closest?.('input, textarea, select, [role="dialog"]')) return;

    function pasteAsLayer(imgSource, label, offset = { x: 0, y: 0 }) {
      if (!state.editorOpen) return;
      saveState();
      const layer = createLayer(label || 'Pasted', imgSource.width, imgSource.height);
      layer.kind = 'placed';
      layer.placed = createPlacedData(imgSource, [1, 0, 0, 1, offset.x, offset.y], label || 'Pasted');
      const rendered = renderPlacedLayer(layer);
      state.layerOffsets.set(layer.id, rendered.offset);
      state.layers.push(layer);
      state.activeLayerId = layer.id;
      state.selectedLayerIds = [layer.id];
      state.activeGroupId = null;
      const tb = state.container?.querySelector('.ge-toolbar');
      tb?.querySelector('[data-tool="move"]')?.click();
      renderLayerPanel();
      composite();
      uiModule.showToast('Pasted as new layer');
    }

    const imageItem = Array.from(e.clipboardData?.items || []).find(item => item.type.startsWith('image/'));
    if (imageItem) {
      e.preventDefault();
      e.stopImmediatePropagation();
      const blob = imageItem.getAsFile();
      if (!blob) return;
      const url = URL.createObjectURL(blob);
      const img = new Image();
      img.onload = () => { handleImportedImage(img, 'Pasted image'); URL.revokeObjectURL(url); };
      img.onerror = () => { URL.revokeObjectURL(url); uiModule?.showToast('Failed to load clipboard image'); };
      img.src = url;
      return;
    }
    if (state.internalClipboard && !e.defaultPrevented && !e.clipboardData?.types?.includes?.('text/plain')) {
      e.preventDefault();
      e.stopImmediatePropagation();
      pasteAsLayer(state.internalClipboard, 'Pasted Selection', state.internalClipboardOffset || { x: 0, y: 0 });
    }
  }, { capture: true, signal });

  const zone = container;
  if (!zone) return;
  const showOverlay = () => {
    if (!state.editorOpen) return;
    let ov = zone.querySelector('.ge-drop-overlay');
    if (!ov) {
      ov = document.createElement('div');
      ov.className = 'ge-drop-overlay';
      ov.innerHTML = '<div class="ge-drop-overlay-msg">Drop image to add as new layer</div>';
      zone.appendChild(ov);
    }
    ov.style.display = '';
  };
  const hideOverlay = () => {
    const ov = zone.querySelector('.ge-drop-overlay');
    if (ov) ov.style.display = 'none';
  };
  const dispose = dropZone(zone, {
    enabled: () => state.editorOpen,
    accept: 'image/*', stop: true,
    onOver: (on) => (on ? showOverlay() : hideOverlay()),
    onFiles: (files) => {
      for (const f of files) {
        const url = URL.createObjectURL(f);
        const img = new Image();
        img.onload = () => { handleImportedImage(img); URL.revokeObjectURL(url); };
        img.onerror = () => URL.revokeObjectURL(url);
        img.src = url;
      }
    },
  });
  signal?.addEventListener('abort', dispose, { once: true });
}
