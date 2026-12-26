/** Quick Edit command box and the AI image-tool runner glue. */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../../ui/widgets/spinner.js';
import { state } from './state.js';
import { createApplyImageTool } from './ai-tool-runner.js';
import { resolveInpaintModel } from './ai-models.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { esc as _escapeAiCommandText } from '../../ui/widgets/escape.js';
import { composite } from './compositor.js';
import { _saveState } from './history-snapshots.js';
import {
  _flipAllLayers,
  _renderLayerPanel,
  _rotateAllLayers,
  createLayer,
  flatten,
} from './layer-model.js';

/** Selected AI endpoint+model from "<base_url>::<model_id>". Returns { endpoint, model }. */
export function _getSelectedAIEndpoint(type) {
  let raw = '';
  if (type === 'inpaint') {
    const option = resolveInpaintModel(document.getElementById('ge-ai-inpaint'));
    if (!option) throw new Error('No available inpaint model. Select or connect an image-editing endpoint.');
    raw = option.value;
  } else if (type) {
    const sel = document.querySelector(`select[data-ge-tool-model="${type}"]`);
    raw = sel?.value || '';
  }
  if (!raw) raw = document.getElementById('ge-ai-model')?.value || '';
  if (!raw) return { endpoint: '', model: '' };
  const idx = raw.indexOf('::');
  if (idx < 0) return { endpoint: raw, model: '' };
  return { endpoint: raw.slice(0, idx), model: raw.slice(idx + 2) };
}

const _BUSY_LABELS = {
  'bg removed': 'Removing…',
  'sharpened': 'Sharpening…',
  'enhanced': 'Enhancing…',
  'harmonized': 'Harmonizing…',
  'upscaled': 'Upscaling…',
  'styled': 'Styling…',
};
function _deriveBusyLabel(layerName) {
  if (!layerName) return 'Processing…';
  return _BUSY_LABELS[String(layerName).toLowerCase()] || 'Processing…';
}

export const _applyImageTool = createApplyImageTool({
  flatten: () => flatten(),
  saveState: _saveState,
  createLayer,
  composite,
  renderLayerPanel: () => _renderLayerPanel(),
  deriveBusyLabel: (name) => _deriveBusyLabel(name),
  getSelectedAIEndpoint: (type) => _getSelectedAIEndpoint(type),
  spinnerModule,
  uiModule,
});

function _setAiCommandStatus(text, kind = '') {
  const el = document.getElementById('ge-ai-command-status');
  if (!el) return;
  el.textContent = text || '';
  el.dataset.kind = kind || '';
}

export function _clickToolButton(toolId) {
  const btn = state.container?.querySelector(`.ge-tool-btn[data-tool="${toolId}"]`);
  if (btn) btn.click();
}

function _runExistingButton(id, status) {
  const btn = document.getElementById(id);
  if (!btn) {
    _setAiCommandStatus('That edit is not available in this editor state.', 'error');
    return null;
  }
  if (btn.disabled) {
    _setAiCommandStatus('That edit is already running.', 'error');
    return null;
  }
  if (status) _setAiCommandStatus(status, 'running');
  btn.click();
  return btn;
}

function _waitForExistingButton(btn) {
  if (!btn) return Promise.resolve();
  return new Promise(resolve => {
    let sawBusy = !!(btn.disabled || btn.classList.contains('ge-btn-processing'));
    let frames = 0;
    const check = () => {
      const busy = !!(btn.disabled || btn.classList.contains('ge-btn-processing'));
      sawBusy ||= busy;
      // Fallback timeout so Quick Edit never stays busy.
      if ((sawBusy && !busy) || (!sawBusy && frames > 2) || frames > 36000) {
        resolve();
        return;
      }
      frames += 1;
      requestAnimationFrame(check);
    };
    requestAnimationFrame(check);
  });
}

export function _openSamPrompt() {
  if (state.tool !== 'sam') {
    _clickToolButton('sam');
  } else {
    const controls = document.getElementById('ge-controls') || document.querySelector('.ge-controls');
    controls?.classList.remove('dismissed');
    document.getElementById('ge-sam-section')?.style.removeProperty('display');
  }
  requestAnimationFrame(() => {
    const input = document.getElementById('ge-sam-query');
    input?.focus();
    input?.select?.();
  });
}

