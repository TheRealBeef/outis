import { tidyControl } from '../data/windowTidy.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { undoToast, moveManyToTrash, openTrash } from '../data/trash.js';
import * as spinnerModule from '../ui/widgets/spinner.js';
import { openWindow } from '../ui/window/registry.js';
import { errorText, renderEmpty } from '../ui/widgets/panelStates.js';
import { leftoverList, renderTestSteps } from './testLog.js';
import { fmtDate, fmtDateTime } from '../ui/widgets/fmtTime.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { liveWindow } from '../ui/window/liveWindow.js';
import { pushView, replaceView } from '../ui/window/viewHistory.js';
import {
  auditNumber,
  filterSkillsByQuickFilter,
  necessityKind,
  skillIsApproved,
  skillNeedsReview,
  skillsSummaryMetrics,
} from './metrics.js?v=20260908autonomousskills1';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson, detailText } from '../ui/boot/http.js';
import { btn } from '../ui/widgets/dom.js';
import Storage from '../ui/boot/storage.js';
import { clamp } from '../ui/widgets/placement.js';
import { createListKit, readView, writeView } from '../ui/widgets/listKit.js';
import { seenAdapter } from '../ui/widgets/listKitNew.js';
import { adoptKitParts, releaseKitParts, windowEscapeLayer, decodeAnchor } from '../memory/windowKit.js';
import { subscribe as liveSubscribe, touches as liveTouches, debounce as liveDebounce } from '../ui/live.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';

const API = window.location.origin;
const SKILL_EDITOR = './editor.js?v=20261027b9';
const COLLAPSED_KEY = 'skillsSectionsCollapsed';
const SKILLS_RELEASE_MS = 60000;
const ICO = (name, size = 14) => icon(name, { size });
const SORTS = [
  { value: 'confidence', label: 'Confidence', icon: 'circle-check' },
  { value: 'saved-turns', label: 'Most saved turns', icon: 'hourglass' },
  { value: 'uses', label: 'Most used', icon: 'flame' },
  { value: 'alpha', label: 'A-Z', icon: 'list-sort' },
  { value: 'recent', label: 'Recent', icon: 'clock' },
];

const _isShippedBuiltin = sk => !!sk && sk.source === 'builtin' && !sk.owner;
const _nameOf = sk => sk?.name || sk?.id || '';
const _deletesForever = sk => !!(sk && sk.status === 'binned');
const _live = () => skills.filter(sk => sk.status !== 'binned');

async function _openEditor(opts) {
  try {
    const mod = await import(SKILL_EDITOR);
    await mod.openSkillEditor(opts);
  } catch (e) {
    console.warn('Skill editor failed to open', e);
    uiModule.showError(e.message || 'The skill editor could not open');
  }
}

let skills = [];
let loaded = false;
let _stale = true;
let _approvalThreshold = 0.85;
let _twoSections = false;
const _mdCache = new Map();

async function _loadApprovalThreshold() {
  try {
    const res = await fetch(`${API}/api/auth/settings`, { credentials: 'same-origin' });
    if (!res.ok) return;
    const val = Number((await res.json()).skill_autosave_min_confidence);
    if (Number.isFinite(val)) _approvalThreshold = clamp(val, 0, 1);
  } catch (_) { /* default floor */ }
}

async function _fetchSkills(signal) {
  const data = await apiJson(`${API}/api/skills`, { signal });
  const seen = new Set();
  skills = (data.skills || []).filter((sk) => {
    const k = _nameOf(sk).toLowerCase();
    if (!k) return true;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  });
  await _loadApprovalThreshold();
  loaded = true;
  _stale = false;
  _setBadge();
}

function _setBadge() {
  const live = _live();
  const own = live.filter(sk => !_isShippedBuiltin(sk)).length;
  const el = document.getElementById('skills-count');
  if (!el) return;
  el.textContent = String(live.length);
  el.title = `${own} yours · ${live.length - own} built-in`;
}

async function _fetchSkillMarkdown(name) {
  if (_mdCache.has(name)) return _mdCache.get(name);
  const data = await apiJson(`${API}/api/skills/${encodeURIComponent(name)}/markdown`);
  const md = data.markdown || '';
  _mdCache.set(name, md);
  return md;
}

function _pageParts(md) {
  const m = /^---\n([\s\S]*?)\n---\n?/.exec(md || '');
  if (!m) return { meta: '', body: md || '' };
  const fm = {};
  m[1].split('\n').forEach((line) => {
    const i = line.indexOf(':');
    if (i > 0) fm[line.slice(0, i).trim()] = line.slice(i + 1).trim().replace(/^"|"$/g, '');
  });
  const bits = [];
  if (fm.version) bits.push(`Version ${fm.version}`);
  if (fm.category) bits.push(fm.category);
  if (fm.created) {
    const d = new Date(fm.created);
    if (!Number.isNaN(d.getTime())) bits.push(`created ${fmtDate(d)}`);
  }
  return { meta: bits.join(' · '), body: md.slice(m[0].length).replace(/^\n+/, '') };
}

function _previewText(md) {
  if (!/^---\n/.test(md || '')) return md || '(empty)';
  const { meta, body } = _pageParts(md);
  return (meta ? meta + '\n\n' : '') + (body || '(empty)');
}

function _sortSkills(list, sort) {
  const arr = list.slice();
  const byName = (a, b) => _nameOf(a).localeCompare(_nameOf(b));
  if (sort === 'confidence') arr.sort((a, b) => (b.confidence || 0) - (a.confidence || 0) || byName(a, b));
  else if (sort === 'saved-turns') {
    arr.sort((a, b) => (auditNumber(b, 'saved_turns') ?? -Infinity) - (auditNumber(a, 'saved_turns') ?? -Infinity)
      || (b.confidence || 0) - (a.confidence || 0) || byName(a, b));
  } else if (sort === 'uses') arr.sort((a, b) => (b.uses || 0) - (a.uses || 0) || byName(a, b));
  else if (sort === 'recent') arr.sort((a, b) => (b.updated_at || b.created_at || 0) - (a.updated_at || a.created_at || 0));
  else arr.sort(byName);
  return arr.filter(sk => sk.pinned).concat(arr.filter(sk => !sk.pinned));
}

const _tokenCache = new WeakMap();
function _skillTokens(sk) {
  let t = _tokenCache.get(sk);
  if (!t) {
    t = new Set(String([sk.name || '', sk.description || '', sk.when_to_use || '', ...(sk.tags || [])].join(' ')).toLowerCase()
      .replace(/-\d+\b/g, '').split(/[^a-z0-9]+/)
      .filter(w => w.length > 2 && !['the', 'and', 'with', 'for', 'from', 'using'].includes(w)));
    _tokenCache.set(sk, t);
  }
  return t;
}

function _skillSimilarity(a, b) {
  const A = _skillTokens(a);
  const B = _skillTokens(b);
  if (!A.size || !B.size) return 0;
  let inter = 0;
  for (const t of A) if (B.has(t)) inter++;
  return inter / (A.size + B.size - inter);
}

const _baseSkillName = name => String(name || '').replace(/-\d+$/, '');

function _keeperScore(sk) {
  return (sk.status === 'published' ? 100000 : 0) + (sk.uses || 0) * 100 + Math.round((sk.confidence || 0) * 100)
    + (sk.audit_by_teacher ? -5 : 0) - String(sk.name || '').length / 1000;
}

