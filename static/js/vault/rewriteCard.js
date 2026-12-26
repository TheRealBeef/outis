import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';

export const REPROPOSE_TEXT = 'The page changed since your rewrite proposal. Read it again and propose the rewrite again.';
const STATUS = { loading: 'Loading', waiting: 'Waiting for you', applied: 'Applied', discarded: 'Discarded', edited: 'In the editor',
  undone: 'Undone', replaced: 'Replaced by a newer proposal', gone: 'Closed: the page is gone' };
const CHOICE_LABEL = { keep: 'Keep', earlier: 'Under Earlier', drop: 'Drop' };
const CHOICE_TIP = { keep: 'Put it back at the end of the new text', earlier: 'Put it under an "Earlier" note',
  drop: 'Leave it out: it is no longer true or not needed' };

function _call(id, act, body) {
  const url = `${window.location.origin}/api/vault/rewrites/${encodeURIComponent(id)}${act ? '/' + act : ''}`;
  return apiJson(url, act ? { method: 'POST', body: body || {} } : {});
}

/** Card line for the reviewer / approval state. */
export function reviewText(v) {
  const r = (v && v.review) || {};
  if (v.status === 'applied') {
    if (r.by === 'user') return 'Applied by you.';
    return r.action === 'applied' ? `Applied by auto-review: ${r.why || 'approved'}` : 'Applied.';
  }
  if (v.status === 'loading') return '';
  if (v.status !== 'waiting') return STATUS[v.status] || v.status;
  if (r.action === 'held') return `Auto-review held it for you: ${r.why || 'no clear verdict'}`;
  return 'Nothing is written until you decide.';
}

function _paint(card, v) {
  card.dataset.status = v.status;
  card.replaceChildren();
  const head = el('div', 'draft-card-head');
  head.innerHTML = icon('file-pen', { size: 14 });
  head.append(el('span', 'draft-card-title', `Rewrite of ${v.title || v.path}`),
    el('span', `draft-card-chip${v.status === 'applied' ? ' draft-card-chip-saved' : ''}`, STATUS[v.status] || v.status));
  card.append(head);
  if (v.reason) card.append(el('div', 'draft-card-summary wiki-rewrite-reason', `Why: ${v.reason}`));
  if (v.status !== 'loading') card.append(el('div', 'draft-card-summary wiki-rewrite-review', reviewText(v)));
  if (v.untrusted) {
    const b = el('div', 'draft-card-banner');
    b.innerHTML = icon('shield-alert', { size: 12 });
    b.append(el('span', '', 'Made after reading outside content; check the text.'));
    card.append(b);
  }
  if (v.status === 'waiting' && v.stale) {
    const b = el('div', 'draft-card-banner wiki-rewrite-stale');
    b.innerHTML = icon('circle-alert', { size: 12 });
    b.append(el('span', '', v.gone ? 'The page is gone.' : 'The page changed since; re-propose.'));
    if (!v.gone) b.append(btn('Ask to re-propose', 'memory-toolbar-btn draft-card-btn', null, { icon: 'refresh-cw', iconSize: 12, attrs: { 'data-act': 'repropose' }, span: true }));
    card.append(b);
  }
  if (['waiting', 'applied', 'undone'].includes(v.status)) {
    const fold = el('details', 'draft-card-more wiki-rewrite-diff');
    fold.open = v.status === 'waiting';
    fold.append(el('summary', '', `Changes to ${v.path}`));
    fold.append(renderLineDiff(v.old || '', v.new || '', { label: `Rewrite of ${v.title || v.path}` }));
    card.append(fold);
  }
  const missing = v.missing || [];
  if (missing.length && !['discarded', 'replaced', 'gone'].includes(v.status)) {
    const box = el('div', 'wiki-rewrite-facts');
    box.append(el('div', 'draft-card-label', 'These facts are no longer in the new text:'));
    const list = el('ul', 'wiki-rewrite-fact-list');
    for (const m of missing) {
      const li = el('li', 'wiki-rewrite-fact');
      li.dataset.index = String(m.i);
      li.append(el('span', 'wiki-rewrite-fact-text', m.text));
      const acts = el('span', 'wiki-rewrite-fact-acts');
      if (v.status === 'waiting') {
        acts.setAttribute('role', 'group');
        acts.setAttribute('aria-label', `What to do with: ${m.text}`);
        for (const c of ['keep', 'earlier', 'drop']) {
          const b = btn(CHOICE_LABEL[c], 'memory-toolbar-btn draft-card-btn wiki-rewrite-choice', null, { title: CHOICE_TIP[c], attrs: { 'data-act': 'choice' }, span: true });
          b.dataset.choice = c;
          b.setAttribute('aria-pressed', m.choice === c ? 'true' : 'false');
          acts.append(b);
        }
      } else if (v.status === 'applied') {
        if (m.put_back) {
          acts.append(el('span', 'draft-card-note', m.choice === 'earlier' ? 'Put back under Earlier' : 'Put back'));
          acts.append(btn('Undo', 'memory-toolbar-btn draft-card-btn', null, { icon: 'undo-2', iconSize: 12, attrs: { 'data-act': 'undo_put' }, span: true }));
        } else if (m.choice === 'keep' || m.choice === 'earlier') {
          acts.append(el('span', 'draft-card-note', m.choice === 'keep' ? 'Kept' : 'Kept under Earlier'));
        } else {
          acts.append(btn('Put it back', 'memory-toolbar-btn draft-card-btn', null, { title: CHOICE_TIP.keep, icon: 'corner-down-left', iconSize: 12, attrs: { 'data-act': 'put_back' }, span: true }));
          const e = btn('Under Earlier', 'memory-toolbar-btn draft-card-btn', null, { title: CHOICE_TIP.earlier, attrs: { 'data-act': 'put_back' }, span: true });
          e.dataset.where = 'earlier';
          acts.append(e);
        }
      } else if (m.choice) {
        acts.append(el('span', 'draft-card-note', CHOICE_LABEL[m.choice] || m.choice));
      }
      li.append(acts);
      list.append(li);
    }
    box.append(list);
    card.append(box);
  }
  const actions = el('div', 'draft-card-actions');
  if (v.status === 'waiting') {
    const apply = btn('Apply', 'memory-toolbar-btn draft-card-btn draft-card-save', null, { icon: 'check', iconSize: 12, attrs: { 'data-act': 'apply' }, span: true });
    if (v.stale) apply.disabled = true;
    actions.append(apply, btn('Edit', 'memory-toolbar-btn draft-card-btn', null, { title: 'Open the text in the wiki editor as an unsaved draft', icon: 'pencil', iconSize: 12, attrs: { 'data-act': 'edit' }, span: true }),
      btn('Discard', 'memory-toolbar-btn draft-card-btn', null, { icon: 'x', iconSize: 12, attrs: { 'data-act': 'discard' }, span: true }));
  } else if (v.can_undo) {
    actions.append(btn('Undo', 'memory-toolbar-btn draft-card-btn', null, { title: 'Put the page back as it was', icon: 'undo-2', iconSize: 12, attrs: { 'data-act': 'undo' }, span: true }));
  }
  if (!['discarded', 'replaced', 'loading', 'gone'].includes(v.status)) {
    actions.append(btn('Open page', 'memory-toolbar-btn draft-card-btn', null, { icon: 'book-open-text', iconSize: 12, attrs: { 'data-act': 'open' }, span: true }));
  }
  if (actions.childElementCount) card.append(actions);
  const err = el('div', 'draft-card-error');
  err.setAttribute('role', 'alert');
  card.append(err);
}

