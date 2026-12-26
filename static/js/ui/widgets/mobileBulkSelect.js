import { isPhoneTouch, selectModeForCard, longPressSelectors } from './selectMode.js';

const HOLD_MS = 450;
const MOVE_CANCEL_PX = 10;

function _bind(card) {
  if (card.dataset.mobileSelectHoldBound === '1') return;
  card.dataset.mobileSelectHoldBound = '1';
  let timer = null;
  let start = null;
  let fired = false;
  const cancel = () => {
    if (timer) clearTimeout(timer);
    timer = null;
    start = null;
  };
  card.addEventListener('pointerdown', (event) => {
    if (!isPhoneTouch() || event.pointerType === 'mouse') return;
    if (event.target.closest('button, input, textarea, select, a, .memory-item-actions')) return;
    if (card.classList.contains('doclib-card-expanded') || card.classList.contains('email-card-expanded')) return;
    const hit = selectModeForCard(card);
    if (!hit) return;
    fired = false;
    start = { x: event.clientX, y: event.clientY };
    timer = setTimeout(() => {
      timer = null;
      fired = true;
      card._suppressNextClick = true;
      setTimeout(() => { card._suppressNextClick = false; }, 500);
      try { navigator.vibrate?.(15); } catch (_) {}
      hit.inst.enterWith(hit.id);
    }, HOLD_MS);
  });
  card.addEventListener('pointermove', (event) => {
    if (!start) return;
    if (Math.hypot(event.clientX - start.x, event.clientY - start.y) > MOVE_CANCEL_PX) cancel();
  });
  card.addEventListener('pointerup', () => { if (!fired) cancel(); else { start = null; fired = false; } });
  card.addEventListener('pointercancel', cancel);
}

function bindCards(root = document) {
  if (!isPhoneTouch()) return;
  const selectors = longPressSelectors();
  if (!selectors.length) return;
  root.querySelectorAll?.(selectors.join(', ')).forEach(_bind);
}

bindCards();
new MutationObserver(() => bindCards()).observe(document.documentElement, { childList: true, subtree: true });
