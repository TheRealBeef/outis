import { fmtDate, fmtDateTime } from '../ui/widgets/fmtTime.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { renderEmpty } from '../ui/widgets/panelStates.js';
import { makeWindowDraggable } from '../ui/window/drag.js';
import { snapModalToZone } from '../ui/window/tileManager.js?v=20261027b9';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { focusReturner } from '../ui/window/shell.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import { initMemoryInjectionTools, showPromotePanel } from './injection.js';
import { showHousekeepingResult } from '../data/housekeepingRuns.js';
import { tidyControl, runTidy } from '../data/windowTidy.js';
import { undoToast } from '../data/trash.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { mountItemQuestions, unmountItemQuestions, onQuestionCount, questionCount } from '../entities/questionsView.js';
import { relTime } from '../ui/widgets/relTime.js';
import { registerView, pushView, replaceView, sameView } from '../ui/window/viewHistory.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { btn } from '../ui/widgets/dom.js';
import { apiJson } from '../ui/boot/http.js';
import { openWindow } from '../ui/window/registry.js';
import { fetchRuleChecks, ruleCheckLine } from './ruleChecks.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { createListKit } from '../ui/widgets/listKit.js';
import { seenAdapter } from '../ui/widgets/listKitNew.js';
import { applyPrivilegeGates } from '../ui/boot/privileges.js';
import { adoptKitParts, windowEscapeLayer, decodeAnchor } from './windowKit.js';
import { renderConflicts } from './conflicts.js';
import { showLeftovers } from '../vault/absorbed.js';

const API = window.location.origin;
const showError = (...a) => uiModule.showError(...a);

const MEMORY_KINDS = ['fact', 'rule', 'pref', 'target'];
const _KIND_HINT = {
  fact: 'A one-line fact, folded later into the page it belongs on',
  rule: 'A standing order: always followed (the agent asks when it blocks the task); goes to the Rules page',
  pref: 'How you like things done ("Use metric units"): a default the task may override; goes to Preferences on the Rules page',
  target: 'An aim of yours or a project\'s',
};
const _KIND_TITLE = { fact: 'Fact', rule: 'Rule', pref: 'Preference', target: 'Target' };
const _GROUP_TITLE = { rule: 'Rules', pref: 'Preferences', fact: 'Facts', target: 'Targets' };
const _GROUP_ORDER = ['rule', 'pref', 'fact', 'target'];
const SORTS = [
  { value: 'newest', label: 'Newest', icon: 'hourglass' },
  { value: 'oldest', label: 'Oldest', icon: 'arrow-down-wide-narrow' },
  { value: 'alpha', label: 'A-Z', icon: 'list-sort' },
  { value: 'uses', label: 'Most sent', icon: 'flame' },
  { value: 'used', label: 'Most used', icon: 'check' },
  { value: 'source', label: 'By chat', icon: 'message-square' },
  { value: 'source_recent', label: 'By chat, newest', icon: 'message-square' },
];
const _bySource = sort => sort === 'source' || sort === 'source_recent';
const MANAGE = 'can_manage_memory';
const AUTOSAVE_MS = 700;
const ICO = (name, size = 14) => icon(name, { size });

const _kindOf = m => (MEMORY_KINDS.includes(m?.kind) ? m.kind : 'fact');
const _catTitle = kind => _KIND_TITLE[kind] || (String(kind || 'fact').charAt(0).toUpperCase() + String(kind || 'fact').slice(1));

const UNKNOWN_SOURCE = { key: 'unknown', kind: 'unknown', label: 'Unknown source', title: 'Unknown source' };
const PROJ = 'project:';
const CHAT_SCOPE = 'chat:';
const SOURCE_CHIP_CHARS = 28;
const _srcOf = e => (e && e.from && e.from.key ? e.from : UNKNOWN_SOURCE);
/** Source name: a chat's title (a deleted chat's kept title, or the server's "Deleted chat <id> (<date>)"). */
function _srcName(f) {
  const title = f.title || f.label || 'Unknown source';
  const base = f.kind === 'chat' || title === f.label ? title : `${f.label}: ${title}`;
  return f.gone && f.kind === 'chat' && !title.startsWith('Deleted chat') ? `${base} (deleted)` : base;
}
const _short = t => (t.length > SOURCE_CHIP_CHARS ? `${t.slice(0, SOURCE_CHIP_CHARS - 1)}…` : t);
const _inProject = (e, pid) => _srcOf(e).project === pid || e.scope === PROJ + pid;
const _chatOnly = e => String(e?.scope || '').startsWith(CHAT_SCOPE);
let _sourceCounts = new Map();

let memories = [];
let ruleLines = [];
let ruleBudget = null;
let ruleChecks = new Map();
let foldedAtoms = [];
let memoryConflicts = [];
let foldConflicts = [];
let targetReview = { expired: [], unsorted: [], days: 2 };
let memoryEntities = {};
let _have = false;
let _stale = true;

const _getJson = (path, signal) => apiJson(`${API}${path}`, { signal });

async function _fetchAll(signal) {
  const soft = p => p.catch((e) => { if (e?.name === 'AbortError') throw e; return null; });
  const [mem, lines, checks, conflicts, folded, links, targets] = await Promise.all([
    _getJson('/api/memory', signal),
    soft(_getJson('/api/memory/lines', signal)),
    soft(fetchRuleChecks()),
    soft(_getJson('/api/memory/conflicts', signal)),
    soft(_getJson('/api/memory/folded', signal)),
    soft(_getJson('/api/entities/links?target_type=memory', signal)),
    soft(_getJson('/api/memory/targets/review', signal)),
  ]);
  memories = Array.isArray(mem?.memory) ? mem.memory : (Array.isArray(mem) ? mem : []);
  ruleLines = Array.isArray(lines?.lines) ? lines.lines : [];
  ruleBudget = lines?.budget || null;
  ruleChecks = new Map((checks || []).map(r => [r.key, r]));
  memoryConflicts = Array.isArray(conflicts?.conflicts) ? conflicts.conflicts : [];
  foldConflicts = Array.isArray(conflicts?.fold) ? conflicts.fold : [];
  foldedAtoms = Array.isArray(folded?.folded) ? folded.folded : [];
  memoryEntities = links?.by_target || {};
  targetReview = {
    expired: Array.isArray(targets?.expired) ? targets.expired : [],
    unsorted: Array.isArray(targets?.unsorted) ? targets.unsorted : [],
    days: targets?.days || 2,
  };
  _have = true;
  _stale = false;
  _setBadge();
}

const LINE = 'line:';
const FOLDED = 'folded:';
function _keyOf(e) { return e._line ? LINE + e.id : e._folded ? FOLDED + e.id : String(e.id); }

/** Atoms, placed lines and folded atoms: one list. */
function _allEntries() {
  const placed = ruleLines.map(l => ({ ...l, _line: true, timestamp: l.as_of ? Date.parse(l.as_of) / 1000 : 0, uses: l.shown || 0 }));
  const folded = foldedAtoms.filter(f => !['rule', 'pref'].includes(f.kind || 'fact'))
    .map(f => ({ ...f, _folded: true, timestamp: f.folded_at || 0 }));
  return [...memories, ...placed, ...folded];
}

function _findEntry(key) {
  key = String(key || '');
  return _allEntries().find(e => _keyOf(e) === key) || null;
}

const _live = e => !e.archived;
const _waits = e => _live(e) && !!e.waits;
/** Why memories are on no page yet: server `waits.key` -> heading, in list order. */
const _WAIT_TITLE = { answer: 'Waiting for your answer', trust: 'Waiting for your trust', page: 'Waiting for their page (being edited or not trusted)',
  place: 'No page found yet, tried again each night', next: 'Go into the wiki with the next Tidy' };

function _visible(filter, sort) {
  let out = filter === 'unfiled' ? memories.filter(_waits) : _allEntries().filter(_live);
  if (filter?.startsWith(PROJ)) out = out.filter(m => _inProject(m, filter.slice(PROJ.length)));
  else if (filter && filter !== 'all' && filter !== 'unfiled') out = out.filter(m => _kindOf(m) === filter);
  if (_bySource(sort)) return _sourceOrder(out, sort);
  const by = {
    newest: (a, b) => (b.timestamp || 0) - (a.timestamp || 0),
    oldest: (a, b) => (a.timestamp || 0) - (b.timestamp || 0),
    alpha: (a, b) => (a.text || '').localeCompare(b.text || ''),
    uses: (a, b) => (b.uses || 0) - (a.uses || 0) || (b.timestamp || 0) - (a.timestamp || 0),
    used: (a, b) => (b.used || 0) - (a.used || 0) || (b.uses || 0) - (a.uses || 0),
  }[sort] || null;
  if (by) out.sort(by);
  const order = filter === 'unfiled' ? Object.keys(_WAIT_TITLE) : _GROUP_ORDER;
  const group = filter === 'unfiled' ? e => e.waits.key : _kindOf;
  return out.map((m, i) => [m, i])
    .sort((a, b) => order.indexOf(group(a[0])) - order.indexOf(group(b[0])) || a[1] - b[1])
    .map(p => p[0]);
}

