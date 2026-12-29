// Phone: the cow and the scroll-to-bottom button step aside while a card's control lies under them; the button sits
// above a strip over the composer (Answer chip, attachments).

import { isPhone } from '../ui/boot/viewport.js';

const FLOATERS = '#scroll-bottom-btn, .lookout-avatar';
const CARD_CONTROL = '[class*="card"] :is(button, a[href], input, textarea, select, summary, label)';
const LIFT = '--strip-lift';
const STEP_PX = 10;
const WAIT_MS = 120;

function _covers(floater, history) {
  const r = floater.getBoundingClientRect();
  if (!r.width || !r.height) return false;
  for (let y = r.top + 2; y < r.bottom; y += STEP_PX) {
    for (let x = r.left + 2; x < r.right; x += STEP_PX) {
      const hit = document.elementsFromPoint(x, y).find(n => history.contains(n));
      const control = hit?.closest(CARD_CONTROL);
      if (control && history.contains(control)) return true;
    }
  }
  return false;
}

function _start() {
  const history = document.getElementById('chat-history');
  if (!history) return;
  let timer = null;
  const check = () => {
    timer = null;
    const overlay = document.querySelector('.composer-overlay');
    const lift = isPhone() && overlay ? Math.max(0, Math.round(overlay.getBoundingClientRect().bottom - history.getBoundingClientRect().bottom)) : 0;
    overlay?.style.setProperty(LIFT, `${lift}px`);
    for (const f of document.querySelectorAll(FLOATERS)) f.classList.toggle('floater-aside', isPhone() && _covers(f, history));
  };
  const soon = () => { timer ??= setTimeout(check, WAIT_MS); };
  history.addEventListener('scroll', soon, { passive: true });
  window.addEventListener('resize', soon);
  new MutationObserver(soon).observe(history, { childList: true, subtree: true });
  new ResizeObserver(soon).observe(history);
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _start, { once: true });
else _start();
