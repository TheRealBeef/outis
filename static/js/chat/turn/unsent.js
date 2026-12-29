/** A message that did not reach the server goes back into the box, above anything typed since. Each one carries an
 * id the server remembers (src/chat/received.py), so one that did arrive is never sent twice. */
import Storage from '../../ui/boot/storage.js';
import { scopedKey } from '../../ui/boot/userScope.js';
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../sessions.js';
import fileHandlerModule from '../fileHandler.js?v=20261027b9';
import { chatState } from '../chatState.js';
import { chatKey, draftOf, saveDraft } from '../drafts.js';
import { _backgroundStreams } from '../streamRegistry.js';

const KEY = 'outis-unsent';
const ASK_MS = 5000;
const ASK_AGAIN_MS = 1000;  // the request may still be on its way
const _paused = new Map();  // sends the server answered with a card and did not keep
const _private = new Map();  // private chats: never on disk

const _all = () => { const d = Storage.getJSON(scopedKey(KEY), {}); return d && typeof d === 'object' ? d : {}; };
const _entry = (sid) => _private.get(sid) || _all()[sid] || null;

function _forget(sid) {
  _private.delete(sid);
  const all = _all();
  if (!(sid in all)) return;
  delete all[sid];
  if (Object.keys(all).length) Storage.setJSON(scopedKey(KEY), all); else Storage.remove(scopedKey(KEY));
}

function _remember(sid, entry) {
  if (sessionModule.isPrivateSession?.(sid)) _private.set(sid, entry);
  else Storage.setJSON(scopedKey(KEY), { ..._all(), [sid]: entry });
}