/** Grouped by source: biggest (or newest) group first, unknown last; newest first inside a group. */
function _sourceOrder(list, sort) {
  const agg = new Map();
  for (const e of list) {
    const k = _srcOf(e).key;
    const g = agg.get(k) || { n: 0, latest: 0 };
    g.n += 1;
    g.latest = Math.max(g.latest, e.timestamp || 0);
    agg.set(k, g);
  }
  _sourceCounts = new Map([...agg].map(([k, g]) => [k, g.n]));
  const rank = (k) => {
    const g = agg.get(k);
    return [k === UNKNOWN_SOURCE.key ? 1 : 0, sort === 'source_recent' ? -g.latest : -g.n, sort === 'source_recent' ? -g.n : -g.latest];
  };
  const cmp = (a, b) => {
    const ka = _srcOf(a).key; const kb = _srcOf(b).key;
    if (ka !== kb) {
      const ra = rank(ka); const rb = rank(kb);
      for (let i = 0; i < ra.length; i += 1) if (ra[i] !== rb[i]) return ra[i] - rb[i];
      return ka.localeCompare(kb);
    }
    return (b.timestamp || 0) - (a.timestamp || 0);
  };
  return list.slice().sort(cmp);
}

/** Projects chip row (where a memory came from is the By chat sort's groups). */
function _projectChips(all) {
  const projects = new Map();
  for (const e of all) {
    const f = _srcOf(e);
    const pid = f.project || (String(e.scope || '').startsWith(PROJ) ? e.scope.slice(PROJ.length) : '');
    if (pid) {
      const p = projects.get(pid) || { name: f.project === pid ? f.project_name : '', n: 0 };
      p.n += 1;
      if (!p.name && f.project === pid) p.name = f.project_name;
      projects.set(pid, p);
    }
  }
  return [...projects].map(([pid, p]) => ({ key: PROJ + pid, label: _short(p.name || pid), count: p.n, group: 'Projects',
    title: 'Memories from this project\'s chats or scoped to it' }));
}

function _chips() {
  const all = _allEntries().filter(_live);
  const unfiled = memories.filter(_waits).length;
  const archived = memories.length - memories.filter(_live).length;
  const counts = {};
  for (const m of all) counts[_kindOf(m)] = (counts[_kindOf(m)] || 0) + 1;
  const have = _have;
  return [
    { key: 'all', label: 'All', count: have ? all.length : '' },
    { key: 'unfiled', label: 'Unfiled', count: have ? unfiled : '', title: 'Saved, but not on a wiki page yet; grouped by what they wait for' },
    { key: 'questions', label: 'Questions', count: questionCount('memory') || '', title: 'What Outis is not sure about in your memories' },
    { key: 'archived', label: 'Archived', icon: 'archive', count: have && archived ? archived : '', title: 'Archived memories (Archive & Trash)',
      run: () => openWindow('archive', { kind: 'memories' }) },
    ...MEMORY_KINDS.filter(k => !have || counts[k])
      .map(k => ({ key: k, label: _GROUP_TITLE[k], count: have ? counts[k] : '', title: _KIND_HINT[k], group: 'Kinds' })),
    ...(have ? _projectChips(all) : []),
  ];
}

function _setBadge() {
  const tab = document.getElementById('memory-count');
  if (tab) tab.textContent = String((_have ? _allEntries() : memories).filter(_live).length);
}

function _anchorWhere(anchor, target) {
  if (anchor === 'tool') return `when using ${target}`;
  if (anchor === 'folder') return `in ${target}/`;
  return '';
}

function _lineWhere(l) {
  const page = l.scope === 'global' ? 'Rules page' : `Project ${l.project || ''}`.trim();
  const only = l.scope === 'global' ? '' : ' (its chats only)';
  if (l.anchor === 'tool' || l.anchor === 'folder') return `${page} · ${_anchorWhere(l.anchor, l.target)}${only}`;
  if (l.anchor === 'request') return `${page} · on request: ${l.target}`;
  return l.kind === 'pref' ? `${page} · Preferences` : `${page} · Rules`;
}

function _atomWhere(m) {
  const kind = _kindOf(m);
  if (kind === 'rule' || kind === 'pref') {
    const [a, ...t] = String(m.anchor || '').split(':');
    const bits = [String(m.scope || '').startsWith('project:') ? 'project' : '', _anchorWhere(a, t.join(':'))].filter(Boolean);
    return 'waiting for your trust' + (bits.length ? ` (${bits.join(', ')})` : '');
  }
  return _chatOnly(m) ? 'kept for its chat' : (m.waits?.text || 'goes into the wiki with the next Tidy');
}

function _foldedWhere(f) {
  return f.path ? `folded into [[${String(f.path).replace(/^.*\//, '').replace(/\.md$/, '')}${f.anchor ? '#' + f.anchor : ''}]]` : 'page gone';
}

const _span = (text, cls = 'memory-item-source', title = '') => `<span class="${cls}"${title ? ` title="${esc(title)}"` : ''}>${esc(text)}</span>`;
const _badge = (kind, title) => `<span class="memory-cat-badge memory-cat-${esc(kind)}" title="${esc(title || '')}">${esc(kind)}</span>`;

/** Where it came from: a chip; click = the By chat view at its group. */
function _srcChipHtml(e) {
  const f = _srcOf(e);
  const what = f.kind === 'unknown' ? 'No source recorded' : `From ${f.label.toLowerCase()} "${f.title}"${f.gone ? ' (deleted)' : f.trashed ? ' (in Trash)' : ''}`;
  return `<button type="button" class="memory-entity-chip memory-source-chip" data-source-key="${esc(f.key)}"`
    + ` title="${esc(what)}; show it with the rest from there (By chat)">${esc(_srcName(f))}</button>`;
}

/** Chat-only target: badge with its expiry ("expired" once past). */
function _chatOnlyBadge(m) {
  if (!_chatOnly(m)) return '';
  const day = String(m.expires || '');
  const past = day && Date.parse(`${day}T00:00:00Z`) + 86400000 <= Date.now();
  const when = day ? fmtDate(`${day}T00:00:00Z`, { timeZone: 'UTC' }) : '';
  const label = past ? 'chat only · expired' : `chat only${when ? ` · until ${when}` : ''}`;
  const title = past ? 'Only for the chat it came from; its date passed, so it waits for your review (keep, make lasting or move to Trash)'
    : 'Recalled only in the chat it came from; after this date it waits for your review';
  return `<span class="memory-cat-badge memory-chat-only${past ? ' memory-chat-only-expired' : ''}" title="${esc(title)}">${esc(label)}</span>`;
}

function _entityChipsHtml(memoryId) {
  const linked = memoryEntities[String(memoryId)] || [];
  if (!linked.length) return '';
  return `<span class="memory-entity-chips">${linked.map(e => `<button type="button" class="memory-entity-chip" data-entity-id="${esc(e.id)}"`
    + ` data-kind="${esc(e.kind || '')}" title="Open entity ${esc(e.name)}">${esc(e.name)}</button>`).join('')}</span>`;
}

function _atomMeta(m) {
  const kind = _kindOf(m);
  const bits = [];
  if (m.archived) bits.push(`<span class="memory-cat-badge" title="On your user page; not recalled as a memory any more">archived</span>`);
  bits.push(_badge(kind, (kind === 'rule' || kind === 'pref')
    ? `${_catTitle(kind)} waiting for your trust: once trusted (Trust window) it moves to the Rules page` : _KIND_HINT[kind]));
  bits.push(_span(_atomWhere(m), 'memory-item-source memory-item-where'));
  if (String(m.scope || '').startsWith('project:')) {
    bits.push(`<span class="memory-cat-badge" title="Recalled only in this project's chats (${esc(m.scope.slice(8))})">project</span>`);
  }
  const only = _chatOnlyBadge(m);
  if (only) bits.push(only);
  bits.push(_srcChipHtml(m));
  const uses = Number(m.uses || 0);
  if (uses > 0) bits.push(_span(`${uses}×`, 'memory-item-uses', `Injected into chat context ${uses} time${uses === 1 ? '' : 's'}`));
  const used = Number(m.used || 0);
  if (used > 0) bits.push(_span(`used ${used}`, 'memory-item-uses', `The agent used it (cited or opened) in ${used} turn${used === 1 ? '' : 's'}`));
  if (m.timestamp) bits.push(_span(relTime(m.timestamp), 'memory-item-time', fmtDateTime(m.timestamp * 1000)));
  return bits.join('');
}

function _lineMeta(l) {
  const bits = [_badge(_kindOf(l), _KIND_HINT[_kindOf(l)]), _span(_lineWhere(l), 'memory-item-source memory-item-where')];
  if (!l.trusted) bits.push(_span('change waits in Trust'));
  if (l.shown || l.used || l.corrected) {
    bits.push(_span(`shown ${l.shown || 0} · used ${l.used || 0} · corrected ${l.corrected || 0}${l.tokens ? ` · ~${l.tokens} tokens/turn` : ''}`, 'memory-item-uses',
      'Turns in the last 90 days that showed this line, that used it, and, in the last 30 days, that you then corrected (denied, stopped, regenerated or edited) or where a tool failed; tokens = what the line costs each turn it is sent'));
  }
  if (l.as_of) bits.push(_span(`as of ${l.as_of}`, 'memory-item-time'));
  bits.push(_srcChipHtml(l));
  return bits.join('');
}

