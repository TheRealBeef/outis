import { relTime as sharedRelTime } from '../ui/widgets/relTime.js';
import { fmtTime, fmtDate, parseTime } from '../ui/widgets/fmtTime.js';
import { fmtElapsed } from '../ui/widgets/ticker.js';
import { icon as drawIcon, CONCEPT } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { clamp } from '../ui/widgets/placement.js';

export { esc };

// ── Icons ───────────────────────────────────────────────────────

/** Registry icon `name` with raw extra attributes (`' class="x"'`). */
export function svg(name, size = 12, extra = '') {
  return drawIcon(name, { size, attrs: extra.trim() });
}

export const ICON = {
  check: 'check',
  x: 'x',
  back: 'chevron-left',
  chevron: 'chevron-right',
  plus: 'plus',
  run: 'play',
  bolt: 'zap',
  pause: 'pause',
  stop: 'square',
  edit: 'square-pen',
  trash: 'trash-2',
  kebab: 'ellipsis',
  copy: 'copy',
  chat: 'message-square',
  external: 'external-link',
  refresh: 'refresh-cw',
  clock: 'clock',
  alert: 'triangle-alert',
  hand: 'hand',
  half: 'circle-half',
  dash: 'minus',
  dots: 'ellipsis',
  gear: 'settings',
  revert: 'rotate-ccw',
  broom: 'brush',
  sparkle: 'sparkles',
  search: 'search',
  link: 'link',
  pulse: 'activity',
  shield: 'shield',
  automation: 'clock-repeat',
};

export const icon = (name, size = 12, extra = '') => svg(ICON[name] || name, size, extra);

const AUTOMATION_ICONS = {
  housekeeping: 'brush',
  email_assistant: 'mail',
  consolidate_memory: 'brain',
  memory_extract: 'brain',
  organise_tidy: 'wand',
  learn_sender_signatures: 'signature',
  test_skills: 'flask-conical',
  audit_skills: 'graduation-cap',
  daily_brief: ICON.clock,
  notify: 'bell',
};

export function automationIcon(automation) {
  const path = AUTOMATION_ICONS[automation?.action]
    || (automation?.automation_type === 'action' ? ICON.gear : automation?.automation_type === 'research' ? ICON.search : ICON.chat);
  return svg(path, 13, ' class="automation-row-icon"');
}

// ── Categories ──────────────────────────────────────────────────

const CATEGORY_MAP = {
  housekeeping: 'Housekeeping', bulk_tidy: 'Housekeeping', email_assistant: 'Email', learn_sender_signatures: 'Email',
  daily_brief: 'Briefings', consolidate_memory: 'Knowledge', test_skills: 'Knowledge', audit_skills: 'Knowledge',
  notebook_file_chats: 'Knowledge', notebook_file_email: 'Knowledge', notebook_file_research: 'Knowledge',
  vault_enrich: 'Knowledge', organise_tidy: 'Knowledge', organise_cards: 'Knowledge',
  organise_harvest: 'Knowledge', lookout_system_review: 'Monitoring', watch_feed: 'Monitoring', watch_page: 'Monitoring',
  watch_price: 'Monitoring', watch_release: 'Monitoring', ticktick_sync: 'Sync', email_starred_tasks: 'Sync',
  data_backup: 'Backups', system_status: 'Monitoring', memory_extract: 'Knowledge',
  suggest_automations: 'Housekeeping',
};

export const CATEGORIES = ['Briefings', 'Email', 'Knowledge', 'Monitoring', 'Housekeeping', 'Sync', 'Backups', 'Custom'];

export function categoryFor(automation) {
  if (automation?.category && CATEGORIES.includes(automation.category)) return automation.category;
  if (automation?.automation_type === 'action' && automation.action) return CATEGORY_MAP[automation.action] || 'Custom';
  return 'Custom';
}

