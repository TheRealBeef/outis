/**
 * Brush / eraser / inpaint stroke begin/continue/end around `strokeTo`.
 *
 * @param {{
 *   saveState:               (label: string) => void,
 *   undo:                    () => void,
 *   strokeTo:                (x: number, y: number) => void,
 *   composite:               () => void,
 *   getActiveMaskLayer:      () => object | null,
 *   activeParentLayer:       () => object | null,
 *   ensureActiveMaskLayer:   () => object | null,
 *   createLayer:             (name: string, w: number, h: number) => object,
 *   renderLayerPanel:        () => void,
 *   syncToolClearIndicators: () => void,
 * }} deps
 */
import { state } from '../state.js';
import { canvasCoords } from '../canvas-coords.js';
import { isLayerPixelLocked, isLayerTransparencyLocked } from '../layer-groups.js';

const STROKE_TOOLS = new Set(['brush', 'eraser', 'smudge', 'dodge', 'burn', 'inpaint']);

function strokeLabel(tool) {
  if (tool === 'brush') return 'Brush stroke';
  if (tool === 'eraser') return 'Eraser stroke';
  if (tool === 'inpaint') return state.inpaintEraseStroke ? 'Erase mask' : 'Paint mask';
  if (tool === 'smudge') return 'Smudge stroke';
  if (tool === 'dodge') return 'Dodge stroke';
  if (tool === 'burn') return 'Burn stroke';
  return 'Stroke';
}

function pointerPressure(e) {
  if (e?.touches?.[0] && Number.isFinite(e.touches[0].force) && e.touches[0].force > 0) return e.touches[0].force;
  return Number.isFinite(e?.pressure) && e.pressure > 0 ? e.pressure : 1;
}

function eventSample(e) {
  const coords = canvasCoords(e, state.mainCanvas);
  return { x: coords.x, y: coords.y, pressure: pointerPressure(e) };
}

export function createStrokeTool({
  saveState, undo, beginStroke, strokeTo, endStroke, composite,
  getActiveMaskLayer, activeParentLayer, ensureActiveMaskLayer, createLayer,
  renderLayerPanel, syncToolClearIndicators, showToast,
}) {
  return {
    /** Begin stroke. True if handled. */
    tryBegin(e) {
      if (!STROKE_TOOLS.has(state.tool)) return false;
      const parent = activeParentLayer();
      const activeMask = state.quickMaskActive && state.wandMask
        ? { mode: 'quick-selection', canvas: state.wandMask, ctx: state.wandMask.getContext('2d') }
        : getActiveMaskLayer();
      if (['brush', 'eraser', 'smudge', 'dodge', 'burn'].includes(state.tool) && !activeMask && parent?.kind === 'placed') {
        showToast?.('Rasterize the placed layer before painting its pixels');
        return true;
      }
      if (['brush', 'eraser', 'smudge', 'dodge', 'burn'].includes(state.tool) && !activeMask && isLayerPixelLocked(state, parent)) {
        showToast?.('Unlock image pixels before painting');
        return true;
      }
      if (state.tool === 'eraser' && !activeMask && isLayerTransparencyLocked(state, parent)) {
        showToast?.('Unlock transparent pixels before erasing');
        return true;
      }
      if (state.tool === 'inpaint') {
        const flip = e && e.ctrlKey && e.altKey;
        state.inpaintEraseStroke = flip ? !state.inpaintEraseMode : state.inpaintEraseMode;
        if (!getActiveMaskLayer()) {
          let parent = activeParentLayer();
          if (!parent) {
            parent = createLayer('Layer 1', state.imgWidth, state.imgHeight);
            state.layers.push(parent);
            state.activeLayerId = parent.id;
          }
          if (parent.masks && parent.masks.length) {
            parent.activeMaskId = parent.masks[parent.masks.length - 1].id;
            const m = getActiveMaskLayer();
            if (m) {
              state.maskCanvas = m.canvas;
              state.maskCtx = m.ctx;
              renderLayerPanel();
            }
          } else {
            const mk = ensureActiveMaskLayer();
            if (mk) {
              state.maskCanvas = mk.canvas;
              state.maskCtx = mk.ctx;
              renderLayerPanel();
            }
          }
        }
      }
      saveState(strokeLabel(state.tool));
      state.drawing = true;
      beginStroke(eventSample(e), state.tool);
      return true;
    },

    /** Continue stroke. True if in progress. */
    tryContinue(e) {
      if (!state.drawing) return false;
      e.preventDefault();
      const events = typeof e.getCoalescedEvents === 'function' ? e.getCoalescedEvents() : [];
      const samples = events.length ? events : [e];
      for (const sampleEvent of samples) strokeTo(eventSample(sampleEvent));
      return true;
    },

    /** End stroke. True if one ran. */
    tryEnd(e) {
      if (!state.drawing) return false;
      const wasDrawingInpaint = state.tool === 'inpaint';
      state.drawing = false;
      endStroke(e ? eventSample(e) : null);
      renderLayerPanel();
      syncToolClearIndicators();
      return true;
    },

    cancel() {
      if (!state.drawing) return false;
      state.drawing = false;
      state.cloneSourceSnapshot = null;
      undo?.();
      state.redoStack = [];
      composite();
      renderLayerPanel();
      syncToolClearIndicators();
      return true;
    },
  };
}