export function _buildAiCommandBox() {
  const wrap = document.createElement('div');
  wrap.className = 'ge-ai-command ge-ai-command-collapsed';
  wrap.id = 'ge-ai-command';
  wrap.innerHTML = `
    <button type="button" class="ge-ai-command-toggle" id="ge-ai-command-toggle" aria-expanded="false">
      <span class="ge-btn-ai-mark" aria-hidden="true">${svgIcon('sparkles', { size: 8 })}</span>
      <span>Quick Edit</span>
      ${svgIcon('chevron-up', { size: 12, cls: 'ge-ai-command-toggle-caret' })}
    </button>
    <div class="ge-ai-command-head">
      <span class="ge-btn-ai-mark" aria-hidden="true">${svgIcon('sparkles', { size: 8 })}</span>
      <span class="ge-ai-command-title">Quick Edit</span>
      <span class="ge-ai-command-scope">Whole image</span>
      <button type="button" class="ge-ai-command-close" id="ge-ai-command-close" title="Collapse Quick Edit" aria-label="Collapse Quick Edit">
        ${svgIcon('chevron-down', { size: 14 })}
      </button>
    </div>
    <form class="ge-ai-command-form" id="ge-ai-command-form">
      <input type="text" class="ge-ai-command-input" id="ge-ai-command-input" autocomplete="off" aria-label="Describe the image edit" placeholder="Describe an edit, or choose an action" />
      <button type="button" class="ge-ai-command-clear" id="ge-ai-command-clear" title="Clear command" aria-label="Clear command" hidden>
        ${svgIcon('x', { size: 13 })}
      </button>
      <button type="submit" class="ge-ai-command-run" id="ge-ai-command-run" title="Run AI edit" aria-label="Run AI edit">
        ${svgIcon('arrow-up', { size: 15 })}
      </button>
    </form>
    <div class="ge-ai-command-suggestions" id="ge-ai-command-suggestions" hidden></div>
    <div class="ge-ai-command-status" id="ge-ai-command-status" aria-live="polite"></div>
  `;
  return wrap;
}

const _AI_COMMAND_SUGGESTIONS = [
  { label: 'Rotate 90', insert: 'rotate 90', hint: 'Turn the image clockwise', kind: 'Local', aliases: ['ro', 'rotate', 'right', 'clockwise', 'turn'] },
  { label: 'Rotate left', insert: 'rotate left', hint: 'Turn the image counter-clockwise', kind: 'Local', aliases: ['rotate left', 'left', 'counter clockwise', 'ccw'] },
  { label: 'Rotate 180', insert: 'rotate 180', hint: 'Flip the canvas upside down', kind: 'Local', aliases: ['rotate 180', 'upside down'] },
  { label: 'Flip horizontal', insert: 'flip horizontal', hint: 'Mirror left to right', kind: 'Local', aliases: ['flip', 'mirror', 'horizontal'] },
  { label: 'Flip vertical', insert: 'flip vertical', hint: 'Mirror top to bottom', kind: 'Local', aliases: ['flip vertical', 'vertical'] },
  { label: 'Remove background', insert: 'remove background', hint: 'Make the background transparent', kind: 'AI', aliases: ['remove bg', 'background', 'transparent', 'cut out'] },
  { label: 'Upscale', insert: 'upscale 2x', hint: 'Increase image resolution', kind: 'AI', aliases: ['upscale', 'bigger', 'larger', '2x', '4x'] },
  { label: 'Denoise', insert: 'denoise', hint: 'Reduce grain and noise', kind: 'AI', aliases: ['denoise', 'noise', 'grain', 'clean up'] },
  { label: 'Sharpen', insert: 'sharpen', hint: 'Make details crisper', kind: 'AI', aliases: ['sharpen', 'sharp', 'clearer', 'crisp', 'enhance'] },
  { label: 'Enhance face', insert: 'enhance face', hint: 'Restore portrait and skin detail', kind: 'AI', aliases: ['face', 'portrait', 'skin', 'selfie', 'restore'] },
  { label: 'Style edit', insert: 'style: ', hint: 'Run a full-image prompt edit', kind: 'AI', aliases: ['style', 'paint', 'anime', 'photo', 'prompt'] },
];

function _matchAiCommandSuggestions(query) {
  const q = (query || '').trim().toLowerCase();
  if (!q) return [];
  return _AI_COMMAND_SUGGESTIONS
    .map((item) => {
      const hay = [item.label, item.insert, ...(item.aliases || [])].map(v => String(v || '').toLowerCase());
      const starts = hay.some(v => v.startsWith(q));
      const contains = hay.some(v => v.includes(q));
      if (!starts && !contains) return null;
      return { item, score: starts ? 0 : 1 };
    })
    .filter(Boolean)
    .sort((a, b) => a.score - b.score || a.item.label.localeCompare(b.item.label))
    .slice(0, 3)
    .map(hit => hit.item);
}