/** "a, b" -> trimmed, deduped tags. */
export function parseTags(text) {
  const out = [];
  const seen = new Set();
  String(text || '').split(',').forEach((raw) => {
    const tag = raw.replace(/#/g, ' ').trim().replace(/\s+/g, ' ').slice(0, 24);
    if (tag && !seen.has(tag.toLowerCase())) { seen.add(tag.toLowerCase()); out.push(tag); }
  });
  return out;
}

/** {value: count} over automations. */
export function facetCounts(automations, pick, { foldCase = false } = {}) {
  const counts = new Map();
  const spelling = new Map();
  (automations || []).forEach((t) => {
    const vals = pick(t);
    (Array.isArray(vals) ? vals : [vals]).forEach((v) => {
      if (!v) return;
      const fold = foldCase ? String(v).toLowerCase() : v;
      if (!spelling.has(fold)) spelling.set(fold, v);
      const key = spelling.get(fold);
      counts.set(key, (counts.get(key) || 0) + 1);
    });
  });
  return counts;
}

/** Tag equality ignoring case. */
export function sameTag(a, b) {
  return String(a || '').toLowerCase() === String(b || '').toLowerCase();
}

/** Automation search text. */
export function searchText(automation) {
  return `${automation?.name || ''} ${automation?.prompt || ''} ${automation?.action || ''} ${(automation?.tags || []).join(' ')}`.toLowerCase();
}

export const EMAIL_ACCOUNT_ACTIONS = new Set(['email_assistant']);
export const COMMAND_ACTIONS = new Set(['run_script', 'run_local', 'ssh_command']);
export const MODEL_BACKED_ACTIONS = new Set([
  'email_assistant',
  'learn_sender_signatures', 'test_skills',
  'audit_skills', 'consolidate_memory',
]);
export const CACHE_LABELS = {
  email_assistant: 'email summaries, reply drafts, translations, calendar cache and tags',
  learn_sender_signatures: 'sender signatures',
};

/** True when automation's model choice matters. */
export function usesModel(automationType, action) {
  return automationType === 'llm' || automationType === 'research' || MODEL_BACKED_ACTIONS.has(action || '');
}

/** Completion alerts: prompt and research automations only. */
export function notifiesOnFinish(automationType) {
  return automationType === 'llm' || automationType === 'research';
}

// ── Automation state ────────────────────────────────────────────

export const STATE_LABELS = {
  running: 'Running', waiting: 'Waiting', approval: 'Needs approval', failed: 'Failed',
  paused: 'Paused', done: 'Done', active: 'Active', draft: 'Draft',
};

export function needsApproval(automation) {
  return !!(automation?.held_call && !automation.held_call.approved);
}

export function lastRunFailed(automation) {
  const st = automation?.last_run_detail?.status || automation?.last_run_status || '';
  const dismissed = automation?.last_run_detail ? !!automation.last_run_detail.dismissed : !!automation?.last_run_dismissed;
  return (st === 'error' || st === 'failed') && !dismissed;
}

/** Display state: running > waiting > approval > paused/done > failed > active. */
export function automationState(automation) {
  const live = automation?.live_state || 'idle';
  if (live === 'running') return 'running';
  if (live === 'queued' || live === 'waiting_idle') return 'waiting';
  if (needsApproval(automation)) return 'approval';
  const status = String(automation?.status || '').toLowerCase();
  if (automation?.draft) return 'draft';  // autosaved form, never runs
  if (status === 'paused') return 'paused';
  if (status === 'completed') return 'done';
  if (lastRunFailed(automation)) return 'failed';
  return 'active';
}

/** Active automation overdue (automation_health.overdue). */
export function isOverdue(automation) {
  return !!(automation?.health?.overdue && String(automation?.status || '') === 'active');
}

export function matchesStatusFilter(automation, filter) {
  if (!filter || filter === 'all') return true;
  const s = automationState(automation);
  const status = String(automation?.status || '').toLowerCase();
  if (filter === 'attention') return s === 'approval' || s === 'failed' || isOverdue(automation);
  if (filter === 'paused') return status === 'paused';
  if (filter === 'done') return status === 'completed';
  if (filter === 'active') return status === 'active';
  return true;
}

/** Daily | Weekly of a built-in that takes both; '' for the rest. */
export function cadenceHtml(automation) {
  if (!automation.cadence) return '';
  const b = (key, label) => `<button type="button" class="automation-toggle-btn${automation.cadence === key ? ' active' : ''}" data-cadence="${key}" aria-pressed="${automation.cadence === key}">${label}</button>`;
  return `<span class="automation-cadence" role="group" aria-label="How often">${b('daily', 'Daily')}${b('weekly', 'Weekly')}${automation.cadence === 'custom' ? '<span class="automation-dim" title="Its schedule was set by hand; Daily or Weekly replaces it">Custom</span>' : ''}</span>`;
}

export const RUN_STATUS_LABELS = {
  success: 'Success', partial: 'Partial', needs_approval: 'Needs approval', error: 'Failed',
  failed: 'Failed', running: 'Running', queued: 'Queued', aborted: 'Stopped', skipped: 'Skipped',
};

const RUN_STATUS_ICON = {
  success: CONCEPT.done, partial: CONCEPT.partial, needs_approval: CONCEPT.approval, error: CONCEPT.failed,
  failed: CONCEPT.failed, running: CONCEPT.running, queued: CONCEPT.queued, aborted: CONCEPT.stopped,
  skipped: CONCEPT.skipped,
};

export function runStatusIcon(status, size = 12) {
  const name = RUN_STATUS_ICON[status] || 'minus';
  const bad = status === 'error' || status === 'failed' || status === 'needs_approval';
  return svg(name, size, ` class="automation-run-icon${bad ? ' is-bad' : ''}" data-status="${esc(status || '')}"`);
}

// ── Time ────────────────────────────────────────────────────────

function _wallText(y, mo, d, hh, mm, { withDate = true, seconds = false, ss = 0 } = {}) {
  const w = new Date(Date.UTC(+y, +mo - 1, +d, +hh, +mm, +ss));
  const clock = fmtTime(w, { seconds, timeZone: 'UTC' });
  if (!withDate) return clock;
  return `${fmtDate(w, { timeZone: 'UTC', weekday: 'short' })}, ${clock}`;
}

/** Backend `local` ISO -> "Sat 10 Oct, 07:00"; own wall clock, no browser zone. */
export function fmtLocalIso(local, { withDate = true } = {}) {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(String(local || ''));
  if (!m) return '';
  const [, y, mo, d, hh, mm] = m;
  return _wallText(y, mo, d, hh, mm, { withDate });
}

/** Wall-clock parts of a UTC instant in `zone` (IANA; '' / 'UTC' = UTC). */
export function zoneParts(isoOrDate, zone) {
  const d = parseTime(isoOrDate);
  if (!d) return null;
  let parts;
  try {
    parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: zone && zone !== 'UTC' ? zone : 'UTC',
      year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
    }).formatToParts(d);
  } catch (_) {
    return zoneParts(d, 'UTC');
  }
  const get = (t) => (parts.find(p => p.type === t) || {}).value || '';
  return { y: get('year'), mo: get('month'), d: get('day'), hh: get('hour'), mm: get('minute'), ss: get('second') };
}

