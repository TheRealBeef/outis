/** Unsent text kept over a chat switch and a reload: per chat, for the new chat, per helper, per project form.
 * In this browser, per user. A Nobody chat's text is never kept. */
import Storage from '../ui/boot/storage.js';
import { scopedKey } from '../ui/boot/userScope.js';

const KEY = 'outis-drafts';
const MAX_DRAFTS = 50;
const MAX_CHARS = 100000;
const MAX_AGE_MS = 30 * 24 * 3600 * 1000;
const SAVE_MS = 300;
export const NEW_CHAT = 'new';

const _name = () => scopedKey(KEY);
function _all() {
  const d = Storage.getJSON(_name(), {});
  return d && typeof d === 'object' && !Array.isArray(d) ? d : {};
}

export function draftOf(key) {
  const d = _all()[key];
  return Array.isArray(d) && typeof d[0] === 'string' ? d[0] : '';
}

const _gone = new Set();  // chats deleted in this tab

/** Keep `text` ('' forgets it). Too long to keep = not kept. */
export function saveDraft(key, text) {
  if (!key || (text && _gone.has(key.split(':')[1]))) return;
  const all = _all();
  const value = String(text || '');
  const keep = value.trim() && value.length <= MAX_CHARS;
  if (keep ? all[key]?.[0] === value : !(key in all)) return;
  delete all[key];
  if (keep) all[key] = [value, Date.now()];
  const rows = Object.entries(all).filter(([, d]) => Array.isArray(d) && Date.now() - d[1] < MAX_AGE_MS)
    .sort((a, b) => b[1][1] - a[1][1]).slice(0, MAX_DRAFTS);
  if (rows.length) Storage.setJSON(_name(), Object.fromEntries(rows)); else Storage.remove(_name());
}

export const chatKey = (sid) => (sid ? `chat:${sid}` : NEW_CHAT);
export const helperKey = (sid, helper) => `chat:${sid}:helper:${helper}`;
const _ofChat = (sid) => (k) => k === chatKey(sid) || k.startsWith(`${chatKey(sid)}:`);

/** Forget a chat's drafts and its helpers'. Returns a function that puts them back (Undo). */
export function dropChat(sid) {
  const had = Object.entries(_all()).filter(([k]) => _ofChat(sid)(k));
  had.forEach(([k]) => saveDraft(k, ''));
  _gone.add(String(sid));
  return () => { _gone.delete(String(sid)); had.forEach(([k, d]) => saveDraft(k, d[0])); };
}

// ── the message box ───────────────────────────────────────────

let _box = null;
let _sessions = null;
let _timer = 0;
let _owner = null;      // draft key of the text in the box
let _private = false;   // text typed in Nobody mode: stays out until the box is empty
let _opened = false;
let _command = false;
let _shown = '';        // what was last put in the box or stored from it: the same text = nothing typed in this tab

const _nobody = () => !!document.getElementById('incognito-toggle')?.checked;
const _sid = () => _sessions?.getCurrentSessionId?.() || '';
const _hidden = () => _nobody() || !!_sessions?.isPrivateSession?.(_sid());

/** Store what the box holds. Call before the open chat changes. */
export function keepComposer() {
  clearTimeout(_timer);
  _timer = 0;
  if (!_box) return;
  const text = _box.value;
  if (_hidden()) { _private = !!text.trim(); return; }
  if (!text.trim()) _private = false;
  if (_private) return;
  if (!_owner && text.trim()) _owner = chatKey(_sid());
  if (!_owner || (text === _shown && !_command)) return;
  saveDraft(_owner, _command ? '' : text);
  _shown = text;
}

function _show(text) { _box.value = text; _shown = text; }

/** The box now belongs to chat `sid` ('' = the new chat): show its draft. `keep`: the text in the box moves along
 * (a chat found for text being sent, or typed while the page loaded). */
export function openComposer(sid, { keep = false } = {}) {
  if (!_box) return;
  clearTimeout(_timer);
  _timer = 0;
  const key = chatKey(sid);
  const typed = !!_box.value.trim();
  const early = !_opened && !_owner && !_private;
  _opened = true;
  const hidden = !!_sessions?.isPrivateSession?.(sid);
  if (hidden ? keep || early : _nobody()) {
    if (typed && _owner) saveDraft(_owner, '');
    _owner = null;
    _private = typed;
    return;
  }
  _private = false;
  if (hidden) {
    _owner = null;
    _show('');
  } else if (typed && (keep || early)) {
    if (_owner && _owner !== key) saveDraft(_owner, '');
    _owner = key;
    _shown = null;
    keepComposer();
  } else {
    _owner = key;
    _show(draftOf(key));
  }
}

/** The new chat got its id: the box goes with it. */
export function adoptComposer(sid) {
  if (_owner === NEW_CHAT) saveDraft(NEW_CHAT, '');
  _owner = _hidden() ? null : chatKey(sid);
  _shown = null;
}

/** The welcome screen shows: the open chat's draft, or an empty box. */
export function refillComposer() {
  if (!_box) return;
  if (_timer) keepComposer();
  if (!_owner) openComposer(_sid());
  else _show(draftOf(_owner));
  if (_nobody()) _show('');
}

/** A slash command runs from the box: it is no draft, also when it opens another chat. */
export function commandRuns(on) {
  _command = on;
  if (on) keepComposer();
}

export function wireComposer(box, sessions) {
  if (!box || _box) return;
  _box = box;
  _sessions = sessions;
  box.dataset.drafts = '1';
  const soon = () => {
    if (_hidden()) _private = !!box.value.trim();
    clearTimeout(_timer);
    _timer = setTimeout(keepComposer, SAVE_MS);
  };
  // sending, queueing and recall change the box without an input event
  for (const type of ['input', 'keyup']) box.addEventListener(type, soon);
  box.closest('form')?.addEventListener('submit', soon);
  window.addEventListener('storage', (e) => {  // typed or sent in another tab
    if (e.key !== _name() || !_owner || box.disabled || box.value !== _shown || draftOf(_owner) === _shown) return;
    _show(draftOf(_owner));
    box.dispatchEvent(new Event('input', { bubbles: true }));
  });
  window.addEventListener('pagehide', keepComposer);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'hidden') keepComposer(); });
}

/** Keep any other text field under `key()` ('' = don't). Fills it with its draft; returns a function to forget it. */
export function keepField(field, key) {
  const k = key();
  const had = k ? draftOf(k) : '';
  if (had && !field.value.trim()) field.value = had;
  field.addEventListener('input', () => { const now = key(); if (now) saveDraft(now, field.value); });
  return () => { const now = key(); if (now) saveDraft(now, ''); };
}
