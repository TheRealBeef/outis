// proposed-change card. Plain text only (may be outside content). Save
// shown only after GET /api/drafts/{id} confirms pending, so a forged or stale payload never gets a working Save.

import { renderLineDiff, diffTruncated } from '../ui/widgets/lineDiff.js';
import { lastChatChild } from '../chat/tail.js';
import { isDocked, moveToSide, moveToChat, placeInDock, sideAvailable, wantsDock } from '../settings/wizards/previewDock.js';
import { subscribe as liveSubscribe, touches as liveTouches } from '../ui/live.js';
import { apiJson } from '../ui/boot/http.js';
import { isStale } from '../notify/decisionRow.js';
import { el, btn } from '../ui/widgets/dom.js';
import { iconEl, CONCEPT } from '../ui/widgets/icons.js';
import { clamp } from '../ui/widgets/placement.js';

const SKILL_EDITOR = '../skills/editor.js?v=20261027b9';

const API = '/api/drafts/';
const TYPE_ICON = {
  automations: CONCEPT.automations, skills: CONCEPT.skills, entities: CONCEPT.entities, tasks: CONCEPT.tasks,
  notes: CONCEPT.notes, leads: CONCEPT.lead, events: CONCEPT.calendar, documents: CONCEPT.documents,
};
const STATUS_LABEL = {
  pending: 'Not saved', saving: 'Saving', saved: 'Saved', discarded: 'Discarded', expired: 'Expired', failed: 'Failed',
};

const START_LABEL = { pending: 'Not started', saving: 'Starting', saved: 'Started' };

function _reasonInput(label) {
  const input = el('input', 'draft-card-input draft-card-reason');
  input.type = 'text';
  input.placeholder = label;
  input.setAttribute('aria-label', label);
  input.maxLength = 500;
  return input;
}

function _fieldRows(fields) {
  const list = el('dl', 'draft-card-fields');
  (fields || []).forEach(f => {
    list.appendChild(el('dt', 'draft-card-label', f.label));
    const dd = el('dd', 'draft-card-value');
    if (f.kind === 'long') {
      const pre = el('pre', 'draft-card-long', f.value);
      dd.appendChild(pre);
    } else {
      dd.textContent = String(f.value ?? '');
    }
    list.appendChild(dd);
  });
  return list;
}

function _changeRows(changes) {
  const list = el('dl', 'draft-card-fields draft-card-changes');
  (changes || []).forEach(c => {
    list.appendChild(el('dt', 'draft-card-label', c.label));
    const dd = el('dd', 'draft-card-value');
    if (c.kind === 'long') {
      dd.appendChild(renderLineDiff(String(c.before || ''), String(c.after || ''), { label: c.label + ' changes' }));
      if (diffTruncated(String(c.before || ''), String(c.after || ''))) {
        dd.appendChild(el('div', 'draft-card-note', 'Long change: only part of the diff is shown. Edit shows it all.'));
      }
    } else {
      const was = el('span', 'draft-card-before', c.before || '(none)');
      const now = el('span', 'draft-card-after', c.after || '(none)');
      dd.append(was, el('span', 'draft-card-arrow', ' → '), now);
    }
    list.appendChild(dd);
  });
  return list;
}

function _summary(d) {
  const label = d.label || 'automation';
  if (d.status === 'saved') {
    if (d.undone) return d.result_text || 'Saved, then undone.';
    if (d.starts) return d.result_text || 'Started.';
    if (d.route && d.result_text) return d.result_text;
    if (d.kind === 'delete') return 'Deleted the ' + label + '.';
    if (d.suggestion && d.result_text) return d.result_text;
    if (d.duplicate_of) return 'Already saved as ' + label + " '" + d.duplicate_of + "'; nothing new was created.";
    return d.kind === 'update' ? 'Saved the change.' : 'Saved as a new ' + label + '.';
  }
  if (d.status === 'discarded' && d.suggestion) return d.result_text || "Dismissed; it won't be suggested again.";
  if (d.status === 'discarded' && d.starts) return 'Discarded; nothing was started.';
  if (d.status === 'discarded') return d.review ? 'Skipped; not proposed again until it changes.' : 'Discarded; nothing was saved.';
  if (d.status === 'expired') return 'Expired; nothing was saved.';
  if (d.status === 'failed') return 'Not saved: ' + (d.result_text || 'the save was refused.');
  if (d.status === 'saving') return 'Saving…';
  return '';
}

