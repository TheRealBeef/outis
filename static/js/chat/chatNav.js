import Storage from '../ui/boot/storage.js';
export const OPENED_KEY = 'outis-chat-opened';
export const STRIP_KEY = 'outis-recent-strip';
export const OPENED_MAX = 30;
export const STRIP_RECENTS = 6;
export const STRIP_PINNED_MAX = 4;
export const PROJECT_CHATS_SHOWN = 3;

const _HOUR = 3600e3;
const _DAY = 24 * _HOUR;

const PROJECT_COLORS = ['var(--color-brand-blue)', 'var(--color-warning)', 'var(--green)',
  'var(--accent-warm)', 'var(--color-blind-orange)', 'var(--color-success)'];

export function projectColor(pid) {
  const s = String(pid || '');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return PROJECT_COLORS[h % PROJECT_COLORS.length];
}

function _ms(v) {
  const t = typeof v === 'number' ? v : Date.parse(v || '');
  return Number.isFinite(t) ? t : 0;
}

export function lastActive(s) {
  return _ms(s && (s.last_message_at || s.updated_at || s.created_at));
}

/** "now", "12 min", "3 h", "2 d", "5 w". */
export function agoShort(value, now = Date.now()) {
  const t = _ms(value);
  if (!t) return '';
  const d = Math.max(0, now - t);
  if (d < 60e3) return 'now';
  if (d < _HOUR) return `${Math.round(d / 60e3)} min`;
  if (d < _DAY) return `${Math.round(d / _HOUR)} h`;
  if (d < 14 * _DAY) return `${Math.round(d / _DAY)} d`;
  return `${Math.round(d / (7 * _DAY))} w`;
}

/** Date group label by local calendar day. */
export function dayGroup(value, now = Date.now()) {
  const t = _ms(value);
  if (!t) return 'Older';
  const start = new Date(now);
  start.setHours(0, 0, 0, 0);
  const today = start.getTime();
  if (t >= today) return 'Today';
  if (t >= today - _DAY) return 'Yesterday';
  if (t >= today - 6 * _DAY) return 'This week';
  return 'Older';
}

/** Live chats: not archived, named, not incognito. */
export function liveChats(sessions, { isIncognito = () => false } = {}) {
  return (sessions || []).filter((s) => s && s.id && !s.archived && !isIncognito(s.id)
    && (s.name || '').trim() !== 'Nobody' && (s.name || '').trim() !== 'Incognito');
}

/** Project id of a chat: the row's `project_id`, else the loaded project list. Lead and worker chats are members too. */
export function projectIdOf(s, projectOf = new Map()) {
  if (!s) return '';
  const p = projectOf.get(s.id);
  return String(s.project_id || (p && p.id) || '');
}

/** Chats lists: chats in no project (project, lead and worker chats live under Projects) and no page review
 *  chat (those live under their wiki page). */
export const AUTOMATIONS_FOLDER = 'Automations';
export function isAutomationChat(s) {
  return !!s && (!!s.automation_chat || s.folder === AUTOMATIONS_FOLDER);
}

export function plainChats(chats, projectOf = new Map()) {
  return (chats || []).filter((s) => !projectIdOf(s, projectOf) && !s.page_review && !isAutomationChat(s));
}

/**
 * Strip candidates: plain chats, plus project chats the user wrote in (automation chats never) (`user_wrote`: a user row typed in that
 * chat; lead steers, project-page messages and wakeups don't count).
 */
export function stripChats(chats, projectOf = new Map()) {
  return (chats || []).filter((s) => !s.page_review && !isAutomationChat(s)
    && (!projectIdOf(s, projectOf) || !!s.user_wrote));
}

/** Projects button state: {running, needs} counts of projects (a lead runs or a member chat runs / needs you). */
export function projectStates({ projects = [], chats = [], states = new Map(), projectOf = new Map(), needProjects = new Set() }) {
  const run = new Set();
  const need = new Set();
  for (const p of projects) {
    if (p && p.lead && p.lead.status === 'active') run.add(p.id);
    if (p && needProjects.has(p.id)) need.add(p.id);
  }
  const live = new Set(projects.map((p) => p && p.id));
  for (const s of chats || []) {
    const pid = projectIdOf(s, projectOf);
    const st = pid && live.has(pid) && states.get(s.id);
    if (!st) continue;
    if (st.running) run.add(pid);
    if (st.needs) need.add(pid);
  }
  return { running: run.size, needs: need.size, runIds: run, needIds: need };
}

const RUN_STATES = new Set(['queued', 'preparing', 'running', 'waiting']);

/** id -> {running, needs, label}. Row `status` = the chat's turn record ({state, reason, label}); `openIds`: this
 * tab's own sends (before the server has a record); `needIds`: chats a Needs-you item points at. */