/** The id this message is sent with: the earlier one when the same text goes out again. */
export function messageId(ctx) {
  const had = _entry(ctx.streamSessionId);
  const again = had && had.text === ctx.msg ? had : null;
  ctx._messageId = again?.id || (crypto.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`);
  _remember(ctx.streamSessionId, { id: ctx._messageId, text: ctx.msg, fileIds: ctx._regenIds || [], sending: !ctx._nudge });
  return ctx._messageId;
}

/** File ids of a failed regenerate, for the same text sent again. */
export function keptFileIds(ctx) {
  const had = _entry(ctx.streamSessionId);
  return had && had.text === ctx.msg && Array.isArray(had.fileIds) ? had.fileIds : [];
}

/** The server answered the send: with the message in the chat, or with a card that asks first. */
export function answered(ctx, res) {
  ctx._accepted = true;
  if (res.headers.get('X-Outis-Message') === 'none') { _paused.set(ctx.streamSessionId, ctx); return; }
  _paused.delete(ctx.streamSessionId);
  _forget(ctx.streamSessionId);
}

/** The card was closed without sending. */
export function giveBackPaused(sid) {
  const ctx = _paused.get(sid);
  _paused.delete(sid);
  if (ctx) backInTheBox(ctx);
}

/** true = stored, false = not in the chat, null = the server can't be reached. Waits while the send is being prepared. */
async function _received(sid, id) {
  for (;;) {
    const got = await _ask(sid, id);
    if (got !== 'preparing') return got;
    await new Promise(r => setTimeout(r, ASK_AGAIN_MS));
  }
}

async function _ask(sid, id) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), ASK_MS);
  try {
    const res = await fetch(`${chatState.API_BASE}/api/chat/received/${encodeURIComponent(sid)}?id=${encodeURIComponent(id)}`,
      { cache: 'no-store', signal: ctrl.signal });
    if (res.status === 404) return false;
    if (!res.ok) return null;
    const d = await res.json();
    return d.preparing ? 'preparing' : d.received === true;
  } catch (_) { return null; } finally { clearTimeout(timer); }
}

const _join = (text, typed) => (typed.trim() ? `${text}\n${typed}` : text);

/** Text, files and attached items back to the chat they were written in. */
export function backInTheBox(ctx) {
  ctx._userMsgEl?.remove();
  const sid = ctx.streamSessionId;
  if (ctx._messageId || ctx._regenIds?.length) _remember(sid, { id: ctx._messageId, text: ctx.msg, fileIds: ctx._regenIds || [] });
  if (sessionModule.getCurrentSessionId() !== sid) {
    if (!sessionModule.isPrivateSession?.(sid)) saveDraft(chatKey(sid), _join(ctx.msg, draftOf(chatKey(sid))));
    return false;
  }
  const input = uiModule.el('message');
  if (!input) return false;
  if (input.value !== ctx.msg) input.value = ctx.msg ? _join(ctx.msg, input.value) : input.value;
  const have = new Set(fileHandlerModule.getPendingRaw());
  const files = (ctx._files || []).filter(f => !have.has(f));
  if (files.length) fileHandlerModule.addFiles(files, { skipCrop: true });
  if (ctx._refs?.length) chatState._contextRefsMod?.restoreRefs?.(ctx._refs);
  input.dispatchEvent(new Event('input', { bubbles: true }));
  if (uiModule.autoResize) uiModule.autoResize(input);
  return true;
}

export function sayNotSent(here, why) {
  uiModule.showError(`Not sent: ${why}. Your message is ${here ? 'back in the box' : 'kept in its chat'}.`);
}

/** The server has it already: show the chat as it is there. */
export function alreadyThere(ctx) {
  ctx._userMsgEl?.remove();
  ctx.holder?.remove();
  _forget(ctx.streamSessionId);
  setTimeout(() => {
    if (sessionModule.getCurrentSessionId() === ctx.streamSessionId) {
      sessionModule.selectSession(ctx.streamSessionId, { showLoading: false });
    }
  }, 0);
}

export const wasReceived = (ctx) => _received(ctx.streamSessionId, ctx._messageId);

/** The send broke before the server answered. true = handled here: the message is in the box again. */
export async function takeBackUnsent(ctx) {
  if (ctx._accepted || ctx.approvalForSend || !ctx._messageId) return false;
  const reason = ctx.abortCtrl?.signal.aborted ? ctx.abortCtrl._reason || '' : '';
  if (reason === 'user-stop') return false;
  let got = await _received(ctx.streamSessionId, ctx._messageId);
  if (got === false) {
    await new Promise(r => setTimeout(r, ASK_AGAIN_MS));
    got = await _received(ctx.streamSessionId, ctx._messageId);
  }
  if (got) { _forget(ctx.streamSessionId); return false; }
  if (ctx._nudge) { chatState._pendingContinue = null; return false; }
  ctx.spinner?.destroy?.();
  ctx.holder?.remove();
  _backgroundStreams.delete(ctx.streamSessionId);
  sessionModule.clearStreaming?.(ctx.streamSessionId);
  sayNotSent(backInTheBox(ctx), got === null ? "Outis can't be reached" : ctx.timedOut ? 'Outis did not answer in time' : 'the connection broke');
  return true;
}

/** Outis is back, or the chat is opened: a message that had arrived after all leaves the box. */
async function _settle(sid) {
  const had = sid && _entry(sid);
  if (!had?.id) return false;
  const paused = _paused.get(sid);
  if (paused && paused.holder?.isConnected && document.querySelector('.image-guard-card')) return false;
  let got = await _received(sid, had.id);
  if (got === false && had.sending) {  // the page went away while it was being sent
    await new Promise(r => setTimeout(r, ASK_AGAIN_MS));
    got = await _received(sid, had.id);
    const now = _entry(sid);
    if (got === false && now?.id === had.id && now.sending && !chatState.isStreaming) {
      _paused.delete(sid);
      backInTheBox(paused || { streamSessionId: sid, msg: had.text, _messageId: had.id, _regenIds: had.fileIds });
    }
  }
  if (!got || _entry(sid)?.id !== had.id) return false;
  _forget(sid);
  const cut = (text) => (text === had.text ? '' : text.startsWith(`${had.text}\n`) ? text.slice(had.text.length + 1) : text);
  if (sessionModule.getCurrentSessionId() !== sid) { saveDraft(chatKey(sid), cut(draftOf(chatKey(sid)))); return false; }
  const input = uiModule.el('message');
  if (input && cut(input.value) !== input.value) {
    input.value = cut(input.value);
    fileHandlerModule.clearPending();
    input.dispatchEvent(new Event('input', { bubbles: true }));
  }
  return true;
}

async function _onBack() {
  const sid = sessionModule.getCurrentSessionId();
  const lost = !!document.querySelector('#chat-history [data-connection-lost]');
  if ((await _settle(sid) || lost) && sessionModule.getCurrentSessionId() === sid && !chatState.isStreaming) {
    sessionModule.selectSession(sid, { showLoading: false });
  }
}

window.addEventListener('outis:live-lost', (e) => { if (!e.detail.lost) _onBack(); });
window.addEventListener('outis:chat-switched', (e) => {
  const sid = e.detail?.to;
  if (sid && _entry(sid)) _onBack();
});