function _isAutomation(d) {
  return !d.object_type || d.object_type === 'automations';
}

function _formValue(f, input) {
  if (f.kind === 'bool') return !!input.checked;
  return input.value;
}

/** Inline field form. `submit` gets changed fields only ({} if none). */
function _inlineForm(card, d, submit, saveLabel) {
  const old = card.querySelector('.draft-card-form');
  if (old) { old.querySelector('input,textarea,select')?.focus(); return; }
  const form = el('form', 'draft-card-form');
  const rows = [];
  (d.form || []).forEach((f, i) => {
    const id = 'draft-form-' + d.draft_id + '-' + i;
    const label = el('label', 'draft-card-label', f.label);
    label.htmlFor = id;
    let input;
    if (f.kind === 'long') {
      input = el('textarea', 'draft-card-input');
      input.rows = clamp(String(f.value ?? '').split('\n').length + 1, 3, 14);
      input.value = String(f.value ?? '');
    } else if (f.kind === 'bool') {
      input = el('input', 'draft-card-check');
      input.type = 'checkbox';
      input.checked = !!f.value;
    } else if (f.kind === 'select') {
      input = el('select', 'draft-card-input');
      (f.options || []).forEach(o => { const opt = el('option', '', o); opt.value = o; input.appendChild(opt); });
      input.value = String(f.value ?? '');
    } else {
      input = el('input', 'draft-card-input');
      input.type = 'text';
      input.value = String(f.value ?? '');
    }
    input.id = id;
    input.dataset.key = f.key;
    const row = el('div', 'draft-card-form-row');
    row.append(label, input);
    form.appendChild(row);
    rows.push([f, input]);
  });
  const actions = el('div', 'draft-card-actions');
  const save = btn(saveLabel || 'Save', 'memory-toolbar-btn draft-card-btn draft-card-save', () => {}, { span: true });
  save.type = 'submit';
  actions.append(save, btn('Cancel', 'memory-toolbar-btn draft-card-btn', () => form.remove(), { span: true }));
  form.appendChild(actions);
  form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const args = {};
    rows.forEach(([f, input]) => {
      const value = _formValue(f, input);
      if (f.kind === 'bool' ? value !== !!f.value : String(value) !== String(f.value ?? '')) args[f.key] = value;
    });
    submit(args, form);
  });
  const errorBox = card.querySelector('.draft-card-error');
  card.insertBefore(form, errorBox || null);
  rows[0]?.[1]?.focus();
}

async function _openSkillEditor(opts) {
  try {
    const mod = await import(SKILL_EDITOR);
    await mod.openSkillEditor(opts);
  } catch (e) {
    console.warn('skill editor failed', e);
  }
}

function _openHref(href) {
  const root = document.getElementById('chat-history') || document.body;
  const a = document.createElement('a');
  a.href = href;
  a.hidden = true;
  root.appendChild(a);
  a.click();
  a.remove();
}

async function _openEditor(card, d) {
  // Re-read first: stale or non-pending drafts don't open.
  let live;
  try {
    live = await apiJson(API + encodeURIComponent(d.draft_id));
  } catch (e) {
    _showError(card, e.message);
    return;
  }
  if (live.status !== 'pending' || (live.stale && _isAutomation(live))) {
    _fill(card, live, live.status === 'pending');
    _showError(card, live.stale ? 'The automation changed since this draft was made; discard it and ask again.'
      : 'This draft is already ' + live.status + '.');
    return;
  }
  if (live.object_type === 'skills') {
    const md = ((live.form || []).find(f => f.key === 'markdown') || {}).value || '';
    await _openSkillEditor({ draft: { draftId: live.draft_id, sessionId: live.session_id || '', markdown: md,
      digest: live.args_digest || '',
      name: live.kind === 'update' ? live.target_id : null } });
    return;
  }
  if (!_isAutomation(live)) {
    _inlineForm(card, live, (args) => _resolveCard(card, live, { decision: 'save', args }), live.save_label || 'Save');
    return;
  }
  try {
    const mod = await import('../automations/index.js?v=20261027b9');
    await mod.openAutomations(null, {
      draftForm: {
        seed: live.form_seed || {}, changes: live.form_changes || [], draftId: live.draft_id,
        sessionId: live.session_id || '', targetId: live.kind === 'update' ? live.target_id : null,
      },
    });
  } catch (e) {
    console.warn('draft edit failed', e);
  }
}

