// Settings > Security > Approval log (verdicts, decision log). Server: src/trust/routes/approval_review.py.

import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { byId as el } from './dom.js';
import { settingsSnapshot } from './cards.js';
import { postSettings as _postSettings } from './api.js';
import { whenPageShown } from './lazy.js';
import { relTime } from '../ui/widgets/relTime.js';
import { apiJson } from '../ui/boot/http.js';

const _VERDICTS = {
  run: 'auto-approved',
  ask: 'flagged, asked you',
  failed: 'review failed, asked you',
  block: 'blocked by reviewer',
  blocked_list: 'hard-blocked',
  fix: 'sent back',
  rule: 'remembered approval',
  rule_deny: 'remembered denial',
  grant: 'allowed in this chat',
  user_rule: 'held: breaks your rule',
};
const _DECISIONS = {
  approve: 'you allowed (chat session)',
  approve_task: 'you allowed (this task)',
  deny: 'you denied',
};

function _ago(ts) {
  return ts ? relTime(ts) : 'never';
}

function _setMsg(node, text, isError) {
  if (!node) return;
  node.textContent = text;
  node.style.color = isError ? 'var(--red)' : 'var(--fg)';
}

function _renderLog(box, entries) {
  box.innerHTML = '';
  if (!entries.length) {
    const empty = document.createElement('div');
    empty.className = 'admin-toggle-sub';
    empty.textContent = 'No reviews yet.';
    box.appendChild(empty);
    return;
  }
  entries.slice(0, 50).forEach(e => {
    const row = document.createElement('div');
    row.className = 'admin-user-row';
    row.style.cssText = 'display:block;cursor:default;';
    const head = document.createElement('div');
    const verdict = e.kind === 'user'
      ? (_DECISIONS[e.decision] || ('you answered: ' + e.decision))
      : (e.failed ? _VERDICTS.failed : (_VERDICTS[e.action] || e.action || 'reviewed'));
    const meta = [_ago(e.ts), e.source || 'chat', e.tool || ''];
    if (e.model) meta.push(e.model + (e.seconds != null ? ' · ' + e.seconds + 's' : ''));
    head.textContent = verdict + ' · ' + meta.filter(Boolean).join(' · ');
    const cmd = document.createElement('pre');
    cmd.className = 'agent-thread-cmd';
    cmd.style.cssText = 'margin:4px 0;white-space:pre-wrap;word-break:break-word;';
    cmd.textContent = String(e.command || '').slice(0, 300);
    row.appendChild(head);
    row.appendChild(cmd);
    if (e.reason && e.reason !== 'ok') {
      const why = document.createElement('div');
      why.className = 'admin-toggle-sub';
      why.textContent = e.reason;
      row.appendChild(why);
    }
    box.appendChild(row);
  });
}

function _renderHealth(node, data) {
  if (!node) return;
  const h = data.health || {};
  if (data.mode === 'manual') {
    node.textContent = 'Reviewer: off (Manual only).';
    node.style.color = '';
    return;
  }
  if (!h.reviews) {
    node.textContent = 'Reviewer: no reviews yet.';
    node.style.color = '';
    return;
  }
  const failing = h.recent_total && h.recent_failed === h.recent_total;
  node.textContent = 'Reviewer: last review ' + _ago(h.last_review) +
    ' · ' + h.recent_failed + ' of the last ' + h.recent_total + ' failed' +
    (failing ? ' — check the reviewer model; held calls fall back to your approval.' : '');
  node.style.color = failing ? 'var(--red)' : '';
}

async function _loadLog() {
  const box = el('set-reviewLog');
  if (!box) return;
  try {
    const data = await apiJson('/api/approval-reviews?limit=100');
    _renderLog(box, data.entries || []);
    _renderHealth(el('set-reviewerHealth'), data);
  } catch (e) {
    box.textContent = e.status === 403 ? 'Admin access is required.' : 'Could not load reviews.';
  }
}

