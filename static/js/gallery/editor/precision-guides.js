/** Rulers, grid, guides; viewport overlays only. */
import { state } from './state.js';

export const RULER_SIZE = 18;
const GRID_MINOR_COLOR = 'rgba(110, 180, 220, 0.22)';
const GRID_MAJOR_COLOR = 'rgba(110, 180, 220, 0.42)';
const GUIDE_COLOR = 'rgba(78, 190, 255, 0.92)';
const GUIDE_DRAG_COLOR = 'rgba(120, 215, 255, 1)';

export function chooseRulerStep(zoom, minimumPixels = 48) {
  const safeZoom = Math.max(0.0001, Number(zoom) || 1);
  const target = minimumPixels / safeZoom;
  const magnitude = 10 ** Math.floor(Math.log10(Math.max(1, target)));
  for (const factor of [1, 2, 5, 10]) {
    const step = magnitude * factor;
    if (step >= target) return step;
  }
  return magnitude * 10;
}

export function pointerToDocument(clientX, clientY, canvasRect, width, height) {
  const scaleX = canvasRect.width / Math.max(1, width);
  const scaleY = canvasRect.height / Math.max(1, height);
  return {
    x: (clientX - canvasRect.left) / Math.max(scaleX, 0.0001),
    y: (clientY - canvasRect.top) / Math.max(scaleY, 0.0001),
  };
}

function normalizedGuides() {
  if (!state.guides || typeof state.guides !== 'object') state.guides = { vertical: [], horizontal: [] };
  state.guides.vertical = Array.isArray(state.guides.vertical) ? state.guides.vertical : [];
  state.guides.horizontal = Array.isArray(state.guides.horizontal) ? state.guides.horizontal : [];
  return state.guides;
}