function _foldedMeta(f) {
  const bits = [_badge(_kindOf(f), _KIND_HINT[_kindOf(f)]), _span(_foldedWhere(f), 'memory-item-source memory-item-where'), _srcChipHtml(f)];
  if (f.as_of) bits.push(_span(`as of ${f.as_of}`, 'memory-item-time'));
  return bits.join('');
}

function _rowHtml(e) {
  const text = `<span class="memory-item-text">${esc(e.text || '')}</span>`;
  if (e._line) {
    return `<div class="memory-item memory-placed-item" data-line-id="${esc(e.id)}"><div class="memory-item-content">${text}`
      + `<div class="memory-item-meta">${_lineMeta(e)}</div></div></div>`;
  }
  if (e._folded) {
    return `<div class="memory-item memory-placed-item" data-folded-id="${esc(e.id)}"><div class="memory-item-content">${text}`
      + `<div class="memory-item-meta">${_foldedMeta(e)}</div></div></div>`;
  }
  return `<div class="memory-item" data-memory-id="${esc(e.id)}"><div class="memory-item-content">${text}`
    + `<div class="memory-item-meta">${_atomMeta(e)}${_entityChipsHtml(e.id)}</div></div></div>`;
}

function _budgetBanner(filter) {
  if (!ruleBudget || !ruleLines.length || !['all', 'rule', 'pref'].includes(filter || 'all')) return null;
  const used = Number(ruleBudget.global || 0);
  const target = Number(ruleBudget.target || 0);
  const over = !!target && used > target;
  const el = document.createElement('span');
  el.className = 'memory-budget-line' + (over ? ' memory-budget-over' : '');
  el.title = 'Every chat carries your rules and preferences (project ones only in that project\'s chats)';
  el.textContent = `Always on: ${used.toLocaleString()} characters, aim for about ${(target / 1000).toLocaleString()}k`
    + (over ? '. The next Tidy merges, shortens and moves what it can' : '');
  return { el, over };
}

async function _promote(memory, anchorEl) {
  const kind = _kindOf(memory);
  if (kind !== 'rule' && kind !== 'target') { showPromotePanel(anchorEl, memory, () => _refresh()); return; }
  try {
    const data = await apiJson(`${API}/api/memory/${encodeURIComponent(memory.id)}/promote-to-profile`, { body: {} });
    uiModule.showToast(kind === 'rule' ? `Rule added to ${data.page}; always on from the next message` : `Goal added to ${data.page} (Goals)`);
  } catch (err) { showError(`Could not move the ${kind}: ${err.message}`); }
  _refresh();
}

async function _setArchived(memory, on) {
  const fd = new FormData();
  fd.append('archived', on ? 'true' : 'false');
  try { await apiJson(`${API}/api/memory/${encodeURIComponent(memory.id)}/archive`, { form: fd }); }
  catch (err) { showError(`Could not ${on ? 'archive' : 'restore'} it: ${err.message}`); }
  _refresh();
}

async function _openAsPage(memory) {
  try {
    const page = await apiJson(`${API}/api/memory/${encodeURIComponent(memory.id)}/page`);
    window.libraryModule?.openPage?.(page.path, page.page_id);
  } catch (err) {
    console.warn('memory page lookup failed', err);
    showError('Could not open the memory page');
  }
}

function _openPath(path) {
  if (path) window.libraryModule?.openPage?.(path);
}

async function _editLine(line, body, done) {
  try {
    const out = await apiJson(`${API}/api/memory/lines/edit`, { body: { id: line.id, hash: line.hash, ...body } });
    if (out?.warning) uiModule.showToast(out.warning);
    else if (done) uiModule.showToast(done);
  } catch (err) { showError('Could not change the line: ' + err.message); }
  await _refresh();
}

async function _deleteFolded(f) {
  try {
    const out = await apiJson(`${API}/api/memory/folded/${encodeURIComponent(f.id)}/delete`, { method: 'POST' });
    await _refresh();
    showLeftovers(out.leftovers);
    if (!out.job) { uiModule.showToast('Its line is no longer on the page'); return; }
    uiModule.undoToastFor(`Removed its line from ${out.path}`, async () => {
      await apiJson(`${API}/api/memory/folded/${encodeURIComponent(f.id)}/undo`, { body: { job: out.job } });
      await _refresh();
    });
  } catch (e) {
    showError(`Could not delete: ${e.message || e}`);
  }
}

async function _forgetFolded(f) {
  const ok = await uiModule.styledConfirm('Forget this memory for good? Its line leaves the page and the page history; no Undo.',
    { confirmText: 'Forget', title: 'Forget memory', danger: true });
  if (!ok) return;
  try {
    const out = await apiJson(`${API}/api/memory/folded/${encodeURIComponent(f.id)}/forget`, { method: 'POST' });
    await _refresh();
    uiModule.showToast('Forgotten');
    showLeftovers(out?.leftovers);
  } catch (e) {
    showError('Could not forget it');
  }
}

export async function deleteMemory(id) {
  try {
    const out = await apiJson(`${API}/api/memory/${encodeURIComponent(id)}`, { method: 'DELETE' });
    undoToast('Memory moved to Trash', out.undo?.source || 'memories', out.undo?.id || id, { onRestored: () => _refresh() });
  } catch (error) {
    showError(`Could not delete the memory: ${error.message || error}`);
    return;
  }
  kit?.remove(String(id));
  _refresh();
}

/** Row menu (kebab, right click, phone long press). */
function _menu(e) {
  const run = fn => () => fn();
  if (e._line) {
    const toRule = e.kind === 'pref';
    return [
      { label: 'Edit', icon: ICO('square-pen'), run: () => { kit._focusNext = true; kit.open(_keyOf(e)); } },
      { label: 'Open page', icon: ICO('file-text'), run: run(() => _openPath(e.path)) },
      { label: toRule ? 'Make rule' : 'Make preference', icon: ICO('repeat'),
        run: run(() => _editLine(e, { kind: toRule ? 'rule' : 'pref' }, toRule ? 'Now a rule' : 'Now a preference')) },
      { label: 'Remove', icon: ICO('trash-2'), danger: true, run: run(() => _editLine(e, { delete: true }, 'Removed (Undo in the page history)')) },
    ];
  }
  if (e._folded) {
    return [
      e.path ? { label: 'Open page', icon: ICO('file-text'), run: run(() => _openPath(e.path)) } : null,
      e.path ? { label: 'Remove from page', icon: ICO('trash-2'), danger: true, run: run(() => _deleteFolded(e)) } : null,
      { label: 'Forget', icon: ICO('x'), danger: true, run: run(() => _forgetFolded(e)) },
    ].filter(Boolean);
  }
  const kind = _kindOf(e);
  const promote = kind === 'rule' ? 'Move to Rules page' : kind === 'target' ? 'Move to Goals' : 'Add to user page';
  return [
    { label: 'Edit', icon: ICO('square-pen'), run: () => { kit._focusNext = true; kit.open(_keyOf(e)); } },
    { label: 'Open as page', icon: ICO('file-text'), run: run(() => _openAsPage(e)) },
    { label: 'Select', icon: ICO('circle-dot'), run: () => kit.select.enterWith(_keyOf(e)) },
    { label: promote, icon: ICO('user'), run: () => kit.open(_keyOf(e)).then(() => _promote(e, kit.detailEl.querySelector('.memory-detail-actions') || kit.detailEl)) },
    { label: e.archived ? 'Restore' : 'Archive', icon: ICO('archive'), run: run(() => _setArchived(e, !e.archived)) },
    { label: 'Move to Trash', icon: ICO('trash-2'), danger: true, run: run(() => deleteMemory(e.id)) },
  ];
}

function _detailHead(e) {
  const kind = _kindOf(e);
  const what = e._line ? `${_catTitle(kind)} on ${e.scope === 'global' ? 'the Rules page' : 'a project page'}`
    : e._folded ? 'Folded memory' : _catTitle(kind);
  return `<div class="memory-detail-head">${_badge(kind, _KIND_HINT[kind])}<span class="memory-detail-title">${esc(what)}</span></div>`;
}

const _actBtn = (label, iconName, onClick, extra = '') =>
  btn(label, `memory-toolbar-btn${extra ? ' ' + extra : ''}`, onClick, { icon: iconName, iconSize: 12, span: true });

function _field(label, control) {
  const wrap = document.createElement('label');
  wrap.className = 'memory-detail-field';
  const l = document.createElement('span');
  l.className = 'memory-detail-label';
  l.textContent = label;
  wrap.append(l, control);
  return wrap;
}

/** Autosaving text box: save(text) on pause and on blur; status line says where it is. */
function _autosaveText(value, save, statusEl) {
  const ta = document.createElement('textarea');
  ta.className = 'styled-prompt-input memory-detail-text';
  ta.rows = 3;
  ta.value = value || '';
  ta.setAttribute('aria-label', 'Memory text');
  let timer = null;
  let last = ta.value;
  const flush = async () => {
    clearTimeout(timer);
    timer = null;
    const next = ta.value.trim();
    if (!next || next === last.trim()) return;
    last = ta.value;
    statusEl.textContent = 'Saving…';
    const ok = await save(next);
    statusEl.textContent = ok ? 'Saved' : 'Not saved';
  };
  ta.addEventListener('input', () => { statusEl.textContent = ''; clearTimeout(timer); timer = setTimeout(flush, AUTOSAVE_MS); });
  ta.addEventListener('blur', flush);
  ta.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); flush(); }
  });
  ta._flush = flush;
  return ta;
}