async function _openSuggestionEditor(card, d) {
  await _openEditor(card, d);
  if (card.closest('#review-updates-modal')) (await import('./reviewUpdates.js?v=20261027b9')).closeReviewUpdates();
}

async function _openSuggestionWizard(card, d) {
  if (window.chatWizard?.wizardHidden?.('automation')) { await _openSuggestionEditor(card, d); return; }
  try {
    const mod = await import('../automations/wizard.js');
    if (!(await mod.startAutomationWizard(d.wizard_text || d.title || '', { direct: true }))) return;
    window.needsYou?.closePopover?.();
    (await import('./reviewUpdates.js?v=20261027b9')).closeReviewUpdates();
  } catch (e) {
    _showError(card, e.message);
  }
}

async function _openSavedForm(d) {
  if (!d.result_id) return;
  try {
    const mod = await import('../automations/index.js?v=20261027b9');
    await mod.openAutomations(null, { draftForm: { seed: {}, changes: [], draftId: null, targetId: d.result_id } });
  } catch (e) {
    console.warn('draft edit failed', e);
  }
}

async function _openSaved(d) {
  if (!_isAutomation(d)) {
    if (d.object_type === 'skills' && d.result_id) await _openSkillEditor({ name: d.result_id });
    else if (d.open_href) _openHref(d.open_href);
    return;
  }
  if (!d.result_id) return;
  try {
    const mod = await import('../automations/index.js?v=20261027b9');
    await mod.openAutomations(d.result_id);
  } catch (_) {}
}

/**
 * Fill `card` for draft `d`. `confirmed`: server said pending; Save / Edit hidden until then.
 */
