/**
 * Whole-document rotate 90/180/270 and flip.
 * @param {{
 *   saveState:           (label?: string) => void,
 *   composite:           () => void,
 *   fitZoom:             () => void,
 *   showCanvasLoading:   (label: string) => void,
 *   hideCanvasLoading:   () => void,
 *   renderLayerPanel:    () => void,
 * }} deps
 */
import { state } from './state.js';
import { flipDocument, rotateDocument } from './document-geometry.js';

export function createCanvasTransforms({
  saveState, composite, fitZoom, showCanvasLoading, hideCanvasLoading, renderLayerPanel,
}) {
  return {
    /** Rotate document by `deg`. rAF so spinner paints before blocking pass. */
    rotateAll(deg) {
      if (!state.layers.length) return;
      saveState(`Rotate ${deg}°`);
      showCanvasLoading('Rotating…');
      requestAnimationFrame(() => {
        try {
          const result = rotateDocument(state, deg);
          const sizeLabel = document.getElementById('ge-canvas-size');
          if (sizeLabel && result) sizeLabel.textContent = `${result.width}×${result.height}`;
          fitZoom();
          composite();
          renderLayerPanel?.();
        } finally {
          hideCanvasLoading();
        }
      });
    },

    /** Mirror every layer horizontally ('h') or vertically ('v'). */
    flipAll(axis) {
      if (!state.layers.length) return;
      saveState(axis === 'h' ? 'Flip horizontal' : 'Flip vertical');
      flipDocument(state, axis);
      composite();
      renderLayerPanel?.();
    },
  };
}
