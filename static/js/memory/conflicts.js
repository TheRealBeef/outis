import { apiJson } from '../ui/boot/http.js';
import { el } from '../ui/widgets/dom.js';
import { infoSide, changesText } from '../ui/widgets/itemTalk.js';
import { trackWork } from '../ui/widgets/statusChip.js';
import { isStale, closeStale } from '../notify/decisionRow.js';
import { undoToast } from '../data/trash.js';

const API = `${window.location.origin}/api/memory/conflicts`;
const _ui = () => window.uiModule;

function _button(label, onClick, cls = '') {
  const b = el('button', `memory-toolbar-btn${cls ? ' ' + cls : ''}`, label);
  b.type = 'button';
  b.addEventListener('click', (e) => { e.stopPropagation(); onClick(); });
  return b;
}

function _changed() {
  try { window.dispatchEvent(new Event('outis:needs-you-refresh')); } catch (_) { /* old browsers */ }
}

async function _undoTalk(u, onChanged) {
  try {
    await apiJson(`${window.location.origin}/api/items/${encodeURIComponent(u.type)}/${encodeURIComponent(u.id)}/talk/undo`,
      { body: { exchange: u.exchange }, fallback: 'Could not undo' });
    _ui()?.showToast?.('Undone');
  } catch (e) { _ui()?.showToast?.(e.message || 'Could not undo', { kind: 'error' }); }
  await onChanged?.();
  _changed();
}

async function _undoJobs(u, onChanged) {
  try {
    const out = await apiJson(`${API}/undo`, { body: { jobs: u.jobs, pair: u.pair || null }, fallback: 'Could not undo' });
    _ui()?.showToast?.(out.conflicts ? 'Undone, except what changed since' : 'Undone');
  } catch (e) { _ui()?.showToast?.(e.message || 'Could not undo', { kind: 'error' }); }
  await onChanged?.();
  _changed();
}

/** Toast with Undo for a settle (button) or an answer round. */
function _settled(msg, out, onChanged) {
  const u = out?.undo || {};
  if (u.exchange) { _ui()?.undoToastFor?.(msg, () => _undoTalk(u, onChanged)); return; }
  if (u.jobs?.length) { _ui()?.undoToastFor?.(msg, () => _undoJobs(u, onChanged)); return; }
  if (u.trash) { undoToast(msg, u.trash.source, u.trash.id, { onRestored: () => { onChanged?.(); _changed(); } }); return; }
  _ui()?.showToast?.(msg);
}

/**
 * One card. `c`: pair {a, b, question?, work_key} or fold {id, memory, page, why, question?, work_key}.
 * opts: onChanged() after any change; openPath(path); openChat(sessionId).
 */