async function _saveAtom(memory, patch) {
  const params = new URLSearchParams({ text: patch.text ?? memory.text, kind: patch.kind ?? _kindOf(memory) });
  if (patch.scope != null) params.set('scope', patch.scope);
  try {
    const out = await apiJson(`${API}/api/memory/${encodeURIComponent(memory.id)}`, { method: 'PUT', form: params, fallback: 'Failed to update memory' });
    if (patch.scope != null) {
      _refresh();
      return true;
    }
    if (out.rule_page) {
      uiModule.showToast(`Rule added to ${out.rule_page}`);
      kit?.close();
      _refresh();
      return true;
    }
    Object.assign(memory, patch);
    kit?.patch(memory);
    return true;
  } catch (error) {
    showError(error.message || 'Failed to update memory');
    return false;
  }
}

/** Target: Lasting or Only its chat (expires, then waits for review); needs the chat it was saved in. */
function _scopeField(memory, status) {
  const sel = document.createElement('select');
  sel.className = 'memory-edit-cat-select memory-detail-scope';
  sel.setAttribute('aria-label', 'How long the target lasts');
  const hasChat = !!memory.session_id;
  sel.innerHTML = '<option value="global">Lasting</option>'
    + `<option value="chat"${hasChat ? '' : ' disabled'}>Only its chat${hasChat ? '' : ' (no chat recorded)'}</option>`;
  sel.value = _chatOnly(memory) ? 'chat' : 'global';
  sel.title = _chatOnly(memory) && memory.expires ? `Only its chat; then it waits for your review (date ${memory.expires})` : 'Lasting: recalled in every chat';
  sel.addEventListener('change', async () => {
    status.textContent = 'Saving…';
    const ok = await _saveAtom(memory, { scope: sel.value });
    status.textContent = ok ? 'Saved' : 'Not saved';
  });
  return _field('Lasts', sel);
}

/** Detail action: the chat (or automation chat) it came from, when that chat is still there. */
function _openChatBtn(acts, e) {
  const f = _srcOf(e);
  if (f.chat && !f.gone) acts.prepend(_actBtn(f.kind === 'automation' ? 'Open automation chat' : 'Open chat', 'message-square', () => _openChat(f)));
}

function _renderAtomDetail(el, memory, ctx) {
  const status = document.createElement('span');
  status.className = 'memory-detail-status';
  status.setAttribute('aria-live', 'polite');
  const ta = _autosaveText(memory.text, text => _saveAtom(memory, { text }), status);
  const kindSel = document.createElement('select');
  kindSel.className = 'memory-edit-cat-select memory-detail-kind';
  kindSel.setAttribute('aria-label', 'Memory kind');
  _fillCategorySelect(kindSel, _kindOf(memory));
  kindSel.addEventListener('change', async () => {
    status.textContent = 'Saving…';
    const ok = await _saveAtom(memory, { kind: kindSel.value, text: ta.value.trim() || memory.text });
    status.textContent = ok ? 'Saved' : 'Not saved';
  });
  const top = document.createElement('div');
  top.className = 'memory-detail-row';
  top.append(_field('Kind', kindSel));
  if (_kindOf(memory) === 'target') top.append(_scopeField(memory, status));
  top.append(status);
  const meta = document.createElement('div');
  meta.className = 'memory-item-meta memory-detail-meta';
  meta.innerHTML = _atomMeta(memory);
  const trust = document.createElement('div');
  trust.className = 'memory-detail-trust';
  import('../trust/review.js').then(m => m.decorateItemChip(trust, ['memory'], memory.id)).catch(() => {});
  const links = document.createElement('div');
  links.className = 'memory-detail-links';
  const linked = memoryEntities[String(memory.id)] || [];
  if (linked.length) {
    links.innerHTML = `<span class="memory-detail-label">Linked</span>${_entityChipsHtml(memory.id)}`;
    links.addEventListener('click', ev => _openEntityChip(ev));
  }
  const acts = document.createElement('div');
  acts.className = 'memory-review-actions memory-detail-actions';
  const kind = _kindOf(memory);
  const promote = kind === 'rule' ? 'Move to Rules page' : kind === 'target' ? 'Move to Goals' : 'Add to user page';
  acts.append(
    _actBtn('Open as page', 'file-text', () => _openAsPage(memory)),
    _actBtn(promote, 'user', () => _promote(memory, acts)),
    _actBtn(memory.archived ? 'Restore' : 'Archive', 'archive', () => _setArchived(memory, !memory.archived)),
    _actBtn('Move to Trash', 'trash-2', () => deleteMemory(memory.id), 'danger'),
  );
  _openChatBtn(acts, memory);
  const talk = document.createElement('div');
  talk.className = 'item-talk-host memory-item-talk';
  const dates = document.createElement('div');
  dates.className = 'memory-detail-dates';
  import('../ui/widgets/timeline.js').then(m => m.mountMemoryDates(dates, memory.id, { signal: ctx.signal })).catch(() => { dates.remove(); });
  el.append(_field('Text', ta), top, dates, meta, trust, links, acts, talk);
  import('../ui/widgets/itemTalk.js').then(m => m.mountItemTalk(talk, {
    type: 'memory', id: memory.id, noun: 'memory',
    onChanged: async () => {
      try {
        const fresh = (await _getJson(`/api/memory/${encodeURIComponent(memory.id)}`))?.memory;
        if (!fresh || ctx.signal.aborted) return;
        Object.assign(memory, fresh);
        kit?.patch(memory);
        kit?.refreshTab('details');
      } catch (_) { /* fields stay as shown */ }
    },
  })).catch(() => {});
  if (ctx.kit?._focusNext) { ctx.kit._focusNext = false; ta.focus(); ta.select(); }
}

function _renderLineDetail(el, line) {
  const status = document.createElement('span');
  status.className = 'memory-detail-status';
  status.setAttribute('aria-live', 'polite');
  const ta = _autosaveText(line.text, async (text) => { await _editLine(line, { text }, null); return true; }, status);
  const meta = document.createElement('div');
  meta.className = 'memory-item-meta memory-detail-meta';
  meta.innerHTML = _lineMeta(line);
  el.append(_field('Text', ta), status, meta);
  const check = line.kind === 'rule' ? ruleChecks.get(line.id) : null;
  if (check) {
    const holder = document.createElement('div');
    holder.className = 'memory-detail-check';
    const draw = (r) => { ruleChecks.set(r.key, r); holder.replaceChildren(ruleCheckLine(r, { edit: false, onChange: draw })); };
    draw(check);
    el.appendChild(holder);
  }
  const toRule = line.kind === 'pref';
  const acts = document.createElement('div');
  acts.className = 'memory-review-actions memory-detail-actions';
  acts.append(
    _actBtn(toRule ? 'Make rule' : 'Make preference', 'repeat',
      () => _editLine(line, { kind: toRule ? 'rule' : 'pref' }, toRule ? 'Now a rule' : 'Now a preference')),
    _actBtn('Open page', 'file-text', () => _openPath(line.path)),
    _actBtn('Remove', 'trash-2', () => _editLine(line, { delete: true }, 'Removed (Undo in the page history)'), 'danger'),
  );
  el.appendChild(acts);
}

function _renderFoldedDetail(el, f) {
  const text = document.createElement('p');
  text.className = 'memory-detail-quote';
  text.textContent = f.text || '';
  const meta = document.createElement('div');
  meta.className = 'memory-item-meta memory-detail-meta';
  meta.innerHTML = _foldedMeta(f);
  const acts = document.createElement('div');
  acts.className = 'memory-review-actions memory-detail-actions';
  if (f.path) acts.append(_actBtn('Open page', 'file-text', () => _openPath(f.path)), _actBtn('Remove from page', 'trash-2', () => _deleteFolded(f), 'danger'));
  acts.append(_actBtn('Forget', 'x', () => _forgetFolded(f), 'danger'));
  _openChatBtn(acts, f);
  el.append(text, meta, acts);
}

const DETAIL_TABS = [
  {
    key: 'details', label: 'Details',
    load: async item => item,
    render: (el, item, _data, ctx) => {
      el.classList.add('memory-detail');
      if (item._line) _renderLineDetail(el, item);
      else if (item._folded) _renderFoldedDetail(el, item);
      else _renderAtomDetail(el, item, ctx);
    },
  },
];

function _openEntityChip(ev) {
  const chip = ev.target.closest('.memory-entity-chip[data-entity-id]');
  if (!chip) return false;
  ev.stopPropagation();
  ev.preventDefault();
  const id = chip.dataset.entityId;
  lazyOpen(() => import('../entities/index.js?v=20261027b9'), m => m.openEntity(id), 'the entity');
  return true;
}

function _reviewBox(cls, title) {
  const box = document.createElement('div');
  box.className = `memory-review-box ${cls}`;
  const head = document.createElement('div');
  head.className = 'memory-review-head';
  const t = document.createElement('span');
  t.className = 'memory-review-title';
  t.textContent = title;
  head.appendChild(t);
  box.appendChild(head);
  return { box, head };
}

