import {
  esc, icon, dateInputValue, timeInputValue, whenPhrase, REPEAT_PRESETS, repeatPreset, repeatLabel,
  REMINDER_PRESETS_TIMED, REMINDER_PRESETS_ALLDAY, reminderLabel, PRIORITIES, utcDate,
} from './util.js';
import * as api from './api.js';
import { fmtDate, fmtDateTime } from '../ui/widgets/fmtTime.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';
import { attachmentsHtml, attachmentClick } from './attachments.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';

const _FIELD_LABELS = {
  title: 'title', content: 'notes', desc: 'description', start_at: 'start', due_at: 'due date', all_day: 'all-day',
  timezone: 'timezone', rrule: 'repeat', repeat_from: 'repeat from', reminders: 'reminders', priority: 'priority',
  tags: 'tags', status: 'status', completed_at: 'completion', sort_order: 'order', checklist: 'checklist',
  parent_remote_id: 'parent', column_remote_id: 'section', list_remote_id: 'list', kind: 'type',
};

function _conflictHtml(item) {
  // Later write wins; "local"/"ticktick" hold overwritten values.
  const keptLocal = !!(item.conflict && item.conflict.kept === 'local');
  const deleted = item.conflict && item.conflict.deleted;
  if (deleted) {
    const text = deleted === 'local'
      ? "Changed in TickTick after you deleted it here, so TickTick's version is back."
      : (item.conflict.list_deleted
        ? 'Its list was deleted in TickTick after your edit here; the task was kept and moved to the Inbox.'
        : 'Deleted in TickTick after your edit here; your version was kept and sent back to TickTick.');
    return `<div class="todo-conflict" role="status">
    <div class="todo-conflict-head">${icon('warn', 13)}<span>${esc(text)}</span></div>
    <button type="button" class="memory-toolbar-btn" data-act="dismiss-conflict">Dismiss</button>
  </div>`;
  }
  const local =(item.conflict && (keptLocal ? item.conflict.ticktick : item.conflict.local)) || {};
  const fields = Object.keys(local);
  if (!fields.length) return '';
  const yours = fields.map(f => {
    let v = local[f];
    if (Array.isArray(v)) v = v.map(x => (x && typeof x === 'object') ? (x.title || JSON.stringify(x)) : x).join(', ');
    if (v && typeof v === 'object') v = JSON.stringify(v);
    return `<li><b>${esc(_FIELD_LABELS[f] || f)}</b>: ${esc(v === null || v === '' || v === undefined ? '(empty)' : v)}</li>`;
  }).join('');
  return `<div class="todo-conflict" role="status">
    <div class="todo-conflict-head">${icon('warn', 13)}<span>${keptLocal ? 'TickTick also changed this task; your later edit was kept for' : 'TickTick also changed this task later; its values were kept for'}: ${esc(fields.map(f => _FIELD_LABELS[f] || f).join(', '))}.</span></div>
    <div class="todo-conflict-yours">${keptLocal ? "TickTick's values" : 'Your values'}:<ul>${yours}</ul></div>
    <button type="button" class="memory-toolbar-btn" data-act="dismiss-conflict">Dismiss</button>
  </div>`;
}

function _spanHint(item) {
  if (!item.start || !item.due) return '';
  let text = '';
  if (item.all_day) {
    const days = Math.round((Date.parse(`${item.day}T00:00:00Z`) - Date.parse(`${item.start_day}T00:00:00Z`)) / 86400000) + 1;
    if (days > 1) text = `${days} days`;
  } else if (item.duration_minutes) {
    const h = Math.floor(item.duration_minutes / 60), m = item.duration_minutes % 60;
    text = [h ? `${h} h` : '', m ? `${m} min` : ''].filter(Boolean).join(' ');
  }
  return text ? `<div class="todo-hint" data-span>Lasts ${esc(text)}</div>` : '';
}