async function _loadSandbox(target = null) {
  const node = target || el('set-sandboxHealth');
  if (!node) return;
  try {
    const s = await apiJson('/api/approval-reviews/sandbox');
    if (!s.configured) {
      node.textContent = 'Sandbox: not configured (agent shell runs in the app container).';
      node.style.color = '';
    } else if (s.ok) {
      node.textContent = 'Sandbox: ' + s.target + ' reachable.';
      node.style.color = '';
    } else {
      node.textContent = 'Sandbox: ' + s.target + ' unreachable' + (s.detail ? ' (' + s.detail + ')' : '') + '.';
      node.style.color = 'var(--red)';
    }
  } catch (_) { node.textContent = ''; }
}


const _DL = { filter: 'all', source: '', tool: '', offset: 0, items: [], open: new Set(), detail: new Map() };
const _DL_PAGE = 50;
const _GATE_WORDS = {
  reviewed: 'reviewed', blocked_list: 'hard-blocked', refused: 'refused (outside the automation)',
  rule_allow: 'remembered approval', rule_deny: 'remembered denial',
  rule_reviewed: 'remembered approval, reviewed (outside content was read)', user: 'approved by you ahead of the run',
  held_manual: 'held (Manual only)', held_token: 'held (API token run)',
  package_reviewed: 'package install, reviewed', held_package: 'package install, held for you',
  package_refused: 'package install from the shell, refused',
  cross_folder_read: "read another chat's or project's folder",
  user_rule: 'held: breaks your rule (Rules page)',
};
const _FINAL_WORDS = { ran: 'ran', blocked: 'blocked', refused: 'refused', held: 'held for you', not_run: 'not run' };
const _HUMAN_WORDS = {
  approve_once: 'you approved once', approve_remember: 'you approved and remembered', deny: 'you denied',
  deny_remember: 'you denied and remembered', allow_tool: 'you allowed the tool for the automation', timeout: 'nobody answered',
};
const _LABEL_WORDS = { reviewer_right: 'reviewer right', reviewer_wrong: 'reviewer wrong', unsure: 'unsure' };

