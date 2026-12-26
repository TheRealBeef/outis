import { fitTabRow } from './libraryChrome.js';

const calOn = (el) => !el.classList.contains('cal-filter-off')
  && !!el.parentElement?.querySelector(':scope > .cal-filter-item.cal-filter-off');
const galleryOn = (el) => el.classList.contains('active') || el.classList.contains('gallery-active-filter-pill');

export const CHIP_STRIPS = [
  ['.skills-summary-strip', 'skills-summary-chip'],
  ['#memory-category-filters', 'skills-summary-chip'],
  ['.memory-category-filters:has(> .memory-cat-chip)', 'memory-cat-chip'],
  ['.doclib-lang-chips', 'skills-summary-chip', { items: ':scope > :is(.skills-summary-chip, .memory-cat-chip)' }],
  ['.doclib-chips', 'doclib-chip'],
  ['.automations-activity-filters', 'memory-cat-chip'],
  ['.gallery-tag-chips', 'gallery-chip', { isActive: galleryOn, removeSel: '.gallery-chip-clear' }],
  ['.gallery-album-chips', 'gallery-chip', { isActive: galleryOn, removeSel: '.gallery-chip-clear' }],
  ['.gallery-ai-tags', 'gallery-ai-chip', { removeSel: '.gallery-tag-x' }],
  ['.cal-filters', '', { items: ':scope > .cal-filter-item', isActive: calOn, checkable: true }],
];

const CHIP_STRIP_SELECTOR = CHIP_STRIPS.map(([sel]) => sel).join(',');

function _initStrip(strip) {
  if (!strip || strip._tabFit) return;
  const entry = CHIP_STRIPS.find(([sel]) => strip.matches(sel));
  if (!entry) return;
  const [, chipClass, opts = {}] = entry;
  const fit = fitTabRow(strip, {
    items: opts.items || (chipClass ? `:scope > .${chipClass}` : ':scope > button'),
    moreClass: chipClass,
    label: strip.getAttribute('aria-label') ? `More: ${strip.getAttribute('aria-label').toLowerCase()}` : 'More tags',
    isActive: opts.isActive || null,
    checkable: !!opts.checkable,
    removeSel: opts.removeSel || '',
    chips: true,
  });
  strip.classList.add('chip-ovf-strip');
  fit?.layout(true);
}

function scanChipStrips(root = document) {
  if (root.nodeType === Node.ELEMENT_NODE && root.matches?.(CHIP_STRIP_SELECTOR)) _initStrip(root);
  root.querySelectorAll?.(CHIP_STRIP_SELECTOR).forEach(_initStrip);
}

const TRANSCRIPT_SELECTOR = '#chat-history';

export function initChipScrollRows() {
  if (window._chipScrollRowsBound) return;
  window._chipScrollRowsBound = true;
  const added = new Set();
  const targets = new Set();
  let queued = false;
  const flush = () => {
    queued = false;
    const roots = [...added];
    const parents = [...targets];
    added.clear();
    targets.clear();
    for (const node of roots) if (node.isConnected) scanChipStrips(node);
    for (const t of parents) if (t.isConnected && !t._tabFit && t.matches?.(CHIP_STRIP_SELECTOR)) _initStrip(t);
  };
  const start = () => {
    scanChipStrips();
    new MutationObserver(records => {
      for (const record of records) {
        if (!record.addedNodes.length) continue;
        const t = record.target;
        if (t.nodeType !== Node.ELEMENT_NODE || t.closest(TRANSCRIPT_SELECTOR)) continue;
        record.addedNodes.forEach(node => {
          if (node.nodeType === Node.ELEMENT_NODE && !node.classList.contains('tab-ovf-more')) added.add(node);
        });
        if (!t._tabFit) targets.add(t);
      }
      if (!queued && (added.size || targets.size)) { queued = true; requestAnimationFrame(flush); }
    }).observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
}

initChipScrollRows();