function _renderReview() {
  const host = document.getElementById('memory-review');
  if (!host) return;
  host.replaceChildren();
  renderConflicts(host, {
    pairs: memoryConflicts, folds: foldConflicts, box: _reviewBox, onChanged: () => _refresh(), openPath: _openPath,
    openChat: (sid) => sessionModule?.selectSession?.(sid),
  });
  _renderTargetReview(host);
  host.hidden = !host.childElementCount;
}

const _TARGET_ACTS = {
  expired: [
    ['extend', 'Keep for its chat', 'clock', 'Only its chat, for another few days'],
    ['lasting', 'Make lasting', 'check', 'Recalled in every chat from now on'],
    ['trash', 'Move to Trash', 'trash-2', 'Undo in the toast or the Trash'],
  ],
  unsorted: [
    ['chat', 'Only its chat', 'message-square', 'It mattered only in the chat it came from: chat-only, expires, then asks again'],
    ['lasting', 'Lasting', 'check', 'Keep it as a lasting aim (not asked again)'],
    ['trash', 'Move to Trash', 'trash-2', 'Undo in the toast or the Trash'],
  ],
};

async function _settleTargets(ids, action) {
  try {
    const out = await apiJson(`${API}/api/memory/targets/settle`, { body: { ids, action } });
    if (action === 'trash') {
      undoToast(`Moved ${_plural(out.changed || 0)} to Trash`, 'memories', out.undo?.ids || out.ids || [], { onRestored: () => _refresh() });
    } else {
      uiModule.showToast(action === 'lasting' ? 'Now lasting' : action === 'chat' ? 'Now only for its chat' : 'Kept for its chat a while longer');
    }
  } catch (e) {
    showError(`Could not change those targets: ${e.message || e}`);
  }
  await _refresh();
}

function _targetRow(m, which) {
  const row = document.createElement('div');
  row.className = 'memory-target-review-row';
  row.dataset.memoryId = m.id;
  const text = document.createElement('span');
  text.className = 'memory-item-text';
  text.textContent = m.text || '';
  const meta = document.createElement('div');
  meta.className = 'memory-item-meta';
  meta.innerHTML = (which === 'expired' ? _chatOnlyBadge(m) : '') + _srcChipHtml(m)
    + (m.timestamp ? _span(relTime(m.timestamp), 'memory-item-time', fmtDateTime(m.timestamp * 1000)) : '');
  const acts = document.createElement('div');
  acts.className = 'memory-review-actions';
  for (const [act, label, ic, title] of _TARGET_ACTS[which]) {
    if (act === 'chat' && !m.session_id) continue;
    const b = _actBtn(label, ic, () => _settleTargets([m.id], act), act === 'trash' ? 'danger' : '');
    b.title = title;
    b.dataset.targetAct = act;
    acts.appendChild(b);
  }
  row.append(text, meta, acts);
  return row;
}

function _renderTargetReview(host) {
  const parts = [
    ['expired', 'memory-target-expired', n => `Chat-only targets past their date (${n})`,
      'Kept only for the chat they came from; their date passed. Nothing is deleted until you choose.'],
    ['unsorted', 'memory-target-unsorted', n => `Targets saved from a chat, before chat-only targets existed (${n})`,
      'One-off check: mark the ones that only mattered in their chat, keep the lasting ones.'],
  ];
  for (const [which, cls, title, hint] of parts) {
    const list = targetReview[which] || [];
    if (!list.length) continue;
    const { box, head } = _reviewBox(cls, title(list.length));
    const all = document.createElement('span');
    all.className = 'memory-source-acts';
    const ids = list.map(m => m.id);
    const allTrash = btn('Move all to Trash', 'lk-link', () => _settleTargets(ids, 'trash'));
    all.appendChild(allTrash);
    head.appendChild(all);
    const p = document.createElement('p');
    p.className = 'memory-desc';
    p.textContent = hint;
    box.appendChild(p);
    for (const m of list) box.appendChild(_targetRow(m, which));
    box.addEventListener('click', (ev) => {
      const chip = ev.target.closest('.memory-source-chip[data-source-key]');
      if (!chip) return;
      const f = (list.find(m => _srcOf(m).key === chip.dataset.sourceKey) || {}).from;
      if (f?.chat && !f.gone) { ev.preventDefault(); _openChat(f); }
    });
    host.appendChild(box);
  }
}

/** Memory Tidy now (all steps, or ``step``); the slash command and tour use it too. */
export function tidyMemories(step = '') {
  const ctl = kit?.bar.querySelector('.tidy-split');
  return ctl?._tidy ? ctl._tidy.run(step) : runTidy('memory', step, { onDone: () => _refresh() });
}

const _plural = n => `${n} ${n === 1 ? 'memory' : 'memories'}`;

/** Move to Trash: atoms, and folded atoms / placed rules (their lines leave the page; restore puts them back). */
async function _bulkTrash(ids) {
  const atoms = ids.filter(id => !id.startsWith(LINE) && !id.startsWith(FOLDED));
  const folded = ids.filter(id => id.startsWith(FOLDED)).map(id => id.slice(FOLDED.length));
  const lines = ids.filter(id => id.startsWith(LINE)).map(id => _findEntry(id)).filter(Boolean);
  folded.push(...lines.filter(l => l.memory).map(l => String(l.memory)));
  const handWritten = lines.filter(l => !l.memory).length;
  if (!atoms.length && !folded.length) {
    uiModule.showToast('Lines you wrote on the Rules page are removed there, one by one');
    return false;
  }
  const out = await apiJson(`${API}/api/memory/bulk-delete`, { body: { ids: atoms, folded } });
  const skipped = handWritten + (out.missed || 0);
  if (out.run) showHousekeepingResult(out.run, { onUndone: () => _refresh() });
  else {
    undoToast(`Moved ${_plural(out.deleted || 0)} to Trash`, out.undo?.source || 'memories', out.undo?.ids || out.ids || [],
      { onRestored: () => _refresh() });
  }
  if (skipped) uiModule.showToast(`${skipped} left: remove ${skipped === 1 ? 'it' : 'them'} on ${skipped === 1 ? 'its' : 'their'} page`);
  showLeftovers(out.leftovers);
  _stale = true;
  return undefined;
}

function _groupOf(e) {
  if (kit?.state.filter === 'unfiled' && e.waits && !_bySource(kit.state.sort)) return { key: `wait-${e.waits.key}`, label: _WAIT_TITLE[e.waits.key] || 'Not on a page yet' };
  if (!_bySource(kit?.state.sort)) return { key: _kindOf(e), label: _GROUP_TITLE[_kindOf(e)] || _catTitle(_kindOf(e)) };
  const f = _srcOf(e);
  return { key: f.key, label: `${_srcName(f)} —`, data: f, count: kit?.state.q ? undefined : _sourceCounts.get(f.key) };
}

function _groupExtra(head) {
  const f = head.data;
  if (!f) return '';
  const n = head.total ?? head.count;
  const key = esc(f.key);
  const open = f.chat && !f.gone
    ? `<button type="button" class="lk-link" data-source-act="open" data-source-key="${key}">Open ${f.kind === 'automation' ? 'automation chat' : 'chat'}</button>` : '';
  return `<span class="memory-source-noun">${n === 1 ? 'memory' : 'memories'}</span><span class="memory-source-acts">${open}`
    + `<button type="button" class="lk-link" data-source-act="select" data-source-key="${key}">Select all</button>`
    + `<button type="button" class="lk-link" data-source-act="forget" data-source-key="${key}" data-needs-privilege="${MANAGE}">Forget all</button></span>`;
}

function _sourceEntries(key) {
  return _visible(kit?.state.filter || 'all', kit?.state.sort || 'newest').filter(e => _srcOf(e).key === key);
}

function _openChat(f) {
  if (!f?.chat) return;
  sessionModule?.selectSession?.(f.chat);
}

function _selectSource(key) {
  const sel = kit?.select;
  if (!sel) return;
  if (!sel.isActive()) sel.enter({ render: false });
  for (const e of _sourceEntries(key)) sel.toggleId(_keyOf(e), true);
  sel.enterWith(null);
}

async function _forgetSource(key) {
  const list = _sourceEntries(key);
  const f = _srcOf(list[0]);
  const n = list.length;
  const ok = await uiModule.styledConfirm(
    `Forget all ${_plural(n)} from ${f.label.toLowerCase()} "${f.title}" for good? Folded lines leave their pages and the page history, copies in the Trash go too; there is no Undo.`,
    { confirmText: `Forget ${_plural(n)}`, title: 'Forget memories', danger: true });
  if (!ok) return;
  try {
    const out = await apiJson(`${API}/api/memory/sources/forget`, { body: { source: key } });
    uiModule.showToast(`Forgot ${_plural(out.forgotten || 0)}`);
    showLeftovers(out.leftovers);
  } catch (e) {
    showError(`Could not forget them: ${e.message || e}`);
  }
  await _refresh();
}

function _onSourceAct(ev) {
  const b = ev.target.closest('[data-source-act]');
  if (!b || !kit?.list.contains(b)) return;
  ev.preventDefault();
  ev.stopPropagation();
  const key = b.dataset.sourceKey;
  const act = b.dataset.sourceAct;
  if (act === 'open') _openChat(_srcOf(_sourceEntries(key)[0]));
  else if (act === 'select') _selectSource(key);
  else if (act === 'forget') _forgetSource(key);
}

/** Row source chip: the By chat view, scrolled to that chat's group (no single-source filter: groups are the
 *  view; the Select all / Forget all links on the group head act on it). */
