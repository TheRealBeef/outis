/**
 * Canvas mouse, touch, pinch-zoom and pan wiring.
 * Exposes `canvasArea._resetPan()` for zoom/fit reset.
 * @param {{
 *   canvasArea:        HTMLDivElement,
 *   beginDraw:         (e: Event) => void,
 *   continueDraw:      (e: Event) => void,
 *   endDraw:           (e?: Event) => void,
 *   cancelDraw?:       () => void,
 *   updateBrushCursor: (e: Event) => void,
 *   syncZoomControls?: () => void,
 * }} ctx
 */
import { state } from './state.js';
import {
  applyCanvasPan,
  isDirectPanIntent,
  nextPanOffset,
  syncPanCursor,
} from './canvas-navigation.js';

let canvasWindowBindings;

export function wireCanvasEvents({ canvasArea, beginDraw, continueDraw, endDraw, cancelDraw, updateBrushCursor, updateEyedropperPreview, syncZoomControls, onViewportChange }) {
  canvasWindowBindings?.abort();
  canvasWindowBindings = new AbortController();
  const { signal } = canvasWindowBindings;
  let suppressMouseUntil = 0;
  state.mainCanvas.addEventListener('mousedown', (e) => {
    if (Date.now() < suppressMouseUntil) return;
    if (isDirectPanIntent(state.tool, state.spacePanActive, e.button)) return;
    beginDraw(e);
  });
  window.addEventListener('mousemove', (e) => {
    if (Date.now() < suppressMouseUntil) return;
    continueDraw(e);
  }, { signal });
  window.addEventListener('mouseup', (e) => {
    if (Date.now() < suppressMouseUntil) return;
    endDraw(e);
  }, { signal });
  let activePenId = null;
  state.mainCanvas.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'pen') return;
    suppressMouseUntil = Date.now() + 500;
    activePenId = e.pointerId;
    try { state.mainCanvas.setPointerCapture(activePenId); } catch {}
    beginDraw(e);
    e.preventDefault();
  });
  state.mainCanvas.addEventListener('pointermove', (e) => {
    if (e.pointerType !== 'pen' || e.pointerId !== activePenId) return;
    continueDraw(e);
    e.preventDefault();
  });
  const endPen = (e) => {
    if (e.pointerType !== 'pen' || e.pointerId !== activePenId) return;
    if (e.type === 'pointercancel') cancelDraw?.();
    else endDraw(e);
    try { state.mainCanvas.releasePointerCapture(activePenId); } catch {}
    activePenId = null;
    suppressMouseUntil = Date.now() + 500;
    e.preventDefault();
  };
  state.mainCanvas.addEventListener('pointerup', endPen);
  state.mainCanvas.addEventListener('pointercancel', endPen);
  canvasArea.addEventListener('mousedown', (e) => {
    if (state.tool !== 'lasso') return;
    if (e.target === state.mainCanvas) return;
    beginDraw(e);
  });
  state.mainCanvas.addEventListener('mouseenter', (e) => {
    if (state.tool === 'eyedropper') updateEyedropperPreview?.(e);
    if (['brush', 'eraser', 'inpaint', 'lasso', 'clone', 'heal', 'smudge', 'dodge', 'burn'].includes(state.tool)) updateBrushCursor(e);
  });
  state.mainCanvas.addEventListener('mouseleave', () => {
    if (state.cursorEl) state.cursorEl.style.display = 'none';
    if (state.tool === 'eyedropper') updateEyedropperPreview?.(null, true);
    if (state.tool === 'transform' && state.hoveredHandle) {
      state.hoveredHandle = null;
      state.mainCanvas.style.cursor = 'default';
      continueDraw?.({ clientX: -1, clientY: -1, target: null });
    }
  });

  let multiActive = false;
  let multiStartDist = 0;
  let multiStartZoom = 1;
  let multiStartCenter = { x: 0, y: 0 };
  let multiStartPan = { x: 0, y: 0 };
  const touchInfo = (e) => {
    const t1 = e.touches[0], t2 = e.touches[1];
    const cx = (t1.clientX + t2.clientX) / 2;
    const cy = (t1.clientY + t2.clientY) / 2;
    const dx = t2.clientX - t1.clientX;
    const dy = t2.clientY - t1.clientY;
    return { cx, cy, dist: Math.hypot(dx, dy) };
  };
  const applyCanvasOffset = (x, y) => applyCanvasPan(state, canvasArea, x, y);
  state.mainCanvas.addEventListener('touchstart', (e) => {
    e.preventDefault();
    if (e.touches.length >= 2) {
      if (!multiActive) endDraw();
      multiActive = true;
      const info = touchInfo(e);
      multiStartDist = info.dist;
      multiStartZoom = state.zoom;
      multiStartCenter = { x: info.cx, y: info.cy };
      multiStartPan = { x: state.panX || 0, y: state.panY || 0 };
      return;
    }
    if (multiActive) return;
    if (state.tool === 'hand') return;
    beginDraw(e);
  }, { passive: false });
  state.mainCanvas.addEventListener('touchmove', (e) => {
    e.preventDefault();
    if (multiActive && e.touches.length >= 2) {
      const info = touchInfo(e);
      const ratio = info.dist / Math.max(1, multiStartDist);
      const newZoom = Math.max(0.1, Math.min(5, multiStartZoom * ratio));
      if (Math.abs(newZoom - state.zoom) > 0.001) {
        state.zoom = newZoom;
        state.mainCanvas.style.width = (state.imgWidth * state.zoom) + 'px';
        state.mainCanvas.style.height = (state.imgHeight * state.zoom) + 'px';
        const label = state.container.querySelector('.ge-zoom-label');
        if (label) label.textContent = Math.round(state.zoom * 100) + '%';
        syncZoomControls?.();
        onViewportChange?.();
      }
      const dx = info.cx - multiStartCenter.x;
      const dy = info.cy - multiStartCenter.y;
      applyCanvasOffset(multiStartPan.x + dx, multiStartPan.y + dy);
      onViewportChange?.();
      return;
    }
    if (multiActive) return;
    continueDraw(e);
  }, { passive: false });
  state.mainCanvas.addEventListener('touchend', (e) => {
    if (multiActive) {
      if (e.touches.length < 2) multiActive = false;
      return;
    }
    endDraw(e);
  });
  state.mainCanvas.addEventListener('touchcancel', () => {
    multiActive = false;
    cancelDraw?.();
  });

  let panning = false;
  let pid = null;
  let transformPointerId = null;
  let startX = 0, startY = 0;
  let startPanX = 0, startPanY = 0;
  const getOffset = () => ({ x: state.panX || 0, y: state.panY || 0 });
  const applyOffset = (x, y) => {
    const result = applyCanvasPan(state, canvasArea, x, y);
    onViewportChange?.();
    return result;
  };
  canvasArea.addEventListener('pointerdown', (e) => {
    const directPan = isDirectPanIntent(state.tool, state.spacePanActive, e.button);
    if (state.tool === 'lasso' && !directPan) return;
    if (e.target.closest('button, input, .ge-adj-popup, .ge-transform-popup, .ge-fx-popup, .ge-inpaint-popup, .ge-controls, .ge-right-panel, .ge-fx-menu')) return;
    const onImage = e.target === state.mainCanvas || e.target === state.transformOverlay;
    if (onImage && !directPan) return;
    if (state.transformActive && !directPan) {
      beginDraw(e);
      if (state.transformHandle || state.moving) {
        if (e.pointerType && e.pointerType !== 'mouse') {
          transformPointerId = e.pointerId;
          try { canvasArea.setPointerCapture(transformPointerId); } catch {}
          e.preventDefault();
        }
        return;
      }
    }
    const off = getOffset();
    panning = true;
    pid = e.pointerId;
    startX = e.clientX;
    startY = e.clientY;
    startPanX = off.x;
    startPanY = off.y;
    try { canvasArea.setPointerCapture(pid); } catch {}
    state.navigationPanning = true;
    syncPanCursor(state, canvasArea, true);
    e.preventDefault();
  });
  canvasArea.addEventListener('pointermove', (e) => {
    if (transformPointerId !== null && e.pointerId === transformPointerId) {
      continueDraw(e);
      return;
    }
    if (!panning || e.pointerId !== pid) return;
    const next = nextPanOffset(
      { x: startX, y: startY },
      { x: startPanX, y: startPanY },
      { x: e.clientX, y: e.clientY },
    );
    applyOffset(next.x, next.y);
  });
  const endPan = (e) => {
    if (transformPointerId !== null && (!e || e.pointerId === transformPointerId)) {
      const capturedId = transformPointerId;
      transformPointerId = null;
      if (e?.type === 'pointercancel') cancelDraw?.();
      else endDraw(e);
      try { canvasArea.releasePointerCapture(capturedId); } catch {}
    }
    if (!panning) return;
    panning = false;
    try { canvasArea.releasePointerCapture(pid); } catch {}
    pid = null;
    state.navigationPanning = false;
    syncPanCursor(state, canvasArea, false);
  };
  canvasArea.addEventListener('pointerup', endPan);
  canvasArea.addEventListener('pointercancel', endPan);
  window.addEventListener('blur', () => {
    if (!state.editorOpen || !canvasArea.contains(state.mainCanvas)) return;
    endDraw();
    if (activePenId !== null) {
      try { state.mainCanvas.releasePointerCapture(activePenId); } catch {}
      activePenId = null;
    }
    multiActive = false;
    endPan();
    state.spacePanActive = false;
    syncPanCursor(state, canvasArea, false);
    if (state.cursorEl) state.cursorEl.style.display = 'none';
  }, { signal });
  canvasArea._resetPan = () => applyOffset(0, 0);
  const navigation = {
    resetPan: canvasArea._resetPan,
    setTemporaryPan(active) {
      state.spacePanActive = !!active;
      syncPanCursor(state, canvasArea, panning);
    },
    updateCursor() {
      syncPanCursor(state, canvasArea, panning);
    },
  };
  navigation.updateCursor();
  return navigation;
}
