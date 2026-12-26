import { apiJson } from '../ui/boot/http.js';
import { el, btn } from '../ui/widgets/dom.js';
import { iconEl, CONCEPT } from '../ui/widgets/icons.js';

const STATE_ICON = { met: 'check', open: 'circle', failed: CONCEPT.warning, waived: 'handshake' };
const STATE_LABEL = { met: 'met', open: 'not checked yet', failed: 'not met', waived: 'waived by the user' };
const SETTLED = new Set(['met', 'waived']);

function _announce(plan) {
  if (plan && typeof plan.id === 'string') window.dispatchEvent(new CustomEvent('outis:plan', { detail: plan }));
}

async function _call(p, body) {
  try {
    const data = await apiJson('/api/plans/' + encodeURIComponent(p.id) + '/acceptance', { method: 'POST', body });
    _announce(data.plan);
  } catch (e) {
    window.uiModule?.showToast?.(e.message);
  }
}

function _iconBtn(label, name, onClick) {
  return btn('', 'memory-toolbar-btn plan-edit-icon plan-note-btn', onClick, { title: label, icon: name, iconSize: 12 });
}

/** Inline text editor in place of `host`'s text; Enter saves, Escape cancels. */
function _editInline(host, text, onSave) {
  const input = el('input', 'draft-card-input plan-acceptance-input');
  input.type = 'text';
  input.value = text || '';
  input.maxLength = 300;
  host.replaceChildren(input);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); const v = input.value.trim(); if (v) onSave(v); }
    if (e.key === 'Escape') {
      e.preventDefault(); e.stopPropagation();
      if (text) host.replaceChildren(document.createTextNode(text)); else host.remove();
    }
  });
  setTimeout(() => input.focus(), 0);
}

/** Summary like "2 of 5 met" (+ ", 1 waived"; '' without points). */
export function acceptanceSummary(p) {
  const items = (p && p.acceptance) || [];
  if (!items.length) return '';
  const waived = items.filter(i => i.state === 'waived').length;
  return `${items.filter(i => i.state === 'met').length} of ${items.length} met` + (waived ? `, ${waived} waived` : '');
}

/** Acceptance block or null when the plan has no points and is not editable. */
export function acceptanceBlock(p, { editable = false } = {}) {
  const items = (p && p.acceptance) || [];
  if (!items.length && !editable) return null;
  const box = el('div', 'plan-card-section plan-acceptance');
  const head = el('div', 'plan-notes-head');
  head.appendChild(el('span', 'draft-card-label', 'Acceptance'));
  const sum = acceptanceSummary(p);
  if (sum) head.appendChild(el('span', 'plan-note-meta', sum));
  box.appendChild(head);
  const list = el('ul', 'plan-notes-list plan-acceptance-list');
  items.forEach((it) => {
    const li = el('li', 'plan-note plan-acceptance-item' + (SETTLED.has(it.state) ? ' plan-note-done' : ''));
    li.dataset.itemId = it.id;
    li.dataset.state = it.state;
    const top = el('div', 'plan-note-head');
    const mark = iconEl(STATE_ICON[it.state] || 'circle', { size: 12, cls: 'plan-note-icon' });
    mark.setAttribute('aria-label', STATE_LABEL[it.state] || it.state);
    top.appendChild(mark);
    top.appendChild(el('span', 'plan-note-meta', STATE_LABEL[it.state] || it.state));
    const proposed = it.origin === 'proposed' && it.by !== 'user';
    if (it.by === 'user') top.appendChild(el('span', 'plan-note-meta', '· yours'));
    else if (proposed) {
      const chip = el('span', 'draft-card-chip plan-change-chip plan-acceptance-proposed', 'proposed by the agent');
      chip.title = 'The agent drafted this point; edit, keep or remove it';
      top.appendChild(chip);
    } else if (it.origin === 'correction') top.appendChild(el('span', 'plan-note-meta', '· from a correction'));
    if (it.retracted) {
      const chip = el('span', 'draft-card-chip plan-change-chip', 'reopened');
      chip.title = it.retracted.why || '';
      top.appendChild(chip);
    }
    if (editable) {
      const acts = el('span', 'plan-note-actions');
      if (SETTLED.has(it.state)) {
        acts.appendChild(_iconBtn('Not checked yet', 'rotate-ccw', () => _call(p, { action: 'open', item: it.id })));
      } else {
        acts.appendChild(_iconBtn('Mark met (your check)', 'check', () => _call(p, { action: 'met', item: it.id })));
        acts.appendChild(_iconBtn('Accept as it is (waive)', 'handshake', () => _call(p, { action: 'waive', item: it.id })));
      }
      if (proposed) acts.appendChild(_iconBtn('Keep (make it yours)', 'pin', () => _call(p, { action: 'keep', item: it.id })));
      acts.appendChild(_iconBtn('Edit', 'pencil', () => _editInline(text, it.text, v => _call(p, { action: 'edit', item: it.id, text: v }))));
      acts.appendChild(_iconBtn('Remove', 'x', () => _call(p, { action: 'remove', item: it.id })));
      top.appendChild(acts);
    }
    li.appendChild(top);
    const text = el('div', 'plan-note-text', it.text);
    li.appendChild(text);
    const foot = [];
    if (it.state === 'met' && (it.evidence || []).length) {
      foot.push(it.evidence[0] === 'user' ? 'you marked it met' : 'evidence ' + it.evidence.join(', '));
    }
    if (it.notes_n) foot.push(`${it.notes_n} render report note${it.notes_n === 1 ? '' : 's'}`);
    if (it.note && !(it.state === 'waived' && it.note === STATE_LABEL.waived)) foot.push(it.note);
    if (it.retracted?.why) foot.push(it.retracted.why);
    if (foot.length) li.appendChild(el('div', 'plan-note-foot plan-note-meta', foot.join(' · ')));
    list.appendChild(li);
  });
  box.appendChild(list);
  if (editable) {
    const add = btn('Add point', 'memory-toolbar-btn draft-card-btn plan-acceptance-add', () => {
      const host = el('div', 'plan-note-text');
      box.insertBefore(host, add);
      _editInline(host, '', v => _call(p, { action: 'add', text: v }));
    }, { span: true });
    box.appendChild(add);
  }
  return box;
}

export default { acceptanceBlock, acceptanceSummary };