function _showSourceGroup(ev) {
  const chip = ev.target.closest('.memory-source-chip[data-source-key]');
  if (!chip || !kit) return false;
  ev.stopPropagation();
  ev.preventDefault();
  const key = chip.dataset.sourceKey;
  (async () => {
    if (!_bySource(kit.state.sort)) {
      const sel = document.getElementById('memory-sort');
      if (sel) { sel.value = 'source'; sel.dispatchEvent(new Event('change', { bubbles: true })); }
      await kit.reload({ keepScroll: true });
    }
    const head = () => kit.list.querySelector(`.lk-group-head[data-group="${CSS.escape(key)}"]`);
    head()?.querySelector('.lk-group-toggle[aria-expanded="false"]')?.click();
    const first = _sourceEntries(key)[0];
    if (first) kit.reveal(_keyOf(first));
    head()?.scrollIntoView({ block: 'start' });
  })();
  return true;
}

async function _bulkReview(ids) {
  const atoms = ids.filter(id => !id.startsWith(LINE) && !id.startsWith(FOLDED));
  const m = await import('../projects/reviewStart.js');
  const b = kit?.root.querySelector('#memory-bulk-review');
  await m.reviewPicked('memories', atoms.map(id => `mem:${id}`), b);
  return undefined;
}

let kit = null;

function _ensureKit() {
  if (kit) return kit;
  const host = document.getElementById('memory-kit-host');
  if (!host) return null;
  kit = createListKit(host, {
    key: 'memory',
    title: 'Memories',
    titleFromNav: false,
    noun: ['memory', 'memories'],
    icon: 'memory',
    layout: 'split',
    rows: 'list',
    id: _keyOf,
    ids: {
      search: 'memory-search', sort: 'memory-sort', select: 'memory-select-btn',
      selectBar: 'memory-bulk-bar', selectAll: 'memory-select-all', selectCount: 'memory-selected-count',
      cancel: 'memory-bulk-cancel', list: 'memory-list', detail: 'memory-detail',
    },
    load: async ({ filter, sort, signal }) => {
      if (_stale || !_have) await _fetchAll(signal);
      return _visible(filter, sort);
    },
    fetchItem: async id => _findEntry(id),
    search: { placeholder: 'Search memories…', label: 'Search memories', text: e => `${e.text || ''} ${_kindOf(e)} ${_srcName(_srcOf(e))}` },
    chips: _chips(),
    filter: 'all',
    sort: { options: SORTS, value: 'newest', label: 'Sort memories' },
    actions: [
      { key: 'new', label: 'New memory', primary: true, icon: 'plus', title: 'Add a memory by hand',
        run: () => _openAdd('new-memory-input'),
        menu: [
          { key: 'hand', label: 'Write one', icon: 'square-pen', run: () => _openAdd('new-memory-input') },
          { key: 'import', label: 'Import from a file…', icon: 'download', title: 'The AI reads it and suggests memories you approve',
            run: () => document.getElementById('memory-import-btn')?.click() },
          { key: 'export', label: 'Export all…', icon: 'upload', run: () => document.getElementById('memory-export-btn')?.click() },
        ] },
    ],
    review: { title: 'Review: walk through these with the agent, one by one (it asks, you confirm, correct or add)',
      run: () => import('../projects/reviewStart.js').then(m => m.openListReview('memories')) },
    tidy: () => tidyControl('memory', { id: 'memory-tidy-btn', onDone: () => _refresh() }),
    select: {
      actions: [
        { key: 'review', id: 'memory-bulk-review', label: 'Review picked', icon: 'circle-check', title: 'Walk through the picked ones with the agent', run: ids => _bulkReview(ids) },
        { key: 'trash', id: 'memory-bulk-delete', label: 'Move to Trash', icon: 'trash-2', danger: true, run: ids => _bulkTrash(ids) },
      ],
      errorText: 'Could not change those memories.',
    },
    row: e => _rowHtml(e),
    group: e => _groupOf(e),
    groupCollapse: true,
    groupExtra: head => _groupExtra(head),
    menu: e => _menu(e),
    onRowClick: (_item, ev) => _openEntityChip(ev) || _showSourceGroup(ev),
    views: { questions: { render: (el, k) => mountItemQuestions(el, { type: 'memory', query: () => k.state.q }), leave: (el) => unmountItemQuestions(el) } },
    empty: { text: 'No memories yet.', icon: 'memory', action: { label: 'New memory', run: () => _showMemoryTab('add') },
      matchText: 'No memories match your search.' },
    errorText: "Couldn't load memories.",
    loadingText: 'Loading memories…',
    newness: seenAdapter('memory'),
    detail: { head: e => _detailHead(e), defaultTab: 'details', tabs: DETAIL_TABS },
    escapeLayer: windowEscapeLayer,
    onLoad: () => _afterLoad(),
    onDraw: () => _decorateTrust(),
    onDetail: (item) => _step(item ? { open: _keyOf(item) } : null),
  });
  adoptKitParts(kit, 'memory');
  onQuestionCount(() => kit.setChips(_chips()));
  kit.list.addEventListener('click', _onSourceAct);
  const review = document.createElement('div');
  review.id = 'memory-review';
  review.className = 'memory-review';
  review.hidden = true;
  const sugg = document.createElement('div');
  sugg.id = 'memory-suggestions-body';
  sugg.className = 'memory-suggestions hidden';
  kit.slot.append(review, sugg);
  kit.bar.querySelector('.tidy-split')?.setAttribute('data-needs-privilege', MANAGE);
  kit.bar.querySelector('[data-action="review"]')?.setAttribute('data-review-list', 'memories');
  applyPrivilegeGates(kit.root);
  kit.layoutBar();
  return kit;
}

function _afterLoad() {
  if (!kit) return;
  kit.setChips(_chips());
  const b = _budgetBanner(kit.state.filter);
  kit.setBanner(b ? b.el : null, { tone: b?.over ? 'over' : '' });
  _renderReview();
  if (kit.state.openId && !_findEntry(kit.state.openId)) kit.close();
}

let _trustQueued = false;
function _decorateTrust() {
  if (!kit || _trustQueued) return;
  _trustQueued = true;
  requestAnimationFrame(() => {
    _trustQueued = false;
    if (kit) import('../trust/review.js').then(m => m.decorateUntrusted(kit.list, 'memory', '.memory-item', { idKey: 'memoryId', host: '.memory-item-meta' })).catch(() => {});
  });
}

window.addEventListener('outis:trust-changed', () => _decorateTrust());
window.addEventListener('outis:open-memory', (e) => { if (e?.detail?.id) openMemory(e.detail.id); });

/** Fetch again and redraw (kept scroll, selection, open item). */
function _refresh() {
  _stale = true;
  if (kit) return kit.reload({ keepScroll: true });
  return loadMemories();
}

/** Startup / outside callers: refresh the open list, or the tab count while the list is not built. */
export async function loadMemories() {
  if (kit) { _stale = true; await kit.reload({ keepScroll: true }); syncToggles(); return; }
  try {
    const data = await _getJson('/api/memory');
    memories = Array.isArray(data?.memory) ? data.memory : (Array.isArray(data) ? data : []);
    _setBadge();
  } catch (e) {
    console.warn('[memory] count not loaded', e);
  }
  _ensureNewMemoryCategorySelect();
  syncToggles();
}

let activeMemoryModalMode = 'memory';
let _quietTab = false;

function _step(state) {
  if (_quietTab) replaceView('memory', state); else pushView('memory', state);
}

function _memoryViewState() {
  const tab = document.querySelector('#memory-modal .memory-tab.active')?.dataset.memoryTab;
  if (tab === 'add') return { tab: 'add' };
  return kit?.state.openId ? { open: kit.state.openId } : null;
}

function _openAdd(focusId) {
  _showMemoryTab('add');
  setTimeout(() => document.getElementById(focusId)?.focus(), 0);
}

function _showMemoryTab(name) {
  if (name === 'add') _ensureNewMemoryCategorySelect();
  const tab = document.querySelector(`#memory-modal .memory-tab[data-memory-tab="${name}"]`);
  if (!tab || tab.classList.contains('active')) return;
  tab.click();
}

async function _restoreMemoryView(st) {
  if (activeMemoryModalMode !== 'memory') return false;
  if (sameView(_memoryViewState(), st)) return false;
  if (st?.tab === 'add') { _showMemoryTab('add'); return true; }
  _quietTab = true;
  try { _showMemoryTab('browse'); } finally { _quietTab = false; }
  if (!kit) return true;
  if (st?.open) return kit.open(st.open, { step: false });
  kit.close();
  return true;
}
registerView('memory', st => _restoreMemoryView(st));
registerView('skills', async (st) => {
  if (activeMemoryModalMode !== 'skills') return false;
  if (st?.tab === 'add') { _showMemoryTab('add'); return true; }
  _quietTab = true;
  try { _showMemoryTab('skills'); } finally { _quietTab = false; }
  const m = await import('../skills/index.js?v=20261027b9');
  return m.showSkillView?.(st) ?? true;
});