/** "Sat 10 Oct, 07:00" (today: "07:00:12") for UTC instant in `zone`. */
export function fmtInZone(iso, zone, { seconds = false, now = new Date() } = {}) {
  const p = zoneParts(iso, zone);
  if (!p) return '';
  const today = zoneParts(now, zone);
  const isToday = today && today.y === p.y && today.mo === p.mo && today.d === p.d;
  if (isToday) return `Today ${_wallText(p.y, p.mo, p.d, p.hh, p.mm, { withDate: false, seconds, ss: p.ss })}`;
  return _wallText(p.y, p.mo, p.d, p.hh, p.mm, { seconds, ss: p.ss });
}

/** "YYYY-MM-DD" and "HH:MM" of UTC instant in `zone`. */
export function dateTimeInZone(iso, zone) {
  const p = zoneParts(iso, zone);
  if (!p) return { date: '', time: '' };
  return { date: `${p.y}-${p.mo}-${p.d}`, time: `${p.hh}:${p.mm}` };
}

export function relTime(iso, now = Date.now()) {
  return sharedRelTime(iso, now);
}

export function fmtDuration(ms) {
  return fmtElapsed(ms);
}

/** Drop trailing " (Zone)" when it is panel zone. */
export function stripZone(desc, zone) {
  const text = String(desc || '');
  const suffix = ` (${zone || 'UTC'})`;
  return text.endsWith(suffix) ? text.slice(0, -suffix.length) : text;
}

// ── Schedule text <-> builder ───────────────────────────────────

export const DAY_KEYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];
export const DAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const pad2 = (n) => String(n).padStart(2, '0');

export function normClock(text) {
  const m = /^(\d{1,2}):(\d{2})$/.exec(String(text || '').trim());
  if (!m || +m[1] > 23 || +m[2] > 59) return '';
  return `${pad2(+m[1])}:${m[2]}`;
}

/**
 * Builder state -> schedule phrase (src/automations/schedule.py).
 * state: {repeat, time, date, every, unit, days:[0..6], dom, cron}
 */