/** name -> {group, keep, keepName, names} for near-duplicate skills. */
function _duplicateMeta(list) {
  const parent = new Map();
  list.map(_nameOf).filter(Boolean).forEach(n => parent.set(n, n));
  const find = (x) => { let p = parent.get(x) || x; while (p !== parent.get(p)) p = parent.get(p); return p; };
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) {
      const an = _nameOf(list[i]);
      const bn = _nameOf(list[j]);
      if (!an || !bn) continue;
      if (_baseSkillName(an) === _baseSkillName(bn) || _skillSimilarity(list[i], list[j]) >= 0.38) {
        const pa = find(an); const pb = find(bn);
        if (pa !== pb) parent.set(pb, pa);
      }
    }
  }
  const groups = new Map();
  for (const sk of list) {
    const n = _nameOf(sk);
    if (!n) continue;
    const root = find(n);
    if (!groups.has(root)) groups.set(root, []);
    groups.get(root).push(sk);
  }
  const meta = new Map();
  let idx = 1;
  for (const group of groups.values()) {
    if (group.length < 2) continue;
    const sorted = group.slice().sort((a, b) => _keeperScore(b) - _keeperScore(a));
    const keep = _nameOf(sorted[0]);
    const names = sorted.map(_nameOf).filter(Boolean);
    for (const sk of sorted) meta.set(_nameOf(sk), { group: idx, keep: _nameOf(sk) === keep, keepName: keep, names });
    idx++;
  }
  return meta;
}

function _groupDuplicates(list, meta) {
  if (!meta.size) return list;
  const blocks = [];
  const byGroup = new Map();
  list.forEach((sk, index) => {
    const dm = meta.get(_nameOf(sk));
    if (!dm) { blocks.push({ index, items: [sk] }); return; }
    if (!byGroup.has(dm.group)) { const b = { index, items: [] }; byGroup.set(dm.group, b); blocks.push(b); }
    byGroup.get(dm.group).items.push(sk);
  });
  for (const b of byGroup.values()) b.items.sort((a, b2) => Number(meta.get(_nameOf(b2)).keep) - Number(meta.get(_nameOf(a)).keep));
  return blocks.sort((a, b) => a.index - b.index).flatMap(b => b.items);
}

function _visibleSkills(filter, sort) {
  const q = filter || 'all';
  let user = filterSkillsByQuickFilter(_live().filter(sk => !_isShippedBuiltin(sk)), q, _approvalThreshold);
  const meta = _duplicateMeta(user);
  for (const sk of user) {
    const dm = meta.get(_nameOf(sk));
    if (dm) Object.assign(sk, { _duplicateGroup: dm.group, _duplicateKeep: dm.keep, _duplicateKeepName: dm.keepName, _duplicateNames: dm.names });
    else { delete sk._duplicateGroup; delete sk._duplicateKeep; delete sk._duplicateKeepName; delete sk._duplicateNames; }
  }
  const builtins = (q === 'all' || q === 'builtin') ? _sortSkills(_live().filter(_isShippedBuiltin), sort) : [];
  user = _groupDuplicates(_sortSkills(user, sort), meta);
  _twoSections = !!(user.length && builtins.length);
  return [...user, ...builtins];
}

function _chips() {
  const live = _live();
  const user = live.filter(sk => !_isShippedBuiltin(sk));
  const m = skillsSummaryMetrics(user, _approvalThreshold);
  const n = v => (loaded ? v : '');
  return [
    { key: 'all', label: 'All', count: n(live.length), title: 'Show all skills' },
    { key: 'builtin', label: 'Built-in', count: n(live.length - user.length), title: 'Shipped procedures' },
    { key: 'approved', label: 'Approved', count: n(m.approved), title: 'Skills approved for use' },
    { key: 'draft', label: 'Draft', count: n(user.length - m.approved), title: 'Unapproved skills; automatic review handles eligible drafts. Moved to Trash: More > Trash' },
  ];
}

function _statusPill(sk) {
  const s = sk.status || 'draft';
  if (s === 'published') return `<span class="memory-cat-badge skill-status-pill skill-status-published" data-status="published" title="Published" aria-label="Published">${icon('check', { size: 11 })}</span>`;
  if (s === 'draft') return '<span class="memory-cat-badge skill-status-pill skill-status-draft" data-status="draft">draft</span>';
  if (s === 'binned') return '<span class="memory-cat-badge skill-status-pill skill-status-bin" data-status="binned" title="Moved to bin after audit">bin</span>';
  return `<span class="memory-cat-badge skill-status-pill skill-status-other" data-status="${esc(s)}">${esc(s)}</span>`;
}

function _sourcePill(sk) {
  if (_isShippedBuiltin(sk)) return '<span class="skill-builtin-badge" title="Built-in skill">built-in</span>';
  if (sk.source !== 'teacher-escalation') return '';
  return `<span class="memory-cat-badge skill-teacher-pill" title="Created by teacher escalation: ${esc(sk.teacher_model || 'teacher')}">teacher-created</span>`;
}

function _auditModelPills(sk) {
  if (_isShippedBuiltin(sk)) return '';
  const verdict = String(sk.audit_verdict || '').toLowerCase();
  if (!verdict && sk.in_use_before_audit) return '<span class="memory-cat-badge skill-model-pill skill-model-student skill-audit-pending" title="Passed the quick check: the agent can use it now; the full skill check comes later">in use</span>';
  if (!verdict) return '<span class="memory-cat-badge skill-model-pill skill-model-student skill-audit-pending" title="Queued for automatic skill check">queued</span>';
  if (skillNeedsReview(sk, _approvalThreshold)) {
    const why = (sk.audit_worker_model ? ` Last check: ${sk.audit_worker_model}.` : '') + (sk.audit_summary ? ` ${sk.audit_summary}` : '');
    return `<span class="memory-cat-badge skill-model-pill skill-model-student skill-audit-${esc(verdict)}" title="Draft: the previous check did not approve it. Eligible drafts are reviewed automatically.${esc(why)}">draft</span>`;
  }
  return sk.audit_teacher_model
    ? `<span class="memory-cat-badge skill-model-pill skill-model-teacher" title="Improved automatically by ${esc(sk.audit_teacher_model)}">improved</span>` : '';
}

function _necessityPill(sk) {
  const kind = necessityKind(sk);
  if (!kind || (kind === 'duplicate' && sk._duplicateGroup)) return '';
  const nec = sk.necessity || {};
  const dup = (nec.redundant_with || []).filter(Boolean);
  const label = kind === 'duplicate' ? 'duplicate' : kind === 'trivial' ? 'broad' : 'possibly-irrelevant';
  const why = (nec.reason || 'May not be worth keeping') + (dup.length ? ' | overlaps: ' + dup.join(', ') : '');
  return `<span class="memory-cat-badge skill-necessity-pill skill-necessity-${kind}" title="${esc(why)}">${label}</span>`;
}

function _duplicatePill(sk) {
  if (!sk._duplicateGroup) return '';
  const others = (sk._duplicateNames || []).filter(n => n !== _nameOf(sk));
  const similar = others.length ? ` Similar: ${others.join(', ')}.` : '';
  if (sk._duplicateKeep) return `<span class="memory-cat-badge skill-duplicate-group skill-duplicate-keep" title="Best of its duplicates by status, uses, confidence and specificity.${esc(similar)}">keep</span>`;
  return `<span class="memory-cat-badge skill-duplicate-group skill-duplicate-lower" title="Duplicate; ${esc(sk._duplicateKeepName || '')} is the better copy.${esc(similar)}">duplicate of ${esc(sk._duplicateKeepName || '')}</span>`;
}

