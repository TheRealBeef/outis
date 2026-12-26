import spinnerModule from '../ui/widgets/spinner.js';

/** Cover `target` with a spinner and block clicks; returns { ready, remove } or null. */
export function showEmailDeleteOverlay(target, spinnerSize = 18) {
  if (!target) return null;
  const wp = spinnerModule.createWhirlpool(spinnerSize);
  const overlay = document.createElement('div');
  overlay.className = 'email-delete-overlay';
  overlay.appendChild(wp.element);
  const prevPos = target.style.position;
  const prevPointerEvents = target.style.pointerEvents;
  if (getComputedStyle(target).position === 'static') target.style.position = 'relative';
  target.style.pointerEvents = 'none';
  target.classList.add('email-delete-busy');
  target.appendChild(overlay);
  const ready = new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  return {
    ready,
    remove() {
      try { wp.destroy?.(); } catch (_) {}
      overlay.remove();
      target.classList.remove('email-delete-busy');
      target.style.pointerEvents = prevPointerEvents;
      target.style.position = prevPos;
    }
  };
}

export default { showEmailDeleteOverlay };