function _checklistHtml(item) {
  const rows = (item.checklist || []).map((c, i) => `
    <li class="todo-check-row${c.done ? ' done' : ''}" data-index="${i}" data-key="${esc(c.id || i)}">
      <button type="button" class="todo-check todo-check-sm${c.done ? ' checked' : ''}" role="checkbox" aria-checked="${c.done ? 'true' : 'false'}" aria-label="${c.done ? 'Uncheck' : 'Check'} ${esc(c.title)}" data-act="check-item">${c.done ? icon('check', 10) : ''}</button>
      <input class="todo-check-text" value="${esc(c.title)}" aria-label="Checklist item" data-act="rename-item">
      <button type="button" class="todo-icon-btn" data-act="item-up" title="Move up" aria-label="Move up"${i === 0 ? ' disabled' : ''}>${icon('up', 11)}</button>
      <button type="button" class="todo-icon-btn" data-act="item-down" title="Move down" aria-label="Move down"${i === (item.checklist.length - 1) ? ' disabled' : ''}>${icon('down', 11)}</button>
      <button type="button" class="todo-icon-btn" data-act="item-delete" title="Remove item" aria-label="Remove item">${icon('x', 11)}</button>
    </li>`).join('');
  return `<ul class="todo-checklist">${rows}</ul>
    <input class="todo-input todo-check-add" placeholder="Add checklist item" aria-label="Add checklist item" data-act="add-item">`;
}

function _mirrorHtml(item, lists, connected) {
  const lst = connected ? lists.find(l => l.id === item.list_id) : null;
  if (!lst) return '';
  if (lst.local_only) {
    const on = item.mirror === true;
    const sel = item.mirror_list || '';
    const targets = lists.filter(l => !l.local_only && l.kind !== 'note' && (!l.closed || l.id === sel));
    return `<div class="todo-field" data-section="mirror">
      <label class="todo-label">TickTick</label>
      <label class="todo-inline-check"><input type="checkbox" data-act="mirror"${on ? ' checked' : ''}> Mirror to TickTick</label>
      ${on ? `<select class="todo-input" data-act="mirror-list" aria-label="TickTick list">${targets.map(l => {
        const v = l.is_inbox ? '' : l.id;
        return `<option value="${esc(v)}"${v === sel ? ' selected' : ''}>${esc(l.name)}</option>`;
      }).join('')}</select>` : ''}
      <div class="todo-hint">${on ? 'A copy lives in TickTick; turning this off deletes it there.' : 'Outis only: this list is not in TickTick.'}</div>
    </div>`;
  }
  const out = item.mirror === false;
  return `<div class="todo-field" data-section="mirror">
      <label class="todo-label">TickTick</label>
      <label class="todo-inline-check"><input type="checkbox" data-act="keep-out"${out ? ' checked' : ''}> Keep out of TickTick</label>
      ${out ? '<div class="todo-hint">Outis only: not in TickTick although its list syncs.</div>' : ''}
    </div>`;
}

// Outis-only planning data (project link, blockers, estimate); never TickTick fields
export function estimateText(n) {
  if (!n) return '';
  const h = Math.floor(n / 60), m = n % 60;
  return `${h ? `${h}h` : ''}${m ? `${m}m` : ''}`;
}

function _planningHtml(item, projects, tasks) {
  const pj = item.project || (item.project_id ? { id: item.project_id, name: 'Project' } : null);
  const opts = [...(projects || [])];
  if (pj && !opts.some(p => p.id === pj.id)) opts.unshift(pj);
  const blockers = item.blockers || [];
  const taken = new Set([item.id, ...blockers.map(b => b.id)]);
  const pick = (tasks || []).filter(t => !taken.has(t.id) && t.kind !== 'note');
  return `<div class="todo-field">
        <label class="todo-label" for="todo-detail-project">Project</label>
        <select class="todo-input" id="todo-detail-project" data-act="project" aria-label="Project">
          <option value=""${pj ? '' : ' selected'}>No project</option>
          ${opts.map(p => `<option value="${esc(p.id)}"${pj && p.id === pj.id ? ' selected' : ''}>${esc(p.name)}</option>`).join('')}
        </select>
      </div>
      <div class="todo-field">
        <label class="todo-label" for="todo-detail-estimate">Estimate</label>
        <input class="todo-input" id="todo-detail-estimate" data-act="estimate" placeholder="e.g. 45m, 1h30m" autocomplete="off" value="${esc(estimateText(item.estimate_minutes))}">
      </div>
      <div class="todo-field">
        <label class="todo-label">Waiting for</label>
        <div class="todo-chips">
          ${blockers.map(b => `<span class="todo-chip${b.open ? '' : ' done'}" data-blocker="${esc(b.id)}"><button type="button" class="todo-chip-link" data-act="open-blocker" title="${b.open ? 'Open' : 'Done'}: open this task">${icon(b.open ? 'blocked' : 'check', 10)}${esc(b.title)}</button><button type="button" data-act="remove-blocker" aria-label="Stop waiting for ${esc(b.title)}">${icon('x', 9)}</button></span>`).join('')}
          <input class="todo-input todo-chip-add" data-act="add-blocker" list="todos-blocker-suggest" placeholder="+ task" aria-label="Wait for another task (its title)">
          <datalist id="todos-blocker-suggest">${pick.map(t => `<option value="${esc(t.title)}" data-id="${esc(t.id)}">`).join('')}</datalist>
        </div>
      </div>`;
}

