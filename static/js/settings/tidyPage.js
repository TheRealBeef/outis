import { postSettings } from './api.js';
import { settingsSnapshot } from './cards.js';
import { friendlyError } from '../ui/widgets/panelStates.js';
import { el, settingRow, saveStatus, markChangedRows, ICONS } from './kit.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';

export const STEPS = Object.freeze([
  { step: 'global', key: 'organise_global_personas', label: 'Whole-collection plan',
    hint: 'Folder layout and which topic goes where; no content changes.' },
  { step: 'local', key: 'organise_local_personas', label: 'Changes per topic',
    hint: 'Moves, renames, merges, splits, rewrites and links inside one topic.' },
  { step: 'harvest', key: 'organise_harvest_personas', label: 'Chat harvest',
    hint: 'What finished chats hold that belongs in memories, entities, skills or the wiki.' },
  { step: 'jury', key: 'organise_jury_personas', label: 'Review jury',
    hint: 'Checks a finished run: keep it, report it, or undo a clearly worse result.' },
]);
export const REVIEW_STEPS = Object.freeze([
  { step: 'review', key: 'lookout_review_personas', label: 'Review lenses', lens: 'review_lens', lensName: 'Review lens',
    hint: 'Each persona reads the collected evidence through its Review lens; a model scorecard and one ranking on Main follow.' },
]);
const GROUPS = Object.freeze([
  { host: '#set-organise-steps', panel: 'library', status: '#set-organise-card h2', steps: STEPS },
  { host: '#set-lookout-review-steps', panel: 'lookout', status: '#set-lookout-review-card h2', steps: REVIEW_STEPS },
]);
export const MAX_PERSONAS = 6;

const LEFT = drawIcon('chevron-left', { size: 11 });

let _modal = null;
let _settings = {};
let _personas = [];
const _wired = new Set();
const _wiredHosts = new WeakSet();
let _loading = null;

/** Pure: the list after an edit (`move` earlier, `remove`, `add`); null = refused. */
export function editList(ids, action, id) {
  const list = Array.isArray(ids) ? ids.slice() : [];
  const at = list.indexOf(id);
  if (action === 'add') {
    if (at >= 0 || list.length >= MAX_PERSONAS) return null;
    return [...list, id];
  }
  if (at < 0) return null;
  if (action === 'remove') return list.length > 1 ? list.filter(x => x !== id) : null;
  if (action === 'earlier') {
    if (at === 0) return null;
    [list[at - 1], list[at]] = [list[at], list[at - 1]];
    return list;
  }
  return null;
}

function _byId(id) {
  return _personas.find(p => p.id === id) || null;
}

function _hasLens(p, def) {
  return !!(p && String(p[(def && def.lens) || 'tidy_lens'] || '').trim());
}

function _def(stepName) {
  for (const g of GROUPS) {
    const d = g.steps.find(s => s.step === stepName);
    if (d) return { def: d, group: g };
  }
  return null;
}

function _camel(key) {
  return key.replace(/_([a-z])/g, (_, c) => c.toUpperCase());
}

const _canEdit = () => window._isAdmin !== false;