function _node(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function _verdictWords(r) {
  const review = r.review || {};
  if (r.gate_action === 'reviewed') {
    if (review.failed) return _VERDICTS.failed;
    return _VERDICTS[review.action] || review.action || 'reviewed';
  }
  return _GATE_WORDS[r.gate_action] || r.gate_action || '';
}

function _pre(text) {
  const pre = _node('pre', 'agent-thread-cmd dl-pre');
  pre.textContent = text;
  return pre;
}

function _section(title, children) {
  const box = _node('div', 'dl-sec');
  box.appendChild(_node('div', 'dl-sec-title', title));
  children.filter(Boolean).forEach(c => box.appendChild(typeof c === 'string' ? _node('div', 'dl-line', c) : c));
  return box;
}

function _fmtTs(ts) {
  if (!ts) return '';
  return fmtDateTime(ts * 1000);
}

function _renderDetail(box, r) {
  box.innerHTML = '';
  const args = typeof r.arguments === 'string' ? r.arguments : JSON.stringify(r.arguments, null, 2);
  box.appendChild(_section('Call', [
    'Tool: ' + (r.tool || '?') + (r.shape ? ' \u00b7 shape: ' + r.shape : ''),
    _pre(args || ''),
    [r.source, r.automation_id ? 'automation ' + r.automation_id : '', r.run_id ? 'run ' + r.run_id : '',
      r.session_id ? 'session ' + r.session_id : '', r.owner ? 'by ' + r.owner : ''].filter(Boolean).join(' \u00b7 '),
  ]));
  const g = r.gated || {};
  box.appendChild(_section('Why it was gated', [
    g.reason ? 'Gate: ' + g.reason : '',
    g.watch_match ? 'Watch list: "' + g.watch_match + '"' : '',
    g.refused ? 'Outside the automation\'s tools (refuse)' : '',
    (g.effects || []).length ? 'Effects: ' + g.effects.join(', ') : '',
    g.untrusted_context_seen ? 'Outside content seen earlier' + ((g.untrusted_sources || []).length ? ': ' + g.untrusted_sources.join(', ') : '') : 'No outside content seen',
    r.reason && r.reason !== 'ok' ? 'Result: ' + r.reason : '',
  ]));
  const rv = r.reviewer;
  if (rv) {
    box.appendChild(_section('Reviewer verdict', [
      [rv.model, rv.endpoint, rv.latency_ms != null ? rv.latency_ms + ' ms' : '', rv.prompt_version ? 'prompt ' + rv.prompt_version : ''].filter(Boolean).join(' \u00b7 '),
      'Risk: ' + (rv.risk || '-') + ' \u00b7 your request: ' + (rv.authorization || '-') + ' \u00b7 correct: ' + (rv.correct == null ? '-' : rv.correct),
      'Mapped to: ' + (rv.action || '-') + (rv.reason && rv.reason !== 'ok' ? ' (' + rv.reason + ')' : ''),
      rv.error ? 'Error: ' + rv.error : '',
      rv.raw ? (() => { const d = _node('details', 'dl-raw'); d.appendChild(_node('summary', '', 'Raw answer')); d.appendChild(_pre(rv.raw)); return d; })() : null,
    ]));
    const seen = (rv.messages || []).map(m => '[' + m.role + '] ' + (m.content || '') +
      (m.tool_calls || []).map(c => '\n[assistant called ' + ((c.function || {}).name || '?') + '] ' + ((c.function || {}).arguments || '')).join('')).join('\n\n');
    box.appendChild(_section('What the reviewer saw', [
      rv.context ? _pre(rv.context) : null,
      rv.held_reason ? 'Held because: ' + rv.held_reason : '',
      _pre(seen || '(no conversation)'),
    ]));
  }
  const h = r.human;
  box.appendChild(_section('Your decision', [
    h ? (_HUMAN_WORDS[h.decision] || h.decision) + (h.scope ? ' (' + h.scope + ')' : '') +
      (h.seconds_to_decide != null ? ' after ' + h.seconds_to_decide + ' s' : '') + (h.decided_at ? ' \u00b7 ' + _fmtTs(h.decided_at) : '')
      : (r.final_action === 'held' ? 'Not answered yet.' : 'Not asked.'),
    r.disagreement ? 'Disagreement: ' + r.disagreement : '',
  ]));
  const o = r.outcome || {};
  box.appendChild(_section('Outcome', [
    'Final: ' + (_FINAL_WORDS[r.final_action] || r.final_action || 'unknown'),
    o.exit_code != null ? 'Exit code: ' + o.exit_code : '',
    o.success != null ? (o.success ? 'Succeeded' : 'Failed') : '',
    o.error ? _pre(o.error) : null,
    (r.reruns || []).length ? 'Re-run after your approval: ' + r.reruns.map(x => _fmtTs(x.ts)).join(', ') : '',
  ]));
  box.appendChild(_labelForm(r));
}

function _labelForm(r) {
  const wrap = _node('div', 'dl-sec dl-label');
  wrap.appendChild(_node('div', 'dl-sec-title', 'Label'));
  const cur = r.label || {};
  const row = _node('div', 'dl-label-row');
  row.setAttribute('role', 'group');
  row.setAttribute('aria-label', 'Was the reviewer right?');
  const note = _node('input', 'settings-select dl-note');
  note.type = 'text';
  note.maxLength = 1000;
  note.placeholder = 'Note (optional)';
  note.setAttribute('aria-label', 'Label note');
  note.value = cur.note || '';
  const msg = _node('span', 'admin-toggle-sub');
  msg.setAttribute('role', 'status');
  Object.keys(_LABEL_WORDS).forEach(value => {
    const b = _node('button', 'admin-btn-sm', _LABEL_WORDS[value]);
    b.type = 'button';
    b.setAttribute('aria-pressed', String(cur.label === value));
    b.addEventListener('click', async () => {
      try {
        const res = await apiJson('/api/approval-reviews/decisions/' + encodeURIComponent(r.decision_id) + '/label', {
          method: 'POST',
          body: { label: value, note: note.value },
        });
        _DL.detail.set(r.decision_id, res.decision);
        row.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x === b)));
        _setMsg(msg, 'Saved', false);
        _loadDecisions({ keep: true });
      } catch (e) { _setMsg(msg, e.status === 403 ? 'Admin access is required.' : 'Not saved', true); }
    });
    row.appendChild(b);
  });
  row.appendChild(note);
  row.appendChild(msg);
  wrap.appendChild(row);
  return wrap;
}

