import { attachTriggerPopup } from '../chat/triggerPopup.js';
import { kindLabel, loadKinds } from './api.js';

const POPUP_ID = 'entity-mention-autocomplete';
const MAX_VISIBLE = 8;
const TRIGGER = /(^|[\s(["'])@([^\s@\[\]()]{0,40}(?: [^\s@\[\]()]{1,40}){0,2})$/;

/** Ids keep [A-Za-z0-9_-], rest %-encoded; must match server + markdown.js. */
export function encodeMentionId(id) {
  return Array.from(new TextEncoder().encode(String(id ?? '')))
    .map(b => (/[A-Za-z0-9_-]/.test(String.fromCharCode(b)) && b < 128)
      ? String.fromCharCode(b)
      : '%' + b.toString(16).toUpperCase().padStart(2, '0'))
    .join('');
}

/** Mention token for entity (brackets dropped). */
export function mentionToken(entity) {
  const name = String(entity?.name || '').replace(/[\[\]\n]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 200);
  return `@[${name}](entity:${encodeMentionId(entity.id)})`;
}

async function _search(query) {
  try {
    const res = await fetch(`/api/entities?q=${encodeURIComponent(query)}&limit=${MAX_VISIBLE}`,
      { credentials: 'same-origin' });
    if (!res.ok) return [];
    const data = await res.json();
    const list = Array.isArray(data) ? data : (data.entities || data.items || []);
    return list.filter(e => e && e.id && e.name && e.status !== 'archived').slice(0, MAX_VISIBLE);
  } catch {
    return [];
  }
}

/** Compact fields show `@Name` and track pick spans. `expandMentions` expands only those spans; hand-typed
 * `@Name` stays text. */
function _mentionsOf(field) {
  if (!field._entityMentions) field._entityMentions = [];
  return field._entityMentions;
}

function _trackEdit(field, oldValue, newValue) {
  const list = _mentionsOf(field);
  if (!list.length || oldValue === newValue) return;
  let pre = 0;
  const max = Math.min(oldValue.length, newValue.length);
  while (pre < max && oldValue[pre] === newValue[pre]) pre++;
  let suf = 0;
  while (suf < max - pre && oldValue[oldValue.length - 1 - suf] === newValue[newValue.length - 1 - suf]) suf++;
  const oldEnd = oldValue.length - suf;
  const delta = newValue.length - oldValue.length;
  field._entityMentions = list.filter(m => {
    if (m.end <= pre) return true;
    if (m.start >= oldEnd) { m.start += delta; m.end += delta; return true; }
    return false;
  }).filter(m => newValue.slice(m.start, m.end) === `@${m.name}`);
}

/** `text` (default field value) with picked spans as tokens; other `text` unchanged. */
export function expandMentions(field, text) {
  const value = String(field?.value ?? '');
  const out = text == null ? value : String(text);
  const list = field ? _mentionsOf(field) : [];
  if (!list.length || out !== value) return out;
  let result = out;
  for (const m of [...list].sort((a, b) => b.start - a.start)) {
    if (result.slice(m.start, m.end) !== `@${m.name}`) continue;
    result = result.slice(0, m.start) + mentionToken(m) + result.slice(m.end);
  }
  return result;
}

/** Picked mentions still in text. */
export function pickedMentions(field) {
  return field ? [..._mentionsOf(field)] : [];
}

/** un-pick mention; name stays as plain words. */
export function unmatchMention(field, mention) {
  if (!field || !mention) return;
  const value = String(field.value ?? '');
  if (value.slice(mention.start, mention.end) !== `@${mention.name}`) return;
  const next = value.slice(0, mention.start) + value.slice(mention.start + 1);
  _trackEdit(field, value, next);
  field._entityMentionPrev = next;
  field.value = next;
  field.dispatchEvent(new Event('input', { bubbles: true }));
}

/** Wire @ picker to textarea/input. Idempotent. */
export function initEntityMention(field, { compact = false } = {}) {
  if (!field || field._entityMentionWired) return;
  field._entityMentionWired = true;
  field._entityMentionCompact = !!compact;

  field._entityMentionPrev = field.value;
  field.addEventListener('input', () => {
    if (!field.value) field._entityMentions = [];
    else _trackEdit(field, field._entityMentionPrev ?? '', field.value);
    field._entityMentionPrev = field.value;
  });

  attachTriggerPopup(field, {
    id: POPUP_ID,
    label: 'Entities',
    debounce: 120,
    refreshOn: ['click'],
    match: (f) => {
      const pos = f.selectionStart;
      if (pos == null || pos !== f.selectionEnd) return null;
      const m = f.value.slice(0, pos).match(TRIGGER);
      if (!m) return null;
      return { start: pos - m[2].length - 1, end: pos, query: m[2] };
    },
    search: (m) => loadKinds().catch(() => {}).then(() => _search(m.query)),
    row: (e) => ({ token: '@' + e.name, help: [kindLabel(e.kind), e.summary || ''].filter(Boolean).join(' · ') }),
    empty: (m) => (m.query ? `No entity matches @${m.query}` : null),
    pick: (entity, match) => {
      let token;
      let pick = null;
      if (field._entityMentionCompact) {
        const name = String(entity.name || '').replace(/[\[\]\n]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 200);
        pick = { name, id: entity.id };
        token = `@${name} `;
      } else {
        token = mentionToken(entity) + ' ';
      }
      const value = field.value;
      const next = value.slice(0, match.start) + token + value.slice(match.end);
      _trackEdit(field, value, next);
      if (pick) _mentionsOf(field).push({ ...pick, start: match.start, end: match.start + 1 + pick.name.length });
      field._entityMentionPrev = next;
      field.value = next;
      const caret = match.start + token.length;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      field.focus();
      field.setSelectionRange(caret, caret);
    },
  });
}

export default { initEntityMention, mentionToken, encodeMentionId, expandMentions, pickedMentions, unmatchMention };
