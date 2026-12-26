/** Zoom / fit, Quick Mask, selection nudge, inpaint popover placement. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { state } from './state.js';
import { translateSelectionMask as _translateSelectionMask } from './selection-mask.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { clampLeft, clampTop } from '../../ui/widgets/placement.js';
import { _clickToolButton } from './ai-command.js';
import { composite } from './compositor.js';
import { _saveState } from './history-snapshots.js';
import { _selectionMaskAsDocument, _syncSelectionOverlay } from './selection-ops.js';


export function _fitZoom() {
  const fit = _getFitZoom();
  if (!fit) return;
  state.zoom = fit;
  state.zoomViewMode = 'fit';
  _applyZoom({ resetPan: true });
}

function _getFitZoom() {
  const area = state.container.querySelector('.ge-canvas-area');
  if (!area || !state.imgWidth) return null;
  const pad = 20;
  const rulerPad = state.rulersVisible ? 18 : 0;
  const maxW = area.clientWidth - pad * 2 - rulerPad;
  const maxH = area.clientHeight - pad * 2 - rulerPad;
  // never <= 0: a tiny area gave negative zoom and canvas errors
  return Math.max(0.01, Math.min(1, maxW / state.imgWidth, maxH / state.imgHeight));
}

export function _applyZoom({ resetPan = false } = {}) {
  if (!state.mainCanvas) return;
  state.mainCanvas.style.width = (state.imgWidth * state.zoom) + 'px';
  state.mainCanvas.style.height = (state.imgHeight * state.zoom) + 'px';
  const label = state.container.querySelector('.ge-zoom-label');
  if (label) label.textContent = Math.round(state.zoom * 100) + '%';
  _syncZoomControls();
  const area = state.container && state.container.querySelector('.ge-canvas-area');
  if (resetPan && area && area._resetPan) area._resetPan();
  _syncSelectionOverlay();
  state.precisionGuides?.redrawRulers();
}

export function _buildQuickMaskBar() {
  const bar = document.createElement('div');
  bar.id = 'ge-quick-mask-bar';
  bar.className = 'ge-quick-mask-bar';
  bar.hidden = true;
  bar.innerHTML = `
    <span class="ge-quick-mask-label">Quick Mask</span>
    <div class="ge-quick-mask-tools" role="group" aria-label="Quick Mask brush mode">
      <button type="button" class="ge-quick-mask-tool active" data-tool="brush">Brush</button>
      <button type="button" class="ge-quick-mask-tool" data-tool="eraser">Erase</button>
    </div>
    <button type="button" class="ge-quick-mask-done">Done</button>`;
  bar.querySelectorAll('.ge-quick-mask-tool').forEach(button => {
    button.addEventListener('click', () => {
      bar.querySelectorAll('.ge-quick-mask-tool').forEach(item => item.classList.toggle('active', item === button));
      _clickToolButton(button.dataset.tool);
    });
  });
  bar.querySelector('.ge-quick-mask-done')?.addEventListener('click', () => _setQuickMaskActive(false));
  return bar;
}

function _setQuickMaskActive(active) {
  const next = !!active;
  if (next && !_selectionMaskAsDocument({ materializeLasso: true })) {
    uiModule?.showToast('Make a selection before using Quick Mask');
    return false;
  }
  state.quickMaskActive = next;
  state.wandMaskVisible = true;
  const bar = document.getElementById('ge-quick-mask-bar');
  if (bar) bar.hidden = !next;
  document.querySelectorAll('.ge-quick-mask-toggle').forEach(button => {
    button.classList.toggle('active', next);
    button.setAttribute('aria-pressed', next ? 'true' : 'false');
  });
  if (next) {
    bar?.querySelectorAll('.ge-quick-mask-tool').forEach(item => item.classList.toggle('active', item.dataset.tool === 'brush'));
    _clickToolButton('brush');
  }
  composite();
  return true;
}

export function _toggleQuickMask() {
  return _setQuickMaskActive(!state.quickMaskActive);
}

export function _nudgeSelectionBoundary(dx, dy) {
  const mask = _selectionMaskAsDocument({ materializeLasso: true });
  if (!mask) return false;
  if (!state.selectionNudgeHistorySaved) {
    _saveState('Nudge selection boundary');
    state.selectionNudgeHistorySaved = true;
  }
  state.wandMask = _translateSelectionMask(mask, dx, dy, state.imgWidth, state.imgHeight);
  state.wandMaskSpace = 'document';
  state.wandLastSeed = null;
  state.savedSelections = [];
  state.lastSelection = null;
  state.nextSavedSelectionId = 1;
  clearTimeout(state.selectionNudgeTimer);
  state.selectionNudgeTimer = setTimeout(() => { state.selectionNudgeHistorySaved = false; }, 300);
  composite();
  return true;
}

export function _syncZoomControls() {
  const actualBtn = document.getElementById('ge-zoom-100');
  const fit = _getFitZoom();
  const isFit = fit !== null && Math.abs(state.zoom - fit) < 0.001 &&
    (fit < 0.999 || state.zoomViewMode !== 'scale');
  if (actualBtn) {
    const isActual = !isFit && Math.abs(state.zoom - 1) < 0.001;
    actualBtn.classList.toggle('active', isFit || isActual);
    actualBtn.setAttribute('aria-pressed', isActual ? 'true' : 'false');
    actualBtn.title = isActual ? 'Switch to fit view' : 'Switch to actual size';
    actualBtn.setAttribute('aria-label', isActual ? 'Actual size; switch to fit view' : 'Fit view; switch to actual size');
    const label = actualBtn.querySelector('.ge-stacked-label');
    if (label) label.textContent = isActual ? 'SCALE' : 'FIT';
    const glyph = actualBtn.querySelector('.ge-stacked-glyph');
    if (glyph) glyph.innerHTML = isActual ? '1:1' : svgIcon('maximize', { size: 14 });
  }
}

let _inpaintPanelPosition = null;

function _setFixedPos(panel, left, top) {
  panel.style.left = `${left}px`;
  panel.style.top = `${top}px`;
  const r = panel.getBoundingClientRect();
  if (Math.abs(r.left - left) > 0.5) panel.style.left = `${left - (r.left - left)}px`;
  if (Math.abs(r.top - top) > 0.5) panel.style.top = `${top - (r.top - top)}px`;
}

function _applyInpaintPanelPosition(panel, position) {
  const left = clampLeft(position.left, panel.offsetWidth);
  const top = clampTop(position.top, panel.offsetHeight);
  _setFixedPos(panel, left, top);
  return { left, top };
}

export function _positionInpaintPanel(anchorBtn) {
  const panel = document.getElementById('ge-inpaint-section');
  if (!panel || window.innerWidth <= 820) return;
  if (_inpaintPanelPosition) {
    panel.classList.add('ge-inpaint-popover');
    panel.dataset.userMoved = '1';
    _inpaintPanelPosition = _applyInpaintPanelPosition(panel, _inpaintPanelPosition);
    return;
  }
  panel.classList.add('ge-inpaint-popover');
  const layersHeader = document.querySelector('.ge-layers-header');
  const rightPanel = document.querySelector('.ge-right-panel');
  const ref = layersHeader || rightPanel;
  if (!ref) {
    const r = anchorBtn?.getBoundingClientRect?.();
    if (!r) return;
    requestAnimationFrame(() => {
      if (!panel.isConnected || _inpaintPanelPosition || panel.dataset.userMoved === '1') return;
      const panelW = panel.offsetWidth || 320;
      const panelH = panel.offsetHeight || 520;
      const left = clampLeft(r.right + 10, panelW);
      const top = clampTop(r.top, panelH);
      _setFixedPos(panel, left, top);
    });
    return;
  }
  const place = () => {
    if (!panel.isConnected || _inpaintPanelPosition || panel.dataset.userMoved === '1') return;
    const refRect = ref.getBoundingClientRect();
    const panelW = panel.offsetWidth || 320;
    const panelH = panel.offsetHeight || 520;
    let left = refRect.left - panelW - 10;
    let top = refRect.top;
    const box = state.container?.getBoundingClientRect?.();
    const maxRight = box && box.width ? Math.min(window.innerWidth, box.right) : window.innerWidth;
    left = Math.max(12, Math.min(maxRight - panelW - 12, left));
    top = clampTop(top, panelH);
    _setFixedPos(panel, left, top);
  };
  requestAnimationFrame(place);
  setTimeout(place, 250);
}

export function _wireInpaintPopoverWindow() {
  const panel = document.getElementById('ge-inpaint-section');
  if (!panel || panel.dataset.windowWired === '1') return;
  panel.dataset.windowWired = '1';
  const closeBtn = document.getElementById('ge-inpaint-popover-close');
  closeBtn?.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    panel.classList.add('dismissed');
    panel.style.display = 'none';
    document.getElementById('ge-controls')?.classList.remove('ge-inpaint-popover-host');
  });
  const head = panel.querySelector('[data-inpaint-drag]');
  if (!head) return;
  head.addEventListener('pointerdown', (e) => {
    if (window.innerWidth <= 820 || e.button !== 0 || e.target.closest('button')) return;
    e.preventDefault();
    e.stopPropagation();
    panel.classList.add('ge-inpaint-popover');
    const startX = e.clientX;
    const startY = e.clientY;
    const r0 = panel.getBoundingClientRect();
    panel.dataset.userMoved = '1';
    _inpaintPanelPosition = { left: r0.left, top: r0.top };
    head.setPointerCapture(e.pointerId);
    head.style.cursor = 'grabbing';
    const onMove = (ev) => {
      const w = panel.offsetWidth || r0.width;
      const h = panel.offsetHeight || r0.height;
      const nx = clampLeft(r0.left + ev.clientX - startX, w);
      const ny = clampTop(r0.top + ev.clientY - startY, h);
      panel.dataset.userMoved = '1';
      _setFixedPos(panel, nx, ny);
      _inpaintPanelPosition = { left: nx, top: ny };
    };
    const onUp = () => {
      try { head.releasePointerCapture(e.pointerId); } catch {}
      head.style.cursor = '';
      head.removeEventListener('pointermove', onMove);
      head.removeEventListener('pointerup', onUp);
      head.removeEventListener('pointercancel', onUp);
      head.removeEventListener('lostpointercapture', onUp);
    };
    head.addEventListener('pointermove', onMove);
    head.addEventListener('pointerup', onUp);
    head.addEventListener('pointercancel', onUp);
    head.addEventListener('lostpointercapture', onUp);
  });
}
