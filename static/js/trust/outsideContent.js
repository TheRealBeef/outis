import Storage from '../ui/boot/storage.js';
import { iconEl, CONCEPT } from '../ui/widgets/icons.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';

const API = '/api/session/';
export const OUTSIDE_LINE_TEXT = 'Outside content read in this chat — changes ask first';
export const OUTSIDE_LINE_DETAIL = 'The agent read outside content here (web, email, files or other untrusted text). '
  + 'From now on its changes in this chat ask first (kinds set to Save silently still save) '
  + 'and "Allow for this chat" no longer skips the check. A new chat starts clean.';

function _sid() {
  return window.sessionModule?.getCurrentSessionId?.() || '';
}

const COLLAPSE_KEY = 'outis-outside-line-collapsed';
const COLLAPSE_MAX = 300;
const CHIP_ID = 'outside-content-chip';

function _collapsedMap() {
  const m = Storage.getJSON(COLLAPSE_KEY, {});
  return m && typeof m === 'object' ? m : {};
}
export function isOutsideLineCollapsed(sid) { return !!(sid && _collapsedMap()[sid]); }
function _setCollapsed(sid, on) {
  if (!sid) return;
  const m = _collapsedMap();
  if (on) m[sid] = Date.now(); else delete m[sid];
  const keys = Object.keys(m);
  if (keys.length > COLLAPSE_MAX) keys.sort((a, b) => m[a] - m[b]).slice(0, keys.length - COLLAPSE_MAX).forEach(k => delete m[k]);
  Storage.setJSON(COLLAPSE_KEY, m);
}

function _removeChip() { document.getElementById(CHIP_ID)?.remove(); }

function _showChip(bar) {
  const meta = document.getElementById('current-meta');
  if (!meta) return;
  let chip = document.getElementById(CHIP_ID);
  if (!chip) {
    chip = document.createElement('button');
    chip.type = 'button';
    chip.id = CHIP_ID;
    chip.className = 'outside-content-chip';
    chip.title = `${OUTSIDE_LINE_TEXT}. Show the line, review or mark trusted.`;
    chip.setAttribute('aria-label', 'Outside content read in this chat: show the line, review or mark trusted');
    chip.setAttribute('aria-haspopup', 'menu');
    chip.appendChild(_icon());
    chip.addEventListener('click', () => _chipMenu(chip));
    meta.after(chip);
  }
  chip.dataset.sid = bar?.dataset.sid || '';
}

async function _chipMenu(chip) {
  const bar = document.getElementById('outside-content-line');
  const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
  const r = chip.getBoundingClientRect();
  openContextMenu([
    { label: 'Show the line', action: () => _expand(bar) },
    { label: 'Review in Trust', action: () => _review(bar) },
    { label: 'Mark trusted…', action: () => _markTrusted(bar) },
  ], { x: r.left, y: r.bottom + 4, returnFocus: chip, keyboard: true });
}

function _run(bar, act) {
  const b = bar?.querySelector(`[data-trust-act="${act}"]`);
  if (!b?.dataset.trustId) return;
  b.dataset.trustTitle = document.getElementById('current-meta')?.textContent?.trim() || 'This chat';
  lazyOpen(() => import('./review.js'), m => m.runInPlace(b), 'the review');
}
function _review(bar) { _run(bar, 'review'); }
function _markTrusted(bar) { _run(bar, 'mark'); }

function _textButton(cls, label, title, act, bar) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = `outside-content-hide ${cls}`;
  b.textContent = label;
  if (title) b.title = title;
  b.dataset.trustAct = act;
  b.dataset.trustStore = 'chat';
  b.addEventListener('click', (e) => { e.stopPropagation(); _run(bar, act); });
  return b;
}

function _collapse(bar) {
  if (!bar) return;
  _setCollapsed(bar.dataset.sid, true);
  bar.hidden = true;
  _showChip(bar);
  document.getElementById(CHIP_ID)?.focus({ preventScroll: true });
}

function _expand(bar) {
  _removeChip();
  if (!bar) return;
  _setCollapsed(bar.dataset.sid, false);
  bar.hidden = false;
  bar.querySelector('.outside-content-hide')?.focus({ preventScroll: true });
}

function _icon() {
  return iconEl(CONCEPT.warning, { size: 12 });
}

export function clearOutsideContentLine() {
  document.getElementById('outside-content-line')?.remove();
  _removeChip();
}

