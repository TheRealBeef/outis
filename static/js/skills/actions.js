import { renderDraftCard } from '../agent/draftCard.js?v=20261027b9';
import { branchPoint } from '../chat/branch.js';
import { styledDialog, showToast, undoToastFor } from '../ui/widgets/ui.js?v=20261027b9';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const API = '/api/skills';


function _sid() {
  return window.sessionModule?.getCurrentSessionId?.() || '';
}

function _post(path, body) {
  return apiJson(API + path, { body: body || {} });
}

function _showCard(draft, root) {
  const card = renderDraftCard(draft, root ? { root } : {});
  card?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
  window.dispatchEvent(new Event('outis:needs-you-refresh'));
  return card;
}

/** Save as skill: draft from exchange `msgEl` answers (null: latest). */
export async function saveAsSkill(msgEl, { focus = '', sid = _sid() } = {}) {
  if (!sid) { showToast('Open a chat first'); return null; }
  showToast('Drafting a skill from this answer…', { duration: 4000 });
  try {
    const { draft } = await _post('/actions/learn', { session_id: sid, focus, ...(msgEl ? branchPoint(msgEl) : {}) });
    return _showCard(draft);
  } catch (err) {
    showToast('No skill drafted: ' + err.message);
    return null;
  }
}

/** Update skill: run review for `name` (picked if absent). */
export async function updateSkill(msgEl, { name = '', focus = '', sid = _sid() } = {}) {
  if (!sid) { showToast('Open a chat first'); return null; }
  const point = msgEl ? branchPoint(msgEl) : {};
  if (!name) {
    const pick = await pickSkill(sid, point, focus);
    if (!pick) return null;
    ({ name, focus } = pick);
  }
  showToast(`Reviewing ${name}…`, { duration: 4000 });
  try {
    const out = await _post('/actions/refine', { session_id: sid, name, focus, ...point });
    if (out.unchanged) { showToast(out.unchanged, { duration: 6000 }); return null; }
    return _showCard(out.draft);
  } catch (err) {
    showToast('No update proposed: ' + err.message);
    return null;
  }
}

/** "Update which skill?" picker: {name, focus} or null. */
export async function pickSkill(sid, point = {}, focus = '') {
  let data;
  try {
    data = await _post('/actions/skills', { session_id: sid, ...point });
  } catch (err) {
    showToast(err.message);
    return null;
  }
  const skills = data.skills || [];
  if (!skills.length) { showToast('You have no skills of your own yet; use Save as skill.'); return null; }
  const dlg = styledDialog({
    id: 'skill-action-picker', title: 'Update which skill?', className: 'chat-picker-box',
    classes: { overlay: 'modal chat-picker' },
    body: '<div class="chat-picker-hint">The review reads this answer and proposes changes as a card; nothing is saved until you Save.</div>'
      + '<input type="text" class="styled-prompt-input chat-picker-query skill-pick-focus" autocomplete="off" maxlength="300" placeholder="What to fix (optional)" aria-label="What to fix (optional)" />'
      + '<input type="text" class="styled-prompt-input chat-picker-query skill-pick-query" autocomplete="off" placeholder="Search skills..." aria-label="Search skills" />'
      + '<div class="chat-picker-results" role="listbox" aria-label="Skills"></div>',
    buttons: [{ label: 'Cancel', value: null, className: 'chat-picker-cancel' }],
    focus: '.skill-pick-query',
  });
  const { overlay } = dlg;
  const focusIn = overlay.querySelector('.skill-pick-focus');
  const query = overlay.querySelector('.skill-pick-query');
  const list = overlay.querySelector('.chat-picker-results');
  focusIn.value = focus || '';
  let rows = [];
  let sel = 0;
  const draw = () => {
    const q = query.value.trim().toLowerCase();
    rows = skills.filter(s => !q || s.name.toLowerCase().includes(q) || (s.description || '').toLowerCase().includes(q));
    const used = rows.filter(s => s.used);
    const rest = rows.filter(s => !s.used);
    rows = [...used, ...rest];
    let html = '';
    let i = 0;
    for (const [label, items] of [['Used in this answer', used], [used.length ? 'Your other skills' : 'Your skills', rest]]) {
      if (!items.length) continue;
      html += `<div class="chat-picker-group" role="presentation">${_esc(label)}</div>`;
      for (const s of items) {
        html += `<div class="chat-picker-row slash-ac-row" role="option" data-idx="${i++}">`
          + `<span class="slash-ac-token">${_esc(s.name)}</span>`
          + `<span class="slash-ac-help">${_esc(s.status === 'draft' ? 'draft' : (s.description || ''))}</span></div>`;
      }
    }
    list.innerHTML = html || '<div class="slash-ac-empty">No skill matches.</div>';
    sel = Math.min(sel, Math.max(0, rows.length - 1));
    mark();
  };
  const mark = () => {
    list.querySelectorAll('.chat-picker-row').forEach((el) => {
      const on = Number(el.dataset.idx) === sel;
      el.classList.toggle('slash-ac-row-sel', on);
      el.setAttribute('aria-selected', String(on));
      if (on) el.scrollIntoView?.({ block: 'nearest' });
    });
  };
  const choose = (s) => { if (s) dlg.close({ name: s.name, focus: focusIn.value.trim() }); };
  list.addEventListener('click', (e) => {
    const row = e.target.closest('.chat-picker-row');
    if (row) choose(rows[Number(row.dataset.idx)]);
  });
  const onKey = (e) => {
    if (e.key === 'Enter') { e.preventDefault(); choose(rows[sel]); return; }
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && rows.length) {
      e.preventDefault();
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length;
      mark();
    }
  };
  query.addEventListener('input', () => { sel = 0; draw(); });
  query.addEventListener('keydown', onKey);
  focusIn.addEventListener('keydown', onKey);
  draw();
  return dlg.done;
}

