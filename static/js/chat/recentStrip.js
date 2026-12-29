import sessionModule from './sessions.js';
import { navModel, onNavChange, openChats, close as closePanel, isOpen as panelOpen, navIcon } from './chatSwitcher.js';
import { projectColor, recentSnapshot, stripLayout, stripOn, setStripOn } from './chatNav.js';
import { esc as _esc } from '../ui/widgets/escape.js';

const STRIP_ID = 'recent-strip';
const MORE_ID = 'recent-strip-more';

let _snap = [];
let _snapFor = null;

const _on = () => stripOn();

function _strip() {
  let el = document.getElementById(STRIP_ID);
  if (el) return el;
  const host = document.getElementById('chat-container');
  if (!host) return null;
  el = document.createElement('nav');
  el.id = STRIP_ID;
  el.className = 'recent-strip';
  el.setAttribute('aria-label', 'Recent chats');
  const top = host.querySelector(':scope > .chat-top-bar');
  host.insertBefore(el, top || host.firstChild);
  el.addEventListener('click', (e) => {
    const more = e.target.closest(`#${MORE_ID}`);
    if (more) {
      if (panelOpen('chats')) { closePanel(); return; }
      openChats({ anchor: more, align: 'right', mode: 'menu', focus: e.detail === 0 });
      return;
    }
    const pill = e.target.closest('.rs-pill[data-sid]');
    if (!pill) return;
    try { window.odyDockAreas?.revealChat?.(); } catch (_) { /* no dock areas */ }
    sessionModule.selectSession(pill.dataset.sid);
  });
  el.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    const pills = [...el.querySelectorAll('.rs-pill')].filter((p) => p.offsetParent);
    const i = pills.indexOf(document.activeElement);
    if (i < 0) return;
    e.preventDefault();
    const next = pills[(i + (e.key === 'ArrowRight' ? 1 : -1) + pills.length) % pills.length];
    next.focus();
  });
  return el;
}

function _pill(s, m) {
  const st = m.states.get(s.id);
  const cur = s.id === m.current;
  const p = m.projectOf.get(s.id);
  const name = s.name || 'Untitled chat';
  const state = st?.label || (st?.running ? 'running' : st?.needs ? 'waiting for you' : '');
  const tip = [name, state, p ? `project ${p.name}` : ''].filter(Boolean).join(' · ');
  return `<button type="button" class="rs-pill${cur ? ' rs-cur' : ''}${st?.needs ? ' rs-need' : ''}" data-sid="${_esc(s.id)}" title="${_esc(tip)}" aria-label="${_esc(tip)}"${cur ? ' aria-current="page"' : ''}>`
    + (st?.running ? '<span class="cn-dot cn-run"></span>' : st?.needs ? '<span class="cn-dot cn-need"></span>' : '')
    + (p ? `<span class="rs-bar" style="background:${projectColor(p.id)}"></span>` : '')
    + `<span class="rs-t">${_esc(name)}</span></button>`;
}

function _render(m = navModel()) {
  const root = document.documentElement;
  const on = _on() && m.strip.length > 0;
  root.classList.toggle('recent-strip-on', on);
  const el = on ? _strip() : document.getElementById(STRIP_ID);
  if (!el) return;
  el.hidden = !on;
  if (!on) return;
  const chats = m.strip;
  const curIn = chats.some((s) => s.id === m.current);
  if (_snapFor !== m.current || (curIn && !_snap.includes(m.current)) || !_snap.length) {
    _snap = recentSnapshot({ chats, current: m.current, opened: m.opened });
    _snapFor = m.current;
  }
  const { pinned, recents } = stripLayout({ chats, current: m.current, states: m.states, snapshot: _snap, opened: m.opened });
  const byId = new Map(chats.map((s) => [s.id, s]));
  const html = pinned.map((id) => _pill(byId.get(id), m)).join('')
    + (pinned.length && recents.length ? '<span class="rs-sep" aria-hidden="true"></span>' : '')
    + recents.map((id) => _pill(byId.get(id), m)).join('')
    + '<span class="rs-grow"></span>'
    + `<button type="button" class="rs-pill rs-more" id="${MORE_ID}" aria-haspopup="dialog" aria-expanded="${panelOpen('chats') ? 'true' : 'false'}" title="All chats (Ctrl+E)">${navIcon('list', 13)}<span class="rs-t">More</span>${navIcon('down', 12)}</button>`;
  if (el.dataset.html === html) return;
  const focusSid = document.activeElement?.closest?.(`#${STRIP_ID} .rs-pill`)?.dataset?.sid;
  const focusMore = document.activeElement?.id === MORE_ID;
  el.innerHTML = html;
  el.dataset.html = html;
  if (focusMore) document.getElementById(MORE_ID)?.focus({ preventScroll: true });
  else if (focusSid) el.querySelector(`.rs-pill[data-sid="${CSS.escape(focusSid)}"]`)?.focus({ preventScroll: true });
  const cur = el.querySelector('.rs-cur');
  if (cur && el.scrollWidth > el.clientWidth && cur.offsetLeft + cur.offsetWidth > el.scrollLeft + el.clientWidth) {
    el.scrollLeft = cur.offsetLeft + cur.offsetWidth - el.clientWidth + 8;
  }
}

/** Settings > Appearance switch. */
function _wireSetting() {
  const box = document.getElementById('set-recent-strip');
  if (!box) return;
  box.checked = stripOn();
  box.addEventListener('change', () => setStripOn(box.checked));
  window.addEventListener('outis:server-prefs', () => { box.checked = stripOn(); });
}

function _init() {
  onNavChange((m) => _render(m));
  window.addEventListener('outis:recent-strip', () => _render());
  window.addEventListener('outis:server-prefs', () => _render());
  _wireSetting();
  _render();
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _init, { once: true });
  else _init();
}

export default { render: _render };