export function builderToText(st) {
  const time = normClock(st.time) || '09:00';
  switch (st.repeat) {
    case 'once': return st.date ? `once ${st.date} ${time}` : '';
    case 'interval': {
      const n = Math.max(1, parseInt(st.every, 10) || 1);
      return `every ${n}${st.unit === 'h' ? 'h' : 'm'}`;
    }
    case 'daily': return `daily ${time}`;
    case 'weekdays': return `every weekday ${time}`;
    case 'weekly': {
      const days = [...new Set(st.days || [])].sort((a, b) => a - b);
      if (!days.length) return '';
      if (days.join(',') === '0,1,2,3,4') return `every weekday ${time}`;
      return `every ${days.map(d => DAY_KEYS[d]).join(',')} ${time}`;
    }
    case 'monthly': {
      const dom = clamp(parseInt(st.dom, 10) || 1, 1, 31);
      return `monthly ${dom} ${time}`;
    }
    case 'cron': return st.cron ? `cron: ${String(st.cron).trim()}` : '';
    default: return '';
  }
}

const CRON_DOW = { 0: 6, 1: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6 };

/** Builder state from automation schedule columns (automation-zone wall clock). */
export function builderFromAutomation(automation, zone) {
  const st = { repeat: 'daily', time: '09:00', date: '', every: 30, unit: 'm', days: [0], dom: 1, cron: '' };
  if (!automation) return st;
  const time = normClock(automation.scheduled_time) || '09:00';
  st.time = time;
  switch (automation.schedule) {
    case 'daily': st.repeat = 'daily'; break;
    case 'weekly': st.repeat = 'weekly'; st.days = [Number(automation.scheduled_day ?? 0) % 7]; break;
    case 'monthly': st.repeat = 'monthly'; st.dom = Number(automation.scheduled_day ?? 1) || 1; break;
    case 'once': {
      st.repeat = 'once';
      if (automation.scheduled_date) {
        const dt = dateTimeInZone(automation.scheduled_date, zone);
        st.date = dt.date; st.time = dt.time || time;
      }
      break;
    }
    case 'cron': {
      const expr = String(automation.cron_expression || '').trim();
      st.cron = expr;
      st.repeat = 'cron';
      const parts = expr.split(/\s+/);
      if (parts.length === 5) {
        const [mi, h, dom, mon, dow] = parts;
        let m;
        if (h === '*' && dom === '*' && mon === '*' && dow === '*' && (m = /^\*\/(\d+)$/.exec(mi))) {
          st.repeat = 'interval'; st.every = +m[1]; st.unit = 'm';
        } else if (mi === '*' && h === '*' && dom === '*' && mon === '*' && dow === '*') {
          st.repeat = 'interval'; st.every = 1; st.unit = 'm';
        } else if (mi === '0' && dom === '*' && mon === '*' && dow === '*' && (h === '*' || /^\*\/(\d+)$/.test(h))) {
          st.repeat = 'interval'; st.unit = 'h'; st.every = h === '*' ? 1 : +h.slice(2);
        } else if (/^\d+$/.test(mi) && /^\d+$/.test(h) && dom === '*' && mon === '*') {
          st.time = `${pad2(+h)}:${pad2(+mi)}`;
          if (dow === '*') st.repeat = 'daily';
          else if (dow === '1-5') st.repeat = 'weekdays';
          else if (/^[0-7](,[0-7])*$/.test(dow)) {
            st.repeat = 'weekly';
            st.days = [...new Set(dow.split(',').map(d => CRON_DOW[+d]))].sort((a, b) => a - b);
          }
        }
      }
      break;
    }
    default: break;
  }
  return st;
}

/** Builder state for a builderToText() phrase; null otherwise ("Typed"). */
export function textToBuilder(text) {
  const low = String(text || '').trim().toLowerCase().replace(/\s+/g, ' ');
  const base = { repeat: 'daily', time: '09:00', date: '', every: 30, unit: 'm', days: [0], dom: 1, cron: '' };
  let m;
  if ((m = /^once (\d{4}-\d{2}-\d{2}) (\d{1,2}:\d{2})$/.exec(low))) return { ...base, repeat: 'once', date: m[1], time: normClock(m[2]) || '09:00' };
  if ((m = /^every (\d+) ?(m|h)$/.exec(low))) return { ...base, repeat: 'interval', every: +m[1], unit: m[2] };
  if ((m = /^daily (\d{1,2}:\d{2})$/.exec(low))) return { ...base, repeat: 'daily', time: normClock(m[1]) || '09:00' };
  if ((m = /^every weekday (\d{1,2}:\d{2})$/.exec(low))) return { ...base, repeat: 'weekdays', time: normClock(m[1]) || '09:00' };
  if ((m = /^monthly (\d{1,2}) (\d{1,2}:\d{2})$/.exec(low))) return { ...base, repeat: 'monthly', dom: +m[1], time: normClock(m[2]) || '09:00' };
  if ((m = /^cron:? (.+)$/.exec(low))) return { ...base, repeat: 'cron', cron: m[1] };
  if ((m = /^every ([a-z,]+) (\d{1,2}:\d{2})$/.exec(low))) {
    const days = m[1].split(',').map(d => DAY_KEYS.indexOf(d.slice(0, 3)));
    if (days.length && days.every(d => d >= 0)) return { ...base, repeat: 'weekly', days, time: normClock(m[2]) || '09:00' };
  }
  return null;
}

