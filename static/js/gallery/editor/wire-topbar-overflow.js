/**
 * Topbar overflow: hide AI controls when narrow.
 *
 * @param {{
 *   container:            HTMLElement,
 *   registerDocClickAway: (handler: (e: Event) => void) => void,
 * }} deps
 */
import { state } from './state.js';
import { placeNear } from '../../ui/widgets/placement.js';

let disposeTopbar;

export function wireTopbarOverflow({ container }) {
  disposeTopbar?.();
  const cleanups = [];
  disposeTopbar = () => cleanups.forEach(cleanup => cleanup());
  const sizeLabel = document.getElementById('ge-canvas-size');
  function updateSizeLabel() {
    if (sizeLabel) sizeLabel.textContent = `${state.imgWidth}×${state.imgHeight}`;
  }
  updateSizeLabel();

  const topbar = container.querySelector('.ge-topbar');
  const aiGroup = [
    container.querySelector('#ge-ai-model'),
    ...container.querySelectorAll('.ge-topbar span[style*="font-size:calc(9px * var(--font-scale))"]'),
  ].filter(Boolean);

  // native popovers escape toolbar clip + stacking
  topbar?.querySelectorAll('.dropdown[hidden]').forEach(menu => {
    if (!menu.showPopover) return;
    const anchor = menu.parentElement.querySelector('button');
    if (!anchor) return;
    menu.setAttribute('popover', 'manual');
    const position = () => {
      placeNear(anchor, menu, { align: 'end' });
    };
    const sync = () => {
      if (menu.hidden) {
        if (menu.matches(':popover-open')) menu.hidePopover();
      } else if (menu.isConnected) {
        if (!menu.matches(':popover-open')) menu.showPopover();
        position();
      }
    };
    const observer = new MutationObserver(sync);
    observer.observe(menu, { attributes: true, attributeFilter: ['hidden'] });
    topbar.addEventListener('scroll', position, { passive: true });
    window.addEventListener('resize', position);
    cleanups.push(() => {
      observer.disconnect();
      topbar.removeEventListener('scroll', position);
      window.removeEventListener('resize', position);
      if (menu.matches(':popover-open')) menu.hidePopover();
    });
  });

  function syncOverflow() {
    if (!topbar) return;
    aiGroup.forEach(el => { el.style.display = ''; });
    if (topbar.scrollWidth > topbar.clientWidth) {
      aiGroup.forEach(el => { el.style.display = 'none'; });
    }
  }

  if (topbar && window.ResizeObserver) {
    const ro = new ResizeObserver(() => syncOverflow());
    ro.observe(topbar);
    cleanups.push(() => ro.disconnect());
  }
  requestAnimationFrame(syncOverflow);
}