/** Make skill (a wiki page with steps): draft card into `host`. */
export async function makeSkillFromPage(path, host) {
  try {
    const { draft } = await _post('/from-page', { path });
    return _showCard(draft, host);
  } catch (err) {
    showToast('No skill made: ' + err.message);
    return null;
  }
}

// ── merge suggestions ───────────────────────────────────────────

function _mergeCard(s, onDone) {
  const card = document.createElement('div');
  card.className = 'ask-user-card draft-card skill-merge-card';
  card.setAttribute('role', 'group');
  card.setAttribute('aria-label', 'Merge suggestion');
  let undoing = null;
  const undo = (job) => {
    undoing ||= _post('/merge-suggestions/undo', { job })
      .then(() => { fill('undone'); onDone?.(); })
      .catch((e) => { undoing = null; throw e; });
    return undoing;
  };
  const fill = (state, job) => {
    const names = s.skills.map(k => k.name);
    card.innerHTML = `<div class="draft-card-head"><span class="draft-card-title"></span>`
      + `<span class="draft-card-chip draft-card-chip-${state === 'merged' ? 'saved' : 'pending'}"></span></div>`
      + '<ul class="draft-card-reasons"></ul><div class="draft-card-actions"></div>'
      + '<div class="draft-card-error" role="alert" hidden></div>';
    card.querySelector('.draft-card-title').textContent = state === 'merged'
      ? `Merged into ${s.keeper}: ${s.others.join(', ')}`
      : `Merge ${names.join(', ')} into ${s.keeper}`;
    card.querySelector('.draft-card-chip').textContent = state === 'merged' ? 'Merged' : state === 'undone' ? 'Undone' : 'Suggestion';
    const why = card.querySelector('.draft-card-reasons');
    if (state === 'open') {
      for (const k of s.skills) {
        const li = document.createElement('li');
        li.className = 'draft-card-note';
        li.textContent = `${k.name} (${k.status}${k.uses ? `, used ${k.uses}x` : ''}${k.from_outside ? ', from outside' : ''}): ${k.description}`;
        why.appendChild(li);
      }
      if (s.reason) {
        const r = document.createElement('li');
        r.className = 'draft-card-note';
        r.textContent = `Why: ${s.reason}`;
        why.appendChild(r);
      }
      const li = document.createElement('li');
      li.className = 'draft-card-note';
      li.textContent = `Keeps ${s.keeper}'s text, adds the others' steps and checks, moves them to Trash.`;
      why.appendChild(li);
    }
    const actions = card.querySelector('.draft-card-actions');
    const err = card.querySelector('.draft-card-error');
    const btn = (label, cls, fn) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'memory-toolbar-btn' + (cls ? ' ' + cls : '');
      b.textContent = label;
      b.addEventListener('click', async () => {
        actions.querySelectorAll('button').forEach(x => { x.disabled = true; });
        err.hidden = true;
        try { await fn(); } catch (e) {
          actions.querySelectorAll('button').forEach(x => { x.disabled = false; });
          err.textContent = e.message;
          err.hidden = false;
        }
      });
      actions.appendChild(b);
    };
    if (state === 'open') {
      btn('Merge', 'draft-card-save', async () => {
        const out = await _post('/merge-suggestions/apply', { key: s.key });
        fill('merged', out.job);
        onDone?.();
        undoToastFor(`Merged into ${out.keeper}`, () => _undoMerge(() => undo(out.job)));
      });
      btn('Skip', 'draft-card-discard', async () => {
        await _post('/merge-suggestions/skip', { key: s.key });
        card.remove();
      });
    } else if (state === 'merged' && job) {
      btn('Undo', '', () => undo(job));
    }
  };
  fill('open');
  return card;
}

async function _undoMerge(run) {
  try {
    await run();
    showToast('Merge undone');
  } catch (err) {
    showToast('Undo failed: ' + err.message);
  }
}

/** Fill `host` with merge suggestions (empty when none). */
export async function renderMergeSuggestions(host, { onDone } = {}) {
  if (!host) return 0;
  let list = [];
  let note = '';
  try {
    const res = await fetch(API + '/merge-suggestions', { credentials: 'same-origin' });
    if (res.ok) {
      const data = await res.json();
      list = data.suggestions || [];
      note = data.note || '';
    }
  } catch (_) { /* none */ }
  host.replaceChildren();
  if (!list.length) { host.hidden = true; return 0; }
  host.hidden = false;
  const head = document.createElement('div');
  head.className = 'draft-card-note';
  head.textContent = (list.length === 1 ? 'These skills look alike' : `${list.length} groups of skills look alike`)
    + (note ? ` (${note}):` : ':');
  host.appendChild(head);
  list.forEach(s => host.appendChild(_mergeCard(s, onDone)));
  return list.length;
}

export default { saveAsSkill, updateSkill, pickSkill, makeSkillFromPage, renderMergeSuggestions };
