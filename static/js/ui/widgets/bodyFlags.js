const FLAGS = [
  ['bf-doc-version-open', '.doc-version-panel:not(.hidden)'],
  ['bf-plan-change-waiting', '#composer-overlay .plan-change-waiting:not([hidden])'],
  ['bf-incognito-on', '.chat-top-bar .incognito-indicator[data-display]:not([data-display="none"])'],
  ['bf-lookout-shown', '#lookout-host:not([hidden])'],
  ['bf-lead-detail-open', '.lead-detail:not([hidden])'],
];
const IDS = new Set(['composer-overlay', 'lookout-host']);
const CLASSES = ['doc-version-panel', 'plan-change-waiting', 'incognito-indicator', 'lead-detail',
  'chat-top-bar'];
const ANY = '#composer-overlay, #lookout-host, ' + CLASSES.map(c => '.' + c).join(', ');

const watched = (el) => el.nodeType === 1 && (IDS.has(el.id) || CLASSES.some(c => el.classList.contains(c)));

export function syncBodyFlags() {
  const body = document.body;
  if (!body) return;
  for (const [cls, sel] of FLAGS) body.classList.toggle(cls, !!document.querySelector(sel));
}

function relevant(records) {
  for (const r of records) {
    if (r.type === 'attributes') { if (watched(r.target)) return true; continue; }
    for (const list of [r.addedNodes, r.removedNodes]) {
      for (const n of list) {
        if (n.nodeType !== 1) continue;
        if (watched(n) || (n.firstElementChild && n.querySelector(ANY))) return true;
      }
    }
  }
  return false;
}

export function syncCardFlags() {
  for (const card of document.querySelectorAll('.admin-card')) {
    card.classList.toggle('ac-expanded', !!card.querySelector('.doclib-card-expanded'));
    card.classList.toggle('ac-expanded-chat', !!card.querySelector('.doclib-chat-row.doclib-card-expanded'));
  }
}

const CARD_CLASSES = ['doclib-card', 'doclib-chat-row', 'doclib-card-expanded'];
const isCard = (el) => el.nodeType === 1 && CARD_CLASSES.some(c => el.classList.contains(c));

function cardRelevant(records) {
  for (const r of records) {
    if (r.type === 'attributes') {
      if (r.attributeName === 'class' && (isCard(r.target)
          || String(r.oldValue || '').includes('doclib-card-expanded'))) return true;
      continue;
    }
    for (const list of [r.addedNodes, r.removedNodes]) {
      for (const n of list) {
        if (n.nodeType !== 1) continue;
        if (n.classList.contains('doclib-card-expanded') || (n.firstElementChild && n.querySelector('.doclib-card-expanded'))) return true;
      }
    }
  }
  return false;
}

function start() {
  syncBodyFlags();
  syncCardFlags();
  new MutationObserver((records) => { if (cardRelevant(records)) syncCardFlags(); })
    .observe(document.documentElement, { subtree: true, childList: true, attributes: true,
      attributeFilter: ['class'], attributeOldValue: true });
  new MutationObserver((records) => { if (relevant(records)) syncBodyFlags(); })
    .observe(document.documentElement, { subtree: true, childList: true, attributes: true,
      attributeFilter: ['class', 'hidden', 'data-display'] });
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
}

export default { syncBodyFlags, syncCardFlags };