/** Show the line for ``info`` ({sources}) in chat ``sid`` (the open one). */
export function showOutsideContentLine(info = {}, sid = _sid()) {
  const box = document.getElementById('chat-history');
  if (!box) return null;
  let bar = document.getElementById('outside-content-line');
  if (!bar) {
    bar = document.createElement('div');
    bar.id = 'outside-content-line';
    bar.className = 'branch-link outside-content-line';
    bar.setAttribute('role', 'note');
    bar.appendChild(_icon());
    const label = document.createElement('span');
    label.className = 'outside-content-label';
    const text = document.createElement('span');
    text.className = 'outside-content-text';
    text.textContent = OUTSIDE_LINE_TEXT;
    label.appendChild(text);
    label.appendChild(document.createTextNode(' '));
    bar.appendChild(label);
    const why = document.createElement('button');
    why.type = 'button';
    why.className = 'outside-content-why';
    why.textContent = 'Why';
    why.setAttribute('aria-expanded', 'false');
    why.setAttribute('aria-controls', 'outside-content-detail');
    const detail = document.createElement('div');
    detail.id = 'outside-content-detail';
    detail.className = 'outside-content-detail';
    detail.hidden = true;
    why.addEventListener('click', () => {
      const open = why.getAttribute('aria-expanded') !== 'true';
      why.setAttribute('aria-expanded', String(open));
      detail.hidden = !open;
    });
    label.appendChild(why);
    const hide = document.createElement('button');
    hide.type = 'button';
    hide.className = 'outside-content-hide';
    hide.textContent = 'Hide';
    hide.title = 'Show this as a small icon next to the chat title';
    hide.addEventListener('click', () => _collapse(bar));
    label.appendChild(document.createTextNode(' '));
    label.appendChild(hide);
    label.appendChild(document.createTextNode(' '));
    label.appendChild(_textButton('outside-content-review', 'Review', 'Open Trust on this chat: what it read and its text', 'review', bar));
    label.appendChild(document.createTextNode(' '));
    label.appendChild(_textButton('outside-content-trust', 'Mark trusted',
      'Treat what this chat read so far as your own (asks first; Undo)', 'mark', bar));
    bar.appendChild(detail);
    box.parentNode.insertBefore(bar, box);
  }
  bar.dataset.sid = sid || '';
  bar.dataset.fp = info.fp || '';
  for (const b of bar.querySelectorAll('[data-trust-act]')) { b.dataset.trustId = sid || ''; b.dataset.trustFp = info.fp || ''; }
  const sources = (info.sources || []).filter(Boolean);
  const detail = bar.querySelector('.outside-content-detail');
  detail.textContent = OUTSIDE_LINE_DETAIL + (sources.length ? `\nRead: ${sources.join(', ')}` : '');
  if (isOutsideLineCollapsed(sid)) { bar.hidden = true; _showChip(bar); } else { bar.hidden = false; _removeChip(); }
  return bar;
}

export async function refreshOutsideContentLine(sid = _sid()) {
  const shown = document.getElementById('outside-content-line');
  if (!sid || (shown && shown.dataset.sid !== sid)) clearOutsideContentLine();
  if (!sid) return;
  if (window.sessionModule?.isPrivateSession?.(sid)) { clearOutsideContentLine(); return; }
  let info = null;
  try {
    const res = await fetch(`${API}${encodeURIComponent(sid)}/outside-content`, { credentials: 'same-origin' });
    if (!res.ok) return;
    info = await res.json();
  } catch (_) { return; }
  if (_sid() !== sid) return;
  if (info && info.outside_content) showOutsideContentLine(info, sid);
  else clearOutsideContentLine();
}

window.addEventListener('outis:agent-tool-output', (e) => {
  if (!e?.detail?.outside_content) return;
  const shown = document.getElementById('outside-content-line');
  if (shown && shown.dataset.sid === _sid()) return;
  refreshOutsideContentLine();
});
window.addEventListener('outis:chat-busy-change', (e) => {
  if (e?.detail && !e.detail.active) refreshOutsideContentLine();
});
window.addEventListener('outis:trust-changed', () => refreshOutsideContentLine());

const chatOutsideContent = { refreshOutsideContentLine, showOutsideContentLine, clearOutsideContentLine, isOutsideLineCollapsed };
export default chatOutsideContent;