function _turnSavingsHtml(sk) {
  const turns = auditNumber(sk, 'saved_turns');
  const calls = auditNumber(sk, 'saved_tool_calls');
  if (turns === null && !(sk.audit_verdict || sk.audited_at)) return '';
  if (turns === null) return '<span class="memory-cat-badge skill-tag-pill skill-turns-saved skill-turns-unknown" title="No no-skill baseline turn estimate recorded yet">saves ?t</span>';
  const cls = turns > 0 ? 'positive' : turns < 0 ? 'negative' : 'zero';
  const label = turns > 0 ? `saves ${turns}t` : turns < 0 ? `${Math.abs(turns)}t slower` : 'saves 0t';
  const callLabel = calls === null ? '' : calls > 0 ? `; saves ${calls} tool call${calls === 1 ? '' : 's'}`
    : calls < 0 ? `; uses ${Math.abs(calls)} extra tool call${calls === -1 ? '' : 's'}` : '; saves 0 tool calls';
  return `<span class="memory-cat-badge skill-tag-pill skill-turns-saved skill-turns-${cls}" title="Audit estimate versus no-skill baseline: ${esc(label.replace('t', ' turn') + callLabel)}">${esc(label)}</span>`;
}

function _statsHtml(sk) {
  const teacher = sk.audit_by_teacher
    ? `<span class="skill-teachermark" title="Teacher rewrote this skill; audit model passed after the rewrite${esc(sk.audit_teacher_model ? `: ${sk.audit_teacher_model}` : '')}">${icon('graduation-cap', { size: 13 })}</span>` : '';
  return teacher + (skillIsApproved(sk, _approvalThreshold) ? _statusPill(sk) : '');
}

const _usesHtml = sk => `<span class="memory-cat-badge skill-tag-pill skill-usage-pill" title="Turns in the last 90 days that offered this skill, that ran it (opened, cited, invoked or its body sent), and, in the last 30 days, that you then corrected (denied, stopped, regenerated or edited) or where a tool failed; tokens = what its line or body costs each turn it is sent">shown ${esc(String(sk.shown || 0))} · used ${esc(String(sk.uses || 0))} · corrected ${esc(String(sk.corrected || 0))}${sk.tokens ? ` · ~${esc(String(sk.tokens))} tokens/turn` : ''}</span>`;
const _tagPills = sk => [...new Set((sk?.tags || []).map(t => String(t || '').trim()).filter(Boolean))]
  .map(tag => `<span class="memory-cat-badge skill-tag-pill" title="Skill tag">${esc(tag)}</span>`).join('');

const _testing = new Set();
let _auditCurrent = null;

function _rowHtml(sk) {
  const name = _nameOf(sk);
  const builtin = _isShippedBuiltin(sk);
  const draft = !builtin && skillNeedsReview(sk, _approvalThreshold);
  const busy = _testing.has(name) || _auditCurrent === name;
  const pills = builtin ? _sourcePill(sk) : `${_sourcePill(sk)}${_necessityPill(sk)}${_duplicatePill(sk)}${_auditModelPills(sk)}`
    + `<span class="skill-stats">${_statsHtml(sk)}</span>${sk.status === 'binned' ? _statusPill(sk) : ''}`;
  return `<div class="memory-item skill-card${builtin ? ' skill-builtin-card' : ''}${draft ? ' skill-audit-draft' : ''}" data-skill-name="${esc(name)}" data-skill-status="${esc(builtin ? 'published' : sk.status || 'draft')}">`
    + `<div class="memory-item-content"><div class="skill-card-title-row">`
    + `${sk.pinned ? `<span class="skill-pin-mark" title="Pinned">${ICO('pin', 11)}</span>` : ''}<span class="skill-card-name memory-item-text">${esc(name)}</span>`
    + `${busy ? `<span class="lib-loading-spin skill-busy" title="${_auditCurrent === name ? 'Auditing' : 'Testing'}" aria-label="${_auditCurrent === name ? 'Auditing' : 'Testing'}"></span>` : ''}</div>`
    + `<div class="memory-item-meta skill-card-meta">${pills}`
    + `${sk.description ? `<span class="memory-item-source skill-card-desc">${esc(sk.description)}</span>` : ''}</div></div></div>`;
}

async function _deleteSkill(name) {
  const sk = skills.find(s => _nameOf(s) === name);
  const forever = _deletesForever(sk);
  if (forever && !await uiModule.styledConfirm(`Delete skill "${name}" for good? This removes its page and history.`, { confirmText: 'Delete forever', danger: true })) return;
  try {
    await apiJson(`${API}/api/skills/${encodeURIComponent(name)}`, { method: 'DELETE' });
    _mdCache.delete(name);
    kit?.remove(name);
    await _refresh();
    if (forever) uiModule.showToast('Skill deleted');
    else undoToast(`Skill "${name}" moved to Trash`, 'skills', name, { onRestored: () => { _mdCache.delete(name); _refresh(); } });
  } catch (e) { uiModule.showError('Delete failed: ' + e.message); }
}

async function _skillCall(name, path, opts, ok, fail) {
  try {
    await apiJson(`${API}/api/skills/${encodeURIComponent(name)}${path}`, opts);
    await _refresh();
    if (kit?.state.openId === name) kit.refreshTab('details');
    if (ok) uiModule.showToast(ok);
  } catch (e) { uiModule.showError(`${fail}: ${e.message}`); }
}
const _restoreSkill = name => _skillCall(name, '/restore', { method: 'POST' }, 'Skill restored as a draft', 'Restore failed');
const _setSkillPinned = (name, pinned) => _skillCall(name, '/pin', { body: { pinned } }, pinned ? 'Skill pinned' : 'Skill unpinned', 'Pin failed');
const _setSkillStatus = (name, status) => _skillCall(name, '', { method: 'PUT', body: { status } },
  status === 'published' ? 'Skill approved' : 'Skill moved to draft', 'Update failed');

function _menu(sk) {
  const name = _nameOf(sk);
  if (_isShippedBuiltin(sk)) {
    return [{ label: 'Open', icon: ICO('eye'), run: () => kit.open(name) },
      { label: 'Select', icon: ICO('circle-dot'), run: () => kit.select.enterWith(name) }];
  }
  return [
    { label: 'Edit', icon: ICO('square-pen'), run: () => _openEditor({ name }) },
    sk.status === 'binned'
      ? { label: 'Restore', icon: ICO('archive-restore'), run: () => _restoreSkill(name) }
      : { label: sk.pinned ? 'Unpin' : 'Pin', icon: ICO('pin'), run: () => _setSkillPinned(name, !sk.pinned) },
    { label: 'Test', icon: ICO('play'), run: () => _testFromList(name) },
    { label: 'Select', icon: ICO('circle-dot'), run: () => kit.select.enterWith(name) },
    { label: _deletesForever(sk) ? 'Delete forever' : 'Move to Trash', icon: ICO('trash-2'), danger: true, run: () => _deleteSkill(name) },
  ];
}

function _detailHead(sk) {
  const name = _nameOf(sk);
  return `<div class="memory-detail-head skill-detail-head" data-skill-name="${esc(name)}"><span class="memory-detail-title">${esc(name)}</span>`
    + `${_sourcePill(sk)}${_isShippedBuiltin(sk) ? '' : _statusPill(sk)}</div>`;
}

function _actBtn(label, iconName, onClick, extra = '') {
  const b = btn(label, `memory-toolbar-btn${extra ? ' ' + extra : ''}`, null, { icon: iconName, iconSize: 12, span: true });
  b.addEventListener('click', (e) => { e.stopPropagation(); onClick(b); });
  return b;
}