function _error(card, text) {
  const err = card.querySelector('.draft-card-error');
  if (err) err.textContent = text || '';
}

async function _act(card, b) {
  const id = card.dataset.rewriteId;
  const v = card._view || {};
  const act = b.dataset.act;
  const li = b.closest('.wiki-rewrite-fact');
  const index = li ? Number(li.dataset.index) : undefined;
  if (act === 'open') {
    const m = await import('../ui/boot/lazyModules.js');
    m.libraryModule.openPage(v.path, v.page_id);
    return;
  }
  if (act === 'repropose') {
    window.chatModule?.sendKeepingDraft?.(REPROPOSE_TEXT);
    return;
  }
  card.querySelectorAll('button').forEach(x => { x.disabled = true; });
  try {
    let out;
    if (act === 'choice') out = await _call(id, 'choice', { index, choice: b.dataset.choice });
    else if (act === 'put_back') out = await _call(id, 'put_back', { index, where: b.dataset.where || 'keep' });
    else if (act === 'undo_put') out = await _call(id, 'undo_put', { index });
    else out = await _call(id, act, {});
    card._view = out;
    _paint(card, out);
    if (act === 'edit' && typeof out.draft === 'string') {
      const m = await import('../ui/boot/lazyModules.js');
      m.libraryModule.openPage(out.path, out.page_id, { rewriteDraft: { id, body: out.draft } });
    }
    if (act === 'undo' && out.conflicts) _error(card, `Undone, except ${out.conflicts} page${out.conflicts > 1 ? 's' : ''} changed since`);
    window.dispatchEvent(new CustomEvent('outis:wiki-rewrite', { detail: { id, status: out.status } }));
  } catch (e) {
    const d = e.data || {};
    if (d.conflict || Array.isArray(d.open)) {
      try { card._view = await _call(id); _paint(card, card._view); } catch (_) { /* keep old */ }
    } else {
      card.querySelectorAll('button').forEach(x => { x.disabled = false; });
    }
    if (Array.isArray(d.open)) d.open.forEach(i => card.querySelector(`.wiki-rewrite-fact[data-index="${i}"]`)?.classList.add('wiki-rewrite-fact-open'));
    _error(card, e.message || 'Could not do that');
  }
}

/** Render (or refresh) the card for `ref` in `root`; returns the card element. */
export function renderRewriteCard(root, ref) {
  const r = ref || {};
  if (!root || typeof r.id !== 'string' || !/^rw-[0-9a-f]{6,32}$/.test(r.id)) return null;
  let card = [...root.querySelectorAll('.wiki-rewrite-card')].find(c => c.dataset.rewriteId === r.id);
  if (!card) {
    card = el('div', 'ask-user-card draft-card wiki-rewrite-card');
    card.setAttribute('role', 'group');
    card.setAttribute('aria-label', `Page rewrite ${r.title || r.path || ''}`);
    card.dataset.rewriteId = r.id;
    card.addEventListener('click', (e) => {
      const b = e.target.closest('button[data-act]');
      if (b && card.contains(b) && !b.disabled) _act(card, b);
    });
    _paint(card, { id: r.id, path: r.path || '', title: r.title || '', status: 'loading', missing: [], review: {} });
    root.appendChild(card);
  }
  _call(r.id).then((v) => { card._view = v; _paint(card, v); })
    .catch((e) => _error(card, e.status === 404 ? 'This rewrite card is gone.' : (e.message || 'Could not load')));
  return card;
}

export default { renderRewriteCard, reviewText, REPROPOSE_TEXT };
