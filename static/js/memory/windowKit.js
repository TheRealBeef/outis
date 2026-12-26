// Memory window (#memory-modal) helpers shared by its two list kits (memory/index.js, skills/index.js): header
// parts in / out of a kit, Escape scoped to the window, deep-link ids.

import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { isWindowShown, isEscapeTarget } from '../ui/window/toolWindowZOrder.js';

const _parts = which => document.querySelector(`.memory-kit-parts[data-kit-parts="${which}"]`);

/** Window header parts (on/off switch, description) into kit `k`: switch to the head, text to the slot. */
export function adoptKitParts(k, which) {
  const parts = _parts(which);
  if (!parts || !k) return;
  const sw = parts.querySelector('.memory-kit-switch');
  const swText = parts.querySelector('.memory-kit-switch-text');
  if (sw) k.head.querySelector('.lk-head-tail')?.prepend(...[swText, sw].filter(Boolean));
  const desc = parts.querySelector('.memory-kit-desc');
  if (desc) k.slot.prepend(desc);
}

/** Parts back to their holder (before the kit is destroyed). */
export function releaseKitParts(k, which) {
  const parts = _parts(which);
  if (!parts || !k) return;
  const sw = k.root.querySelector('.memory-kit-switch');
  const swText = k.root.querySelector('.memory-kit-switch-text');
  const desc = k.root.querySelector('.memory-kit-desc');
  if (swText) parts.appendChild(swText);
  if (sw) parts.appendChild(sw);
  if (desc) parts.appendChild(desc);
}

/** Kit `escapeLayer`: Escape closes the detail only while the memory window is the Escape target. */
export function windowEscapeLayer(when, dismiss) {
  const modal = document.getElementById('memory-modal');
  let unreg = null;
  const active = () => { try { return !!when() && !!modal && isWindowShown(modal); } catch (_) { return false; } };
  const sync = () => {
    const on = active();
    if (on && !unreg) {
      unreg = registerEscapeLayer(() => { unreg = null; dismiss(); }, () => {
        const ok = active() && isEscapeTarget(modal);
        if (!ok) { unreg = null; setTimeout(sync, 0); }
        return ok;
      });
    } else if (!on && unreg) { unreg(); unreg = null; }
  };
  sync.drop = () => { if (unreg) { unreg(); unreg = null; } };
  return sync;
}

/** `#memory-<id>` / `#skill-<name>` link value, decoded. */
export function decodeAnchor(value) {
  try { return decodeURIComponent(String(value || '').replace(/\+/g, ' ')).trim(); }
  catch (_) { return String(value || '').trim(); }
}

export default { adoptKitParts, releaseKitParts, windowEscapeLayer, decodeAnchor };