function _renderDetails(el, sk, md, ctx) {
  const name = _nameOf(sk);
  const builtin = _isShippedBuiltin(sk);
  el.classList.add('memory-detail', 'skill-detail-preview');
  const top = document.createElement('div');
  top.className = 'skill-detail-facts';
  top.innerHTML = `${sk.description ? `<p class="skill-card-desc memory-detail-quote">${esc(sk.description)}</p>` : ''}`
    + `<div class="memory-item-meta memory-detail-meta skill-card-tags">${_tagPills(sk)}${builtin ? '' : _usesHtml(sk)}${builtin ? '' : _turnSavingsHtml(sk)}`
    + `${builtin ? '' : _necessityPill(sk) + _duplicatePill(sk) + _auditModelPills(sk)}</div>`;
  el.appendChild(top);
  if (!builtin) {
    const acts = document.createElement('div');
    acts.className = 'memory-review-actions memory-detail-actions skill-detail-actions';
    const pub = sk.status === 'binned'
      ? _actBtn('Restore', 'archive-restore', () => _restoreSkill(name))
      : sk.status === 'published'
        ? _actBtn('Unpublish', 'file-pen', () => _setSkillStatus(name, 'draft'))
        : _actBtn('Publish', 'check', () => _setSkillStatus(name, 'published'), 'skill-publish');
    pub.title = sk.status === 'binned' ? 'Restore as a draft (audited again)' : sk.status === 'published' ? 'Move back to draft' : 'Publish: appears in the skills index';
    acts.append(
      pub,
      _actBtn('Test', 'play', () => _testSkill(el, name), 'skill-test-btn'),
      _actBtn('Edit', 'square-pen', () => _openEditor({ name })),
      _actBtn(sk.pinned ? 'Unpin' : 'Pin', 'pin', () => _setSkillPinned(name, !sk.pinned)),
      _actBtn(_deletesForever(sk) ? 'Delete forever' : 'Move to Trash', 'trash-2', () => _deleteSkill(name), 'danger'),
    );
    el.appendChild(acts);
  }
  const test = document.createElement('div');
  test.className = 'skill-test-host';
  const page = document.createElement('div');
  page.className = 'skill-card-preview skill-detail-page';
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'skill-preview-copy';
  copy.title = 'Copy skill';
  copy.setAttribute('aria-label', 'Copy skill');
  copy.innerHTML = ICO('copy');
  copy.addEventListener('click', () => {
    uiModule.copyToClipboard(md || '');
    copy.classList.add('copied');
    copy.innerHTML = ICO('check');
    setTimeout(() => { copy.classList.remove('copied'); copy.innerHTML = ICO('copy'); }, 1200);
  });
  const pre = document.createElement('pre');
  pre.className = 'skill-md-pre';
  pre.textContent = _previewText(md);
  page.append(copy, pre);
  const split = _pageParts(md);
  const shown = document.createElement('div');
  shown.className = 'skill-page-rendered md-prose';
  if (split.meta) shown.innerHTML = `<div class="skill-page-meta">${esc(split.meta)}</div>`;
  const prose = document.createElement('div');
  prose.textContent = split.body || '(empty)';
  shown.appendChild(prose);
  Promise.all([import('../ui/widgets/markdown.js'), import('../automations/runs.js')]).then(([m, r]) => {
    const html = split.body ? r.neutralizeRemoteMedia(m.mdToHtml(split.body, { html: false, shortcodes: false })) : '';
    if (html) prose.innerHTML = html;
  }).catch(() => {});
  const source = document.createElement('details');
  source.className = 'fold skill-source-fold';
  source.innerHTML = '<summary>Source</summary>';
  source.appendChild(page);
  const field = document.createElement('div');
  field.className = 'memory-detail-field';
  field.innerHTML = '<span class="memory-detail-label">Page</span>';
  field.append(shown, source);
  el.append(test, field);
  if (!builtin) {
    const talk = document.createElement('div');
    talk.className = 'item-talk-host skill-item-talk';
    el.appendChild(talk);
    import('../ui/widgets/itemTalk.js').then(m => m.mountItemTalk(talk, {
      type: 'skill', id: name, noun: 'skill',
      onChanged: () => { _mdCache.delete(name); _refresh(); kit?.refreshTab('details'); },
    })).catch(() => {});
  }
  if (_testing.has(name)) _testSkill(el, name, false, ctx);
}

const HISTORY_AUTHOR = { user: 'you', agent: 'agent', audit: 'audit', teacher: 'teacher', import: 'import', system: 'app' };
const HISTORY_OP = {
  create: 'created', edit: 'edited', patch: 'patched', repair: 'repaired', rewrite: 'rewrote', merge: 'merged',
  assist: 'edited with Assist', restore: 'restored', undo: 'undid a run', import: 'imported', baseline: 'text before history',
  approve: 'approved', review: 'reviewed', rename: 'renamed',
};

function _renderHistory(el, sk, data) {
  const versions = data?.versions || [];
  if (!versions.length) { renderEmpty(el, { text: 'No earlier versions yet.', icon: 'documents' }); return; }
  const list = document.createElement('ol');
  list.className = 'skill-history-list';
  list.innerHTML = versions.map(v => `<li class="skill-history-row"><span class="skill-history-when">${esc(fmtDateTime(v.ts) || v.ts)}</span>`
    + `<span>${esc(HISTORY_AUTHOR[v.author] || v.author)} ${esc(HISTORY_OP[v.op] || v.op)}</span>`
    + `${v.current ? '<span class="memory-cat-badge">current</span>' : ''}${v.reason ? `<span class="skill-history-why">${esc(v.reason)}</span>` : ''}</li>`).join('');
  const open = _actBtn('Compare or restore in the editor', 'history', () => _openEditor({ name: _nameOf(sk) }));
  el.append(list, open);
}

const DETAIL_TABS = [
  { key: 'details', label: 'Details', load: sk => _fetchSkillMarkdown(_nameOf(sk)), render: _renderDetails,
    errorText: 'The skill page could not be loaded.' },
  { key: 'history', label: 'History', when: sk => !_isShippedBuiltin(sk),
    load: (sk, { signal }) => fetch(`${API}/api/skills/${encodeURIComponent(_nameOf(sk))}/history`, { credentials: 'same-origin', signal })
      .then(r => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))),
    render: _renderHistory, errorText: "Couldn't load the history." },
];

async function _fetchTestStatus(name) {
  try {
    const r = await fetch(`${API}/api/skills/${encodeURIComponent(name)}/test-status`);
    return r.ok ? await r.json() : { status: 'none' };
  } catch (_) { return { status: 'none' }; }
}

function _testHost(el) { return el.querySelector('.skill-test-host') || el; }

function _setTesting(name, on) {
  const had = _testing.has(name);
  if (on) _testing.add(name); else _testing.delete(name);
  const sk = skills.find(s => _nameOf(s) === name);
  if (sk && had !== !!on) kit?.patch(sk);
}

