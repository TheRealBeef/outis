/** Transform handle drawing, hit-testing, overlay sync. */
import { state } from '../state.js';
import {
  hitTestTransformHandle,
  pointInTransformFrame,
  transformFrameGeometry,
} from '../transform-frame-geometry.js';

/** Position overlay canvas; margin is screen-space slack. */
export function syncOverlay(margin) {
  if (!state.transformOverlay || !state.mainCanvas) return;
  if (!state.transformActive) {
    state.transformOverlay.style.display = 'none';
    return;
  }
  const imageMargin = margin / Math.max(0.0001, state.zoom);
  const W = Math.ceil(state.mainCanvas.width + 2 * imageMargin);
  const H = Math.ceil(state.mainCanvas.height + 2 * imageMargin);
  if (state.transformOverlay.width !== W) state.transformOverlay.width = W;
  if (state.transformOverlay.height !== H) state.transformOverlay.height = H;
  state.transformOverlay.style.display = '';
  state.transformOverlay.style.position = 'absolute';
  state.transformOverlay.style.width  = (W * state.zoom) + 'px';
  state.transformOverlay.style.height = (H * state.zoom) + 'px';
  state.transformOverlay.style.pointerEvents = 'none';
  state.transformOverlay.style.zIndex = '5';
  state.transformOverlay.style.left = Math.round(state.mainCanvas.offsetLeft - margin) + 'px';
  state.transformOverlay.style.top  = Math.round(state.mainCanvas.offsetTop  - margin) + 'px';
  state.transformOverlay.style.transform = state.mainCanvas.style.transform || 'none';
}


function rotationHandleInside(frame) {
  let inside = false;
  const outside = transformFrameGeometry(frame, { zoom: state.zoom }).rotationHandle;
  try {
    const area = state.container && state.container.querySelector('.ge-canvas-area');
    if (area && !inside) {
      const aRect = area.getBoundingClientRect();
      const mRect = state.mainCanvas.getBoundingClientRect();
      const scaleX = mRect.width / state.mainCanvas.width;
      const scaleY = mRect.height / state.mainCanvas.height;
      const knobClientX = mRect.left + outside.x * scaleX;
      const knobClientY = mRect.top + outside.y * scaleY;
      if (knobClientY < aRect.top + 6) inside = true;
      if (knobClientX < aRect.left + 6 || knobClientX > aRect.right - 6) inside = true;
      const popupRect = state.transformPopup?.getBoundingClientRect?.();
      if (popupRect
        && knobClientX >= popupRect.left
        && knobClientX <= popupRect.right
        && knobClientY >= popupRect.top
        && knobClientY <= popupRect.bottom) {
        inside = true;
      }
    }
  } catch {}
  return inside;
}

function transformFrame() {
  if (state.transformTarget === 'selection') {
    if (!state.transformSelectionBounds) return null;
    return {
      centerX: state.transformCenter?.x ?? state.transformSelectionBounds.centerX,
      centerY: state.transformCenter?.y ?? state.transformSelectionBounds.centerY,
      width: state.transformPendingW || state.transformSelectionBounds.width,
      height: state.transformPendingH || state.transformSelectionBounds.height,
      rotation: state.transformPendingRot || 0,
    };
  }
  const layer = state.transformLayer;
  if (!layer) return null;
  const off = state.layerOffsets.get(layer.id) || { x: 0, y: 0 };
  const fallbackCenter = {
    x: off.x + layer.canvas.width / 2,
    y: off.y + layer.canvas.height / 2,
  };
  return {
    centerX: state.transformCenter?.x ?? fallbackCenter.x,
    centerY: state.transformCenter?.y ?? fallbackCenter.y,
    width: state.transformPendingW || layer.canvas.width,
    height: state.transformPendingH || layer.canvas.height,
    rotation: state.transformPendingRot || 0,
  };
}