function _applyMemoryModalMode(mode) {
  activeMemoryModalMode = mode === 'skills' ? 'skills' : 'memory';
  const modal = document.getElementById('memory-modal');
  if (!modal) return;
  modal.dataset.memoryMode = activeMemoryModalMode;
  modal.setAttribute('aria-label', activeMemoryModalMode === 'skills' ? 'Skills' : 'Memory');
  const titleText = document.getElementById('memory-modal-title-text');
  if (titleText) titleText.textContent = activeMemoryModalMode === 'skills' ? 'Skills' : 'Memory';
  document.getElementById('close-memory-modal')?.setAttribute('aria-label', activeMemoryModalMode === 'skills' ? 'Close Skills' : 'Close Memory');
  modal.querySelectorAll('[data-memory-scope]').forEach((el) => {
    const out = !!el.dataset.memoryScope && el.dataset.memoryScope !== activeMemoryModalMode;
    el.hidden = out;
    el.classList.toggle('hidden', out);
    el.setAttribute('aria-hidden', out ? 'true' : 'false');
  });
}

export function memoryModalMode() { return activeMemoryModalMode; }

let _memoryReturnFocus = null;
export function openMemoryModal(tabName = 'browse') {
  const modal = document.getElementById('memory-modal');
  if (!modal) return;
  const mode = tabName === 'skills' ? 'skills' : 'memory';
  _applyMemoryModalMode(mode);
  if (modal.classList.contains('hidden') || !_memoryReturnFocus) _memoryReturnFocus = focusReturner();
  if (!modal.dataset.focusReturn) {
    modal.dataset.focusReturn = '1';
    new MutationObserver(() => {
      if (!_memoryReturnFocus || !modal.classList.contains('hidden') || modal.classList.contains('modal-minimized')) return;
      const back = _memoryReturnFocus;
      _memoryReturnFocus = null;
      back(modal);
    }).observe(modal, { attributes: true, attributeFilter: ['class'] });
  }
  modal.querySelector(':scope > .modal-content')?.classList.remove('modal-closing');
  modal.classList.remove('hidden', 'modal-minimized');
  modal.style.display = '';
  const tab = document.querySelector(`.memory-tab[data-memory-tab="${mode === 'skills' ? 'skills' : 'browse'}"]`);
  if (tab) {
    _quietTab = true;
    try { tab.click(); } finally { _quietTab = false; }
  }
}

/** Deep link: open the memory window at one memory (id or its prefix), filters cleared. */
export async function openMemory(memoryId) {
  openMemoryModal('browse');
  const k = _ensureKit();
  const wanted = decodeAnchor(memoryId);
  if (!k || !wanted) return false;
  try { await _fetchAll(); } catch (_) { _stale = true; }
  if (k.state.filter !== 'all') k.setFilter('all');
  k.search('');
  await k.reload();
  const hit = memories.find(m => String(m.id) === wanted) || memories.find(m => String(m.id).startsWith(wanted))
    || _findEntry(wanted);
  if (!hit) { uiModule.showToast('That memory is gone'); return false; }
  const id = _keyOf(hit);
  await k.open(id);
  k.reveal(id);
  const inner = k.list.querySelector(`[data-lk-row][data-id="${CSS.escape(id)}"] .memory-item`);
  if (inner) {
    inner.classList.remove('memory-item-focus');
    void inner.offsetWidth;
    inner.classList.add('memory-item-focus');
    setTimeout(() => inner.classList.remove('memory-item-focus'), 2200);
  }
  return true;
}