function _renderTestLog(box, job, name) {
  const logEl = box.querySelector('.skill-test-log');
  const verdictEl = box.querySelector('.skill-test-verdict');
  if (!logEl) return;
  const follow = renderTestSteps(logEl, job.log, `skill-test-${String(name).replace(/[^\w-]+/g, '-')}`);
  const add = (txt, cls) => { const d = document.createElement('div'); d.className = cls; d.textContent = txt; logEl.appendChild(d); };
  if (job.status === 'awaiting_approval' && job.approval) {
    const a = job.approval;
    const wrap = document.createElement('div');
    wrap.className = 'skill-test-approval';
    const q = document.createElement('div');
    q.className = 'skill-test-meta';
    q.textContent = a.question || 'Allow this exact action once?';
    wrap.appendChild(q);
    if (a.action) {
      const pre = document.createElement('pre');
      pre.className = 'skill-test-out';
      pre.textContent = [a.action.tool || 'tool', a.action.content || '',
        Array.isArray(a.action.effects) ? `Effects: ${a.action.effects.join(', ')}` : '',
        a.action.workspace ? `Workspace: ${a.action.workspace}` : '',
        a.action.digest ? `Approval fingerprint: ${a.action.digest}` : ''].filter(Boolean).join('\n');
      wrap.appendChild(pre);
    }
    const row = document.createElement('div');
    row.className = 'modal-footer';
    for (const [decision, label, cls] of [['deny', 'Deny', 'confirm-btn confirm-btn-secondary'], ['approve', 'Allow this time', 'confirm-btn confirm-btn-primary']]) {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = cls;
      b.textContent = label;
      b.addEventListener('click', async () => {
        row.querySelectorAll('button').forEach((x) => { x.disabled = true; });
        try {
          await apiJson(`${API}/api/skills/${encodeURIComponent(name)}/test-approval`, { body: { approval_id: a.approval_id, decision } });
          _followTest(box, name, { now: true });
        } catch (error) {
          add(`Approval failed: ${error.message || error}`, 'skill-test-err');
          row.querySelectorAll('button').forEach((x) => { x.disabled = false; });
        }
      });
      row.appendChild(b);
    }
    wrap.appendChild(row);
    logEl.appendChild(wrap);
  }
  if (job.status === 'running') add('…running (you can close this: it keeps going)', 'skill-test-meta');
  if (follow) logEl.scrollTop = logEl.scrollHeight;
  if (job.status === 'done' && job.verdict) _renderVerdict(verdictEl, job.verdict, name);
  else if (verdictEl) verdictEl.replaceChildren();
}

function _renderVerdict(el, v, name) {
  if (!el) return;
  const verdict = v?.verdict || 'unknown';
  const cls = { pass: 'ok', needs_work: 'warn', fail: 'bad', inconclusive: 'unknown' }[verdict] || 'unknown';
  const label = { pass: 'PASS', needs_work: 'NEEDS WORK', fail: 'FAIL', inconclusive: 'INCONCLUSIVE' }[verdict] || 'UNCLEAR';
  const conf = typeof v?.confidence === 'number' ? Math.round(v.confidence * 100) + '%' : '';
  const issues = Array.isArray(v?.issues) ? v.issues : [];
  const sk = skills.find(s => _nameOf(s) === name);
  const pub = sk?.status === 'published';
  el.innerHTML = `<div class="skill-eval-head"><span class="skill-eval-badge skill-eval-${cls}">${label}${conf ? ' · ' + conf : ''}</span>`
    + `<span class="skill-eval-summary">${esc(v?.summary || '')}</span></div>`
    + (issues.length ? `<ul class="skill-eval-issues">${issues.map(i => `<li>${esc(i)}</li>`).join('')}</ul>` : '')
    + '<div class="skill-test-left-host"></div>';
  const left = Array.isArray(v?.leftovers) ? v.leftovers : [];
  if (left.length) {
    const host = el.querySelector('.skill-test-left-host');
    host.appendChild(Object.assign(document.createElement('div'), { className: 'skill-test-err', textContent: 'Left after the test (check by hand):' }));
    host.appendChild(leftoverList(left));
  }
  const acts = document.createElement('div');
  acts.className = 'memory-review-actions skill-eval-actions-wrap';
  const approve = _actBtn(pub ? 'Approved' : 'Approve', '', () => _setSkillStatus(name, pub ? 'draft' : 'published'),
    'skill-eval-approve' + (pub ? ' is-approved' : verdict === 'pass' ? ' suggested' : ''));
  approve.dataset.act = 'approve';
  approve.title = pub ? 'Already approved: click to unpublish' : 'Publish: appears in the skills index';
  const retry = _actBtn('Retry', '', () => _testSkill(el.closest('.lk-tab-body') || el, name, true));
  retry.dataset.act = 'retry';
  const copy = _actBtn('Copy', '', () => {
    const log = el.closest('.skill-test')?.querySelector('.skill-test-log');
    uiModule.copyToClipboard(`${log ? log.innerText.trim() + '\n\n' : ''}=== Eval: ${label}${conf ? ` (${conf})` : ''} ===\n${v?.summary || ''}`
      + (issues.length ? '\nIssues:\n- ' + issues.join('\n- ') : ''));
  });
  copy.dataset.act = 'copy';
  acts.append(approve, retry, copy);
  el.appendChild(acts);
}

const _follows = new Map();

/** Follow a running test into `box` on its skill_test status pings (slow backstop); `now`: read at once. */
function _followTest(box, name, { now = false, statusId = '' } = {}) {
  _follows.get(name)?.();
  let sid = String(statusId || '');
  let stopped = false;
  const stop = () => {
    if (stopped) return;
    stopped = true;
    off();
    clearInterval(backstop);
    if (_follows.get(name) === stop) _follows.delete(name);
  };
  const tick = async () => {
    if (stopped) return false;
    const job = await _fetchTestStatus(name);
    if (stopped) return false;
    if (job.status_id) sid = String(job.status_id);
    const shown = box.isConnected && box.closest('.lk-detail')?.querySelector(`.skill-detail-head[data-skill-name="${CSS.escape(name)}"]`);
    if (shown) _renderTestLog(box, job, name);
    const live = job.status === 'running' || job.status === 'awaiting_approval';
    if (!live) {
      stop();
      _setTesting(name, false);
      if (job.status === 'done') _refresh();
    }
    return live;
  };
  const go = liveDebounce(tick, 250);
  const off = liveSubscribe('status', (p) => {
    if (p.resync || (Array.isArray(p.what) && p.what.includes('skill_test') && (!sid || liveTouches(p, sid)))) go();
  });
  const backstop = setInterval(tick, BACKSTOP_MS);
  _follows.set(name, stop);
  _setTesting(name, true);
  if (now) tick();
}

/** Start (or attach to) a test; `force`: fresh run (Retry). */
async function _testSkill(tabEl, name, force = false) {
  const host = _testHost(tabEl);
  host.innerHTML = '<div class="skill-test"><div class="skill-test-log"></div><div class="skill-test-verdict"></div></div>';
  const box = host.querySelector('.skill-test');
  const logEl = box.querySelector('.skill-test-log');
  let job = force ? { status: 'none' } : await _fetchTestStatus(name);
  if (job.status === 'none') {
    logEl.innerHTML = '<div class="skill-test-meta">Starting test…</div>';
    let model = '';
    let endpoint = '';
    try {
      model = window.sessionModule?.getCurrentModel?.() || '';
      endpoint = window.sessionModule?.getCurrentEndpointUrl?.() || '';
    } catch (_) { /* default model */ }
    try {
      const started = await apiJson(`${API}/api/skills/${encodeURIComponent(name)}/test`, { body: { model, endpoint_url: endpoint } });
      job = { status: 'running', log: [], status_id: started?.status_id || '' };
    } catch (e) {
      const detail = e.status ? detailText(e.data, '') : '';
      const text = !e.status ? errorText(e, 'Test could not start.')
        : detail ? `Test could not start: ${detail}` : 'Test could not start. Check that a chat model is set up.';
      logEl.innerHTML = `<div class="skill-test-err">${esc(text)}</div>`;
      return;
    }
  }
  _renderTestLog(box, job, name);
  if (job.status === 'running' || job.status === 'awaiting_approval') _followTest(box, name, { statusId: job.status_id });
}

async function _testFromList(name) {
  if (!kit) return;
  await kit.open(name, { tab: 'details' });
  const tab = kit.detailEl.querySelector('.lk-tab-body[data-tab-body="details"]');
  if (tab) _testSkill(tab, name);
}