/** Draw outline, 8 handles, rotate knob. */
export function drawHandles(margin) {
  if (!state.transformActive || (state.transformTarget !== 'selection' && !state.transformLayer)) return;
  syncOverlay(margin);
  if (!state.transformOverlayCtx) return;
  const frame = transformFrame();
  if (!frame) return;
  const rotInside = rotationHandleInside(frame);
  const geometry = transformFrameGeometry(frame, {
    zoom: state.zoom,
    rotationInside: rotInside,
  });
  const ctx = state.transformOverlayCtx;
  const accent = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#e06c75';
  const imageMargin = margin / Math.max(0.0001, state.zoom);
  ctx.clearRect(0, 0, state.transformOverlay.width, state.transformOverlay.height);
  ctx.save();
  ctx.translate(imageMargin, imageMargin);
  const sz = 10 / state.zoom;
  const stroke = 1.5 / state.zoom;

  const { tl, tr, br, bl } = geometry.corners;

  const drawRectOutline = () => {
    ctx.beginPath();
    ctx.moveTo(tl.x, tl.y);
    ctx.lineTo(tr.x, tr.y);
    ctx.lineTo(br.x, br.y);
    ctx.lineTo(bl.x, bl.y);
    ctx.closePath();
    ctx.stroke();
  };
  ctx.lineWidth = 3 / state.zoom;
  ctx.strokeStyle = 'rgba(0, 0, 0, 0.82)';
  ctx.setLineDash([6 / state.zoom, 4 / state.zoom]);
  ctx.lineDashOffset = 1 / state.zoom;
  drawRectOutline();
  ctx.lineWidth = 1.5 / state.zoom;
  ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#e06c75';
  ctx.lineDashOffset = 0;
  drawRectOutline();
  ctx.setLineDash([]);

  const topHandle = geometry.resizeHandles.find(handle => handle.id === 't');
  if (!rotInside) {
    ctx.beginPath();
    ctx.moveTo(topHandle.x, topHandle.y);
    ctx.lineTo(geometry.rotationHandle.x, geometry.rotationHandle.y);
    ctx.strokeStyle = accent;
    ctx.lineWidth = 1 / state.zoom;
    ctx.stroke();
  }
  for (const c of geometry.handles) {
    const active = c.id === state.transformHandle;
    const hovered = !active && c.id === state.hoveredHandle;
    const edge = c.id.length === 1 && c.id !== 'rot';
    const baseRadius = edge ? sz * 0.42 : sz / 2;
    const radius = active ? sz * 0.75 : hovered ? sz * 0.6 : baseRadius;
    ctx.beginPath();
    ctx.arc(c.x, c.y, radius, 0, Math.PI * 2);
    ctx.fillStyle = active ? '#fff' : hovered ? '#ffd' : accent;
    ctx.fill();
    ctx.lineWidth = stroke;
    ctx.strokeStyle = active ? accent : 'rgba(0, 0, 0, 0.72)';
    ctx.stroke();
    if (hovered) {
      ctx.beginPath();
      ctx.arc(c.x, c.y, radius + 2 / state.zoom, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(224, 108, 117, 0.7)';
      ctx.lineWidth = stroke;
      ctx.stroke();
    }
  }
  const pivotRadius = 3 / state.zoom;
  ctx.beginPath();
  ctx.arc(geometry.pivot.x, geometry.pivot.y, pivotRadius, 0, Math.PI * 2);
  ctx.strokeStyle = accent;
  ctx.lineWidth = 1 / state.zoom;
  ctx.stroke();
  ctx.restore();
}


/**
 * Handle id under (x, y) or null. Must mirror `drawHandles`.
 */
export function getHandleAt(x, y, options = {}) {
  if (state.transformTarget !== 'selection' && !state.transformLayer) return null;
  const frame = transformFrame();
  if (!frame) return null;
  const rotationInside = rotationHandleInside(frame);
  const geometry = transformFrameGeometry(frame, {
    zoom: state.zoom,
    rotationInside,
  });
  const hit = hitTestTransformHandle(geometry, x, y, {
    zoom: state.zoom,
    pointerType: options.pointerType,
  });
  if (hit || !rotationInside) return hit;

  const unclippedGeometry = transformFrameGeometry(frame, {
    zoom: state.zoom,
    rotationInside: false,
  });
  return hitTestTransformHandle(unclippedGeometry, x, y, {
    zoom: state.zoom,
    pointerType: options.pointerType,
  });
}

/** True inside rotated frame only. */
export function containsFramePoint(x, y) {
  const frame = transformFrame();
  if (!frame) return false;
  return pointInTransformFrame(transformFrameGeometry(frame, { zoom: state.zoom }), x, y);
}