/** Schedule phrase for existing automation. */
export function scheduleTextFromAutomation(automation, zone) {
  if (!automation || (automation.trigger_type || 'schedule') !== 'schedule' || !automation.schedule) return '';
  return builderToText(builderFromAutomation(automation, zone));
}

/** Schedule phrase for /api/automations/parse draft (local wall clock). */
export function scheduleTextFromDraft(draft) {
  if (!draft) return '';
  const time = normClock(draft.scheduled_time) || '09:00';
  switch (draft.schedule) {
    case 'once': {
      const m = /^(\d{4}-\d{2}-\d{2})[T ](\d{1,2}:\d{2})/.exec(String(draft.scheduled_date || ''));
      return m ? `once ${m[1]} ${normClock(m[2]) || time}` : '';
    }
    case 'weekly': return `every ${DAY_KEYS[Number(draft.scheduled_day ?? 0) % 7]} ${time}`;
    case 'monthly': return `monthly ${Number(draft.scheduled_day ?? 1) || 1} ${time}`;
    case 'cron': return draft.cron_expression ? `cron: ${draft.cron_expression}` : `daily ${time}`;
    default: return `daily ${time}`;
  }
}

// ── Event triggers ──────────────────────────────────────────────

const EVENT_NOUNS = {
  session_created: ['new chat', 'new chats'],
  message_sent: ['message you send', 'messages you send'],
  document_created: ['new document', 'new documents'],
  memory_added: ['new memory', 'new memories'],
  research_completed: ['finished research report', 'finished research reports'],
  email_received: ['new email', 'new emails'],
  skill_added: ['new skill', 'new skills'],
  todo_completed: ['completed task', 'completed tasks'],
  todo_overdue: ['overdue task', 'overdue tasks'],
  todo_moved: ['moved task', 'moved tasks'],
  todo_starts: ['calendar start', 'calendar starts'],
  todo_ends: ['calendar end', 'calendar ends'],
  entity_date: ['dated entity fact', 'dated entity facts'],
  note_follow_up: ['note follow-up', 'note follow-ups'],
  event_missing: ['missed expectation', 'missed expectations'],
  webhook_received: ['webhook call', 'webhook calls'],
  meter_due: ['meter coming due', 'meters coming due'],
  file_added: ['new file in a watched folder', 'new files in a watched folder'],
  file_changed: ['changed file in a watched folder', 'changed files in a watched folder'],
};
const EVENT_LABELS = {
  todo_completed: 'Task completed (Tasks / TickTick)',
  todo_overdue: 'Task overdue (Tasks / TickTick)',
  todo_moved: 'Task moved to another list or section',
  todo_starts: 'Before / after a calendar event starts',
  todo_ends: 'Before / after a calendar event ends',
  entity_date: 'Before / after a dated entity fact (expiry, birthday)',
  note_follow_up: 'Before / after a note follow-up date',
  event_missing: 'Expected event did not happen',
  webhook_received: 'Another automation\'s webhook was called',
  meter_due: 'A meter reaches its service point (mileage, hours)',
  file_added: 'A file lands in a watched folder',
  file_changed: 'A file in a watched folder changes',
};
export const FOLDER_EVENTS = ['file_added', 'file_changed'];

export const OFFSET_ANCHORS = {
  todo_starts: 'a calendar event or dated task starts', todo_ends: 'a calendar event or dated task ends',
  entity_date: "an entity's dated fact falls due", note_follow_up: "a note's follow-up date comes",
};
export const DATE_EVENTS = ['entity_date', 'note_follow_up'];

/** "30 days before an entity's dated fact falls due" (server triggers.describe_offset). */
export function offsetSentence(event, offset) {
  const n = Number(offset) || 0;
  const anchor = OFFSET_ANCHORS[event] || '';
  if (!n) return `When ${anchor}`;
  const a = Math.abs(n);
  const date = DATE_EVENTS.includes(event);
  const span = date && a % 1440 === 0 ? `${a / 1440} day${a === 1440 ? '' : 's'}` : (date && a % 60 === 0 ? `${a / 60} h` : `${a} min`);
  return `${span} ${n < 0 ? 'before' : 'after'} ${anchor}`;
}

