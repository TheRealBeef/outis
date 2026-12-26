import { esc } from '../ui/widgets/escape.js';
import { localDateTimeInput, parseTime } from '../ui/widgets/fmtTime.js';
import { dateField } from '../ui/widgets/dateField.js';

const START_OPTIONS = [['free', 'When the queue is free'], ['after_chat', 'After a chat finishes'], ['time', 'At a time']];

/** Local datetime-local value of an ISO time. */
export function localInputValue(iso) {
  const d = parseTime(iso);
  return d ? localDateTimeInput(d) : '';
}

/** Chats to wait for: running ones first, then recent. */
export function chatChoices(selected = '') {
  const sm = window.sessionModule;
  const open = new Set((sm?.getOpenSessionIds?.() || []).map(String));
  const all = (sm?.getSessions?.() || []).filter(s => s && s.id && !(sm?.isIncognitoSession?.(s.id)));
  const rows = [...all.filter(s => open.has(String(s.id))), ...all.filter(s => !open.has(String(s.id))).slice(0, 40)];
  if (selected && !rows.some(s => String(s.id) === String(selected))) rows.unshift({ id: selected, name: 'This chat' });
  return rows.map(s => `<option value="${esc(s.id)}"${String(s.id) === String(selected) ? ' selected' : ''}>${esc(s.name || 'Untitled chat')}${open.has(String(s.id)) ? ' (running)' : ''}</option>`).join('');
}

/** Start condition fields (shared with the composer's Send later). */
export function startFieldsHtml(kind, chatId, startAt, prefix) {
  return `<div class="queue-start">
    <label class="queue-start-label">Start
      <select class="memory-sort-select ${prefix}-start" aria-label="When it starts">
        ${START_OPTIONS.map(([v, l]) => `<option value="${v}"${v === kind ? ' selected' : ''}>${l}</option>`).join('')}
      </select></label>
    <select class="memory-sort-select ${prefix}-chat" aria-label="Chat to wait for"${kind === 'after_chat' ? '' : ' hidden'}>${chatChoices(chatId)}</select>
    <input type="datetime-local" class="automation-form-input ${prefix}-at" aria-label="Start at"${kind === 'time' ? '' : ' hidden'} value="${esc(localInputValue(startAt) || localInputValue(new Date(Date.now() + 3600e3).toISOString()))}">
  </div>`;
}

/** Wire the start select to show its field; returns a reader for the fields. */
export function wireStartFields(root, prefix) {
  const sel = root.querySelector(`.${prefix}-start`);
  const chat = root.querySelector(`.${prefix}-chat`);
  const at = root.querySelector(`.${prefix}-at`);
  if (at) dateField(at);
  const sync = () => {
    if (chat) chat.hidden = sel.value !== 'after_chat';
    if (at) at.hidden = sel.value !== 'time';
  };
  sel?.addEventListener('change', sync);
  return () => {
    const out = { start_kind: sel?.value || 'free' };
    if (out.start_kind === 'after_chat') out.start_session_id = chat?.value || '';
    if (out.start_kind === 'time') {
      const d = at?.value ? new Date(at.value) : null;
      if (!d || isNaN(d.getTime())) throw new Error('Pick a date and time.');
      out.start_at = d.toISOString();
    }
    return out;
  };
}