function _row(def) {
  const ids = Array.isArray(_settings[def.key]) ? _settings[def.key] : [];
  const box = el('div', {
    id: `set-${_camel(def.key)}`, class: 'set-organise-lenses', 'data-organise-step': def.step,
    role: 'group', 'aria-label': `${def.label} perspectives`,
  });
  ids.forEach((id, i) => {
    const p = _byId(id);
    const name = p ? p.name : id;
    const chip = el('span', { class: 'set-chip set-organise-chip', 'data-persona': id });
    const lensName = def.lensName || 'Tidy lens';
    if (!_hasLens(p, def)) {
      chip.classList.add('set-organise-skipped');
      chip.title = p ? `No ${lensName}: skipped (add one in Settings > Personas)` : 'Unknown persona: skipped';
    } else {
      chip.title = p[def.lens || 'tidy_lens'];
    }
    chip.append(el('span', { class: 'set-organise-no' }, String(i + 1)), el('span', {}, name));
    if (i > 0 && _canEdit()) {
      chip.append(el('button', {
        type: 'button', class: 'set-organise-btn', 'data-act': 'earlier',
        title: `Move ${name} earlier`, 'aria-label': `Move ${name} earlier`, html: LEFT,
      }));
    }
    if (ids.length > 1 && _canEdit()) {
      chip.append(el('button', {
        type: 'button', class: 'set-organise-btn', 'data-act': 'remove',
        title: `Remove ${name}`, 'aria-label': `Remove ${name}`, html: ICONS.close,
      }));
    }
    box.append(chip);
  });
  const free = _personas.filter(p => _hasLens(p, def) && !ids.includes(p.id));
  if (free.length && ids.length < MAX_PERSONAS && _canEdit()) {
    const add = el('select', { class: 'settings-select set-organise-add', 'aria-label': `Add a perspective to ${def.label}` },
      el('option', { value: '' }, 'Add…'), ...free.map(p => el('option', { value: p.id }, p.name)));
    box.append(add);
  }
  const n = ids.filter(id => _hasLens(_byId(id), def)).length;
  const count = n === 1 ? '1 perspective, no merge call' : `${n} perspectives, then one merge on Main`;
  return settingRow({ label: def.label, control: box, hint: `${def.hint} ${count}.`, key: def.key });
}

function _render() {
  if (!_modal) return;
  for (const g of GROUPS) {
    const host = _modal.querySelector(g.host);
    if (!host) continue;
    host.replaceChildren(...g.steps.map(_row));
    const panel = _modal.querySelector(`[data-settings-panel="${g.panel}"]`);
    if (panel) markChangedRows(panel).catch(() => {});
  }
}

async function _save(def, ids, group) {
  const status = saveStatus(_modal.querySelector(group.status));
  const before = _settings[def.key];
  status.saving();
  _settings[def.key] = ids;
  _render();
  try {
    const res = await postSettings({ [def.key]: ids });
    if (res && res.ok === false) throw new Error('Not saved.');
    status.saved();
  } catch (e) {
    _settings[def.key] = before;
    _render();
    status.failed(friendlyError(e, 'Not saved.'));
  }
}

function _wire() {
  if (!_modal) return;
  if (!_wired.has('reset')) {
    _wired.add('reset');
    document.addEventListener('outis:settings-reset', () => refreshTidyPage(_modal));
  }
  for (const g of GROUPS) {
    const host = _modal.querySelector(g.host);
    if (!host || _wiredHosts.has(host)) continue;
    _wiredHosts.add(host);
    host.addEventListener('click', event => {
      const btn = event.target.closest && event.target.closest('.set-organise-btn');
      if (!btn || !_canEdit()) return;
      const found = _def(btn.closest('[data-organise-step]').dataset.organiseStep);
      const id = btn.closest('[data-persona]').dataset.persona;
      const next = found && editList(_settings[found.def.key], btn.dataset.act, id);
      if (next) _save(found.def, next, found.group);
    });
    host.addEventListener('change', event => {
      const sel = event.target;
      if (!sel.classList || !sel.classList.contains('set-organise-add') || !sel.value || !_canEdit()) return;
      const found = _def(sel.closest('[data-organise-step]').dataset.organiseStep);
      const next = found && editList(_settings[found.def.key], 'add', sel.value);
      if (next) _save(found.def, next, found.group);
    });
  }
}

/** Load persona lists, draw step rows on Tidy / Lookout open. */
export function refreshTidyPage(modalEl) {
  _modal = modalEl || _modal;
  if (!_modal) return Promise.resolve();
  _wire();
  if (_loading) return _loading;
  _loading = (async () => {
    try {
      const [settings, data] = await Promise.all([settingsSnapshot(), apiJson('/api/personas')]);
      _settings = settings || {};
      _personas = (data && data.personas) || [];
      _render();
    } catch (e) {
      for (const g of GROUPS) {
        const host = _modal.querySelector(g.host);
        if (host) host.textContent = friendlyError(e, 'Could not load the personas.');
      }
    }
  })().finally(() => { _loading = null; });
  return _loading;
}