function _fill(card, d, confirmed = false) {
  const was = card.querySelector('.draft-card-reason');
  const typed = was ? { value: was.value, focused: document.activeElement === was } : null;
  card.innerHTML = '';
  card.dataset.status = d.status || 'pending';
  if (d.session_id) card.dataset.sessionId = d.session_id;
  const pending = d.status === 'pending';

  const notice = !!d.notice && d.status === 'saved';
  const head = el('div', 'draft-card-head');
  head.appendChild(iconEl(TYPE_ICON[d.object_type] || CONCEPT.automations, { size: 13 }));
  const deleted = d.status === 'saved' && d.kind === 'delete';
  head.appendChild(el('span', 'draft-card-title', deleted
    ? String(d.title || '').replace(/^Delete /, 'Deleted ')
    : (pending ? (d.wizard_preview ? 'Preview: ' : d.suggestion ? '' : 'Proposed: ') : (notice && !d.undone ? 'Saved: ' : '')) + (d.title || 'Proposed change')));
  head.appendChild(el('span', 'draft-card-chip draft-card-chip-' + (d.status || 'pending'),
    d.undone ? 'Undone' : (d.status === 'saved' && d.duplicate_of ? 'Already saved' : (d.suggestion && d.status === 'discarded' ? 'Dismissed' : (d.starts && START_LABEL[d.status]) || STATUS_LABEL[d.status] || d.status || ''))));
  card.appendChild(head);
  if (d.wizard_preview && (isDocked(card) || sideAvailable())) {
    const docked = isDocked(card);
    const side = el('button', 'memory-toolbar-btn draft-card-side-btn', docked ? 'Move to chat' : 'Move to side panel');
    side.type = 'button';
    side.title = docked ? 'Show the preview in the chat' : 'Show the preview in a side panel';
    side.addEventListener('click', () => { if (isDocked(card)) moveToChat(card); else moveToSide(card); _fill(card, d, confirmed); });
    head.appendChild(side);
  }

  if (!pending) {
    if (notice && !d.undone) {
      if (d.kind === 'update' && (d.changes || []).length) card.appendChild(_changeRows(d.changes));
      else card.appendChild(_fieldRows(d.fields));
    } else {
      card.appendChild(el('div', 'draft-card-summary', _summary(d)));
    }
    const actions = el('div', 'draft-card-actions');
    if (d.status === 'saved' && d.result_id && !d.undone && d.kind !== 'delete') {
      actions.appendChild(btn('Open', 'memory-toolbar-btn draft-card-btn', () => _openSaved(d), { span: true }));
      if (notice && _isAutomation(d)) actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', () => _openSavedForm(d), { span: true }));
      else if (d.object_type === 'skills') actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', () => _openSkillEditor({ name: d.result_id }), { span: true }));
      else if (d.amend && d.undo_available && (d.form || []).length) {
        actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', () => _inlineForm(card, d, async (args, form) => {
          if (!Object.keys(args).length) { form.remove(); return; }
          try {
            const next = await apiJson(API + encodeURIComponent(d.draft_id) + '/amend', { body: { session_id: _sessionOf(card, d), args } });
            _fill(card, next);
          } catch (e) {
            _showError(card, e.message);
          }
        }, 'Save'), { span: true }));
      }
    }
    if (d.undo_available) {
      actions.appendChild(btn('Undo', 'memory-toolbar-btn draft-card-btn', async (ev) => {
        const b = ev.currentTarget;
        b.disabled = true;
        try {
          const next = await apiJson(API + encodeURIComponent(d.draft_id) + '/undo', { body: { session_id: _sessionOf(card, d) } });
          _fill(card, next);
        } catch (e) {
          b.disabled = false;
          _showError(card, e.message);
        }
      }, { span: true }));
    }
    if (actions.childNodes.length) card.appendChild(actions);
    card.appendChild(el('div', 'draft-card-error', ''));
    return;
  }

  if (d.untrusted_seen) {
    const banner = el('div', 'draft-card-banner');
    banner.setAttribute('role', 'note');
    banner.appendChild(iconEl(CONCEPT.warning, { size: 12 }));
    banner.appendChild(el('span', '', d.untrusted_note || ('Outside content was read in this ' + (d.chat_marked ? 'chat' : 'turn')
      + ', so this change asks first; check every field.')));
    card.appendChild(banner);
  }
  if ((d.review || d.user_action) && (d.reasons || []).length) {
    const why = el('ul', 'draft-card-reasons');
    d.reasons.forEach(r => why.appendChild(el('li', 'draft-card-note', r)));
    card.appendChild(why);
  }
  if (d.review && (d.family_effects || []).length) {
    const fx = el('div', 'draft-card-banner draft-card-effects');
    fx.setAttribute('role', 'note');
    fx.appendChild(iconEl(CONCEPT.warning, { size: 12 }));
    const list = el('ul', 'draft-card-reasons');
    d.family_effects.forEach(f => list.appendChild(el('li', '',
      (f.label || f.id) + (f.added ? ' (new)' : '') + ': ' + (f.note || 'can change things'))));
    fx.appendChild(list);
    card.appendChild(fx);
  }
  if (d.kind === 'update' && (d.changes || []).length) card.appendChild(_changeRows(d.changes));
  else card.appendChild(_fieldRows(d.fields));
  if (d.wizard_preview) {
    card.appendChild(el('div', 'draft-card-note draft-card-wizard-note',
      'Live preview: it updates as you answer. When it looks right, Save (or Edit first).'));
  }
  if (d.plan_text) {
    const det = el('details', 'draft-card-plan');
    det.appendChild(el('summary', '', 'What the server checked'));
    det.appendChild(el('pre', 'draft-card-long', d.plan_text));
    card.appendChild(det);
  }

  const error = el('div', 'draft-card-error', '');
  error.setAttribute('role', 'alert');
  const actions = el('div', 'draft-card-actions');
  const resolve = (body) => _resolveCard(card, d, body);
  const label = d.label || 'automation';
  const live = confirmed && !d.stale;
  const docConflict = confirmed && d.stale && d.object_type === 'documents' && d.kind === 'update';
  if (docConflict) {
    card.appendChild(el('div', 'draft-card-note',
      'The document changed since this card was made. Save as a new version keeps both in its history, or discard it.'));
    actions.appendChild(btn('Save as new version', 'memory-toolbar-btn draft-card-btn draft-card-save', () => resolve({ decision: 'save', on_conflict: 'new_version' }), { span: true }));
  } else if (d.stale) {
    card.appendChild(el('div', 'draft-card-note',
      'The ' + label + ' changed since this draft was made; Save is off. Discard it and ask again.'));
  }
  const canEdit = _isAutomation(d) || (d.form || []).length > 0;
  if (live && d.suggestion) {
    actions.appendChild(btn(d.save_label || 'Create', 'memory-toolbar-btn draft-card-btn draft-card-save', () => _openSuggestionEditor(card, d), { span: true }));
    actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', () => _openSuggestionWizard(card, d), { span: true }));
  } else {
    if (live) actions.appendChild(btn(d.save_label || (d.kind === 'delete' ? 'Delete' : 'Save'), 'memory-toolbar-btn draft-card-btn draft-card-save', () => resolve({ decision: 'save' }), { span: true }));
    if (live && d.editable !== false && canEdit) actions.appendChild(btn('Edit', 'memory-toolbar-btn draft-card-btn', () => _openEditor(card, d), { span: true }));
  }
  const reason = (d.review || d.user_action) ? null : _reasonInput('Reason, sent with Discard (optional)');
  actions.appendChild(btn(d.suggestion ? 'Dismiss' : d.review ? 'Skip' : 'Discard', 'memory-toolbar-btn draft-card-btn draft-card-discard', () => resolve(reason && reason.value.trim() ? { decision: 'discard', reason: reason.value.trim() } : { decision: 'discard' }), { span: true }));
  if (reason) {
    actions.appendChild(reason);
    if (typed?.value) reason.value = typed.value;
    if (typed?.focused) queueMicrotask(() => { try { reason.focus({ preventScroll: true }); } catch (_) {} });
  }
  card.appendChild(actions);
  if (!live || d.review || d.user_action || d.starts) {
    card.appendChild(error);
    return;
  }

  const more = el('details', 'draft-card-more');
  more.appendChild(el('summary', '', "Save and don't ask again…"));
  const moreRow = el('div', 'draft-card-actions');
  moreRow.appendChild(btn('In this chat', 'memory-toolbar-btn draft-card-btn', () => resolve({ decision: 'save', remember: 'chat' }), { span: true }));
  moreRow.appendChild(btn(d.kind === 'create' ? 'For the new ' + label : 'For this ' + label, 'memory-toolbar-btn draft-card-btn', () => resolve({ decision: 'save', remember: 'object' }), { span: true }));
  more.appendChild(moreRow);
  card.appendChild(more);
  card.appendChild(error);
}

