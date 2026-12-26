const IDS = new Set(['gallery-detail', 'gallery-editor-container', 'gallery-images-container',
  'doclib-panel-graph', 'incognito-indicator']);

const watched = (el) => IDS.has(el.id) || el.parentElement?.classList?.contains('ge-controls');

export function mirrorDisplay(el) {
  if (!el?.style) return;
  const v = el.style.display || '';
  if (el.getAttribute('data-display') !== v) el.setAttribute('data-display', v);
  if (el.id === 'gallery-detail') el.parentElement?.toggleAttribute('data-detail-open', v === 'flex');
}

/** Mirror each child of `root` (after it was filled from HTML). */
export function mirrorChildren(root) {
  for (const el of root?.children || []) mirrorDisplay(el);
}

function start() {
  for (const id of IDS) mirrorDisplay(document.getElementById(id));
  new MutationObserver((records) => {
    for (const r of records) if (r.target.nodeType === 1 && watched(r.target)) mirrorDisplay(r.target);
  }).observe(document.documentElement, { attributes: true, attributeFilter: ['style'], subtree: true });
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
}

export default { mirrorDisplay, mirrorChildren };