export function chatStates(sessions, { openIds = [], needIds = [] } = {}) {
  const open = new Set(openIds);
  const need = new Set(needIds);
  const out = new Map();
  for (const s of sessions || []) {
    if (!s || !s.id) continue;
    const rec = s.status && typeof s.status === 'object' && s.status.state ? s.status : null;
    const running = (rec ? RUN_STATES.has(rec.state) : !!s.running) || open.has(s.id);
    const needs = !running && ((rec ? rec.state === 'waiting_you' : !!s.waiting) || need.has(s.id));
    const label = rec && (running || needs) && rec.label ? String(rec.label) : '';
    if (running || needs) out.set(s.id, { running, needs, label });
  }
  return out;
}

/** Row status signature (state + reason) per id, for "did a ping change any dot". */
export function statusSig(rows) {
  const out = new Map();
  for (const s of rows || []) if (s && s.id) out.set(String(s.id), `${s.status?.state || ''}|${s.status?.reason || ''}|${s.running ? 1 : 0}|${s.waiting || ''}`);
  return out;
}

/** Chat ids from Needs-you items (`link.kind === 'chat'`). */
export function needIdsOf(needsState) {
  const ids = new Set();
  for (const src of (needsState && needsState.sources) || []) {
    for (const it of src.items || []) {
      const l = it && it.link;
      if (l && l.kind === 'chat' && l.session_id) ids.add(String(l.session_id));
    }
  }
  return [...ids];
}

/** Project ids with a Needs-you item. */
export function needProjectsOf(needsState) {
  const ids = new Set();
  for (const src of (needsState && needsState.sources) || []) {
    for (const it of src.items || []) {
      const l = it && it.link;
      if (l && l.kind === 'project' && l.project_id) ids.add(String(l.project_id));
    }
  }
  return ids;
}

/** Opened list with `id` in front. */
export function pushOpened(list, id, max = OPENED_MAX) {
  if (!id) return (list || []).slice(0, max);
  return [id, ...(list || []).filter((x) => x !== id)].slice(0, max);
}

/** Snapshot of the recent order (taken on chat switch): current, opened lately, then by activity. */
export function recentSnapshot({ chats, current = '', opened = [], size = STRIP_RECENTS + STRIP_PINNED_MAX }) {
  const have = new Map((chats || []).map((s) => [s.id, s]));
  const out = [];
  const add = (id) => { if (id && have.has(id) && !out.includes(id)) out.push(id); };
  add(current);
  for (const id of opened || []) { if (out.length >= size) break; add(id); }
  if (out.length < size) {
    const rest = [...have.values()].sort((a, b) => lastActive(b) - lastActive(a));
    for (const s of rest) { if (out.length >= size) break; add(s.id); }
  }
  return out;
}

/**
 * Strip layout: {pinned, recents}. Pinned = other chats running / needing you (needs first, then
 * opened order); recents = the snapshot minus pinned. The current chat is never pinned.
 */
export function stripLayout({ chats, current = '', states = new Map(), snapshot = [], opened = [],
  recents = STRIP_RECENTS, pinnedMax = STRIP_PINNED_MAX }) {
  const have = new Set((chats || []).map((s) => s.id));
  const rank = (id) => { const i = opened.indexOf(id); return i < 0 ? 1e6 : i; };
  const pinned = [...states.entries()]
    .filter(([id, st]) => id !== current && have.has(id) && (st.running || st.needs))
    .sort((a, b) => (Number(b[1].needs) - Number(a[1].needs)) || (rank(a[0]) - rank(b[0])))
    .slice(0, pinnedMax)
    .map(([id]) => id);
  const rec = (snapshot || []).filter((id) => have.has(id) && !pinned.includes(id)).slice(0, recents);
  return { pinned, recents: rec };
}

/** Text match on name and tags. */
export function matches(s, q) {
  const needle = String(q || '').trim().toLowerCase();
  if (!needle) return true;
  const hay = [s.name || '', ...((Array.isArray(s.tags) ? s.tags : []).map((t) => '#' + t))].join(' ').toLowerCase();
  return needle.split(/\s+/).every((w) => hay.includes(w.replace(/^#/, '')));
}

/** Rows grouped by day: [{label, items}]. */
export function groupByDay(chats, now = Date.now()) {
  const out = [];
  for (const s of chats) {
    const g = dayGroup(s.last_message_at || s.updated_at || s.created_at, now);
    const last = out[out.length - 1];
    if (last && last.label === g) last.items.push(s);
    else out.push({ label: g, items: [s] });
  }
  return out;
}


export function readOpened() {
  const v = Storage.getJSON(OPENED_KEY, []);
  return Array.isArray(v) ? v.filter((x) => typeof x === 'string') : [];
}

export function writeOpened(list) {
  Storage.setJSON(OPENED_KEY, (list || []).slice(0, OPENED_MAX));
}

export function stripOn() {
  return Storage.getBool(STRIP_KEY, true);
}

export function setStripOn(on) {
  Storage.setBool(STRIP_KEY, on);
  try { window.dispatchEvent(new CustomEvent('outis:recent-strip', { detail: { on: !!on } })); } catch (_) { /* old browsers */ }
}