const _AUDIT_ACTIVE = new Set(['queued', 'running']);
const _AUDIT_STATUS_LABEL = { queued: 'queued', running: 'running', success: 'done', skipped: 'nothing to do', error: 'failed', aborted: 'stopped', partial: 'partly done' };
const _AUDIT_STATUS_CLASS = { success: 'done', skipped: 'done', error: 'failed', aborted: 'failed', partial: 'failed' };
let _auditPoll = null;
let _auditRunId = null;
let _auditSeen = 0;
let _auditMisses = 0;
let _auditLast = null;
let _auditOff = null;
const AUDIT_MISS_MS = 3000;
const AUDIT_MISS_TRIES = 6;
const _auditPinged = liveDebounce(() => _pollAuditRun(), 300);

function _auditListen(on) {
  if (on && !_auditOff) {
    _auditOff = liveSubscribe('automations', (p) => {
      if (_auditRunId && (p.resync || liveTouches(p, _auditRunId))) _auditPinged();
    });
  } else if (!on && _auditOff) { _auditOff(); _auditOff = null; }
}

async function _startAuditRun(names = null) {
  const explicit = Array.isArray(names) ? names.filter(Boolean) : null;
  if (explicit && !explicit.length) { uiModule.showToast('No selected skills to audit'); return false; }
  const label = explicit ? `${explicit.length} selected ${explicit.length === 1 ? 'skill' : 'skills'}` : 'all your skills (built-ins and binned skills are skipped)';
  const ok = await uiModule.styledConfirm(
    `Audit ${label}? Each is tested from top to bottom, then published or moved to draft using your auto-approve confidence threshold. Runs as the Skills Tidy automation.`,
    { confirmText: 'Audit' });
  if (!ok) return false;
  try {
    const data = await apiJson(`${API}/api/skills/audit-run`, { body: explicit ? { names: explicit } : { all: true } });
    uiModule.showToast('Skills audit started');
    _followAuditRun(data.run_id, { id: data.run_id, automation_id: data.automation_id, automation_name: data.automation_name, status: 'queued' });
    return true;
  } catch (e) {
    uiModule.showError('Audit failed to start: ' + (e.message || e));
    return false;
  }
}

function _auditRunTitle(run) {
  const total = run.total || 0;
  const done = run.done || 0;
  if (_AUDIT_ACTIVE.has(run.status)) return total ? `Skills audit: ${done}/${total}` + (run.current ? ` (${run.current})` : '') : 'Skills audit: starting';
  return total ? `Skills audit: ${done}/${total} audited` : 'Skills audit';
}

function _renderAuditRunCard(box, run) {
  _auditLast = run;
  let card = box.querySelector('.nb-job-card');
  if (!card) {
    card = document.createElement('div');
    card.className = 'draft-card nb-job-card skills-audit-run-card';
    card.setAttribute('role', 'group');
    box.appendChild(card);
  }
  card.dataset.runId = run.id || '';
  card.dataset.status = run.status || '';
  card.replaceChildren();
  const active = _AUDIT_ACTIVE.has(run.status);
  const head = document.createElement('div');
  head.className = 'draft-card-head';
  head.insertAdjacentHTML('beforeend', ICO('circle-check'));
  const title = document.createElement('span');
  title.className = 'draft-card-title';
  title.textContent = _auditRunTitle(run);
  const chip = document.createElement('span');
  chip.className = 'draft-card-chip nb-job-status nb-job-status-' + (_AUDIT_STATUS_CLASS[run.status] || run.status);
  chip.textContent = _AUDIT_STATUS_LABEL[run.status] || run.status || '';
  head.append(title, chip);
  card.appendChild(head);
  const counts = {};
  for (const r of run.results || []) counts[r.result] = (counts[r.result] || 0) + 1;
  const summary = Object.entries(counts).map(([k, v]) => v + ' ' + String(k).replace(/_/g, ' ')).join(' · ');
  let line = active ? summary : (run.result || summary);
  if (line && line === run.error) line = '';
  if (line) {
    const sum = document.createElement('div');
    sum.className = 'draft-card-summary';
    sum.textContent = line + (run.teacher ? ' · teacher: ' + run.teacher : '');
    card.appendChild(sum);
  }
  const left = (run.results || []).flatMap(r => ((r.cleanup && r.cleanup.leftovers) || []).map(e => ({ ...e, label: `${r.skill}: ${e.label || 'Change'}` })));
  if (left.length) {
    const lb = document.createElement('div');
    lb.className = 'draft-card-summary skills-audit-leftovers';
    lb.appendChild(Object.assign(document.createElement('div'), { className: 'draft-card-error', textContent: 'Left after testing (check by hand):' }));
    lb.appendChild(leftoverList(left));
    card.appendChild(lb);
  }
  if (run.error && !active) card.appendChild(Object.assign(document.createElement('div'), { className: 'draft-card-error', textContent: run.error }));
  if (!active && (run.rewrites || []).length) {
    const list = document.createElement('div');
    list.className = 'draft-card-summary';
    for (const rw of run.rewrites) {
      const row = document.createElement('div');
      row.className = 'draft-card-actions';
      const label = document.createElement('span');
      label.textContent = `Rewritten: ${rw.name}` + ((rw.authors || []).includes('teacher') ? ' (teacher)' : '') + (rw.changed ? ' (changed since; see its History)' : '');
      row.appendChild(label);
      if (rw.undoable) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'memory-toolbar-btn draft-card-btn';
        b.textContent = 'Undo';
        b.dataset.act = 'audit-undo-rewrite';
        b.addEventListener('click', async (e) => {
          e.stopPropagation();
          b.disabled = true;
          try {
            await apiJson(`${API}/api/skills/${encodeURIComponent(rw.name)}/history/undo-run`, { body: { run_id: run.id } });
            uiModule.showToast(`${rw.name}: back to its text before this audit`);
            b.textContent = 'Undone';
            _refresh();
          } catch (err) {
            b.disabled = false;
            uiModule.showError('Could not undo: ' + (err.message || err));
          }
        });
        row.appendChild(b);
      }
      list.appendChild(row);
    }
    card.appendChild(list);
  }
  const actions = document.createElement('div');
  actions.className = 'draft-card-actions';
  const mk = (label, act, onClick) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'memory-toolbar-btn draft-card-btn';
    b.textContent = label;
    b.dataset.act = act;
    b.addEventListener('click', async (e) => {
      e.stopPropagation();
      b.disabled = true;
      try { await onClick(); } finally { b.disabled = false; }
    });
    actions.appendChild(b);
  };
  if (active) {
    mk('Stop', 'audit-stop', async () => {
      try { await apiJson(`/api/automations/${encodeURIComponent(run.automation_id)}/stop`, { method: 'POST' }); }
      catch (e) { uiModule.showError('Could not stop the audit: ' + (e.message || e)); }
      _pollAuditRun();
    });
  } else mk('Dismiss', 'audit-dismiss', async () => _clearAuditRun());
  if (run.automation_id) mk('Automation', 'audit-automation', async () => window.automationsModule?.openAutomations?.(run.automation_id));
  card.appendChild(actions);
  if (!active && run.id) {
    const host = document.createElement('div');
    host.className = 'skills-audit-merge';
    host.hidden = true;
    card.appendChild(host);
    import('./actions.js').then(m => m.renderMergeSuggestions(host, { onDone: () => _refresh() })).catch(() => {});
  }
}

function _auditRunBox() { return document.getElementById('skills-audit-runs'); }