export function renderDetail(host, item, { lists = [], tags = [], subtasks = [], columns = null, connected = false, projects = null, tasks = [] } = {}) {
  const isNote = item.kind === 'note';
  const done = item.status !== 'open';
  const preset = repeatPreset(item.repeat);
  const reminders = (item.reminders || []).map(r => reminderLabel(r, item.all_day));
  const listOpts = lists.filter(l => !l.closed || l.id === item.list_id)
    .map(l => `<option value="${esc(l.id)}"${l.id === item.list_id ? ' selected' : ''}>${esc(l.name)}</option>`).join('');
  const reminderPresets = (item.all_day ? REMINDER_PRESETS_ALLDAY : REMINDER_PRESETS_TIMED)
    .filter(([label]) => !reminders.includes(label));
  host.innerHTML = `
    <div class="todo-detail-head">
      <button type="button" class="todo-icon-btn todo-detail-back" data-act="close" title="Close (Esc)" aria-label="Close details">${icon('back', 14)}</button>
      ${isNote ? '' : `<button type="button" class="todo-check${done ? ' checked' : ''}" role="checkbox" aria-checked="${done ? 'true' : 'false'}" data-act="toggle-done" aria-label="${done ? 'Reopen' : 'Complete'}">${done ? icon('check', 11) : ''}</button>`}
      <input class="todo-detail-title" value="${esc(item.title)}" aria-label="Title" data-act="title">
      <button type="button" class="todo-icon-btn" data-act="detail-more" title="More actions" aria-label="More actions" aria-haspopup="menu">${icon('more', 13)}</button>
      <button type="button" class="todo-icon-btn" data-act="delete" title="Move to Trash" aria-label="Move to Trash">${icon('trash', 13)}</button>
    </div>
    ${item.sync_error ? `<div class="todo-sync-err">${icon('warn', 12)}<span>Not synced: ${esc(item.sync_error)}</span></div>` : ''}
    ${item.conflict ? _conflictHtml(item) : ''}
    ${item.wiki?.path ? `<div class="todo-wiki-link">${icon('link', 12)}<span>From the wiki: <a href="#" data-act="open-wiki" title="Open the page; ticking this task ticks the line there">${esc(item.wiki.path.replace(/\.md$/i, ''))}</a></span></div>` : ''}
    <div class="todo-detail-body">
      <div class="item-talk-host"></div>
      ${isNote ? '' : `
      <div class="todo-field">
        <label class="todo-label">Due</label>
        <div class="todo-field-row todo-date-row">
          <input type="date" class="todo-input" data-act="due-date" aria-label="Due date" value="${esc(dateInputValue(item.due, item.all_day, item.day))}">
          <input type="time" class="todo-input" data-act="due-time" aria-label="Due time" value="${esc(timeInputValue(item.due, item.all_day))}"${item.all_day || !item.due ? ' disabled hidden' : ''}>
          <label class="todo-inline-check"><input type="checkbox" data-act="all-day"${item.all_day || !item.due ? ' checked' : ''}> All day</label>
          ${item.due ? `<button type="button" class="todo-icon-btn" data-act="clear-due" title="Clear the due date" aria-label="Clear the due date">${icon('x', 11)}</button>` : ''}
        </div>
      </div>
      <div class="todo-field">
        <label class="todo-label">Start</label>
        <div class="todo-field-row todo-date-row">
          <input type="date" class="todo-input" data-act="start-date" aria-label="Start date" value="${esc(dateInputValue(item.start, item.all_day, item.start_day))}">
          <input type="time" class="todo-input" data-act="start-time" aria-label="Start time" value="${esc(timeInputValue(item.start, item.all_day))}"${item.all_day ? ' disabled hidden' : ''}>
          ${item.start ? `<button type="button" class="todo-icon-btn" data-act="clear-start" title="Clear the start" aria-label="Clear the start">${icon('x', 11)}</button>` : ''}
        </div>
        ${_spanHint(item)}
      </div>
      <div class="todo-field">
        <label class="todo-label">Repeat</label>
        <div class="todo-field-row">
          <select class="todo-input" data-act="repeat" aria-label="Repeat">
            ${REPEAT_PRESETS.map(([v, l]) => `<option value="${v}"${v === preset ? ' selected' : ''}>${l}</option>`).join('')}
          </select>
          ${item.repeat ? `<select class="todo-input" data-act="repeat-from" aria-label="Repeat from">
            <option value="calendar"${!item.repeat_from || item.repeat_from === '2' ? ' selected' : ''}>by calendar</option>
            <option value="due"${item.repeat_from === '0' ? ' selected' : ''}>from due date</option>
            <option value="completion"${item.repeat_from === '1' ? ' selected' : ''}>from completion</option>
          </select>` : ''}
        </div>
        <input class="todo-input todo-repeat-custom" data-act="repeat-custom" aria-label="Custom repeat" placeholder="every 2 weeks, every mon,fri, RRULE:…"
          value="${esc(preset === 'custom' ? (item.repeat || '') : '')}"${preset === 'custom' ? '' : ' hidden'}>
        ${item.repeat ? `<div class="todo-hint">${icon('repeat', 11)} ${esc(repeatLabel(item.repeat))}</div>` : ''}
      </div>
      <div class="todo-field">
        <label class="todo-label">Reminders</label>
        <div class="todo-chips">
          ${reminders.map((r, i) => `<span class="todo-chip">${icon('bell', 10)}${esc(r)}<button type="button" data-act="remove-reminder" data-index="${i}" aria-label="Remove reminder ${esc(r)}">${icon('x', 9)}</button></span>`).join('')}
          <select class="todo-input todo-chip-add" data-act="add-reminder" aria-label="Add reminder"${!item.due ? ' disabled title="Set a due date first"' : ''}>
            <option value="">+ Reminder</option>
            ${reminderPresets.map(([label, value]) => `<option value="${esc(value)}">${esc(label)}</option>`).join('')}
            ${item.all_day && item.due ? '<option value="custom">Custom…</option>' : ''}
          </select>
          ${item.all_day && item.due ? `<span class="todo-reminder-custom" hidden>
            <input type="time" class="todo-input" data-act="reminder-time" aria-label="Custom reminder time">
            <select class="todo-input" data-act="reminder-day" aria-label="Custom reminder day">
              <option value="">on the day</option><option value="day before">the day before</option>
            </select>
            <button type="button" class="todo-icon-btn" data-act="add-custom-reminder" title="Add this reminder" aria-label="Add this reminder">${icon('plus', 11)}</button>
          </span>` : ''}
        </div>
      </div>
      <div class="todo-field">
        <label class="todo-label">Priority</label>
        <select class="todo-input" data-act="priority" aria-label="Priority">
          ${PRIORITIES.map(([v, l]) => `<option value="${v}"${v === item.priority ? ' selected' : ''}>${l}</option>`).join('')}
        </select>
      </div>`}
      <div class="todo-field">
        <label class="todo-label">List</label>
        <select class="todo-input" data-act="move" aria-label="List">${listOpts}</select>
      </div>
      ${isNote ? '' : _mirrorHtml(item, lists, connected)}
      ${Array.isArray(columns) && !isNote ? `
      <div class="todo-field">
        <label class="todo-label">Section</label>
        <select class="todo-input" data-act="section" aria-label="Section">
          <option value=""${(item.column_id || '') === '' ? ' selected' : ''}>No section</option>
          ${columns.map(c => `<option value="${esc(c.id)}"${c.id === (item.column_id || item.column || '') ? ' selected' : ''}>${esc(c.name)}</option>`).join('')}
        </select>
      </div>` : ''}
      <div class="todo-field">
        <label class="todo-label">Tags</label>
        <div class="todo-chips">
          ${(item.tags || []).map((t, i) => `<span class="todo-chip">#${esc(t)}<button type="button" data-act="remove-tag" data-index="${i}" aria-label="Remove tag ${esc(t)}">${icon('x', 9)}</button></span>`).join('')}
          <input class="todo-input todo-chip-add" data-act="add-tag" list="todos-tag-suggest" placeholder="+ tag" aria-label="Add tag">
          <datalist id="todos-tag-suggest">${tags.filter(t => !(item.tags || []).includes(t)).map(t => `<option value="${esc(t)}">`).join('')}</datalist>
        </div>
      </div>
      ${isNote ? '' : _planningHtml(item, projects, tasks)}
      ${attachmentsHtml(item)}
      <div class="todo-field" data-section="entities"></div>
      <div class="todo-field">
        <label class="todo-label">${isNote ? 'Note' : 'Notes'}</label>
        <textarea class="todo-input todo-content" data-act="content" rows="${isNote ? 12 : 5}" aria-label="Notes">${esc(item.content || '')}</textarea>
      </div>
      ${isNote ? '' : `<div class="todo-field">
        <label class="todo-label">Checklist</label>
        ${_checklistHtml(item)}
      </div>
      <div class="todo-field" data-section="subtasks">
        <label class="todo-label">Subtasks</label>
        <div class="todo-subtasks">${(subtasks || []).map(c => `
          <div class="todo-subtask${c.status !== 'open' ? ' done' : ''}" data-sub="${esc(c.id)}">
            <button type="button" class="todo-check todo-check-sm${c.status !== 'open' ? ' checked' : ''}" role="checkbox" aria-checked="${c.status !== 'open' ? 'true' : 'false'}" data-act="sub-toggle" aria-label="${c.status !== 'open' ? 'Reopen' : 'Complete'} ${esc(c.title)}">${c.status !== 'open' ? icon('check', 10) : ''}</button>
            <button type="button" class="todo-subtask-title" data-act="sub-open">${esc(c.title)}</button>
          </div>`).join('')}</div>
        <input class="todo-input todo-check-add" placeholder="Add subtask" aria-label="Add subtask" data-act="add-subtask">
      </div>`}
      <div class="todo-field" data-section="comments" hidden>
        <label class="todo-label">Comments</label>
        <div class="todo-comments"></div>
        <input class="todo-input todo-check-add" placeholder="Add a comment" aria-label="Add a comment" maxlength="1024" data-act="add-comment">
      </div>
    </div>`;
  upgradeDateFields(host);
}

export function renderComments(host, comments) {
  const section = host.querySelector('[data-section="comments"]');
  if (!section) return;
  section.hidden = false;
  const box = section.querySelector('.todo-comments');
  box.innerHTML = comments.length
    ? comments.map(c => `<div class="todo-comment"><div class="todo-comment-meta">${esc(c.author || '')}${c.created ? ` · ${esc(fmtDateTime(c.created))}` : ''}</div><div class="todo-comment-text">${esc(c.text || '')}</div></div>`).join('')
    : '<div class="todo-hint">No comments.</div>';
}

/** Patch for one control; null = nothing to save. */
export function patchFor(host, item, act, target) {
  const q = (sel) => host.querySelector(sel);
  const allDay = q('[data-act="all-day"]')?.checked;
  switch (act) {
    case 'title': {
      const v = target.value.trim();
      return v && v !== item.title ? { title: v } : null;
    }
    case 'content':
      return target.value !== (item.content || '') ? { content: target.value } : null;
    case 'due-date': case 'due-time': case 'all-day': {
      const date = q('[data-act="due-date"]').value;
      let time = allDay ? '' : q('[data-act="due-time"]').value;
      if (!date) return null;
      if (!allDay && !time) time = '09:00';
      return { due: whenPhrase(date, time), all_day: !!allDay };
    }
    case 'start-date': case 'start-time': {
      const date = q('[data-act="start-date"]').value;
      if (!date) return null;
      const timeEl = q('[data-act="start-time"]');
      const timedStart = !item.due && !!timeEl.value && !timeEl.disabled;
      const time = allDay && !timedStart ? '' : timeEl.value;
      const start = whenPhrase(date, time);
      if (timedStart) return { start, all_day: false };
      if (item.due) {
        const due = allDay ? (item.day || dateInputValue(item.due, false, '')) : item.due;
        const later = allDay ? date > due : new Date(`${date}T${time || '00:00'}`) > utcDate(item.due);
        if (!later) return { start, due, all_day: !!allDay };
      }
      return { start };
    }
    case 'repeat': {
      if (target.value === 'custom') return null;
      return { repeat: target.value || 'none' };
    }
    case 'repeat-custom':
      return target.value.trim() ? { repeat: target.value.trim() } : null;
    case 'repeat-from':
      return { repeat_from: target.value };
    case 'priority':
      return target.value !== item.priority ? { priority: target.value } : null;
    case 'move':
      return target.value !== item.list_id ? { list: target.value } : null;
    case 'mirror':
      return { mirror: target.checked ? 'on' : 'list' };
    case 'keep-out':
      return { mirror: target.checked ? 'off' : 'list' };
    case 'mirror-list':
      return target.value !== (item.mirror_list || '') ? { mirror_list: target.value } : null;
    case 'section':
      return target.value !== (item.column_id || item.column || '') ? { column: target.value } : null;
    case 'add-reminder': {
      if (!target.value || target.value === 'custom') return null;
      return { reminders: [...(item.reminders || []), target.value], ...(item.all_day ? { all_day: true } : {}) };
    }
    case 'project':
      return target.value !== (item.project_id || '') ? { project: target.value } : null;
    case 'estimate': {
      const v = target.value.trim();
      return v !== estimateText(item.estimate_minutes) ? { estimate: v } : null;
    }
    case 'add-blocker': {
      const v = target.value.trim();
      const opt = [...(target.list?.options || [])].find(o => o.value === v);
      if (!opt?.dataset.id) return null;
      return { blocked_by: [...(item.blocked_by || []), opt.dataset.id] };
    }
    case 'add-tag': {
      const v = target.value.trim().replace(/^#/, '');
      if (!v || (item.tags || []).includes(v)) return null;
      return { tags: [...(item.tags || []), v] };
    }
    case 'add-item': {
      const v = target.value.trim();
      if (!v) return null;
      return { checklist: [...(item.checklist || []), { title: v, done: false }] };
    }
    case 'rename-item': {
      const i = Number(target.closest('[data-index]').dataset.index);
      const v = target.value.trim();
      const list = (item.checklist || []).map(c => ({ ...c }));
      if (!list[i] || list[i].title === v) return null;
      if (!v) list.splice(i, 1); else list[i].title = v;
      return { checklist: list };
    }
    default:
      return null;
  }
}

/** Patches for button clicks; null = not a field edit. */
export function clickPatch(item, act, target) {
  const idx = Number(target.closest('[data-index]')?.dataset.index);
  switch (act) {
    case 'clear-due': return { due: '' };
    case 'clear-start': return { start: '' };
    case 'remove-reminder': {
      const list = [...(item.reminders || [])];
      list.splice(idx, 1);
      return { reminders: list, ...(item.all_day ? { all_day: true } : {}) };
    }
    case 'add-custom-reminder': {
      const host = target.closest('.todo-reminder-custom');
      const time = host?.querySelector('[data-act="reminder-time"]')?.value;
      if (!time) return null;
      const day = host.querySelector('[data-act="reminder-day"]').value;
      const hm = time.replace(/^0(\d):/, '$1:');
      return { reminders: [...(item.reminders || []), day ? `${hm} ${day}` : hm], all_day: true };
    }
    case 'remove-blocker': {
      const gone = target.closest('[data-blocker]')?.dataset.blocker;
      return { blocked_by: (item.blocked_by || []).filter(b => b !== gone) };
    }
    case 'remove-tag': {
      const list = [...(item.tags || [])];
      list.splice(idx, 1);
      return { tags: list };
    }
    case 'item-delete': case 'item-up': case 'item-down': {
      const list = (item.checklist || []).map(c => ({ ...c }));
      if (act === 'item-delete') list.splice(idx, 1);
      else {
        const j = act === 'item-up' ? idx - 1 : idx + 1;
        if (j < 0 || j >= list.length) return null;
        [list[idx], list[j]] = [list[j], list[idx]];
      }
      return { checklist: list.map((c, i) => ({ ...c, sort_order: i })) };
    }
    default:
      return null;
  }
}

/** Copy the task (subtasks, links); one Undo trashes the copies. Opens the copy. */
export async function duplicateTask(item, h) {
  let out;
  try { out = await api.duplicateItem(item.id); } catch (e) { h.error(e); return null; }
  h.changed(0);
  uiModule.undoToastFor(`Duplicated "${item.title}"`, async () => {
    try { await api.undoTaskRun(out.run_id); } catch (e) { h.error(e); }
    h.changed(0);
  });
  if (out?.id) await h.select(out.id);
  return out;
}

/** Save the task as a task template (name asked; default its title). */
export async function saveTaskTemplate(item, h) {
  const name = await uiModule.styledPrompt('Template name', {
    title: 'Save as template', defaultValue: item.title, confirmText: 'Save',
  });
  if (!name || !name.trim()) return null;
  try {
    const tpl = await api.saveTemplate({ kind: 'task', item_id: item.id, name: name.trim() });
    uiModule.showToast(`Saved the template "${tpl.name}"`);
    window.dispatchEvent(new CustomEvent('outis:task-templates-changed'));
    return tpl;
  } catch (e) { h.error(e); return null; }
}

function _moreMenu(btn, item, h) {
  const r = btn.getBoundingClientRect();
  const items = [{ label: 'Duplicate', icon: icon('copy', 14), action: () => duplicateTask(item, h) }];
  if (item.kind !== 'note') items.push({ label: 'Save as template…', icon: icon('layout-template', 14), action: () => saveTaskTemplate(item, h) });
  openContextMenu(items, { x: r.left, y: r.bottom + 2, returnFocus: btn });
}

/** Detail pane controls shared by Tasks panel and Calendar. Host hooks: item() the task shown (null = none)
 * save(patch, opts) PATCH + redraw ({quiet} = autosave); resolves false on failure select(id) show a task
 * close() close the pane changed(delay) reload host view setDone(id, done) complete / reopen -> true when it
 * went through remove(item) move to Trash (host shows Undo) error(e) show a failure confirm(text, o) ask
 * (styledConfirm) notice(text) optional: short toast addSubtask(item, text) optional: create a subtask Listeners
 * live as long as the pane element. */
export function wireDetail(pane, h) {
  let contentTimer = null;
  pane.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]');
    const item = h.item();
    if (!btn || !item) return;
    const act = btn.dataset.act;
    if (act === 'close') { h.close(); return; }
    if (act === 'toggle-done') {
      if (await h.setDone(item.id, item.status === 'open')) { await h.select(item.id); h.changed(0); }
      return;
    }
    if (act === 'delete') {
      await h.remove(item);
      return;
    }
    if (act === 'detail-more') { _moreMenu(btn, item, h); return; }
    if (['attach', 'open-attachment', 'remove-attachment'].includes(act)) {
      await attachmentClick(act, btn, { item: h.item, refresh: (id) => h.select(id), error: h.error, ui: uiModule });
      return;
    }
    if (act === 'open-wiki') {
      e.preventDefault();
      try { window.libraryModule?.openPage?.(item.wiki?.path); } catch (_) { /* Library not ready */ }
      return;
    }
    if (act === 'open-blocker') {
      const id = btn.closest('[data-blocker]')?.dataset.blocker;
      if (id) h.select(id);
      return;
    }
    if (act === 'dismiss-conflict') {
      try {
        await api.dismissConflict(item.id);
        window.dispatchEvent(new Event('outis:needs-you-refresh'));
      } catch (err) { h.error(err); }
      await h.select(item.id);
      return;
    }
    if (act === 'sub-toggle' || act === 'sub-open') {
      const subId = btn.closest('[data-sub]')?.dataset.sub;
      if (!subId) return;
      if (act === 'sub-open') { h.select(subId); return; }
      const box = btn.closest('[aria-checked]') || btn;
      const done = box.getAttribute('aria-checked') !== 'true';
      if (await h.setDone(subId, done)) { h.changed(0); h.select(item.id); }
      return;
    }
    if (act === 'check-item') {
      const li = btn.closest('[data-key]');
      const entry = item.checklist[Number(li.dataset.index)];
      try { await api.checkItem(item.id, li.dataset.key, !entry.done); } catch (err) { h.error(err); }
      await h.select(item.id);
      h.changed(100);
      return;
    }
    const patch = clickPatch(item, act, btn);
    if (patch) await h.save(patch);
  });
  const fieldChange = async (e) => {
    const t = e.target.closest('[data-act]');
    const item = h.item();
    if (!t || !item) return;
    const act = t.dataset.act;
    if (act === 'repeat') {
      const custom = pane.querySelector('[data-act="repeat-custom"]');
      if (custom) custom.hidden = t.value !== 'custom';
      if (t.value === 'custom') { custom?.focus(); return; }
    }
    if (act === 'add-reminder' && t.value === 'custom') {
      const row = pane.querySelector('.todo-reminder-custom');
      if (row) { row.hidden = false; row.querySelector('[data-act="reminder-time"]')?.focus(); }
      t.value = '';
      return;
    }
    if (act === 'all-day') {
      pane.querySelectorAll('[data-act="due-time"], [data-act="start-time"]').forEach(x => { x.disabled = t.checked; x.hidden = t.checked; });
    }
    if (act === 'content' && e.type !== 'change') return;
    if (act === 'add-subtask' || act === 'add-comment') {
      const text = t.value.trim();
      if (!text) return;
      t.value = '';
      try {
        if (act === 'add-subtask') await (h.addSubtask ? h.addSubtask(item, text) : api.createItem({ title: text, parent: item.id, list: item.list_id }));
        else await api.addComment(item.id, text);
      } catch (err) { h.error(err); }
      if (act === 'add-subtask') h.changed(0);
      h.select(h.item()?.id || item.id);
      return;
    }
    if ((act === 'mirror' && !t.checked && item.in_ticktick) || (act === 'keep-out' && t.checked && item.in_ticktick)) {
      const ok = h.confirm ? await h.confirm('This deletes its copy in TickTick (the task stays here).',
        { title: 'Remove from TickTick', confirmText: 'Remove from TickTick', cancelText: 'Cancel', danger: true }) : true;
      if (!ok) { t.checked = !t.checked; return; }
    }
    const patch = patchFor(pane, item, act, t);
    if (!patch) return;
    if (['add-tag', 'add-item', 'add-reminder', 'add-blocker'].includes(act)) t.value = '';
    const asked = act === 'due-date' ? t.value : (act === 'repeat' || act === 'repeat-custom') ? item.day : '';
    const saved = await h.save(patch, { quiet: !!e.autosave });
    const after = h.item();
    if (saved !== false && after && after.id === item.id && after.repeat && after.day && asked && after.day !== asked) {
      h.notice?.(`Moved to ${fmtDate(after.day, { weekday: 'short' })}, the first day it repeats`);
    }
  };
  pane.addEventListener('change', fieldChange);
  pane.addEventListener('keydown', (e) => {
    const t = e.target.closest('[data-act]');
    if (!t) return;
    if (e.key === 'Enter' && t.tagName === 'INPUT') { e.preventDefault(); t.blur(); if (['add-tag', 'add-item', 'add-subtask', 'add-comment', 'add-blocker'].includes(t.dataset.act)) fieldChange({ target: t, type: 'change' }); }
  });
  pane.addEventListener('focusout', (e) => {
    const t = e.target.closest('[data-act="title"], [data-act="content"], [data-act="rename-item"]');
    if (t) fieldChange({ target: t, type: 'change' });
  });
  pane.addEventListener('input', (e) => {
    if (!e.target.closest('[data-act="content"]')) return;
    clearTimeout(contentTimer);
    const t = e.target;
    contentTimer = setTimeout(() => { if (document.activeElement === t) fieldChange({ target: t, type: 'change', autosave: true }); }, 1200);
  });
}
