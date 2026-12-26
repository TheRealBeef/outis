/**
 * Magic-wand flood-fill selection. Shift adds, Alt subtracts.
 *
 * @param {{
 *   activeLayer: () => object | null,
 *   saveState:   () => void,
 *   composite:   () => void,
 *   wandHits:    (cx: number, cy: number) => boolean,
 *   runMagicWand: (cx: number, cy: number, mode: 'replace'|'add'|'subtract') => void,
 * }} deps
 */
import { state } from '../state.js';
import { selectionModeForEvent } from '../selection-modifiers.js';
import { canvasCoords } from '../canvas-coords.js';

export function createWandTool({ activeLayer, saveState, composite, wandHits, runMagicWand, deselectSelection }) {
  return {
    click(e) {
      const layer = activeLayer();
      if (!layer) return;
      const coords = canvasCoords(e, state.mainCanvas);
      const mode = selectionModeForEvent(e, state.wandMode || 'replace');
      if (mode === 'replace' && wandHits(coords.x, coords.y)) {
        if (deselectSelection) {
          deselectSelection();
          return;
        }
        saveState();
        state.wandMask = null;
        state.wandLayerId = null;
        state.wandMaskSpace = 'layer';
        state.selectionSource = null;
        state.wandLastSeed = null;
        composite();
        return;
      }
      runMagicWand(coords.x, coords.y, mode);
    },
  };
}