function _setAuditCurrent(name) {
  if (_auditCurrent === name) return;
  const before = _auditCurrent;
  _auditCurrent = name;
  for (const n of [before, name]) {
    const sk = n && skills.find(s => _nameOf(s) === n);
    if (sk) kit?.patch(sk);
  }
}

function _clearAuditRun() {
  if (_auditPoll) { clearTimeout(_auditPoll); _auditPoll = null; }
  _auditListen(false);
  _auditRunId = null;
  _auditLast = null;
  _setAuditCurrent(null);
  const box = _auditRunBox();
  if (box) { box.replaceChildren(); box.hidden = true; }
}

function _followAuditRun(runId, run) {
  if (!runId) return;
  if (_auditRunId !== runId) _auditSeen = 0;
  _auditRunId = runId;
  const box = _auditRunBox();
  if (box && run) { box.hidden = false; _renderAuditRunCard(box, run); }
  if (_auditPoll) clearTimeout(_auditPoll);
  if (run?.id && !_AUDIT_ACTIVE.has(run.status)) { _auditListen(false); return; }  // finished: drawn once (a redraw would reset its Undo)
  _auditListen(true);
  _auditPoll = setTimeout(_pollAuditRun, 600);
}

async function _pollAuditRun() {
  if (_auditPoll) { clearTimeout(_auditPoll); _auditPoll = null; }
  const runId = _auditRunId;
  if (!runId) return;
  let run = null;
  try {
    const res = await fetch(`${API}/api/skills/audit-run/${encodeURIComponent(runId)}`, { credentials: 'same-origin' });
    if (res.status === 404) {
      // the run row appears once scheduled; a no-op run may never write one
      if (++_auditMisses > AUDIT_MISS_TRIES) {
        _auditMisses = 0;
        _auditListen(false);
        const box = _auditRunBox();
        if (box) { box.hidden = false; _renderAuditRunCard(box, { id: runId, status: 'skipped', result: 'Nothing to audit.' }); }
        return;
      }
    } else if (res.ok) {
      _auditMisses = 0;
      run = (await res.json()).run;
    }
  } catch (_) { /* retry */ }
  if (runId !== _auditRunId) return;
  if (run) {
    const box = _auditRunBox();
    if (box) { box.hidden = false; _renderAuditRunCard(box, run); }
    _applyAuditResults(run);
    const active = _AUDIT_ACTIVE.has(run.status);
    _setAuditCurrent(active ? run.current || null : null);
    if (!active) { _auditListen(false); _refresh(); return; }
  }
  _auditPoll = setTimeout(_pollAuditRun, run ? BACKSTOP_MS : AUDIT_MISS_MS);
}

async function _showActiveAuditRun() {
  if (_auditRunId) return;
  try {
    const res = await fetch(`${API}/api/skills/audit-run`, { credentials: 'same-origin' });
    if (!res.ok) return;
    const run = (await res.json()).run;
    if (run?.id && !_auditRunId) _followAuditRun(run.id, run);
  } catch (_) { /* no card */ }
}

function _applyAuditResults(run) {
  const results = Array.isArray(run?.results) ? run.results : [];
  for (const r of results.slice(_auditSeen)) {
    const state = r?.skill_state;
    if (!r?.skill || !state) continue;
    const i = skills.findIndex(s => _nameOf(s) === r.skill);
    if (i < 0) continue;
    skills[i] = { ...skills[i], ...state };
    kit?.patch(skills[i]);
  }
  _auditSeen = results.length;
}

function _nonPassing(names) {
  const picked = new Set(names);
  return skills.filter((sk) => {
    if (!picked.has(_nameOf(sk)) || _isShippedBuiltin(sk)) return false;
    const nec = necessityKind(sk);
    if (nec === 'duplicate' || nec === 'trivial' || nec === 'irrelevant') return true;
    if ((sk.audit_verdict || '') !== 'pass') return true;
    return Number(sk.confidence || 0) < _approvalThreshold;
  }).map(_nameOf);
}

async function _binMany(names) {
  const live = names.filter((n) => { const sk = skills.find(s => _nameOf(s) === n); return sk && !_isShippedBuiltin(sk) && !_deletesForever(sk); });
  if (!live.length) { uiModule.showToast('Nothing to move to the Trash'); return false; }
  const { moved, failed } = await moveManyToTrash('skills', live);
  moved.forEach(n => _mdCache.delete(n));
  _stale = true;
  if (failed.length) uiModule.showError(`${failed.length} skill${failed.length === 1 ? '' : 's'} not moved: ${failed[0].error}`);
  if (moved.length) {
    undoToast(moved.length === 1 ? `Skill "${moved[0]}" moved to Trash` : `${moved.length} skills moved to Trash`, 'skills', moved,
      { onRestored: () => { moved.forEach(n => _mdCache.delete(n)); _refresh(); } });
  }
  return undefined;
}

async function _bulkNonPassing(names) {
  const targets = _nonPassing(names);
  if (!targets.length) { uiModule.showToast('No selected non-passing skills'); return false; }
  return _binMany(targets);
}

async function _bulkAudit(names) {
  const picked = new Set(names);
  const ordered = (kit?.visibleItems() || []).map(_nameOf).filter(n => picked.has(n));
  return (await _startAuditRun(ordered)) ? undefined : false;
}

async function _bulkReview(names) {
  const m = await import('../projects/reviewStart.js');
  await m.reviewPicked('skills', names.map(n => `skill:${n}`), kit?.root.querySelector('#skills-bulk-review'));
  return undefined;
}

let kit = null;
let _quietStep = false;

function _seedCollapsed() {
  let saved = null;
  try { saved = Storage.getJSON(COLLAPSED_KEY, null); } catch (_) { saved = null; }
  writeView('skills', { collapsed: Array.isArray(saved) ? saved : ['builtin'] });
}

