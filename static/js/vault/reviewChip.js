import { icon } from '../ui/widgets/icons.js';

const CHIP_ID = 'page-review-strip';
let _seq = 0;

function _host() {
  let el = document.getElementById(CHIP_ID);
  if (el) return el;
  const bar = document.querySelector('#chat-container > .chat-top-bar');
  if (!bar) return null;
  el = document.createElement('div');
  el.id = CHIP_ID;
  el.className = 'project-strip page-review-strip';
  el.setAttribute('role', 'navigation');
  el.setAttribute('aria-label', 'Page under review');
  el.hidden = true;
  bar.after(el);
  return el;
}

/** Show the chip for chat `sid` when it is a page review chat, else hide it. */
export async function syncReviewChip(sid) {
  const seq = ++_seq;
  const el = _host();
  if (!el) return;
  if (!sid) { el.hidden = true; el.replaceChildren(); return; }
  let row = null;
  try {
    const res = await fetch(`${window.location.origin}/api/sessions?ids=${encodeURIComponent(sid)}`, { credentials: 'same-origin' });
    const rows = res.ok ? await res.json() : [];
    row = (Array.isArray(rows) ? rows : []).find(r => r && r.id === sid) || null;
  } catch (_) { row = null; }
  if (seq !== _seq) return;
  const pr = row && row.page_review;
  if (!pr || !pr.path) { el.hidden = true; el.replaceChildren(); return; }
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'project-strip-link page-review-chip';
  btn.title = `Open the page ${pr.path}`;
  btn.innerHTML = `${icon('book-open-text', { size: 12 })}<span></span>`;
  btn.querySelector('span').textContent = `Reviewing ${pr.title || pr.path}`;
  btn.addEventListener('click', () => {
    import('../ui/boot/lazyModules.js').then(L => L.lazyOpen(() => L.libraryModule.openPage(pr.path, pr.page_id), () => {}, 'the page'));
  });
  const row1 = document.createElement('div');
  row1.className = 'project-strip-row';
  row1.append(btn);
  el.replaceChildren(row1);
  el.hidden = false;
}

if (typeof window !== 'undefined') {
  window.addEventListener('outis:chat-switched', (e) => {
    let sid = e?.detail?.to || '';
    if (!sid) { try { sid = window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { sid = ''; } }
    syncReviewChip(sid);
  });
}

export default { syncReviewChip };