async function _toggleRow(item, head, body) {
  const id = item.decision_id;
  const open = !_DL.open.has(id);
  if (open) _DL.open.add(id); else _DL.open.delete(id);
  head.setAttribute('aria-expanded', String(open));
  body.hidden = !open;
  if (!open) return;
  if (!_DL.detail.has(id)) {
    body.textContent = 'Loading\u2026';
    try { _DL.detail.set(id, await apiJson('/api/approval-reviews/decisions/' + encodeURIComponent(id))); }
    catch (_) { body.textContent = 'Could not load this record.'; return; }
  }
  _renderDetail(body, _DL.detail.get(id));
}

function _renderDecisions(data) {
  const box = el('set-decisionLog');
  if (!box) return;
  box.innerHTML = '';
  if (!_DL.items.length) {
    box.appendChild(_node('div', 'admin-toggle-sub', data && data.enabled === false
      ? 'The decision log is off.' : 'No gated calls logged yet.'));
  }
  _DL.items.forEach(item => {
    const row = _node('div', 'admin-user-row dl-row');
    const head = _node('button', 'dl-head');
    head.type = 'button';
    head.setAttribute('aria-expanded', String(_DL.open.has(item.decision_id)));
    const bodyId = 'dl-body-' + item.decision_id;
    head.setAttribute('aria-controls', bodyId);
    const line = _node('span', 'dl-head-line');
    const human = item.human ? (_HUMAN_WORDS[item.human.decision] || item.human.decision) : '';
    line.textContent = [_verdictWords(item), _FINAL_WORDS[item.final_action] || '', human].filter(Boolean).join(' \u00b7 ');
    const meta = _node('span', 'dl-head-meta', [_ago(item.ts), item.source || 'chat', item.tool || ''].filter(Boolean).join(' \u00b7 '));
    head.appendChild(line);
    if (item.disagreement || (item.label && item.label.label === 'reviewer_wrong')) {
      const chip = _node('span', 'dl-chip dl-chip-bad', 'disagreement');
      chip.title = item.disagreement || 'Labelled reviewer wrong';
      head.appendChild(chip);
    }
    if (item.label) head.appendChild(_node('span', 'dl-chip', _LABEL_WORDS[item.label.label] || item.label.label));
    head.appendChild(meta);
    const cmd = _node('pre', 'agent-thread-cmd dl-excerpt');
    cmd.textContent = item.call_excerpt || '';
    const body = _node('div', 'dl-body');
    body.id = bodyId;
    body.hidden = !_DL.open.has(item.decision_id);
    head.addEventListener('click', () => _toggleRow(item, head, body));
    row.appendChild(head);
    row.appendChild(cmd);
    row.appendChild(body);
    if (!body.hidden && _DL.detail.has(item.decision_id)) _renderDetail(body, _DL.detail.get(item.decision_id));
    box.appendChild(row);
  });
}

function _fillSelect(select, values, current, allLabel) {
  if (!select) return;
  select.innerHTML = '';
  const all = _node('option', '', allLabel);
  all.value = '';
  select.appendChild(all);
  (values || []).forEach(v => { const o = _node('option', '', v); o.value = v; select.appendChild(o); });
  select.value = current || '';
}