function _ensureKit() {
  if (kit) return kit;
  const host = document.getElementById('skills-kit-host');
  if (!host) return null;
  _seedCollapsed();
  kit = createListKit(host, {
    key: 'skills',
    title: 'Skills',
    titleFromNav: false,
    noun: ['skill', 'skills'],
    icon: 'automation',
    layout: 'split',
    rows: 'list',
    id: _nameOf,
    ids: {
      count: 'skills-count-h2', search: 'skills-search', sort: 'skills-sort', select: 'skills-select-btn',
      selectBar: 'skills-bulk-bar', selectAll: 'skills-select-all', selectCount: 'skills-selected-count',
      cancel: 'skills-bulk-cancel', list: 'skills-list', detail: 'skills-detail',
    },
    load: async ({ filter, sort, signal }) => {
      if (_stale || !loaded) await _fetchSkills(signal);
      return _visibleSkills(filter, sort);
    },
    fetchItem: async name => skills.find(s => _nameOf(s) === name) || null,
    search: { placeholder: 'Search skills…', label: 'Search skills',
      text: sk => [sk.name, sk.description, sk.when_to_use || sk.problem, sk.category, ...(sk.tags || [])].filter(Boolean).join(' ') },
    chips: _chips(),
    filter: 'all',
    sort: { options: SORTS, value: 'confidence', label: 'Sort skills' },
    actions: [
      { key: 'new', label: 'New skill', primary: true, icon: 'plus', title: 'Write a skill in the skill editor', run: () => _openEditor({ template: 'blank' }),
        menu: [
          { key: 'hand', label: 'Write by hand', icon: 'square-pen', title: 'The skill editor: templates, checks, try a query', run: () => _openEditor({ template: 'blank' }) },
          { key: 'assistant', label: 'With the assistant', icon: 'sparkles', title: 'Describe the skill; the assistant writes it as a card you save',
            run: () => document.getElementById('skill-wizard-btn')?.click() },
          { key: 'import', label: 'Import from URL…', icon: 'download', title: 'Import a skill from GitHub or skills.sh',
            run: () => { document.querySelector('#memory-modal .memory-tab[data-memory-tab="add"]')?.click(); setTimeout(() => document.getElementById('skill-import-url')?.focus(), 0); } },
        ] },
      { key: 'trash', label: 'Trash', icon: 'trash-2', title: 'Skills in the Trash', run: () => openTrash('skills') },
    ],
    review: { title: 'Review: walk the skills one by one with a lead, or check them for updates',
      run: () => import('../projects/reviewStart.js').then(m => m.openListReview('skills')) },
    tidy: () => tidyControl('skills', { id: 'skills-audit-btn', run: () => _startAuditRun() }),
    select: {
      actions: [
        { key: 'audit', id: 'skills-bulk-audit', label: 'Audit selected', icon: 'circle-check', title: 'Audit the selected skills now (a Skills Tidy run)', run: ids => _bulkAudit(ids) },
        { key: 'review', id: 'skills-bulk-review', label: 'Review picked', icon: 'circle-check', title: 'Walk through the picked ones with a lead', run: ids => _bulkReview(ids) },
        { key: 'nonpassing', id: 'skills-bulk-delete-nonpassing', label: 'Move non-passing to Trash', icon: 'trash-2', danger: true,
          title: 'Move selected duplicates, failed audits and low-confidence skills to Trash', run: ids => _bulkNonPassing(ids) },
        { key: 'trash', id: 'skills-bulk-delete', label: 'Move to Trash', icon: 'trash-2', danger: true, title: 'Move selected skills to Trash', run: ids => _binMany(ids) },
      ],
      errorText: 'Could not change those skills.',
    },
    row: sk => _rowHtml(sk),
    rowClass: sk => (_testing.has(_nameOf(sk)) ? 'skill-test-running' : '') + (_auditCurrent === _nameOf(sk) ? ' skill-audit-active' : ''),
    group: sk => (_twoSections ? (_isShippedBuiltin(sk) ? { key: 'builtin', label: 'Built-in skills' } : { key: 'user', label: 'Your skills' }) : null),
    groupCollapse: true,
    menu: sk => _menu(sk),
    empty: { text: 'No skills yet. The agent saves them from chats.', icon: 'automation',
      action: { label: 'New skill', run: () => _openEditor({ template: 'blank' }) }, matchText: 'No skills match your search.' },
    errorText: "Couldn't load skills.",
    loadingText: 'Loading skills…',
    newness: seenAdapter('skills'),
    detail: { head: sk => _detailHead(sk), defaultTab: 'details', tabs: DETAIL_TABS },
    escapeLayer: windowEscapeLayer,
    onLoad: (k) => { k.setChips(_chips()); if (k.state.openId && !skills.some(s => _nameOf(s) === k.state.openId)) k.close(); },
    onDetail: (sk) => {
      const st = sk ? { skill: _nameOf(sk) } : null;
      if (_quietStep) replaceView('skills', st); else pushView('skills', st);
    },
  });
  adoptKitParts(kit, 'skills');
  const runs = document.createElement('div');
  runs.id = 'skills-audit-runs';
  runs.className = 'lib-nb-runs';
  runs.hidden = true;
  kit.slot.appendChild(runs);
  if (_auditLast) { runs.hidden = false; _renderAuditRunCard(runs, _auditLast); }
  kit.bar.querySelector('[data-action="review"]')?.setAttribute('data-review-list', 'skills');
  kit.list.addEventListener('click', (e) => {
    if (!e.target.closest('.lk-group-toggle')) return;
    try { Storage.setJSON(COLLAPSED_KEY, readView('skills').collapsed || []); } catch (_) { /* storage off */ }
  });
  _showActiveAuditRun();
  return kit;
}

function _refresh() {
  _stale = true;
  if (kit) return kit.reload({ keepScroll: true });
  return loadSkills();
}

/** Skills tab shown: build the list (or refresh it). */
export function showSkills() {
  clearTimeout(_releaseTimer);
  _releaseTimer = null;
  if (kit) return _refresh();
  _stale = true;
  _ensureKit();
  return Promise.resolve();
}

/** Startup / outside callers: refresh the open list, or only the tab count while it is not built. */
export async function loadSkills() {
  if (kit) { _stale = true; await kit.reload({ keepScroll: true }); return; }
  try { await _fetchSkills(); } catch (e) { console.warn('[skills] count not loaded', e); }
}

/** Back / Forward: {skill: name} open, null = the list. False when the skill is gone. */
export async function showSkillView(st) {
  const k = _ensureKit();
  if (!k) return false;
  _quietStep = true;
  try {
    if (st?.skill) return await k.open(st.skill, { step: false });
    k.close();
    return true;
  } finally { _quietStep = false; }
}

/** Deep link (`#skill-<name>`): open the Skills window at one skill, filters cleared. */
export async function openSkill(name) {
  const target = decodeAnchor(name);
  openWindow('skills');
  const k = _ensureKit();
  if (!k) return false;
  if (k.state.filter !== 'all') k.setFilter('all');
  k.search('');
  _stale = true;
  await k.reload();
  if (!target) return true;
  const ok = await k.open(target);
  if (!ok) uiModule.showToast('That skill is gone');
  else k.reveal(target);
  return ok;
}

async function importSkillFromUrl() {
  const input = document.getElementById('skill-import-url');
  const url = (input?.value || '').trim();
  if (!url) { uiModule.showError('Paste a GitHub or skills.sh URL first'); return; }
  const btn = document.getElementById('skill-import-url-btn');
  if (btn) btn.disabled = true;
  try {
    const data = await apiJson(`${API}/api/skills/import-from-url`, { body: { url } });
    if (input) input.value = '';
    const name = data.skill?.name || 'skill';
    uiModule.showToast(`Imported ${name} (${data.files || 1} file(s))`);
    if (data.skill?.name) openSkill(data.skill.name); else _refresh();
  } catch (err) {
    uiModule.showError('Import failed: ' + err.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

let _releaseTimer = null;
function _release() {
  _releaseTimer = null;
  const modal = document.getElementById('memory-modal');
  if (!kit || !modal || isWindowShown(modal) || kit.state.selecting || kit.state.openId) return;
  releaseKitParts(kit, 'skills');
  kit.destroy();
  kit = null;
}

document.addEventListener('DOMContentLoaded', () => {
  document.getElementById('skill-import-url-btn')?.addEventListener('click', importSkillFromUrl);
  document.getElementById('skill-import-url')?.addEventListener('keydown', (e) => { if (e.key === 'Enter') importSkillFromUrl(); });
  document.getElementById('skill-new-btn')?.addEventListener('click', () => _openEditor({ template: 'blank' }));
  window.addEventListener('outis:skills-changed', () => { _mdCache.clear(); _refresh(); });
  const modal = document.getElementById('memory-modal');
  if (modal && typeof MutationObserver !== 'undefined') {
    new MutationObserver(() => {
      if (isWindowShown(modal)) { clearTimeout(_releaseTimer); _releaseTimer = null; }
      else if (kit && !_releaseTimer) _releaseTimer = setTimeout(_release, SKILLS_RELEASE_MS);
    }).observe(modal, { attributes: true, attributeFilter: ['class', 'style'] });
  }
  loadSkills();
});

liveWindow('skills', 'skills', () => (kit ? _refresh() : null), {
  root: 'memory-modal',
  dirty: () => !!kit?.state.selecting || !!document.activeElement?.closest?.('#skills-detail textarea'),
});

export default { loadSkills, openSkill, showSkills, showSkillView };