function _card(c, kind, opts) {
  const fold = kind === 'fold';
  const card = el('div', `memory-review-row memory-conflict-row memory-conflict-card${fold ? ' memory-conflict-fold' : ''}`);
  if (fold) card.dataset.id = c.id; else { card.dataset.a = c.a.id; card.dataset.b = c.b.id; }
  const sides = el('div', 'memory-conflict-sides');
  const a = fold ? c.memory : c.a;
  const b = fold ? c.page : c.b;
  const chat = opts.openChat ? (sid) => opts.openChat(sid) : null;
  if (a) sides.append(infoSide(a, { onOpenChat: chat }));
  sides.append(el('span', 'memory-conflict-vs', 'vs'));
  if (b) sides.append(infoSide(b, { onOpenChat: chat }));
  card.append(sides);
  if (fold && c.why) card.append(el('div', 'memory-review-note', `Why: ${c.why}`));
  const fu = c.question?.followup;
  if (fu) card.append(el('div', 'memory-conflict-ask', `Outis asks: ${fu.text}`));

  const err = el('div', 'entity-q-error');
  err.setAttribute('role', 'alert');
  err.hidden = true;
  const work = el('div', 'entity-q-work');
  const busy = (on) => {
    card.classList.toggle('entity-q-busy', on);
    card.querySelectorAll('button, input').forEach(x => { x.disabled = on; });
  };
  const fail = (e) => {
    if (isStale(e)) { closeStale(card, e.message, { onClosed: () => opts.onChanged?.() }); return; }
    err.textContent = e.message || 'Could not save';
    err.hidden = false;
  };
  const settle = async (keep, label) => {
    err.hidden = true;
    busy(true);
    try {
      const out = fold
        ? await apiJson(`${API}/fold`, { body: { id: c.id, keep }, fallback: 'Could not save' })
        : await apiJson(`${API}/resolve`, { body: { a: c.a.id, b: c.b.id, keep }, fallback: 'Could not save' });
      _settled(label, out, opts.onChanged);
      await opts.onChanged?.();
      _changed();
    } catch (e) { fail(e); busy(false); }
  };
  const answer = async (body) => {
    err.hidden = true;
    busy(true);
    const stop = c.work_key ? trackWork(card, { key: c.work_key, slot: work }) : null;
    try {
      const out = await apiJson(`${API}/answer`, { body: { ...(fold ? { fold: c.id } : { a: c.a.id, b: c.b.id }), ...body },
        fallback: 'Could not save' });
      const changes = out?.exchange?.changes || [];
      if (out?.question?.status !== 'pending' || changes.length) {
        _settled(changes.length ? `Updated: ${changesText(changes)}`.slice(0, 200) : (out.note || 'Answered'), out, opts.onChanged);
      }
      await opts.onChanged?.();
      _changed();
    } catch (e) { fail(e); busy(false); } finally { stop?.(); }
  };

  const acts = el('div', 'memory-review-actions');
  if (fu?.options?.length) {
    for (const o of fu.options) acts.append(_button(o, () => answer({ option: o }), 'entity-q-option'));
  } else if (fold) {
    acts.append(_button('Page is right', () => settle('page', 'Memory moved to Trash')),
      _button('Add memory to page', () => settle('memory', 'Added to the page')),
      _button('Fold again later', () => settle('later', 'Left for the next fold')));
  } else {
    acts.append(_button('Keep newer', () => settle(c.a.label === 'Newer' ? 'a' : 'b', 'Kept the newer one')),
      _button('Keep older', () => settle(c.a.label === 'Newer' ? 'b' : 'a', 'Kept the older one')),
      _button('Both are true', () => settle('both', 'Both kept')),
      _button('Merge into one', () => answer({ option: 'Merge into one' })));
  }
  if (fold) acts.append(_button('Open page', () => opts.openPath?.(c.path)));
  card.append(acts);

  const form = el('form', 'entity-q-form');
  const input = el('input', 'styled-prompt-input entity-q-input');
  input.type = 'text';
  input.maxLength = 500;
  input.placeholder = fu ? 'Your answer' : (fold ? 'Or say what is right' : 'Or say what is right: both, with dates, neither...');
  input.setAttribute('aria-label', fu ? `Answer: ${fu.text}` : 'Say what is right');
  const send = el('button', 'memory-toolbar-btn project-primary', 'Answer');
  send.type = 'submit';
  form.append(input, send);
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const text = input.value.trim();
    if (!text) { input.focus(); return; }
    answer({ text });
  });
  input.addEventListener('keydown', (e) => e.stopPropagation());
  card.append(form, work, err);
  return card;
}

/** Conflict boxes into `host` (before anything already there). */
export function renderConflicts(host, { pairs = [], folds = [], box, onChanged, openPath, openChat } = {}) {
  const opts = { onChanged, openPath, openChat };
  const out = [];
  if (pairs.length) {
    const { box: b, head } = box('memory-conflicts', `Conflicting memories (${pairs.length})`);
    head.append(el('span', 'memory-review-note', 'Pick one, or say what is right in your own words'));
    for (const c of pairs) b.append(_card(c, 'pair', opts));
    out.push(b);
  }
  if (folds.length) {
    const { box: b } = box('memory-conflicts memory-fold-conflicts', `Memories that contradict a page (${folds.length})`);
    for (const c of folds) b.append(_card(c, 'fold', opts));
    out.push(b);
  }
  host.append(...out);
}

export default { renderConflicts };
