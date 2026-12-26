/**
 * Inpaint side-panel controls: sliders, mask, tint.
 *
 * @param {{
 *   composite:                () => void,
 *   applyInpaintFeather:      (layer: object, featherPx: number, edgeShiftPx: number) => void,
 *   autoMatchInpaint:         () => void,
 *   syncToolClearIndicators:  () => void,
 *   attachColorPicker:        (el: HTMLInputElement) => void,
 *   uiModule:                 object,
 * }} deps
 */
import { state } from './state.js';
import { invertMaskInPlace } from './mask-utils.js';
import { icon } from '../../ui/widgets/icons.js';

const EYE_OPEN_SM = icon('eye', { size: 12 });
const EYE_OFF_SM  = icon('incognito', { size: 12 });

export function wireInpaintControls({
  composite, applyInpaintFeather, autoMatchInpaint, syncToolClearIndicators,
  attachColorPicker, uiModule,
}) {
  const featherPrev = document.getElementById('ge-feather-preview');
  const strengthPrev = document.getElementById('ge-strength-preview');
  function syncFeatherPreview(v) {
    if (!featherPrev) return;
    const inner = Math.max(0, 50 - v * 1.25);
    featherPrev.style.background = `radial-gradient(circle, var(--fg) 0%, var(--fg) ${inner}%, transparent 75%)`;
  }
  function syncStrengthPreview(v) {
    if (!strengthPrev) return;
    strengthPrev.style.opacity = (v / 100).toFixed(2);
  }

  let featherRafPending = false;
  function scheduleInpaintEdgeRefresh() {
    if (featherRafPending) return;
    featherRafPending = true;
    requestAnimationFrame(() => {
      featherRafPending = false;
      const layer = state.layers.find(l => l.id === state.lastInpaintLayerId);
      if (!layer || !layer.inpaintSource) return;
      const feather = parseInt(document.getElementById('ge-feather-slider')?.value || '0', 10);
      const edge = parseInt(document.getElementById('ge-edgestroke-slider')?.value || '0', 10);
      applyInpaintFeather(layer, feather, edge);
      composite();
    });
  }
  document.getElementById('ge-feather-slider')?.addEventListener('input', (e) => {
    const v = parseInt(e.target.value, 10);
    document.getElementById('ge-feather-label').textContent = v + 'px';
    syncFeatherPreview(v);
    scheduleInpaintEdgeRefresh();
  });
  document.getElementById('ge-edgestroke-slider')?.addEventListener('input', (e) => {
    const v = parseInt(e.target.value, 10);
    const label = document.getElementById('ge-edgestroke-label');
    if (label) label.textContent = (v > 0 ? '+' : '') + v + 'px';
    const prev = document.getElementById('ge-edgestroke-preview');
    if (prev) {
      const dir = v === 0 ? 'transparent' : (v > 0 ? 'rgba(120,200,120,0.5)' : 'rgba(200,120,120,0.5)');
      prev.style.background = dir;
      prev.style.opacity = Math.min(1, Math.abs(v) / 80).toFixed(2);
    }
    scheduleInpaintEdgeRefresh();
  });
  document.getElementById('ge-strength-slider')?.addEventListener('input', (e) => {
    document.getElementById('ge-strength-label').textContent = (e.target.value / 100).toFixed(2);
    syncStrengthPreview(parseInt(e.target.value, 10));
  });
  document.getElementById('ge-inpaint-automatch')?.addEventListener('click', () => {
    if (typeof autoMatchInpaint === 'function') autoMatchInpaint();
  });
  syncFeatherPreview(0);
  syncStrengthPreview(75);

  document.getElementById('ge-mask-vis')?.addEventListener('click', () => {
    state.maskVisible = !state.maskVisible;
    const btn = document.getElementById('ge-mask-vis');
    if (!btn) { composite(); return; }
    btn.innerHTML = `${state.maskVisible ? EYE_OPEN_SM : EYE_OFF_SM}<span id="ge-mask-vis-label">${state.maskVisible ? 'Hide' : 'Show'}</span>`;
    btn.title = state.maskVisible ? 'Hide mask' : 'Show mask';
    btn.classList.toggle('visible', state.maskVisible);
    composite();
  });
  document.getElementById('ge-inpaint-invert')?.addEventListener('click', () => {
    if (!state.maskCtx || !state.maskCanvas) return;
    invertMaskInPlace(state.maskCanvas);
    composite();
    syncToolClearIndicators();
    uiModule.showToast('Mask inverted');
  });
  document.getElementById('ge-inpaint-clear')?.addEventListener('click', () => {
    if (state.maskCtx) { state.maskCtx.clearRect(0, 0, state.maskCanvas.width, state.maskCanvas.height); composite(); }
    syncToolClearIndicators();
  });

  function setInpaintMode(eraseMode) {
    state.inpaintEraseMode = !!eraseMode;
    const paintBtn = document.getElementById('ge-inpaint-mode-paint');
    const eraseBtn = document.getElementById('ge-inpaint-mode-erase');
    if (paintBtn) paintBtn.classList.toggle('active', !state.inpaintEraseMode);
    if (eraseBtn) eraseBtn.classList.toggle('active', state.inpaintEraseMode);
  }
  document.getElementById('ge-inpaint-mode-paint')?.addEventListener('click', () => setInpaintMode(false));
  document.getElementById('ge-inpaint-mode-erase')?.addEventListener('click', () => setInpaintMode(true));

  function applyMaskTintFromHex(hex) {
    const r = parseInt(hex.slice(1, 3), 16);
    const g = parseInt(hex.slice(3, 5), 16);
    const b = parseInt(hex.slice(5, 7), 16);
    state.maskTintColor = `rgba(${r}, ${g}, ${b}, 1)`;
    const inpaintPicker = document.querySelector('.ge-inpaint-mask-color');
    const topbarPicker = document.getElementById('ge-topbar-mask-color');
    if (inpaintPicker && inpaintPicker.value !== hex) inpaintPicker.value = hex;
    if (topbarPicker && topbarPicker.value !== hex) topbarPicker.value = hex;
    composite();
  }
  document.querySelector('.ge-inpaint-mask-color')?.addEventListener('input', (e) => applyMaskTintFromHex(e.target.value));
  document.getElementById('ge-topbar-mask-color')?.addEventListener('input', (e) => applyMaskTintFromHex(e.target.value));
  const topbarMaskColor = document.getElementById('ge-topbar-mask-color');
  if (topbarMaskColor) {
    try { attachColorPicker(topbarMaskColor); topbarMaskColor.value = topbarMaskColor.value; } catch {}
  }
}
