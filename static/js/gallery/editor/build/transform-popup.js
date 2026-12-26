/**
 * Transform popup markup. Caller wires IDs.
 * @returns {string}
 */
import { CLOSE_ICON } from '../../../ui/widgets/closeIcon.js';
import { icon } from '../../../ui/widgets/icons.js';

export function transformPopupHTML() {
  return `
    <div class="ge-adj-head ge-transform-popup-head" data-transform-drag>
      <span class="ge-adj-icon">
        ${icon('arrow-up-down', { size: 14 })}
      </span>
      <span class="ge-adj-title">Transform</span>
      <button type="button" id="ge-transform-aspect" class="ge-transform-aspect-btn" title="Lock aspect ratio" aria-pressed="true">
        ${icon('key-round', { size: 14 })}
      </button>
      <span class="ge-head-btns">
        <button class="ge-adj-min" type="button" title="Minimise" aria-label="Minimise Transform panel" aria-expanded="true" aria-controls="ge-transform-popup-body" id="ge-transform-min">&minus;</button>
        <button class="ge-adj-close" type="button" title="Cancel" id="ge-transform-cancel">${CLOSE_ICON}</button>
      </span>
    </div>
    <div class="ge-transform-popup-body" id="ge-transform-popup-body">
      <div class="ge-transform-field ge-transform-position-field">
        <label for="ge-transform-x" title="Transform centre X">X</label>
        <input type="number" class="ge-transform-popup-input" id="ge-transform-x" step="1" aria-label="Transform centre X" />
        <span class="ge-transform-spin" data-spin-for="ge-transform-x">
          <button type="button" data-spin="down" tabindex="-1" aria-label="Move left">−</button>
          <button type="button" data-spin="up" tabindex="-1" aria-label="Move right">+</button>
        </span>
      </div>
      <div class="ge-transform-field ge-transform-position-field">
        <label for="ge-transform-y" title="Transform centre Y">Y</label>
        <input type="number" class="ge-transform-popup-input" id="ge-transform-y" step="1" aria-label="Transform centre Y" />
        <span class="ge-transform-spin" data-spin-for="ge-transform-y">
          <button type="button" data-spin="down" tabindex="-1" aria-label="Move up">−</button>
          <button type="button" data-spin="up" tabindex="-1" aria-label="Move down">+</button>
        </span>
      </div>
      <div class="ge-row-break ge-transform-position-break"></div>
      <div class="ge-transform-field">
        <label>W</label>
        <input type="number" class="ge-transform-popup-input" id="ge-transform-w" step="1" />
        <span class="ge-transform-spin" data-spin-for="ge-transform-w">
          <button type="button" data-spin="down" tabindex="-1" aria-label="Decrease width">−</button>
          <button type="button" data-spin="up" tabindex="-1" aria-label="Increase width">+</button>
        </span>
      </div>
      <div class="ge-transform-field">
        <label>H</label>
        <input type="number" class="ge-transform-popup-input" id="ge-transform-h" step="1" />
        <span class="ge-transform-spin" data-spin-for="ge-transform-h">
          <button type="button" data-spin="down" tabindex="-1" aria-label="Decrease height">−</button>
          <button type="button" data-spin="up" tabindex="-1" aria-label="Increase height">+</button>
        </span>
      </div>
      <div class="ge-row-break"></div>
      <div class="ge-transform-field">
        <label>↻</label>
        <input type="number" class="ge-transform-popup-input ge-transform-popup-input-rot" id="ge-transform-rot" step="1" value="0" />
        <span class="ge-transform-spin" data-spin-for="ge-transform-rot">
          <button type="button" data-spin="down" tabindex="-1" aria-label="Rotate -1°">−</button>
          <button type="button" data-spin="up" tabindex="-1" aria-label="Rotate +1°">+</button>
        </span>
      </div>
      <span class="ge-transform-quick" aria-label="Transform actions">
        <button type="button" class="ge-transform-quick-btn" id="ge-transform-flip-h" title="Flip horizontally" aria-label="Flip horizontally">
          ${icon('ge-flip-h2', { size: 14 })}
        </button>
        <button type="button" class="ge-transform-quick-btn" id="ge-transform-flip-v" title="Flip vertically" aria-label="Flip vertically">
          ${icon('ge-flip-v2', { size: 14 })}
        </button>
        <button type="button" class="ge-transform-quick-btn" id="ge-transform-rot-90" title="Rotate 90 degrees (Shift: counter-clockwise)" aria-label="Rotate 90 degrees">
          ${icon('rotate-cw', { size: 14 })}
        </button>
      </span>
      <button type="button" class="ge-btn ge-btn-sm" id="ge-transform-cancel-btn">Cancel</button>
      <button type="button" class="ge-btn ge-btn-sm ge-btn-primary" id="ge-transform-apply">Apply</button>
    </div>
    <label class="ge-transform-preserve-field">
      <input type="checkbox" id="ge-transform-preserve-source" />
      <span>Preserve source pixels</span>
    </label>
    <p class="ge-transform-popup-hint">Type <strong>-</strong> before W / H to flip.</p>
  `;
}


/**
 * Spin buttons: tap to tick, hold to repeat (accelerates after 1.5 s).
 * Dispatches `input` on the `data-spin-for` target.
 * @param {HTMLElement} root   Element owning spin groups.
 */
export function attachSpinRepeat(root) {
  root.querySelectorAll('.ge-transform-spin button').forEach(btn => {
    const tick = (shift) => {
      const targetId = btn.parentElement?.dataset?.spinFor;
      if (!targetId) return;
      const input = root.querySelector('#' + CSS.escape(targetId));
      if (!input || input.readOnly) return;
      const step = shift ? 10 : 1;
      const cur = parseInt(input.value, 10) || 0;
      const next = btn.dataset.spin === 'up' ? cur + step : cur - step;
      input.value = String(next);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    };
    let holdTimeout = null, repeatInterval = null, started = 0;
    btn.addEventListener('pointerdown', (e) => {
      e.preventDefault();
      tick(e.shiftKey);
      started = Date.now();
      holdTimeout = setTimeout(() => {
        repeatInterval = setInterval(() => {
          tick(false);
          if (Date.now() - started > 1500 && repeatInterval) {
            clearInterval(repeatInterval);
            repeatInterval = setInterval(() => tick(false), 30);
          }
        }, 70);
      }, 350);
    });
    const endHold = () => {
      if (holdTimeout) clearTimeout(holdTimeout);
      if (repeatInterval) clearInterval(repeatInterval);
      holdTimeout = null; repeatInterval = null;
    };
    btn.addEventListener('pointerup', endHold);
    btn.addEventListener('pointerleave', endHold);
    btn.addEventListener('pointercancel', endHold);
  });
}
