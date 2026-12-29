// What Overview and Work both show of a project's chats: one read, one shape. Server: src/projects/page.py.
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { announcePlan } from '../plans/card.js';

const _known = new Map();
const _seq = new Map();
const _url = (pid, tail) => `/api/projects/${encodeURIComponent(pid)}${tail}`;

export const pageOf = (pid) => _known.get(pid) || null;

/** Fresh data, or null when a newer read is under way. */
export async function loadPage(pid) {
  const seq = (_seq.get(pid) || 0) + 1;
  _seq.set(pid, seq);
  const data = await apiJson(_url(pid, '/page'));
  if (_seq.get(pid) !== seq) return null;
  _known.set(pid, data);
  return data;
}

export const fail = (e, text) => uiModule.showError(errorText(e, text));
export const linkBtn = (act, label, attrs = '') => `<button type="button" class="project-box-link" data-go="${act}" ${attrs}>${esc(label)}</button>`;
export const toolBtn = (act, label, attrs = '', primary = false) => `<button type="button" class="memory-toolbar-btn${primary ? ' project-primary' : ''}" data-go="${act}" ${attrs}><span>${esc(label)}</span></button>`;

/** Card: heading, `sub` beside it, `links` (HTML) at the right, a body. */
export function box(key, title, { sub = '', links = '', body = '' } = {}) {
  return `<section class="project-box" data-box="${key}" aria-label="${esc(title)}"><div class="project-box-head"><h6>${esc(title)}</h6><span class="project-box-sub">${sub}</span><span class="project-box-links">${links}</span></div>${body ? `<div class="project-box-body">${body}</div>` : ''}</section>`;
}

const KEYS = ['id', 'data-go', 'data-id', 'data-sid', 'data-key', 'data-n', 'aria-label'];

/** Set `el`'s HTML when it changed; focus stays, and a field with words in it is left alone. */
export function put(el, html) {
  if (!el || el._html === html) return false;
  const at = el.contains(document.activeElement) ? document.activeElement : null;
  if (at?.matches('input:not([type="checkbox"]), textarea') && at.value) return false;
  const key = at ? KEYS.filter(a => at.hasAttribute(a)).map(a => `[${a}="${CSS.escape(at.getAttribute(a))}"]`).join('') : '';
  el._html = html;
  el.innerHTML = html;
  if (key) el.querySelector(key)?.focus({ preventScroll: true });
  return true;
}

export const helperWords = (h) => [h.status === 'running' ? '' : { queued: 'waiting to start', waiting: 'waiting for your approval', paused: 'paused' }[h.status] || h.status, h.rounds ? `step ${h.rounds}` : ''].filter(Boolean).join(' · ');

/** What a chat's work does when it isn't simply running. */
export function stateWords(r) {
  if (r.state === 'pausing') {
    const n = r.helpers.filter(h => h.status === 'running').length;
    if (!n) return 'pausing: the answer being written still ends';
    return `pausing: ${n} helper${n === 1 ? ' finishes its' : 's finish their'} step`;
  }
  if (r.state === 'paused') return [r.head || 'Paused', r.wait].filter(Boolean).join(': ');
  return r.state === 'waiting' ? r.wait || 'Waiting for you' : '';
}

export function barHtml(part, words) {
  const pct = Math.min(100, Math.round(part * 100));
  return `<span class="plan-progress-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}" aria-label="${esc(words)}"><span class="plan-progress-fill" style="width:${pct}%"></span></span>`;
}
export const chevron = () => icon('chevron-right', { size: 11 });

export async function pauseChat(sid) {
  try {
    await apiJson(`/api/autonomy/chat/${encodeURIComponent(sid)}/goal/pause`, { method: 'POST', body: {} });
    uiModule.showToast('Paused: the answer being written still ends, nothing new starts until Continue');
  } catch (e) { fail(e, 'Not paused'); }
}

/** Stop everything that runs in a chat, after a yes. */
export async function stopChat(sid) {
  if (!await uiModule.styledConfirm('Stop the work in this chat? Its goal and helpers end; what they did stays.', { title: 'Stop the work', confirmText: 'Stop', danger: true })) return;
  try {
    await apiJson(`/api/autonomy/chat/${encodeURIComponent(sid)}/stop`, { method: 'POST', body: {} });
    uiModule.showToast('Stopped');
  } catch (e) { fail(e, 'Not stopped'); }
}

async function _goOn(path) {
  try {
    await apiJson(`/api/autonomy/${path}`, { method: 'POST', body: {} });
    uiModule.showToast('Going on');
  } catch (e) { fail(e, 'Not continued'); }
}
export const continueChat = (sid) => _goOn(`chat/${encodeURIComponent(sid)}/resume`);
export const continueHelper = (id) => _goOn(`helpers/${encodeURIComponent(id)}/continue`);

export const openHelper = (id) => import('../chat/autonomy.js').then(m => m.openTranscript(id)).catch(e => fail(e, 'Not opened'));

/** Answer the waiting change of a plan row; an approved one can be undone. */
export async function answerPlanChange(plan, how) {
  const url = `/api/plans/${encodeURIComponent(plan.id)}/change`;
  const out = await apiJson(url, { method: 'POST', body: { change_id: plan.change.id, decision: how }, fallback: 'Not answered' });
  if (out.plan) announcePlan(out.plan);
  if (how === 'approve') uiModule.undoToastFor('Plan change approved', () => apiJson(`${url}/undo`, { method: 'POST', body: {} }).then(o => announcePlan(o.plan)).catch(e => fail(e, 'Not undone')));
  else uiModule.showToast('Plan change rejected');
  return out;
}