export function _wireAiCommandBox() {
  const wrap = document.getElementById('ge-ai-command');
  const toggle = document.getElementById('ge-ai-command-toggle');
  const closeBtn = document.getElementById('ge-ai-command-close');
  const form = document.getElementById('ge-ai-command-form');
  const input = document.getElementById('ge-ai-command-input');
  const clearBtn = document.getElementById('ge-ai-command-clear');
  const runBtn = document.getElementById('ge-ai-command-run');
  const suggestions = document.getElementById('ge-ai-command-suggestions');
  if (!wrap || !form || !input || !runBtn) return;
  let suggestionItems = [];
  let suggestionIndex = 0;
  let busy = false;
  const syncClearButton = () => {
    if (clearBtn) clearBtn.hidden = !input.value;
  };
  const setBusy = next => {
    busy = !!next;
    wrap.classList.toggle('ge-ai-command-busy', busy);
    input.disabled = busy;
    runBtn.disabled = busy;
    if (clearBtn) clearBtn.disabled = busy;
  };
  const hideSuggestions = () => {
    suggestionItems = [];
    suggestionIndex = 0;
    if (suggestions) {
      suggestions.hidden = true;
      suggestions.innerHTML = '';
    }
  };
  const renderSuggestions = () => {
    if (!suggestions || wrap.classList.contains('ge-ai-command-collapsed')) return;
    suggestionItems = _matchAiCommandSuggestions(input.value);
    suggestionIndex = Math.min(suggestionIndex, Math.max(0, suggestionItems.length - 1));
    if (!suggestionItems.length) {
      hideSuggestions();
      return;
    }
    suggestions.hidden = false;
    suggestions.innerHTML = suggestionItems.map((item, idx) => `
      <button type="button" class="ge-ai-command-suggestion${idx === suggestionIndex ? ' active' : ''}" data-ai-command-suggestion="${idx}">
        <span class="ge-ai-command-suggestion-kind">${_escapeAiCommandText(item.kind || 'Edit')}</span>
        <span class="ge-ai-command-suggestion-main">${_escapeAiCommandText(item.label)}</span>
        <span class="ge-ai-command-suggestion-hint">${_escapeAiCommandText(item.hint || item.insert)}</span>
      </button>
    `).join('');
  };
  const pickSuggestion = (idx, run = false) => {
    const item = suggestionItems[idx];
    if (!item) return false;
    input.value = item.insert;
    hideSuggestions();
    input.focus();
    if (run) form.requestSubmit();
    return true;
  };
  wrap.addEventListener('pointerdown', (e) => e.stopPropagation());
  wrap.addEventListener('click', (e) => e.stopPropagation());
  suggestions?.addEventListener('pointerdown', (e) => e.preventDefault());
  suggestions?.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-ai-command-suggestion]');
    if (!btn) return;
    pickSuggestion(Number(btn.dataset.aiCommandSuggestion), false);
  });
  const setOpen = (open) => {
    wrap.classList.toggle('ge-ai-command-collapsed', !open);
    toggle?.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (open) requestAnimationFrame(() => {
      input.focus();
      renderSuggestions();
    });
    else hideSuggestions();
  };
  wrap.addEventListener('ge-ai-command-close', () => setOpen(false));
  toggle?.addEventListener('click', () => setOpen(wrap.classList.contains('ge-ai-command-collapsed')));
  closeBtn?.addEventListener('click', () => setOpen(false));
  clearBtn?.addEventListener('click', () => {
    input.value = '';
    syncClearButton();
    _setAiCommandStatus('', '');
    hideSuggestions();
    input.focus();
    renderSuggestions();
  });
  input.addEventListener('input', () => {
    syncClearButton();
    renderSuggestions();
  });
  input.addEventListener('keydown', (e) => {
    const open = suggestions && !suggestions.hidden && suggestionItems.length;
    if (open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
      e.preventDefault();
      suggestionIndex = e.key === 'ArrowDown'
        ? (suggestionIndex + 1) % suggestionItems.length
        : (suggestionIndex - 1 + suggestionItems.length) % suggestionItems.length;
      renderSuggestions();
      return;
    }
    if (open && e.key === 'Enter') {
      e.preventDefault();
      pickSuggestion(suggestionIndex, true);
      return;
    }
    if (open && e.key === 'Tab') {
      e.preventDefault();
      pickSuggestion(suggestionIndex, false);
      return;
    }
    if (open && e.key === 'Escape') {
      e.preventDefault();
      hideSuggestions();
    }
  });
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (busy) return;
    hideSuggestions();
    const prompt = input.value.trim();
    if (!prompt) {
      _setAiCommandStatus('Type what you want changed.', 'error');
      input.focus();
      return;
    }
    const p = prompt.toLowerCase();
    setBusy(true);
    try {
      if (/\brotate\b.*\b180\b|\bupside\s*down\b/.test(p)) {
        _rotateAllLayers(180);
        requestAnimationFrame(() => _setAiCommandStatus('Rotated 180.', 'done'));
        return;
      }
      if (/\brotate\b.*\b(left|ccw|counter)\b|\bturn\s+left\b/.test(p)) {
        _rotateAllLayers(270);
        requestAnimationFrame(() => _setAiCommandStatus('Rotated left.', 'done'));
        return;
      }
      if (/\brotate\b|\bturn\s+right\b|\bclockwise\b/.test(p)) {
        _rotateAllLayers(90);
        requestAnimationFrame(() => _setAiCommandStatus('Rotated 90.', 'done'));
        return;
      }
      if (/\bflip\b.*\b(vertical|v)\b|\bmirror\b.*\b(vertical|v)\b/.test(p)) {
        _flipAllLayers('v');
        _setAiCommandStatus('Flipped vertical.', 'done');
        return;
      }
      if (/\bflip\b|\bmirror\b/.test(p)) {
        _flipAllLayers('h');
        _setAiCommandStatus('Flipped horizontal.', 'done');
        return;
      }
      if (/\b(remove|erase|cut\s*out|transparent)\b.*\b(bg|background)\b|\b(bg|background)\b.*\b(remove|erase|transparent)\b/.test(p)) {
        _clickToolButton('rembg');
        const target = _runExistingButton('ge-rembg-run', 'Removing background...');
        if (!target) return;
        await _waitForExistingButton(target);
        _setAiCommandStatus('Background removal finished.', 'done');
        return;
      }
      if (/\b(upscale|higher\s*res|increase\s*resolution|bigger|2x|4x)\b/.test(p)) {
        _clickToolButton('upscale');
        const target = _runExistingButton('ge-upscale-ai', 'Upscaling image...');
        if (!target) return;
        await _waitForExistingButton(target);
        _setAiCommandStatus('Upscale finished.', 'done');
        return;
      }
      if (/\b(denoise|noise|grain|grainy|clean\s*up)\b/.test(p)) {
        _setAiCommandStatus('Denoising image...', 'running');
        await _applyImageTool('/api/image/denoise', { strength: 0.55 }, 'Denoised', runBtn, { busyLabel: 'Denoising...' });
        _setAiCommandStatus('Added denoised layer.', 'done');
        return;
      }
      if (/\b(face|portrait|skin|selfie|restore)\b/.test(p)) {
        _setAiCommandStatus('Enhancing face/portrait...', 'running');
        await _applyImageTool('/api/image/enhance-face', {}, 'Enhanced Face', runBtn, { busyLabel: 'Enhancing...' });
        _setAiCommandStatus('Added enhanced layer.', 'done');
        return;
      }
      if (/\b(sharpen|sharp|crisp|clearer|make it look better|enhance|improve|better)\b/.test(p)) {
        const amount = document.getElementById('ge-sharpen-amount');
        if (amount) {
          amount.value = '65';
          amount.dispatchEvent(new Event('input', { bubbles: true }));
        }
        _clickToolButton('sharpen');
        const target = _runExistingButton('ge-sharpen-run', 'Sharpening image...');
        if (!target) return;
        await _waitForExistingButton(target);
        _setAiCommandStatus('Sharpen finished.', 'done');
        return;
      }

      const stylePrompt = document.getElementById('ge-style-prompt');
      const styleStrength = document.getElementById('ge-style-strength');
      if (stylePrompt) stylePrompt.value = prompt;
      if (styleStrength) {
        styleStrength.value = /\b(subtle|slight|small)\b/.test(p) ? '35' : '55';
        styleStrength.dispatchEvent(new Event('input', { bubbles: true }));
      }
      _clickToolButton('style');
      const target = _runExistingButton('ge-style-run', 'Running full-image AI edit...');
      if (!target) return;
      await _waitForExistingButton(target);
      _setAiCommandStatus('Style edit finished.', 'done');
    } catch (err) {
      console.error('[ge-ai-command] failed', err);
      _setAiCommandStatus(err?.message || 'AI edit failed', 'error');
    } finally {
      setBusy(false);
    }
  });
  syncClearButton();
}