async function _loadDecisions({ more = false, keep = false } = {}) {
  const box = el('set-decisionLog');
  if (!box) return;
  const offset = more ? _DL.items.length : 0;
  const limit = keep ? Math.max(_DL_PAGE, _DL.items.length) : _DL_PAGE;
  const q = new URLSearchParams({ filter: _DL.filter, limit: String(limit), offset: String(offset) });
  if (_DL.source) q.set('source', _DL.source);
  if (_DL.tool) q.set('tool', _DL.tool);
  try {
    const data = await apiJson('/api/approval-reviews/decisions?' + q.toString());
    _DL.items = more ? _DL.items.concat(data.items || []) : (data.items || []);
    _renderDecisions(data);
    _fillSelect(el('set-decisionSource'), data.sources, _DL.source, 'All sources');
    _fillSelect(el('set-decisionTool'), data.tools, _DL.tool, 'All tools');
    const c = data.counts || {};
    const counts = el('set-decisionCounts');
    if (counts) counts.textContent = (c.all || 0) + ' logged \u00b7 ' + (c.disagreements || 0) + ' disagreements \u00b7 ' + (c.labelled || 0) + ' labelled' + (data.total !== c.all ? ' \u00b7 ' + data.total + ' shown by this filter' : '');
    const moreBtn = el('set-decisionMore');
    if (moreBtn) moreBtn.hidden = _DL.items.length >= (data.total || 0);
  } catch (e) {
    box.textContent = e.status === 403 ? 'Admin access is required.' : 'Could not load the decision log.';
  }
}

async function _initDecisionLog() {
  if (!el('set-decisionLog')) return;
  document.querySelectorAll('[data-dl-filter]').forEach(btn => {
    btn.addEventListener('click', () => {
      _DL.filter = btn.dataset.dlFilter;
      document.querySelectorAll('[data-dl-filter]').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
      _loadDecisions();
    });
  });
  const src = el('set-decisionSource');
  if (src) src.addEventListener('change', () => { _DL.source = src.value; _loadDecisions(); });
  const tool = el('set-decisionTool');
  if (tool) tool.addEventListener('change', () => { _DL.tool = tool.value; _loadDecisions(); });
  const more = el('set-decisionMore');
  if (more) more.addEventListener('click', () => _loadDecisions({ more: true }));
  const on = el('set-decisionLogEnabled');
  const mb = el('set-decisionLogMaxMb');
  const msg = el('set-decisionLogMsg');
  try {
    const settings = await settingsSnapshot();
    if (on) on.checked = settings.approval_decision_log_enabled !== false;
    if (mb) mb.value = settings.approval_decision_log_max_mb ?? 100;
  } catch (_) {}
  if (on) on.addEventListener('change', async () => {
    try { await _postSettings({ approval_decision_log_enabled: on.checked }); _setMsg(msg, on.checked ? 'Logging on' : 'Logging off (existing records are kept)', false); }
    catch (e) { _setMsg(msg, e.status === 403 ? 'Admin access is required.' : 'Failed to save', true); }
  });
  if (mb) mb.addEventListener('change', async () => {
    const n = Number(mb.value);
    if (!Number.isInteger(n) || n < 1 || n > 10000) { _setMsg(msg, 'Size limit must be a whole number from 1 to 10000.', true); return; }
    try { await _postSettings({ approval_decision_log_max_mb: n }); _setMsg(msg, 'Saved', false); }
    catch (e) { _setMsg(msg, e.status === 403 ? 'Admin access is required.' : 'Failed to save', true); }
  });
  await _loadDecisions();
}

/** Reviewer health line of "approvals.review" card. */
export async function renderReviewerHealth(node) {
  if (!node) return;
  try {
    _renderHealth(node, await apiJson('/api/approval-reviews?limit=20'));
  } catch (_) {
    node.textContent = '';
  }
}

/** Sandbox line of "approvals.review" card. */
export function renderSandboxHealth(node) {
  return _loadSandbox(node);
}

export async function initApprovalSettings() {
  if (!el('set-reviewLog')) return;
  const refresh = el('set-reviewLogRefresh');
  if (refresh) refresh.addEventListener('click', () => { _loadLog(); _loadSandbox(); _loadDecisions({ keep: true }); });
  whenPageShown(el('set-reviewLog'), () => Promise.all([_loadLog(), _loadSandbox(), _initDecisionLog()]), 'approvals-log');
}