async function _resolveCard(card, d, body) {
  card.querySelectorAll('button').forEach(b => { b.disabled = true; });
  _showError(card, '');
  try {
    const seen = body.decision === 'save' ? { card_digest: d.args_digest || '' } : {};
    const next = await apiJson(API + encodeURIComponent(d.draft_id) + '/resolve', { body:
      Object.assign({ session_id: _sessionOf(card, d), resume: 'client' }, seen, body) });
    _fill(card, next, next.status === 'pending');
    if (next.error) _showError(card, next.error);
    window.dispatchEvent(new Event('outis:needs-you-refresh'));
    if (['saved', 'discarded', 'failed'].includes(next.status) && !next.review && !next.notice && !next.user_action) {
      document.dispatchEvent(new CustomEvent('outis:card-resume',
        { detail: { kind: 'draft', id: d.draft_id, session_id: _sessionOf(card, d) } }));
    }
  } catch (e) {
    card.querySelectorAll('button').forEach(b => { b.disabled = false; });
    _showError(card, e.message);
    if (isStale(e)) window.dispatchEvent(new Event('outis:needs-you-refresh'));
    if (e.status === 409 || e.status === 404 || e.status === 403) refreshDraftCard(card, e.message);
  }
}

function _sessionOf(card, d) {
  return (d && d.session_id) || card.dataset.sessionId || '';
}