export function createPrecisionGuides({ canvasArea, saveState, schedulePersist }) {
  const corner = document.createElement('div');
  corner.className = 'ge-ruler-corner';
  const horizontal = document.createElement('canvas');
  horizontal.className = 'ge-ruler ge-ruler-horizontal';
  horizontal.title = 'Drag down to add a horizontal guide';
  const vertical = document.createElement('canvas');
  vertical.className = 'ge-ruler ge-ruler-vertical';
  vertical.title = 'Drag right to add a vertical guide';
  canvasArea.append(corner, horizontal, vertical);

  let drag = null;
  let frame = null;

  function themeColors() {
    const styles = getComputedStyle(state.container || canvasArea);
    return {
      background: styles.getPropertyValue('--panel').trim() || '#111',
      foreground: styles.getPropertyValue('--fg').trim() || '#ddd',
      border: styles.getPropertyValue('--border').trim() || '#333',
    };
  }

  function prepareRuler(canvas) {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.max(1, window.devicePixelRatio || 1);
    const width = Math.max(1, Math.round(rect.width * ratio));
    const height = Math.max(1, Math.round(rect.height * ratio));
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const ctx = canvas.getContext('2d');
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    return { ctx, rect };
  }

  function drawRuler(canvas, orientation) {
    if (!state.rulersVisible || !state.mainCanvas) return;
    const { ctx, rect } = prepareRuler(canvas);
    const areaRect = canvasArea.getBoundingClientRect();
    const imageRect = state.mainCanvas.getBoundingClientRect();
    const colors = themeColors();
    ctx.clearRect(0, 0, rect.width, rect.height);
    ctx.fillStyle = colors.background;
    ctx.fillRect(0, 0, rect.width, rect.height);
    ctx.strokeStyle = colors.border;
    ctx.beginPath();
    if (orientation === 'horizontal') {
      ctx.moveTo(0, rect.height - 0.5); ctx.lineTo(rect.width, rect.height - 0.5);
    } else {
      ctx.moveTo(rect.width - 0.5, 0); ctx.lineTo(rect.width - 0.5, rect.height);
    }
    ctx.stroke();

    const scale = orientation === 'horizontal'
      ? imageRect.width / Math.max(1, state.imgWidth)
      : imageRect.height / Math.max(1, state.imgHeight);
    const origin = orientation === 'horizontal'
      ? imageRect.left - areaRect.left - RULER_SIZE
      : imageRect.top - areaRect.top - RULER_SIZE;
    const limit = orientation === 'horizontal' ? state.imgWidth : state.imgHeight;
    const major = chooseRulerStep(scale);
    const minor = major / 5;
    ctx.strokeStyle = colors.foreground;
    ctx.fillStyle = colors.foreground;
    ctx.globalAlpha = 0.62;
    ctx.lineWidth = 1;
    ctx.font = '8px ui-monospace, monospace';
    ctx.textBaseline = 'top';
    for (let value = 0; value <= limit + 0.001; value += minor) {
      const pixel = origin + value * scale;
      const rulerLimit = orientation === 'horizontal' ? rect.width : rect.height;
      if (pixel < -2 || pixel > rulerLimit + 2) continue;
      const isMajor = Math.round(value / minor) % 5 === 0;
      if (orientation === 'horizontal') {
        ctx.beginPath();
        ctx.moveTo(Math.round(pixel) + 0.5, rect.height);
        ctx.lineTo(Math.round(pixel) + 0.5, rect.height - (isMajor ? 9 : 4));
        ctx.stroke();
        if (isMajor) ctx.fillText(String(Math.round(value)), pixel + 2, 1);
      } else {
        ctx.beginPath();
        ctx.moveTo(rect.width, Math.round(pixel) + 0.5);
        ctx.lineTo(rect.width - (isMajor ? 9 : 4), Math.round(pixel) + 0.5);
        ctx.stroke();
        if (isMajor) {
          ctx.save();
          ctx.translate(1, pixel - 2);
          ctx.rotate(-Math.PI / 2);
          ctx.fillText(String(Math.round(value)), 0, 0);
          ctx.restore();
        }
      }
    }
    ctx.globalAlpha = 1;
  }

  function redrawRulers() {
    if (frame) cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      frame = null;
      canvasArea.classList.toggle('ge-rulers-visible', !!state.rulersVisible);
      corner.hidden = !state.rulersVisible;
      horizontal.hidden = !state.rulersVisible;
      vertical.hidden = !state.rulersVisible;
      if (state.rulersVisible) {
        drawRuler(horizontal, 'horizontal');
        drawRuler(vertical, 'vertical');
      }
      drawDocumentOverlay();
    });
  }

  const overlay = document.createElement('canvas');
  overlay.className = 'ge-guides-overlay';
  overlay.style.display = 'none';
  canvasArea.append(overlay);
  state.guidesOverlay = overlay;
  let overlayKey = '';
  const overlayStyle = {};

  function setOverlayStyle(name, value) {
    if (overlayStyle[name] === value) return;
    overlayStyle[name] = value;
    overlay.style[name] = value;
  }

  function strokeLines(ctx, values, vertical) {
    if (!values.length) return;
    ctx.beginPath();
    for (const value of values) {
      if (vertical) { ctx.moveTo(value, 0); ctx.lineTo(value, state.imgHeight); }
      else { ctx.moveTo(0, value); ctx.lineTo(state.imgWidth, value); }
    }
    ctx.stroke();
  }

  function gridLines(limit, spacing, major) {
    const out = [];
    for (let value = spacing; value < limit; value += spacing) {
      if ((Math.round(value / spacing) % 4 === 0) === major) out.push(value);
    }
    return out;
  }

  function paintOverlay(ctx, guides) {
    const zoom = Math.max(0.0001, state.zoom || 1);
    ctx.lineWidth = 1 / zoom;
    if (state.gridVisible) {
      const base = Math.max(2, Number(state.gridSize) || 16);
      const spacing = base * Math.max(1, Math.ceil(5 / Math.max(0.0001, base * zoom)));
      for (const major of [false, true]) {
        ctx.strokeStyle = major ? GRID_MAJOR_COLOR : GRID_MINOR_COLOR;
        strokeLines(ctx, gridLines(state.imgWidth, spacing, major), true);
        strokeLines(ctx, gridLines(state.imgHeight, spacing, major), false);
      }
    }
    ctx.strokeStyle = GUIDE_COLOR;
    strokeLines(ctx, guides.vertical, true);
    strokeLines(ctx, guides.horizontal, false);
    if (drag?.moved && Number.isFinite(drag.position)) {
      ctx.strokeStyle = GUIDE_DRAG_COLOR;
      strokeLines(ctx, [drag.position], drag.orientation === 'vertical');
    }
  }

  // Never draws on the document canvas; cheap no-op when nothing changed.
  function drawDocumentOverlay() {
    const guides = normalizedGuides();
    const dragging = !!(drag?.moved && Number.isFinite(drag.position));
    const show = !!state.mainCanvas && state.imgWidth > 0 && state.imgHeight > 0
      && (state.gridVisible || guides.vertical.length > 0 || guides.horizontal.length > 0 || dragging);
    if (!show) {
      if (overlayKey) {
        overlayKey = '';
        setOverlayStyle('display', 'none');
        overlay.width = 0;
        overlay.height = 0;
      }
      return;
    }
    const zoom = Math.max(0.0001, state.zoom || 1);
    // Overlay px per document px: screen resolution, never above document resolution.
    const scale = Math.min(1, zoom * Math.max(1, window.devicePixelRatio || 1));
    const width = Math.max(1, Math.round(state.imgWidth * scale));
    const height = Math.max(1, Math.round(state.imgHeight * scale));
    setOverlayStyle('display', '');
    setOverlayStyle('width', `${state.imgWidth * zoom}px`);
    setOverlayStyle('height', `${state.imgHeight * zoom}px`);
    setOverlayStyle('left', `${state.mainCanvas.offsetLeft}px`);
    setOverlayStyle('top', `${state.mainCanvas.offsetTop}px`);
    setOverlayStyle('transform', state.mainCanvas.style.transform || 'none');
    const key = JSON.stringify([
      width, height, zoom, state.imgWidth, state.imgHeight, !!state.gridVisible, state.gridSize,
      guides.vertical, guides.horizontal, dragging ? [drag.orientation, drag.position] : null,
    ]);
    if (key === overlayKey) return;
    overlayKey = key;
    if (overlay.width !== width) overlay.width = width;
    if (overlay.height !== height) overlay.height = height;
    const ctx = overlay.getContext('2d');
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.setTransform(width / state.imgWidth, 0, 0, height / state.imgHeight, 0, 0);
    paintOverlay(ctx, guides);
  }

  function updateDrag(event) {
    if (!drag || !state.mainCanvas) return;
    const point = pointerToDocument(
      event.clientX, event.clientY,
      state.mainCanvas.getBoundingClientRect(),
      state.imgWidth, state.imgHeight,
    );
    const delta = Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY);
    drag.moved = drag.moved || delta > 3;
    drag.position = drag.orientation === 'vertical'
      ? Math.max(0, Math.min(state.imgWidth, Math.round(point.x)))
      : Math.max(0, Math.min(state.imgHeight, Math.round(point.y)));
    if (drag.moved) drawDocumentOverlay();
  }

  function beginGuide(event, orientation) {
    if (event.button != null && event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    drag = { orientation, startX: event.clientX, startY: event.clientY, moved: false, position: 0 };
    const move = next => updateDrag(next);
    const cancel = () => finish(false);
    const finish = (commit, next) => {
      if (next) updateDrag(next);
      if (commit && drag?.moved) {
        const values = normalizedGuides()[drag.orientation];
        if (!values.some(value => Math.abs(value - drag.position) < 0.5)) {
          saveState?.('Add guide');
          values.push(drag.position);
          values.sort((a, b) => a - b);
          schedulePersist?.();
        }
      }
      drag = null;
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', cancel);
      drawDocumentOverlay();
      redrawRulers();
    };
    const end = next => finish(true, next);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', cancel);
  }

  horizontal.addEventListener('pointerdown', event => beginGuide(event, 'horizontal'));
  vertical.addEventListener('pointerdown', event => beginGuide(event, 'vertical'));
  canvasArea.addEventListener('scroll', redrawRulers, { passive: true });
  const observer = window.ResizeObserver ? new ResizeObserver(redrawRulers) : null;
  observer?.observe(canvasArea);
  redrawRulers();

  return {
    drawDocumentOverlay,
    redrawRulers,
    syncVisibility() { redrawRulers(); drawDocumentOverlay(); },
    clearGuides() {
      const guides = normalizedGuides();
      if (!guides.vertical.length && !guides.horizontal.length) return;
      saveState?.('Clear guides');
      state.guides = { vertical: [], horizontal: [] };
      schedulePersist?.();
      drawDocumentOverlay();
      redrawRulers();
    },
  };
}