const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
/** "Expects Email received by 09:00 on day 28 of each month" (server triggers.describe_expect). */
export function expectSentence(expect) {
  if (!expect?.watch) return '';
  const what = eventLabel(expect.watch);
  if (expect.every === 'hours') return `Expects ${what} at least every ${expect.hours} h`;
  const when = expect.every === 'week' ? `each ${WEEKDAYS[Number(expect.day) % 7]}`
    : expect.every === 'month' ? `on day ${expect.day} of each month` : 'each day';
  return `Expects ${what} by ${expect.at || '09:00'} ${when}`;
}

/** "After every 5 messages you send" (+ progress "3/5" when known). */
export function eventPhrase(event, count) {
  const n = Math.max(1, parseInt(count, 10) || 1);
  const [one, many] = EVENT_NOUNS[event] || [String(event || 'event').replace(/_/g, ' '), `${String(event || 'event').replace(/_/g, ' ')} events`];
  return n === 1 ? `After every ${one}` : `After every ${n} ${many}`;
}

/** Short event label for the select ("Message sent"). */
export function eventLabel(event) {
  if (EVENT_LABELS[event]) return EVENT_LABELS[event];
  const s = String(event || '').replace(/_/g, ' ');
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** Schedule line for any trigger type. */
export function triggerSentence(automation, zone) {
  const tt = automation?.trigger_type || 'schedule';
  if (tt === 'event' && OFFSET_ANCHORS[automation.trigger_event]) return offsetSentence(automation.trigger_event, automation.trigger_offset);
  if (tt === 'event' && automation.trigger_event === 'event_missing') return expectSentence(automation.trigger_expect) || 'When an expected event does not happen';
  if (tt === 'event') return eventPhrase(automation.trigger_event, automation.trigger_count);
  if (tt === 'webhook') return 'When its webhook URL is called';
  return humanizeDescription(stripZone(automation?.schedule_description || '', zone)) || 'Not scheduled';
}

export function humanizeDescription(desc) {
  return String(desc || '').replace(/(?<!\d{4}-\d{2}-\d{2}[ T])\b([01]\d|2[0-3]):([0-5]\d)\b(?!:)/g,
    (_, hh, mm) => _wallText(1970, 1, 1, hh, mm, { withDate: false })).replace(/\b(?:(Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})\b/g,
    (_, wd, y, mo, d, hm) => {
      const [hh, mm] = hm.split(':');
      return _wallText(y, mo, d, hh, mm);
    });
}

const EVENT_GETS = {
  email_received: 'the sender, subject, account and folder of each new email',
  document_created: 'the id and title of each new document',
  session_created: 'the id and name of each new chat, when known',
  research_completed: 'the id and question of each finished research report',
  todo_completed: 'the title, list and tags of each completed task',
  todo_overdue: 'the title, list, tags and due time of each overdue task',
  todo_moved: 'the id, title and tags of each moved task, with the list and section it left and the ones it went to',
  todo_starts: 'the title, list, tags, notes, start and end of the event or task, and the offset',
  todo_ends: 'the title, list, tags, notes, start and end of the event or task, and the offset',
  meter_due: 'the entity, meter, unit, current value, service point, what is left and the state (soon or due)',
  entity_date: 'the entity (name, kind, summary) and the dated fact (text, date, kind, yearly), and the offset',
  note_follow_up: 'the note (title, path, folder, tags, follow-up date) and its text, and the offset',
  event_missing: 'what was expected, the period and its deadline, and when a matching event was last seen',
  webhook_received: 'the name and id of the automation whose webhook was called',
  file_added: 'the path, name, type, size and hash of each new file',
  file_changed: 'the path, name, type, size and hash of each changed file',
};

/** What event-triggered run receives, or '' for actions. */
export function eventDataNote(event, automationType = 'llm') {
  if (automationType !== 'llm' && automationType !== 'research') return '';
  const what = EVENT_GETS[event];
  return what ? `Each run gets ${what}, as outside data next to the prompt.`
    : 'Each run gets only the time the events fired (no details about them).';
}
/** What webhook-triggered run receives. */
export const WEBHOOK_DATA_NOTE = 'The request body (JSON or text, up to 16 KB) is handed to the run as outside data next to the saved prompt. Calls made while it runs are queued for a follow-up run.';

// ── Delivery targets ────────────────────────────────────────────

export const OUTPUT_HELP = {
  inbox: 'The result waits in Results (Running > Activity > Results) until you open it.',
  session: 'The result goes into the automation\'s own chat (reply there); also in Activity.',
  notification: 'Sent on your notification channels (Settings > Notifications); also kept in the run history.',
  email: 'Emailed through your email account; also kept in the run history.',
  app: 'Sent to the Outis app as a message; also kept in the run history. Don\'t ask the automation to push it itself.',
  chat: 'Posted into the chat the automation was set up from; also kept in the run history.',
  doc: 'Saved to a Library document or a wiki page (a dated section, today\'s daily note, or a new page per run); also kept in the run history.',
  none: 'Only the run history.',
};

/** Plain delivery choices (value, label). */
export const DELIVERY_CHOICES = [
  ['inbox', 'Results'],
  ['session', 'Automation chat'],
  ['notification', 'Notify me'],
  ['app', 'Outis app'],
  ['email', 'Email me'],
  ['doc', 'Document or wiki page'],
];

/** Why delivery choice unavailable. */
export const DELIVERY_SETUP = {
  email: ['Add an email account first', 'email'],
};

// MCP tools never used as automation output.
const NOT_DELIVERY = /(?:^|_)(?:block|draft|delete|archive|unsubscribe|mark|move|label|spam|remove|cancel|update|edit)(?:_|$)/i;

/** "Send via tool" targets: MCP delivery tools minus noisy. */
export function toolDeliveryTargets(targets = []) {
  return (targets || []).filter(t => String(t.value || '').startsWith('mcp__')
    && !NOT_DELIVERY.test(String(t.value).split('__').pop() || ''));
}

export function outputLabel(target, targets = [], chatName = '') {
  const raw = String(target || 'inbox');
  if (raw === 'email' || raw.startsWith('email:') || /^[^@\s]+@[^@\s]+$/.test(raw)) {
    const to = raw.startsWith('email:') ? raw.slice(6).split('|')[0] : (raw.includes('@') ? raw : '');
    return to && to !== 'self' ? `Email to ${to}` : 'Email me';
  }
  if (raw.startsWith('chat:')) return chatName ? `Chat "${chatName}"` : 'The chat it was set up from';
  if (raw.toLowerCase() === 'doc:new') return 'A new Library document per run';
  if (raw.toLowerCase().startsWith('doc:')) return `Library document "${raw.slice(4)}"`;
  if (raw.toLowerCase() === 'note:daily') return "Today's daily note";
  if (raw.toLowerCase() === 'note:new') return 'A new wiki page per run';
  if (raw.toLowerCase().startsWith('note:new:')) return `A new wiki page per run in "${raw.slice(9)}"`;
  if (raw.toLowerCase().startsWith('note:')) return `Wiki page "${raw.slice(5)}"`;
  const known = Object.fromEntries(DELIVERY_CHOICES);
  if (known[raw]) {
    const missing = targets.length && raw !== 'session' && raw !== 'inbox' && raw !== 'notification' && !targets.some(t => t.value === raw);
    return known[raw] + (missing ? ` (${DELIVERY_SETUP[raw]?.[0] || 'not available'})` : '');
  }
  if (raw === 'none') return 'Nowhere (run history only)';
  const hit = targets.find(t => t.value === raw);
  if (hit) return `Send via ${hit.label}`;
  if (raw.startsWith('mcp__')) return 'Send via ' + raw.replace(/^mcp__/, '').replace(/__/g, ' > ');
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

export function parseEmailTarget(output) {
  const raw = String(output || '').trim();
  if (!raw) return { enabled: false, to: '', accountId: '' };
  if (raw === 'email') return { enabled: true, to: '', accountId: '' };
  if (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(raw)) return { enabled: true, to: raw, accountId: '' };
  if (!raw.startsWith('email:')) return { enabled: false, to: '', accountId: '' };
  let payload = raw.slice(6).trim();
  let accountId = '';
  const idx = payload.indexOf('|account=');
  if (idx >= 0) { accountId = payload.slice(idx + 9).trim(); payload = payload.slice(0, idx).trim(); }
  return { enabled: true, to: payload && payload !== 'self' ? payload : '', accountId };
}

export function buildEmailTarget(to, accountId) {
  const cleanTo = String(to || '').trim();
  const cleanAccount = String(accountId || '').trim();
  const base = `email:${cleanTo || 'self'}`;
  return cleanAccount ? `${base}|account=${cleanAccount}` : (cleanTo ? base : 'email');
}

export function promptConfig(prompt) {
  const raw = String(prompt || '').trim();
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  } catch (_) {
    const cfg = {};
    for (const line of raw.split(/\r?\n/)) {
      const i = line.indexOf('=');
      if (i > 0) cfg[line.slice(0, i).trim()] = line.slice(i + 1).trim();
    }
    return cfg;
  }
}

// ── Foreground policy wording ───────────────────────────────────

export const POLICY_LABELS = {
  smart: 'Use a free slot', delay: 'Wait until idle', alongside: 'Run anyway', cancel: 'Cancel on use',
};

/** Why due automations wait, from /api/automations/idle-state. */
export function idleSummary(st) {
  if (!st) return '';
  const waiting = st.waiting || [];
  if (!waiting.length) return '';
  const policy = st.policy || 'delay';
  const names = waiting.map(w => w.name).filter(Boolean).join(', ');
  const mins = Math.max(0, ...waiting.map(w => Math.round((w.waiting_seconds || 0) / 60)));
  let why;
  if (policy === 'smart') {
    const total = st.slots_total;
    why = total
      ? `${POLICY_LABELS.smart}: waits for a free model slot (${st.slots_busy ?? 0} of ${total} busy)`
      : `${POLICY_LABELS.smart}: waits for a free model slot`;
  } else if (policy === 'delay' || policy === 'cancel') {
    why = `${POLICY_LABELS[policy]}: waits until you stop using Outis`;
  } else {
    why = `${POLICY_LABELS[policy] || policy}`;
  }
  const cap = st.max_wait_seconds
    ? `runs anyway after ${Math.round(st.max_wait_seconds / 60)} min`
    : 'no maximum wait';
  const waited = mins ? ` (${mins} min so far)` : '';
  return `Waiting${waited}: ${names}. ${why}; ${cap}.`;
}

// ── Display helpers ─────────────────────────────────────────────

const ACTION_NAMES = { notify: 'Reminder (no AI)' };

/** "check_email_urgency" -> "Check email urgency". */
export function actionLabel(name) {
  if (ACTION_NAMES[name]) return ACTION_NAMES[name];
  const s = String(name || '').replace(/_/g, ' ').trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : '';
}

/** One-line plain text from markdown output. */
export function plainText(md, max = 160) {
  const text = String(md || '')
    .replace(/<think>[\s\S]*?<\/think>/gi, ' ')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/`([^`]*)`/g, '$1')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+|\d+[.)]\s+)/gm, '')
    .replace(/(\*\*|__|\*|_|~~)(\S(?:[\s\S]*?\S)?)\1/g, '$2')
    .replace(/^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*$/gm, ' ')
    .replace(/\|/g, ' ')
    .split(/\n+/).map(l => l.replace(/\s+/g, ' ').trim()).filter(Boolean)
    .join(' · ');
  return text.length > max ? text.slice(0, max - 1).trimEnd() + '\u2026' : text;
}

export { heldCallFields } from '../ui/widgets/callFields.js';

/** Readable tool name ("mcp__email__draft_email" -> "Email: draft email"). */
export function toolLabel(name) {
  const raw = String(name || '').trim();
  const m = /^mcp__([^_](?:.*?[^_])?)__(.+)$/.exec(raw);
  if (m) {
    const server = m[1].replace(/[_-]+/g, ' ').trim();
    return `${server.charAt(0).toUpperCase()}${server.slice(1)}: ${m[2].replace(/_/g, ' ').trim()}`;
  }
  const s = raw.replace(/_/g, ' ').trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : '';
}

/** "Last 7 days: 6 of 7 runs ok · avg 40s · ..." ('' without runs). */
export function healthText(h) {
  if (!h || !h.runs_total_7) return '';
  const parts = [`Last 7 days: ${h.runs_ok_7} of ${h.runs_total_7} run${h.runs_total_7 === 1 ? '' : 's'} ok`];
  if (h.avg_duration_ms) parts.push(`avg ${fmtDuration(h.avg_duration_ms)}`);
  if (h.last_delivery_failed) parts.push('last delivery failed');
  return parts.join(' \u00b7 ');
}

/** today's weekday in `zone` (0 = Mon). */
export function todayDowInZone(zone, now = Date.now()) {
  const p = zoneParts(new Date(now), zone);
  if (!p) return 0;
  return (new Date(Date.UTC(+p.y, +p.mo - 1, +p.d)).getUTCDay() + 6) % 7;
}

/** "YYYY-MM-DD" of tomorrow in `zone`. */
export function tomorrowInZone(zone, now = Date.now()) {
  return dateTimeInZone(new Date(now + 86400000).toISOString(), zone).date;
}