function _showError(card, message) {
  const box = card.querySelector('.draft-card-error');
  if (!box) return;
  box.textContent = message || '';
  box.hidden = !message;
}

/** Re-read live status and re-render; this read enables Save. `message`: error to show. */
export async function refreshDraftCard(card, message) {
  const id = card && card.dataset.draftId;
  if (!id) return;
  try {
    const d = await apiJson(API + encodeURIComponent(id));
    _fill(card, d, d.status === 'pending');
    if (message) _showError(card, message);
  } catch (e) {
    if (e.status === 404) {
      card.dataset.status = 'missing';
      const box = card.querySelector('.draft-card-actions');
      if (box) box.remove();
    }
  }
}

function _existing(root, id) {
  return [...root.querySelectorAll('.draft-card')].find(c => c.dataset.draftId === id) || null;
}

/**
 * Render or update card for `draft` at end of `opts.root` (default #chat-history).
 * Server tool-event payloads only; never parsed from assistant text.
 */
export function renderDraftCard(draft, opts = {}) {
  const d = draft || {};
  const root = opts.root || document.getElementById('chat-history');
  if (!root || typeof d.draft_id !== 'string' || !/^d_[A-Za-z0-9_-]{6,}$/.test(d.draft_id)) return null;
  let card = _existing(root, d.draft_id);
  if (d.wizard_preview) {
    const copies = [...document.querySelectorAll('.draft-card')].filter(c => c.dataset.draftId === d.draft_id);
    card = card || copies.find(isDocked) || null;
    copies.forEach((c) => { if (c !== card) c.remove(); });
    if (card && wantsDock()) { if (!isDocked(card)) placeInDock(card, d.session_id); }
    else if (card && card.parentNode !== root) { root.appendChild(card); }
    else if (card && card !== lastChatChild(root)) root.appendChild(card);
  }
  if (!card) {
    card = el('div', 'ask-user-card draft-card');
    card.setAttribute('role', 'group');
    card.setAttribute('aria-label', 'Proposed change');
    card.dataset.draftId = d.draft_id;
    if (d.wizard_preview && wantsDock()) placeInDock(card, d.session_id);
    else root.appendChild(card);
  }
  card.classList.toggle('draft-card-wizard', !!d.wizard_preview);
  _fill(card, d, false);
  if (opts.refresh !== false) refreshDraftCard(card);
  return card;
}

/** Update shown card from resolved payload. */
export function updateDraftCard(draft) {
  const d = draft || {};
  if (typeof d.draft_id !== 'string') return;
  document.querySelectorAll('.draft-card').forEach(card => {
    if (card.dataset.draftId === d.draft_id) {
      if (d.status === 'pending') refreshDraftCard(card);
      else _fill(card, d);
    }
  });
}

window.addEventListener('outis:draft-resolved', (ev) => updateDraftCard(ev.detail));

liveSubscribe('needs_you', (ping) => {
  document.querySelectorAll('.draft-card[data-status="pending"]').forEach((card) => {
    if (card.querySelector('.draft-card-btn:disabled')) return;
    if (ping.resync || liveTouches(ping, card.dataset.draftId)) refreshDraftCard(card);
  });
});
window.addEventListener('outis:draft-refresh', (ev) => {
  const id = ev.detail && ev.detail.draft_id;
  document.querySelectorAll('.draft-card').forEach(card => {
    if (card.dataset.draftId === id) refreshDraftCard(card);
  });
});

export default { renderDraftCard, updateDraftCard, refreshDraftCard };