export async function openMemoryConflicts() {
  openMemoryModal('browse');
  const k = _ensureKit();
  if (!k) return;
  if (k.state.filter !== 'all') k.setFilter('all');
  await _refresh();
  document.getElementById('memory-review')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function reflectMemoryToggle(enabled) {
  document.body.classList.toggle('memory-disabled', !enabled);
  if (!enabled) document.getElementById('synapse-canvas')?.remove();
  window.dispatchEvent(new CustomEvent('memory-visual-state', { detail: { enabled } }));
}

async function syncPrefToggle(elementId, prefKey, onMsg, offMsg) {
  const toggle = document.getElementById(elementId);
  if (!toggle) return;
  try {
    const res = await fetch(`${API}/api/prefs/${prefKey}`);
    if (res.ok) toggle.checked = (await res.json()).value !== false;
  } catch (e) {
    console.error(`Failed to load ${prefKey} pref:`, e);
  }
  toggle.dataset.prefKey = prefKey;
  if (toggle.dataset.bound) return;
  toggle.dataset.bound = '1';
  toggle.addEventListener('change', async () => {
    try {
      const res = await fetch(`${API}/api/prefs/${prefKey}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ value: toggle.checked }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      document.querySelectorAll(`input[data-pref-key="${prefKey}"]`).forEach((other) => {
        if (other !== toggle && other.checked !== toggle.checked) {
          other.checked = toggle.checked;
          other.dispatchEvent(new Event('outis:pref-synced'));
        }
      });
      uiModule.showToast(toggle.checked ? onMsg : offMsg);
    } catch (e) {
      console.error(`Failed to save ${prefKey} pref:`, e);
      toggle.checked = !toggle.checked;
      showError('Failed to save preference');
    }
  });
}

/** Settings > Memory & Skills pref switches: load stored values, bind saves. */
export async function syncSettingsToggles() {
  await syncPrefToggle('set-memory-enabled-toggle', 'memory_enabled', 'Memory enabled', 'Memory disabled');
  await syncPrefToggle('set-skills-enabled-toggle', 'skills_enabled', 'Skills enabled', 'Skills disabled');
  await syncPrefToggle('auto-memory-toggle', 'auto_memory', 'Auto-extract memories enabled', 'Auto-extract memories disabled');
  await syncPrefToggle('auto-skills-toggle', 'auto_skills', 'Auto-extract skills enabled', 'Auto-extract skills disabled');
  await syncPrefToggle('auto-approve-skills-toggle', 'auto_approve_skills', 'Auto-approve skills enabled', 'Auto-approve skills disabled');
}

async function syncToggles() {
  await syncPrefToggle('memory-enabled-header-toggle', 'memory_enabled', 'Memory enabled', 'Memory disabled');
  await syncPrefToggle('skills-enabled-header-toggle', 'skills_enabled', 'Skills enabled', 'Skills disabled');
  await syncSettingsToggles();
  initMemoryInjectionTools();
  const dim = (toggle, target, also) => {
    if (!toggle || !target) return;
    const apply = () => { target.style.opacity = toggle.checked ? '' : '0.3'; also?.(toggle.checked); };
    apply();
    if (toggle.dataset.boundUx) return;
    toggle.dataset.boundUx = '1';
    toggle.addEventListener('change', apply);
    toggle.addEventListener('outis:pref-synced', apply);
  };
  dim(document.getElementById('memory-enabled-header-toggle'), document.getElementById('memory-kit-host'), reflectMemoryToggle);
  dim(document.getElementById('skills-enabled-header-toggle'), document.getElementById('skills-kit-host'));
}

let _memoryDragWired = false;
function _wireMemoryDrag() {
  if (_memoryDragWired) return;
  const modal = document.getElementById('memory-modal');
  const content = modal?.querySelector('.modal-content');
  const header = modal?.querySelector('.modal-header');
  if (!modal || !content || !header) return;
  _memoryDragWired = true;
  makeWindowDraggable(modal, {
    content, header, skipSelector: 'button, input, select, label', enableDock: true, enableLeftDock: true,
    onEnterFullscreen: () => {
      snapModalToZone(modal, { name: 'fullscreen', rect: { left: 0, top: 0,
        width: window.innerWidth || document.documentElement.clientWidth || 0,
        height: window.innerHeight || document.documentElement.clientHeight || 0 } });
    },
  });
}

function _fillCategorySelect(sel, current) {
  const keep = MEMORY_KINDS.includes(current) ? current : (MEMORY_KINDS.includes(sel.value) ? sel.value : 'fact');
  sel.replaceChildren(...MEMORY_KINDS.map((kind) => {
    const opt = document.createElement('option');
    opt.value = kind;
    opt.textContent = _catTitle(kind);
    opt.title = _KIND_HINT[kind];
    opt.selected = kind === keep;
    return opt;
  }));
}

/** Target added by hand: "Only the open chat" when a chat is open (the target then belongs to it). */
function _syncNewScope() {
  const kind = document.getElementById('new-memory-category')?.value;
  const scope = document.getElementById('new-memory-scope');
  if (!scope) return;
  const chat = sessionModule?.getCurrentSessionId?.();
  scope.hidden = kind !== 'target' || !chat;
  if (scope.hidden) scope.value = '';
}

function _ensureNewMemoryCategorySelect() {
  const sel = document.getElementById('new-memory-category');
  if (sel && !sel.options.length) _fillCategorySelect(sel, 'fact');
  if (sel && !sel.dataset.scopeWired) {
    sel.dataset.scopeWired = '1';
    sel.addEventListener('change', _syncNewScope);
  }
  _syncNewScope();
}

export async function addNewMemory() {
  const input = document.getElementById('new-memory-input');
  const text = (input?.value || '').trim();
  _ensureNewMemoryCategorySelect();
  const sel = document.getElementById('new-memory-category');
  const kind = MEMORY_KINDS.includes(sel?.value) ? sel.value : 'fact';
  if (!text) { showError('Memory text cannot be empty'); return; }
  const scopeSel = document.getElementById('new-memory-scope');
  const chat = sessionModule?.getCurrentSessionId?.();
  const chatOnly = kind === 'target' && scopeSel && !scopeSel.hidden && scopeSel.value === 'chat' && chat;
  try {
    const body = { text, kind, ...(chatOnly ? { scope: 'chat', session_id: chat } : {}) };
    const out = await apiJson(`${API}/api/memory/add`, { body, fallback: 'Failed to add memory' });
    input.value = '';
    await _refresh();
    uiModule.showToast(out.action === 'duplicate' ? 'Already saved'
      : out.rule_page ? `Rule added to ${out.rule_page}; always on from the next message`
      : out.action === 'merged' ? 'Updated a similar memory'
      : out.action === 'conflict' ? 'Saved: it contradicts another memory' : 'Memory added');
  } catch (error) {
    showError(error.message || 'Failed to add memory');
  }
}

function _suggestionsHost() {
  openMemoryModal('browse');
  const k = _ensureKit();
  const body = document.getElementById('memory-suggestions-body');
  if (!k || !body) return null;
  body.replaceChildren();
  body.classList.remove('hidden');
  k.list.classList.add('hidden');
  return body;
}

function _closeSuggestions() {
  const body = document.getElementById('memory-suggestions-body');
  if (body) { body.classList.add('hidden'); body.replaceChildren(); }
  kit?.list.classList.remove('hidden');
}

function _suggestionsHead(title, actions) {
  const header = document.createElement('div');
  header.className = 'memory-suggestions-header';
  const t = document.createElement('span');
  t.textContent = title;
  const acts = document.createElement('div');
  acts.className = 'memory-suggestions-actions';
  acts.append(...actions, _actBtn('Back', 'chevron-left', _closeSuggestions));
  header.append(t, acts);
  return { header, title: t };
}

async function _saveSuggestion(item) {
  const from = item.session ? { session_id: item.session } : { origin: 'import' };
  await apiJson(`${API}/api/memory/add`, { body: { text: item.text, kind: item.kind, ...(item.subject ? { subject: item.subject } : {}), ...from } });
}

function _suggestionRow(item, onDone) {
  const div = document.createElement('div');
  div.className = 'memory-suggestion-item';
  const content = document.createElement('div');
  content.className = 'memory-item-content';
  content.innerHTML = `<span class="memory-item-text">${esc(item.text)}</span>${_badge(item.kind, _KIND_HINT[item.kind])}`;
  const acts = document.createElement('div');
  acts.className = 'memory-suggestion-actions';
  const save = _actBtn('Save', 'check', async () => {
    save.disabled = true;
    try {
      await _saveSuggestion(item);
      save.querySelector('span').textContent = 'Saved';
      uiModule.showToast('Saved to memory');
      onDone?.(div);
    } catch (e) {
      save.disabled = false;
      showError(`Could not save the memory: ${e.message || e}`);
    }
  }, 'memory-item-btn save');
  const drop = _actBtn('Skip', 'x', () => onDone?.(div), 'memory-item-btn delete');
  acts.append(save, drop);
  div.append(content, acts);
  return div;
}

function _showSuggestions(body, items, title) {
  if (!items.length) {
    renderEmpty(body, { icon: 'memory', text: title.empty, className: 'memory-empty' });
    return;
  }
  const live = items.map(s => ({ ...s, active: true }));
  const count = () => live.filter(s => s.active).length;
  const saveAll = _actBtn('Save all', 'check', async () => {
    let saved = 0;
    for (const s of live) {
      if (!s.active) continue;
      try { await _saveSuggestion(s); saved += 1; } catch (_) { /* skip */ }
    }
    _closeSuggestions();
    await _refresh();
    uiModule.showToast(`Saved ${saved} ${saved === 1 ? 'memory' : 'memories'}`);
  }, 'memory-item-btn save');
  const { header, title: t } = _suggestionsHead('', [saveAll]);
  const relabel = () => { t.textContent = `${title.head} (${count()})`; };
  relabel();
  body.appendChild(header);
  live.forEach((s) => {
    body.appendChild(_suggestionRow(s, (row) => { s.active = false; row.remove(); relabel(); }));
  });
}

const _asItem = s => ({
  text: typeof s === 'string' ? s : s?.text,
  kind: (typeof s === 'object' && MEMORY_KINDS.includes(s?.kind) && s.kind) || 'fact',
  subject: (typeof s === 'object' && typeof s?.subject === 'string' && s.subject) || '',
});

export async function extractMemory(sessionId) {
  let data;
  try {
    data = await apiJson(`${API}/api/memory/extract`, { form: new URLSearchParams({ session: sessionId }) });
  } catch (e) {
    showError('Failed to extract memory suggestions');
    return;
  }
  const body = _suggestionsHost();
  if (!body) return;
  _showSuggestions(body, (data.suggestions || []).map(_asItem).filter(s => s.text).map(s => ({ ...s, session: sessionId })),
    { head: 'Suggested memories', empty: 'No useful information detected.' });
}

export function exportMemories() {
  if (!memories.length) { uiModule.showToast('No memories to export'); return; }
  const blob = new Blob([JSON.stringify(memories, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'memories.json';
  a.click();
  URL.revokeObjectURL(url);
  uiModule.showToast(`Exported ${memories.length} memories`);
}

export function importMemories() {
  document.getElementById('memory-import-file')?.click();
}

async function handleImportFile(file) {
  if (!file) return;
  const importBtn = document.getElementById('memory-import-btn');
  const before = importBtn ? importBtn.innerHTML : '';
  let spin = null;
  if (importBtn) {
    importBtn.disabled = true;
    importBtn.innerHTML = '';
    spin = spinnerModule.createWhirlpool(12);
    spin.element.classList.add('memory-import-spin');
    importBtn.append(spin.element, document.createTextNode('Importing'));
  }
  try {
    const form = new FormData();
    form.append('file', file);
    const sessionId = sessionModule?.getCurrentSessionId?.();
    if (sessionId) form.append('session', sessionId);
    const data = await apiJson(`${API}/api/memory/import`, { form, fallback: 'Import failed' });
    const body = _suggestionsHost();
    if (!body) return;
    _showSuggestions(body, (data.suggestions || []).map(_asItem).filter(s => s.text),
      { head: `Imported from ${data.filename || file.name}`, empty: 'No useful information found in file.' });
  } catch (error) {
    showError('Import failed: ' + error.message);
  } finally {
    spin?.destroy();
    if (importBtn) { importBtn.disabled = false; importBtn.innerHTML = before; }
    const fileInput = document.getElementById('memory-import-file');
    if (fileInput) fileInput.value = '';
  }
}

document.addEventListener('DOMContentLoaded', () => {
  _wireMemoryDrag();
  const modal = document.getElementById('memory-modal');
  if (modal && !modal.dataset.refreshOnOpen) {
    modal.dataset.refreshOnOpen = '1';
    let was = isWindowShown(modal);
    new MutationObserver(() => {
      const now = isWindowShown(modal);
      if (now && !was && kit && activeMemoryModalMode === 'memory') _refresh();
      was = now;
    }).observe(modal, { attributes: true, attributeFilter: ['class', 'style'] });
  }
  liveWindow('memory', 'memory', () => _refresh(), {
    root: 'memory-modal',
    dirty: () => !!kit?.state.selecting || !!document.activeElement?.closest?.('#memory-detail textarea, #memory-detail select'),
  });

  const tabStrip = document.querySelector('#memory-modal .memory-tabs');
  const strip = enhanceTabStrip(tabStrip, { tabSelector: '[data-memory-tab]', label: 'Memory sections' });
  tabStrip?.querySelectorAll('.memory-tab[data-memory-tab]').forEach((tab) => {
    tab.addEventListener('click', () => {
      if (tab.hidden || tab.classList.contains('hidden')) return;
      const target = tab.dataset.memoryTab;
      tabStrip.querySelectorAll('.memory-tab').forEach(t => t.classList.toggle('active', t === tab));
      strip?.sync();
      document.querySelectorAll('#memory-modal .memory-tab-panel[data-memory-panel]').forEach((p) => {
        p.classList.toggle('hidden', p.dataset.memoryPanel !== target);
      });
      const mode = activeMemoryModalMode;
      if (target === 'browse') _ensureKit();
      if (target === 'skills') {
        import('../skills/index.js?v=20261027b9').then(m => m.showSkills?.()).catch(e => console.warn('[skills] open', e));
      }
      (_quietTab ? replaceView : pushView)(mode, target === 'add' ? { tab: 'add' } : null);
    });
  });

  document.querySelector('#memory-modal .memory-add-back')?.addEventListener('click', () => {
    _showMemoryTab(activeMemoryModalMode === 'skills' ? 'skills' : 'browse');
  });
  _ensureNewMemoryCategorySelect();
  document.getElementById('memory-export-btn')?.addEventListener('click', exportMemories);
  document.getElementById('memory-import-btn')?.addEventListener('click', importMemories);
  document.getElementById('memory-import-file')?.addEventListener('change', (e) => {
    if (e.target.files[0]) handleImportFile(e.target.files[0]);
  });
  window.addEventListener('memory-refresh', () => { _refresh(); });
});

const memoryModule = {
  loadMemories,
  addNewMemory,
  deleteMemory,
  extractMemory,
  tidyMemories,
  openMemoryConflicts,
  importMemories,
  exportMemories,
  openMemoryModal,
  openMemory,
};

export default memoryModule;
window.memoryModule = memoryModule;
