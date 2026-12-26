/** New-canvas / resize size dialog and its parsers. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { smallDialog } from '../../ui/window/shell.js';
import { canvasSizePromptHTML as _canvasSizePromptHTML } from './build/popups.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';

const _CANVAS_SIZE_ICON = svgIcon('table-2', { size: 14 });


export function _promptCanvasSize(opts) {
  opts = opts || {};
  const title    = opts.title    || 'New project';
  const okLabel  = opts.okLabel  || 'Create';
  const initialW = opts.initialW || 1024;
  const initialH = opts.initialH || 1024;
  return new Promise(resolve => {
    // smallDialog (ui/window/shell.js) for X, Escape, backdrop, focus.
    const tpl = document.createElement('template');
    tpl.innerHTML = _canvasSizePromptHTML();
    const src = tpl.content.querySelector('.ge-canvas-prompt');
    const dlg = smallDialog({
      id: 'ge-canvas-size-overlay', titleId: 'ge-canvas-prompt-title', title, portal: true,
      className: 'ge-canvas-prompt', icon: _CANVAS_SIZE_ICON,
      classes: { foot: 'modal-footer ge-canvas-prompt-footer' },
      body: [...(src?.querySelector('.modal-body')?.childNodes || [])],
      foot: [...(src?.querySelector('.modal-footer')?.childNodes || [])],
      focus: () => document.getElementById('ge-canvas-prompt-w'),
      onKey: (e) => {
        if (e.key === 'Enter' && !e.target?.closest?.('button, select')) { e.preventDefault(); onOk(); }
      },
      onClose: (result) => _settle(result),
    });
    const overlay = dlg.overlay;
    const wInput = document.getElementById('ge-canvas-prompt-w');
    const hInput = document.getElementById('ge-canvas-prompt-h');
    const okBtn = document.getElementById('ge-canvas-prompt-ok');
    const cancelBtn = document.getElementById('ge-canvas-prompt-cancel');
    const titleEl = document.getElementById('ge-canvas-prompt-title');
    const presetButtons = overlay.querySelectorAll('[data-canvas-preset]');
    const presetGrid = overlay.querySelector('.ge-canvas-preset-grid');
    const customLabel = overlay.querySelector('.ge-canvas-prompt-custom-label');
    const anchorButtons = overlay.querySelectorAll('[data-canvas-anchor]');
    const anchorOptions = overlay.querySelector('.ge-canvas-anchor-options');
    const resizeOptions = overlay.querySelector('.ge-canvas-resize-options');
    const lockInput = document.getElementById('ge-canvas-prompt-lock');
    const interpolationField = overlay.querySelector('.ge-canvas-interpolation-field');
    const interpolationInput = document.getElementById('ge-canvas-prompt-interpolation');
    const unitsField = overlay.querySelector('.ge-canvas-units-field');
    const unitsInput = document.getElementById('ge-canvas-prompt-units');
    if (titleEl) titleEl.textContent = title;
    if (okBtn) okBtn.textContent = okLabel;
    const showUnits = !!opts.showUnits;
    const initialUnit = showUnits && opts.units === 'percent' ? 'percent' : 'px';
    if (unitsField) unitsField.hidden = !showUnits;
    if (unitsInput) unitsInput.value = initialUnit;
    if (presetGrid) presetGrid.hidden = opts.showPresets === false;
    if (customLabel) customLabel.hidden = opts.showPresets === false;
    wInput.value = initialUnit === 'percent' ? '100' : String(initialW);
    hInput.value = initialUnit === 'percent' ? '100' : String(initialH);
    if (anchorOptions) anchorOptions.hidden = !opts.showAnchor;
    if (resizeOptions) resizeOptions.hidden = !opts.showInterpolation && !opts.keepProportions;
    if (interpolationField) interpolationField.hidden = !opts.showInterpolation;
    if (lockInput) {
      lockInput.checked = !!opts.keepProportions;
      lockInput.hidden = !opts.keepProportions;
    }
    presetButtons.forEach(button => button.classList.remove('active'));
    anchorButtons.forEach((button, index) => button.classList.toggle('active', index === 0));
    setTimeout(() => { wInput.focus(); wInput.select(); }, 0);
    let settled = false;
    function _settle(result) {
      if (settled) return;
      settled = true;
      if (overlay._cancelCanvasSize === onCancel) delete overlay._cancelCanvasSize;
      resolve(result ?? null);
    }
    function cleanup(result) { dlg.close(result); _settle(result); }
    function onOk() {
      const unit = unitsInput?.value === 'percent' ? 'percent' : 'px';
      const dims = unit === 'percent'
        ? _parsePercentSizePrompt(wInput.value, hInput.value, initialW, initialH)
        : _parseCanvasSizePrompt(wInput.value, hInput.value, initialW, initialH);
      if (!dims) { uiModule.showToast('Invalid size'); return; }
      const anchor = overlay.querySelector('[data-canvas-anchor].active')?.dataset.canvasAnchor || '0,0';
      const [anchorX, anchorY] = anchor.split(',').map(Number);
      cleanup({
        ...dims,
        anchorX,
        anchorY,
        interpolation: interpolationInput?.value || 'high',
        keepProportions: !!lockInput?.checked,
        units: unit,
      });
    }
    function onCancel() { cleanup(null); }
    overlay._cancelCanvasSize = onCancel;
    function onPreset(e) {
      const match = String(e.currentTarget.dataset.canvasPreset || '').match(/^(\d+)x(\d+)$/);
      if (!match) return;
      wInput.value = match[1];
      hInput.value = match[2];
      presetButtons.forEach(button => button.classList.toggle('active', button === e.currentTarget));
    }
    function onAnchor(e) {
      anchorButtons.forEach(button => button.classList.toggle('active', button === e.currentTarget));
    }
    const ratio = Number(initialW) / Math.max(1, Number(initialH));
    function onWidthInput() {
      if (!lockInput?.checked || !Number.isFinite(ratio) || ratio <= 0) return;
      const width = Number(wInput.value);
      if (Number.isFinite(width) && width > 0) hInput.value = unitsInput?.value === 'percent'
        ? String(Math.max(1, Math.min(1000, Math.round(width))))
        : String(Math.max(1, Math.round(width / ratio)));
    }
    function onHeightInput() {
      if (!lockInput?.checked || !Number.isFinite(ratio) || ratio <= 0) return;
      const height = Number(hInput.value);
      if (Number.isFinite(height) && height > 0) wInput.value = unitsInput?.value === 'percent'
        ? String(Math.max(1, Math.min(1000, Math.round(height))))
        : String(Math.max(1, Math.round(height * ratio)));
    }
    function onUnitsChange() {
      const percent = unitsInput?.value === 'percent';
      const width = Number(wInput.value);
      const height = Number(hInput.value);
      if (percent) {
        wInput.value = String(Math.max(1, Math.min(100, Math.round(width / initialW * 100)))) || '100';
        hInput.value = String(Math.max(1, Math.min(100, Math.round(height / initialH * 100)))) || '100';
      } else {
        wInput.value = String(Math.max(1, Math.round(initialW * width / 100)));
        hInput.value = String(Math.max(1, Math.round(initialH * height / 100)));
      }
    }
    okBtn.addEventListener('click', onOk);
    cancelBtn.addEventListener('click', onCancel);
    presetButtons.forEach(button => button.addEventListener('click', onPreset));
    anchorButtons.forEach(button => button.addEventListener('click', onAnchor));
    wInput.addEventListener('input', onWidthInput);
    hInput.addEventListener('input', onHeightInput);
    unitsInput?.addEventListener('change', onUnitsChange);
  });
}

function _parseCanvasSizePrompt(widthText, heightText, initialW = 1024, initialH = 1024) {
  const parseWhole = (value) => {
    const text = String(value || '').trim();
    if (!/^\d+$/.test(text)) return null;
    const n = Number(text);
    return Number.isSafeInteger(n) && n >= 1 && n <= 8192 ? n : null;
  };
  const parseRatio = (value) => {
    const m = String(value || '').trim().match(/^(\d+(?:\.\d+)?)\s*(?:x|×|:|\/)\s*(\d+(?:\.\d+)?)$/i);
    if (!m) return null;
    const rw = Number(m[1]);
    const rh = Number(m[2]);
    if (!Number.isFinite(rw) || !Number.isFinite(rh) || rw <= 0 || rh <= 0) return null;
    const w = Math.max(1, Math.min(8192, Math.round(initialW)));
    const h = Math.max(1, Math.min(8192, Math.round(w * rh / rw)));
    return { w, h };
  };
  const ratioDims = parseRatio(widthText) || parseRatio(heightText);
  if (ratioDims) return ratioDims;
  const w = parseWhole(widthText);
  const h = parseWhole(heightText);
  if (!w || !h) return null;
  return { w, h };
}

function _parsePercentSizePrompt(widthText, heightText, initialW, initialH) {
  const parsePercent = (value) => {
    const n = Number(String(value || '').trim());
    return Number.isFinite(n) && n >= 1 && n <= 1000 ? n : null;
  };
  const width = parsePercent(widthText);
  const height = parsePercent(heightText);
  if (width == null || height == null) return null;
  return {
    w: Math.max(1, Math.min(8192, Math.round(initialW * width / 100))),
    h: Math.max(1, Math.min(8192, Math.round(initialH * height / 100))),
  };
}
