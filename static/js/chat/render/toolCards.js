// Tool cards: icons, status and review lines, action targets, steer / continuation / injected-context nodes,
// history tool rows.
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { cowSvg } from '../../ui/theme/branding.js';
import markdownModule from '../../ui/widgets/markdown.js';
import { diffRowsHtml, unifiedRows } from '../../ui/widgets/lineDiff.js';
import { hasAnswers, answersHtml } from '../../projects/answerBubble.js';
import { icon as svgIcon, CONCEPT } from '../../ui/widgets/icons.js';
import { safeUrl, WEB, WEB_RESOLVED } from '../../ui/widgets/safeUrl.js';
import { CALENDAR_ICON, CHAT_ABOUT_ICON, EMAIL_ICON, REPORT_ICON, SEARCH_ICON } from './shared.js';
import { toolMediaHtml } from '../../ui/widgets/mediaRefs.js';
import { fmtDate } from '../../ui/widgets/fmtTime.js';

const CALENDAR_READ_ACTIONS = new Set(['agenda', 'calendar', 'schedule', 'calendars']);
const CALENDAR_READ_TOOLS = ['find_tasks', 'manage_tasks'];

/** True for a task-tool call that reads the calendar. */
const _VISUAL_MAKERS = new Set(['make_visual', 'make_graphic', 'draw_custom', 'animate_puppets']);

export function isCalendarReadTool(tool, command) {
  const lower = String(tool || '').toLowerCase();
  if (!CALENDAR_READ_TOOLS.some(name => lower === name || lower.endsWith('__' + name))) return false;
  let args = command;
  if (typeof command === 'string') {
    try { args = JSON.parse(command || '{}'); } catch (_) { args = null; }
  }
  const action = args && typeof args === 'object' && args.action ? String(args.action).toLowerCase() : '';
  return CALENDAR_READ_ACTIONS.has(action);
}

const TOOL_ICONS = {
  manage_memory: svgIcon('brain', { size: 12 }),
  save_memory: svgIcon('save', { size: 12 }),
  search_memory: svgIcon('search', { size: 12 }),
  manage_skills: svgIcon('graduation-cap', { size: 12 }),
  manage_wiki: svgIcon('book-open', { size: 12 }),
  find_wiki: svgIcon('book-open', { size: 12 }),
  write_wiki: svgIcon('book-open', { size: 12 }),
  organise_wiki: svgIcon('book-open', { size: 12 }),
  file_to_wiki: svgIcon('book-open', { size: 12 }),
  wiki_canvas: svgIcon('book-open', { size: 12 }),
  find_automations: svgIcon('clock-repeat', { size: 12 }),
  save_automation: svgIcon('clock-repeat', { size: 12 }),
  automation_settings: svgIcon('clock-repeat', { size: 12 }),
  control_automation: svgIcon('clock-repeat', { size: 12 }),
  overnight_queue: svgIcon('clock-repeat', { size: 12 }),
  continue_later: svgIcon('clock-repeat', { size: 12 }),
  trigger_research: svgIcon('microscope', { size: 12 }),
  manage_research: svgIcon('microscope', { size: 12 }),
  manage_documents: REPORT_ICON,
  create_document: REPORT_ICON,
  update_document: REPORT_ICON,
  edit_document: REPORT_ICON,
  read_file: svgIcon('file', { size: 12 }),
  write_file: svgIcon('square-pen', { size: 12 }),
  edit_file: svgIcon('square-pen', { size: 12 }),
  browser: svgIcon('shield-alert', { size: 12 }),
  manage_session: CHAT_ABOUT_ICON,
  manage_entity: svgIcon('user-round', { size: 12 }),
  find_entities: svgIcon('user-round', { size: 12 }),
  change_entity: svgIcon('user-round', { size: 12 }),
  entity_facts: svgIcon('user-round', { size: 12 }),
  link_entities: svgIcon('user-round', { size: 12 }),
  manage_settings: svgIcon('sun', { size: 12 }),
  bash: svgIcon('terminal', { size: 12 }),
  host_shell: svgIcon('terminal', { size: 12 }),
  python: svgIcon('python', { size: 12 }),
  generate_image: svgIcon('sparkles', { size: 12 }),
  make_visual: svgIcon('chart-column', { size: 12 }),
  make_graphic: svgIcon('chart-column', { size: 12 }),
  draw_custom: svgIcon('chart-column', { size: 12 }),
  animate_puppets: svgIcon('chart-column', { size: 12 }),
  find_visual: svgIcon('chart-column', { size: 12 }),
  image_gen: svgIcon('sparkles', { size: 12 }),
  ask_user: svgIcon('circle-help', { size: 12 }),
  update_plan: svgIcon('milestone', { size: 12 }),
  update_steps: svgIcon('milestone', { size: 12 }),
  log_plan_item: svgIcon('milestone', { size: 12 }),
  update_acceptance: svgIcon('milestone', { size: 12 }),
  report_plan_check: svgIcon('milestone', { size: 12 }),
  manage_models: svgIcon('rows-2', { size: 12 }),
  youtube_tool: svgIcon('video-play', { size: 12 }),
  make_video: svgIcon('clapperboard', { size: 12 }),
  edit_video: svgIcon('clapperboard', { size: 12 }),
  render_video: svgIcon('clapperboard', { size: 12 }),
  find_cuts: svgIcon('clapperboard', { size: 12 }),
  list_emails: EMAIL_ICON,
  read_email: EMAIL_ICON,
  search_emails: EMAIL_ICON,
  send_email: EMAIL_ICON,
  mcp__email__list_emails: EMAIL_ICON,
  mcp__email__read_email: EMAIL_ICON,
  mcp__email__search_emails: EMAIL_ICON,
  web_search: SEARCH_ICON,
  web_fetch: SEARCH_ICON,
};

export function getToolIcon(tool, command = null) {
  const name = String(tool || '').toLowerCase();
  if (isCalendarReadTool(name, command)) return CALENDAR_ICON;
  if (TOOL_ICONS[name]) return TOOL_ICONS[name];
  if (name.endsWith('manage_memory')) return TOOL_ICONS.manage_memory;
  if (name.endsWith('manage_skills')) return TOOL_ICONS.manage_skills;
  if (name.endsWith('manage_wiki')) return TOOL_ICONS.manage_wiki;
  if (/(?:_automations?|overnight_queue)$/.test(name)) return TOOL_ICONS.save_automation;
  if (name.includes('email')) return EMAIL_ICON;
  if (name.includes('browser')) return TOOL_ICONS.browser;
  return '';
}

/** Escaped href for web links (http(s), paths, anchors); '#' otherwise. */
export function _safeHref(url) {
  const safe = safeUrl(url, { allow: WEB_RESOLVED });
  return safe ? uiModule.esc(safe) : '#';
}

/** Raster data URL only. */
export function safeToolScreenshotSrc(raw) {
  return safeUrl(raw, { allow: ['data:image'] });
}

function _needsApproval(ev) {
  const ask = ev && ev.ask_user;
  if (ask && ask.resolved) return false;
  return !!(ev && (ev.approval_required || (ask && ask.kind === 'tool_approval')));
}

function _reviewAction(ev) {
  const review = ev && ev.review;
  if (!review || typeof review !== 'object') return '';
  return review.failed ? 'failed' : String(review.action || '');
}

const _REVIEW_SUFFIX = {
  run: 'auto-approved',
  ask: 'flagged by review',
  failed: 'review unavailable',
  block: 'by reviewer',
  blocked_list: 'hard rule',
  fix: 'by reviewer',
  user: 'approved by you',
  rule: 'remembered approval',
  rule_deny: 'you denied (remembered)',
  grant: 'allowed in this chat',
  user_rule: 'your rule',
};

const _REVIEW_PROGRESS = {
  reviewing: 'reviewing',
  held: 'needs approval',
  blocked: 'blocked \u00b7 hard rule',
  run: 'auto-approved \u00b7 running',
  user: 'approved by you \u00b7 running',
  ask: 'needs approval \u00b7 flagged by review',
  failed: 'needs approval \u00b7 review unavailable',
  block: 'blocked \u00b7 by reviewer',
  blocked_list: 'blocked \u00b7 hard rule',
  fix: 'sent back \u00b7 by reviewer',
  rule: 'remembered approval \u00b7 running',
  rule_deny: 'blocked \u00b7 you denied (remembered)',
  grant: 'allowed in this chat \u00b7 running',
  user_rule: 'needs approval \u00b7 your rule',
};

export function toolReviewProgress(stateOrReview) {
  const key = typeof stateOrReview === 'string'
    ? stateOrReview
    : (stateOrReview && stateOrReview.failed ? 'failed' : String((stateOrReview && stateOrReview.action) || ''));
  return uiModule.esc(_REVIEW_PROGRESS[key] || '');
}

function _approvalAnswer(ev) {
  const ask = ev && ev.ask_user;
  return ask && ask.kind === 'tool_approval' ? String(ask.resolved || '') : '';
}

const _SI = {
  done: svgIcon(CONCEPT.done, { size: 12 }),
  failed: svgIcon(CONCEPT.failed, { size: 12 }),
  wait: svgIcon(CONCEPT.queued, { size: 12 }),
  stop: svgIcon(CONCEPT.stopped, { size: 12, fill: true }),
  ask: svgIcon(CONCEPT.approval, { size: 12 }),
};

export function toolStatus(ev, ok) {
  if (ev && ev.held) return { icon: _SI.wait, text: uiModule.esc('waits for a plan') };
  if (ev && ev.mcp_held && typeof ev.mcp_held === 'object') {
    return { icon: _SI.ask, text: uiModule.esc(ev.mcp_held.where === 'server'
      ? `waiting for approval in ${ev.mcp_held.server_name || ev.mcp_held.server || 'the server'}`
      : 'held for your approval (Needs you)') };
  }
  const answer = _approvalAnswer(ev);
  if (answer === 'deny') return { icon: _SI.failed, text: uiModule.esc('denied by you') };
  if (answer) {
    if (!ev.approved) return { icon: _SI.done, text: uiModule.esc('approved by you') };
    return ok
      ? { icon: _SI.done, text: uiModule.esc('approved by you \u00b7 done') }
      : { icon: _SI.failed, text: uiModule.esc('approved by you \u00b7 failed') };
  }
  if (ev && ev.stopped) return { icon: _SI.stop, text: uiModule.esc(ev.not_run ? 'stopped before it ran' : 'stopped') };
  if (ev && ev.not_run) return { icon: _SI.wait, text: uiModule.esc('not run \u00B7 batch stopped at approval') };
  // Never runnable here; no card.
  if (ev && ev.unrunnable) return { icon: _SI.failed, text: uiModule.esc('blocked \u00B7 can\'t run in this chat') };
  const action = _reviewAction(ev);
  let icon = ok ? _SI.done : _SI.failed;
  let text = ok ? 'done' : 'failed';
  if (_needsApproval(ev) || action === 'ask' || action === 'failed' || action === 'user_rule') {
    icon = _SI.ask;
    text = 'needs approval';
  } else if (action === 'block' || action === 'blocked_list' || action === 'rule_deny') {
    icon = _SI.failed;
    text = 'blocked';
  } else if (action === 'fix') {
    icon = _SI.failed;
    text = 'sent back';
  }
  if (ev && ev.review && ev.review.breaker) {
    return _needsApproval(ev)
      ? { icon: _SI.ask, text: uiModule.esc('needs approval \u00b7 reviewer stopped retries') }
      : { icon: _SI.stop, text: uiModule.esc('not run \u00b7 reviewer stopped retries') };
  }
  const suffix = _REVIEW_SUFFIX[action];
  return { icon, text: uiModule.esc(suffix ? text + ' \u00b7 ' + suffix : text) };
}

const _RISK_WORDS = {
  low: 'low (read-only or routine, easy to undo)',
  high: 'high (serious but limited harm possible)',
  too_destructive: 'too destructive (catastrophic, never runs)',
};
const _AUTH_WORDS = {
  explicitly_yes: 'you asked for this (explicitly_yes)',
  neutral: 'you did not mention this (neutral)',
  explicitly_no: 'you said not to (explicitly_no)',
};

const _REVIEW_VERDICT = {
  run: 'allowed', user: 'allowed', rule: 'allowed', grant: 'allowed', ask: 'held for you', failed: 'held for you',
  user_rule: 'held for you',
  block: 'refused', blocked_list: 'refused', rule_deny: 'refused', fix: 'sent back',
};
const _REVIEW_LONG_VALUE = 160;

function _reviewSource(review, action) {
  if (action === 'blocked_list') return 'Blocked list';
  if (action === 'user_rule') return 'Your rule';
  if (action === 'user') return 'Your approval';
  if ((action === 'rule' || action === 'rule_deny') && !review.reviewed) return 'Trust rule';
  if (action === 'grant' && !review.reviewed) return 'Allowed in this chat';
  if (action === 'block' && !review.model) return 'Automation setting';
  return 'Auto-review';
}

function _reviewCall(ev, review) {
  const call = (review.call && typeof review.call === 'object') ? review.call : null;
  if (call) return call;
  const tool = String(ev.tool || 'tool');
  const words = tool.startsWith('mcp__') ? tool.split('__').slice(2).join(' ') : tool;
  const title = words.replace(/_/g, ' ').replace(/^./, c => c.toUpperCase());
  let args = [];
  try {
    const data = JSON.parse(ev.command || '');
    if (data && typeof data === 'object' && !Array.isArray(data)) {
      args = Object.entries(data).filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length))
        .slice(0, 12).map(([k, v]) => [k, typeof v === 'string' ? v : JSON.stringify(v)]);
    }
  } catch (_) {
    if (ev.command) args = [['input', String(ev.command)]];
  }
  const keys = ['to', 'recipient', 'recipients', 'title', 'name', 'summary', 'subject', 'path', 'file', 'url', 'query', 'command', 'id', 'input'];
  const found = keys.find(k => args.some(([key, v]) => key === k && v));
  const target = found ? String(args.find(([key]) => key === found)[1]).replace(/\s+/g, ' ').slice(0, 80) : '';
  return { title, args, target, target_key: found || '' };
}

function _reviewArgHtml(key, value) {
  const esc = uiModule.esc;
  const text = String(value == null ? '' : value);
  if (text.length > _REVIEW_LONG_VALUE || text.includes('\n')) {
    const head = text.replace(/\s+/g, ' ').slice(0, 90);
    return `<dt>${esc(key)}</dt><dd><details class="agent-review-long"><summary><span class="agent-review-head">${esc(head)}… </span><span class="agent-review-more">show all ${text.length} chars</span><span class="agent-review-less">hide</span></summary><pre>${esc(text)}</pre></details></dd>`;
  }
  return `<dt>${esc(key)}</dt><dd>${esc(text)}</dd>`;
}

/** Tool call without a summary: the command as code, other args as a short list, never raw JSON. */
export function toolCallHtml(command) {
  const esc = uiModule.esc;
  const raw = String(command || '');
  if (!raw.trim()) return '';
  let data = null;
  try { data = JSON.parse(raw); } catch (_) {}
  if (!data || typeof data !== 'object' || Array.isArray(data)) return `<pre class="agent-thread-cmd">${esc(raw)}</pre>`;
  const entries = Object.entries(data).filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length));
  const code = entries.length === 1 && ['command', 'code', 'cmd', 'script'].includes(entries[0][0]) && typeof entries[0][1] === 'string';
  if (code) return `<pre class="agent-thread-cmd">${esc(entries[0][1])}</pre>`;
  if (!entries.length) return '';
  const rows = entries.slice(0, 12).map(([k, v]) => _reviewArgHtml(k.replace(/_/g, ' '), typeof v === 'string' ? v : JSON.stringify(v)));
  return `<dl class="agent-review-args agent-thread-args">${rows.join('')}</dl>`;
}

function _reviewRow(label, html) {
  return html ? `<div class="agent-review-row"><div class="agent-review-label">${label}</div><div class="agent-review-value">${html}</div></div>` : '';
}

function _reviewOutcome(ev, action) {
  const esc = uiModule.esc;
  const answer = _approvalAnswer(ev);
  if (answer === 'deny') return 'Did not run: you denied it.';
  if (answer && !ev.approved) return 'Approved by you.';
  if (answer) action = 'user';
  if (action === 'ask' || action === 'failed' || _needsApproval(ev)) return 'Did not run: waiting for your approval.';
  if (action === 'fix') return 'Did not run: sent back to the agent to fix the call.';
  if (action === 'block' || action === 'blocked_list' || action === 'rule_deny') return 'Did not run.';
  if (ev.exit_code === undefined && ev.output === undefined && ev.error === undefined) return '';
  const ok = ev.exit_code === 0 || ev.exit_code == null;
  const raw = String((ok ? ev.output : (ev.error || ev.output)) || '').replace(/\s+/g, ' ').trim();
  const preview = raw.length > 200 ? raw.slice(0, 199) + '…' : raw;
  return (ok ? 'Ran: done.' : 'Ran: failed.') + (preview ? ` <span class="agent-review-meta">${esc(preview)}</span>` : '');
}

export function toolReviewHtml(ev) {
  return mcpHeldHtml(ev) + _toolReviewHtml(ev);
}

// Held MCP call line; the server's approval link when it sent one, plain text otherwise (no Yes here)
export function mcpHeldHtml(ev) {
  const h = ev && ev.mcp_held;
  if (!h || typeof h !== 'object') return '';
  const esc = uiModule.esc;
  const where = h.where === 'server' ? (h.server_name || h.server || 'the server') : '';
  const head = where ? `Waiting for approval in ${where}` : 'Held for your approval: Yes / No is in Needs you';
  const href = where ? safeUrl(h.url, { allow: WEB }) : '';
  const lead = href ? `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer">${esc(head)}</a>` : esc(head);
  const rest = [h.summary, h.reason].filter(Boolean).map(t => esc(String(t))).join(' · ');
  return `<div class="agent-thread-summary agent-mcp-held">${lead}${rest ? ` · ${rest}` : ''}</div>`;
}

function _toolReviewHtml(ev) {
  const review = ev && ev.review;
  if (!review || typeof review !== 'object') return '';
  const esc = uiModule.esc;
  const action = review.failed ? 'failed' : String(review.action || '');
  const verdict = _REVIEW_VERDICT[action] || action || 'checked';
  const source = _reviewSource(review, action);
  const call = _reviewCall(ev, review);
  const target = call.target
    ? (['to', 'recipient', 'recipients'].includes(call.target_key) ? ' to ' : ' · ') + call.target : '';
  const summary = `<span class="agent-review-verdict">${esc(source)} ${esc(verdict)}:</span> ${esc((call.title || ev.tool || 'tool') + target)}`;

  const args = Array.isArray(call.args) ? call.args : [];
  const asked = `<div>${esc(call.title || ev.tool || 'tool')} <code class="agent-review-tool">${esc(ev.tool || '')}</code></div>`
    + (args.length ? `<dl class="agent-review-args">${args.map(([k, v]) => _reviewArgHtml(k, v)).join('')}</dl>` : '');
  const why = [
    call.request ? `<div>You asked: “${esc(call.request)}”</div>` : '',
    call.intent ? `<div>Agent said: “${esc(call.intent)}”</div>` : '',
  ].join('');
  let said;
  if (action === 'failed') said = 'The reviewer gave no usable answer, so the call waits for you.';
  else if (review.reason && review.reason !== 'ok') said = review.reason;
  else if (action === 'run') said = 'Looks fine to run.';
  else said = '';
  const meta = [];
  if (review.risk) meta.push('Risk: ' + (_RISK_WORDS[review.risk] || review.risk));
  if (review.authorization) meta.push('Your request: ' + (_AUTH_WORDS[review.authorization] || review.authorization));
  if (review.held) meta.push((action === 'blocked_list' ? 'Rule: ' : 'Checked because: ') + review.held);
  if (review.model) meta.push('Reviewer: ' + review.model + (review.seconds != null ? ` · ${review.seconds} s` : ''));
  const decided = `<div><strong>${esc(verdict.charAt(0).toUpperCase() + verdict.slice(1))}.</strong>${said ? ' ' + esc(said) : ''}</div>`
    + meta.map(line => `<div class="agent-review-meta">${esc(line)}</div>`).join('');
  const outcome = review.breaker && !_approvalAnswer(ev)
    ? (_needsApproval(ev) ? 'Did not run: the reviewer stopped retries; waiting for your approval.'
      : 'Did not run: the reviewer stopped retries.')
    : _reviewOutcome(ev, action);
  const denied = review.breaker && Array.isArray(review.breaker.calls) ? review.breaker.calls : [];
  const deniedHtml = denied.length
    ? `<ol class="agent-review-denials">${denied.map(c => `<li><code class="agent-review-tool">${esc(c.tool || '')}</code> ${esc(c.call || '')} <span class="agent-review-meta">${esc(c.action === 'fix' ? 'sent back' : 'blocked')}: ${esc(c.reason || '')}</span></li>`).join('')}</ol>`
    : '';
  const tone = verdict === 'allowed' ? 'allowed' : (verdict === 'held for you' ? 'held' : 'refused');
  return `<details class="agent-tool-output agent-review" data-verdict="${tone}"${args.length ? ' data-args="1"' : ''}><summary><span class="agent-review-line">${summary}</span></summary><div class="agent-review-body">`
    + _reviewRow('Asked', asked) + _reviewRow('Why', why) + _reviewRow('Decision', decided)
    + _reviewRow('Denied', deniedHtml) + _reviewRow('After', outcome)
    + '</div></details>';
}

function _describeLinkHtml(link) {
  const esc = uiModule.esc;
  if (!link || typeof link !== 'object') return '';
  const href = String(link.href || '');
  const label = esc(String(link.label || href));
  if (/^#(?:session|note|email|event|document|automation|memory|skill|research|entity)-[A-Za-z0-9_.:@%-]+$/.test(href)
      || /^#open=(?:library|notes)&[A-Za-z0-9_.:@%=&+~-]+$/.test(href)) {
    return `<a class="agent-tool-link" href="${esc(href)}">${label}</a>`;
  }
  const safe = _safeHref(href);
  if (safe === '#') return label;
  return `<a class="agent-tool-link" href="${safe}" target="_blank" rel="noopener noreferrer">${label}</a>`;
}

function _describeLinksHtml(links) {
  return (Array.isArray(links) ? links : []).map(_describeLinkHtml).filter(Boolean).join('<span class="agent-tool-sep">, </span>');
}

function _withoutRawOutput(html) {
  const s = String(html || '');
  if (!s || !s.includes('data-raw-output')) return s;
  if (typeof document === 'undefined' || !document.createElement) {
    return s.replace(/<details class="agent-tool-output" data-raw-output="1"><summary>Output<\/summary><pre>[\s\S]*?<\/pre><\/details>/g, '');
  }
  const tpl = document.createElement('template');
  tpl.innerHTML = s;
  [...tpl.content.children].forEach((n) => { if (n.matches('details[data-raw-output]')) n.remove(); });
  return tpl.innerHTML;
}

/** {askHtml, cmdHtml, outHtml} for one tool event; unchanged without describe. */
export function toolDescribeParts(ev, cmdHtml = '', outHtml = '') {
  const d = ev && ev.describe;
  if (!d || typeof d !== 'object' || !d.asked) return { askHtml: '', cmdHtml, outHtml };
  const esc = uiModule.esc;
  const res = (d.result && typeof d.result === 'object') ? d.result : null;
  const askHtml = `<span class="agent-thread-ask" title="${esc(d.asked)}">${esc(d.asked)}</span>`;
  const callLinks = _describeLinksHtml(d.links);
  let body = `<div class="agent-tool-asked">${esc(d.asked)}${callLinks ? ' <span class="agent-tool-sep">·</span> ' + callLinks : ''}</div>`;
  const found = res ? _describeLinksHtml(res.links) : '';
  if (found) body += `<div class="agent-tool-found"><span class="agent-tool-found-label">${esc(res.headline || 'Found')}:</span> ${found}</div>`;
  if (!res) return { askHtml, cmdHtml: body, outHtml };
  const lines = Array.isArray(res.lines) ? res.lines : [];
  const args = Array.isArray(d.args) ? d.args : [];
  const rawOut = String(ev.output || ev.error || '');
  const raw = (args.length ? `<div class="agent-tool-raw-label">Arguments</div><dl class="agent-review-args">${args.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>` : '')
    + (ev.command && !args.length ? `<div class="agent-tool-raw-label">Call</div><pre>${esc(ev.command)}</pre>` : '')
    + `<div class="agent-tool-raw-label">Result</div><pre>${rawOut ? esc(rawOut) : '(empty)'}</pre>`;
  const sizeNote = res.chars ? `<div class="agent-review-meta">${esc(String(res.chars))} characters came back.</div>` : '';
  const summaryBody = (lines.length ? `<ul class="agent-tool-lines">${lines.map(l => `<li>${esc(l)}</li>`).join('')}</ul>` : '')
    + sizeNote
    + `<details class="agent-tool-output agent-tool-raw"><summary>Raw result</summary><div class="agent-tool-raw-body">${raw}</div></details>`;
  const result = `<details class="agent-tool-output agent-tool-result"${res.failed ? ' data-failed="1"' : ''}><summary><span class="agent-tool-headline">${esc(res.headline || 'Result')}</span></summary><div class="agent-tool-result-body">${summaryBody}</div></details>`;
  const keepExtras = _withoutRawOutput(outHtml);
  const runId = res.undo && /^bulk-[0-9a-f]{12}$/.test(String(res.undo.run || '')) ? res.undo.run : '';
  const undoHtml = runId ? `<button type="button" class="memory-toolbar-btn agent-tool-undo" data-bulk-run="${esc(runId)}" title="Put this change back">Undo</button>` : '';
  if (runId) _wireToolUndo();
  return { askHtml, cmdHtml: body, outHtml: result + undoHtml + keepExtras };
}

let _toolUndoWired = false;
function _wireToolUndo() {
  if (_toolUndoWired) return;
  _toolUndoWired = true;
  document.addEventListener('click', async (e) => {
    const btn = e.target.closest?.('.agent-tool-undo[data-bulk-run]');
    if (!btn || btn.disabled) return;
    e.preventDefault();
    btn.disabled = true;
    try {
      const { undoBulk } = await import('../../data/bulkTidy.js');
      const out = await undoBulk(btn.dataset.bulkRun);
      const u = out?.undo || {};
      const n = Number(u.undone) || 0, c = Number(u.conflicts) || 0;
      const left = c ? ` ${c} changed since and ${c === 1 ? 'was' : 'were'} left as ${c === 1 ? 'it is' : 'they are'}.` : '';
      btn.textContent = n ? 'Undone' : 'Nothing put back';
      if (!n) btn.title = 'Everything changed again since this run';
      uiModule.showToast(n ? `Put back ${n} item${n === 1 ? '' : 's'}.${left}` : 'Nothing put back: it changed again since.');
      const ev = { tasks: 'outis:todos-changed', documents: 'outis:documents-changed',
        entities: 'outis:entities-changed' }[u.area] || 'outis:wiki-changed';
      window.dispatchEvent(new CustomEvent(ev));
      if (u.area === 'chats') import('../sessions.js').then(m => m.loadSessions?.()).catch(() => {});
    } catch (err) {
      if (/already undone/i.test(String(err?.message || ''))) { btn.textContent = 'Undone'; return; }
      btn.disabled = false;
      uiModule.showError?.(`Could not undo: ${err.message || err}`);
    }
  });
}

// Injected turn context as collapsed lines under user message. Record: {source, label, sender, text, size}; text
// bounded server-side.
const _INJECTED_SENDER = {
  you: 'sent by you',
  lookout: 'sent by Lookout',
  answer: 'Lookout’s answer, sent by you',
};
const _INJECTED_ICON = svgIcon('eye', { size: 12 });

const _CONT_ICON = svgIcon('refresh-cw', { size: 12 });
const _CONT_ORIGIN = { plan: 'with the approved plan', helper: 'after a helper finished', goal: 'toward the goal' };
// the user set these going
const _BY_YOU = { guided: 'Started by you', question: 'Started by you' };
export function buildContinuationLine(cont) {
  const line = document.createElement('div');
  line.className = 'continuation-line';
  line.dataset.wakeupId = String(cont?.id || '');
  const icon = document.createElement('span');
  icon.className = 'continuation-line-icon';
  icon.innerHTML = _CONT_ICON;
  const text = document.createElement('span');
  text.className = 'continuation-line-text';
  const origin = _CONT_ORIGIN[cont?.origin] || (cont?.trigger ? String(cont.trigger) : 'by itself');
  const k = Number(cont?.loop_k) || 0, n = Number(cont?.loop_n) || 0;
  text.textContent = _BY_YOU[cont?.origin] || `Continued ${origin}${k && n ? ` · ${k} of ${n}` : ''}`;
  line.append(icon, text);
  const note = String(cont?.note || '').trim();
  if (note && cont?.origin === 'agent') {
    const q = document.createElement('span');
    q.className = 'continuation-line-note';
    q.textContent = ` — “${note}”`;
    q.title = 'The agent’s own note when it asked to continue';
    line.appendChild(q);
  }
  return line;
}

export function buildSteerBubble(item) {
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-user msg-user-steer';
  if (item?.id) wrap.dataset.steerId = String(item.id);
  const text = String(item?.text || '');
  wrap.dataset.raw = text;
  const role = document.createElement('div');
  role.className = 'role';
  role.textContent = 'You ';
  const pill = document.createElement('span');
  pill.className = 'queued-pill';
  pill.textContent = 'During the turn';
  pill.title = 'Sent while the agent worked; it got this at its next step';
  role.appendChild(pill);
  const body = document.createElement('div');
  body.className = 'body';
  body.innerHTML = hasAnswers(item?.meta) ? answersHtml(item.meta)
    : markdownModule.processWithThinking(markdownModule.squashOutsideCode(text));
  wrap.appendChild(role);
  wrap.appendChild(body);
  return wrap;
}

export function _steerByRound(metadata) {
  const out = new Map();
  for (const item of (Array.isArray(metadata?.steer_messages) ? metadata.steer_messages : [])) {
    if (!item || !String(item.text || '').trim()) continue;
    const r = Number(item.round || 1) || 1;
    if (!out.has(r)) out.set(r, []);
    out.get(r).push(item);
  }
  return out;
}

export function _appendSteerBubbles(box, items) {
  for (const item of items || []) box.appendChild(buildSteerBubble(item));
}

export function buildInjectedContextNode(items) {
  const list = (Array.isArray(items) ? items : []).filter(it => it && typeof it === 'object' && it.text);
  if (!list.length) return null;
  const esc = uiModule.esc;
  const box = document.createElement('div');
  box.className = 'injected-context';
  box.innerHTML = list.map(it => {
    const label = String(it.label || 'Context');
    const round = Number.isInteger(it.round) && it.round > 0 ? it.round : 0;
    const sender = it.closing ? 'after the answer'
      : it.live ? (round ? `at round ${round}` : 'during the turn')
        : (Number.isInteger(it.after) && it.after > 0 ? `on the previous answer (turn ${it.after})` : (_INJECTED_SENDER[it.sender] || ''));
    const liveMeta = it.closing ? 'Given to the agent after it wrote this answer (one closing round)' : round === 1 ? 'Given to the agent before its first step (round 1)'
      : round ? `Given to the agent at round ${round} of this answer` : 'Given to the agent at a step of this answer';
    const text = String(it.text || '');
    const preview = text.replace(/\s+/g, ' ').trim().slice(0, 140);
    const size = Number(it.size) || text.length;
    return `<details class="injected-context-item" data-source="${esc(String(it.source || ''))}">`
      + `<summary><span class="injected-context-icon">${it.source === 'lookout' ? cowSvg({ size: 12 }) : _INJECTED_ICON}</span><span class="injected-context-label">${esc(label)}</span>`
      + (sender ? `<span class="injected-context-sender" data-sender="${esc(it.live ? 'live' : String(it.sender || ''))}">${esc(sender)}</span>` : '')
      + `<span class="injected-context-preview">${esc(preview)}</span></summary>`
      + `<div class="injected-context-body">${esc(text)}<div class="injected-context-meta">${it.live ? liveMeta : 'Given to the model with this message'} · ${esc(String(size))} characters</div></div></details>`;
  }).join('');
  return box;
}

/** Raster data URL as given, else absolute http(s) href; '' otherwise. */
export function safeDisplayImageSrc(raw) {
  return safeUrl(raw, { allow: [...WEB_RESOLVED, 'data:image'], resolve: true });
}

function _safeExternalToolUrl(raw) {
  const value = String(raw || '').trim();
  if (!value) return '';
  return safeUrl(value.includes('://') ? value : `https://${value}`, { allow: WEB, resolve: true });
}

function _webFetchUrlFromCommand(command) {
  const raw = String(command || '').trim();
  if (!raw) return '';
  try {
    const args = JSON.parse(raw);
    return _safeExternalToolUrl(args && args.url);
  } catch (_) {
    return _safeExternalToolUrl(raw.split(/\s+/)[0]);
  }
}

function _webSearchQueryFromCommand(command) {
  const raw = String(command || '').trim();
  if (!raw) return '';
  try {
    const args = JSON.parse(raw);
    if (args && typeof args.query === 'string') return args.query.trim();
    if (args && Array.isArray(args.queries) && args.queries.length) return String(args.queries[0] || '').trim();
  } catch (_) {}
  return raw;
}

function _searxngSearchUrl(query) {
  const q = String(query || '').trim();
  if (!q) return '';
  try {
    const url = new URL('/search/web', window.location.origin);
    url.search = '';
    url.hash = '';
    url.searchParams.set('q', q);
    return url.href;
  } catch (_) {
    return '';
  }
}

function _toolHeaderLinkHtml(url, title = 'Open link') {
  const href = _safeExternalToolUrl(url);
  if (!href) return '';
  return `<a class="agent-thread-header-link" href="${uiModule.esc(href)}" target="_blank" rel="noopener noreferrer" title="${uiModule.esc(title)}" aria-label="${uiModule.esc(title)}">${svgIcon('link', { size: 12 })}</a>`;
}

function _toolHeaderHashLinkHtml(hash, title = 'Open item', iconHtml = '', className = '') {
  const href = String(hash || '').trim();
  if (!/^#(?:event|note|email|document|automation|research|skill)-[A-Za-z0-9_.:-]+$/.test(href)) return '';
  const cls = `agent-thread-header-link${className ? ' ' + className : ''}`;
  return `<a class="${uiModule.esc(cls)}" href="${uiModule.esc(href)}" title="${uiModule.esc(title)}" aria-label="${uiModule.esc(title)}">${iconHtml || '<span aria-hidden="true">↗</span>'}</a>`;
}

function _calendarEventUidFromToolData(command, data) {
  const direct = String((data && data.uid) || '').trim();
  if (direct) return direct;
  const events = data && Array.isArray(data.events) ? data.events : [];
  if (events.length === 1 && events[0] && events[0].uid) return String(events[0].uid).trim();
  const text = `${command || ''}\n${(data && data.output) || ''}\n${(data && data.anchor) || ''}`;
  const match = text.match(/#event-([A-Za-z0-9_.:-]+)/);
  return match ? match[1] : '';
}

function _safeToolTargetId(value) {
  const id = String(value || '').trim();
  return /^[A-Za-z0-9_.:@-]{2,160}$/.test(id) ? id : '';
}

function _hashTargetFromText(text, kind) {
  const match = String(text || '').match(new RegExp(`#${kind}-([A-Za-z0-9_.:@-]+)`));
  return match ? _safeToolTargetId(match[1]) : '';
}

function _toolOutputText(data) {
  if (!data) return '';
  return [data.output, data.response, data.results, data.content, data.anchor]
    .filter(value => value !== undefined && value !== null)
    .map(String)
    .join('\n');
}

function _target(kind, id, title) {
  const safeId = _safeToolTargetId(id);
  return safeId ? { href: `#${kind}-${safeId}`, title } : null;
}

function _emailTarget(args = {}, data = null) {
  const uid = String((data && data.uid) || args.uid || '').trim();
  if (!/^\d+$/.test(uid)) return null;
  const folder = String((data && data.folder) || args.folder || 'INBOX').trim() || 'INBOX';
  const account = String(
    (data && (data.account_id || data.account)) || args.account_id || args.account || '',
  ).trim();
  const clean = value => String(value || '').replace(/[^A-Za-z0-9_.@-]/g, '_');
  return _target('email', [clean(folder), uid, clean(account)].filter(Boolean).join(':'), 'Open email');
}

const PLAN_TOOL_NAMES = ['update_steps', 'log_plan_item', 'update_acceptance', 'report_plan_check', 'update_plan'];

/** In-app item a tool icon opens, if exposed. */
export function getToolActionTarget(tool, command, data = null) {
  const lower = String(tool || '').toLowerCase();
  let args = null;
  try { args = JSON.parse(command || '{}'); } catch (_) {}
  const output = _toolOutputText(data);

  if (PLAN_TOOL_NAMES.some((n) => lower === n || lower.endsWith(n))) {
    return { href: '#plan', title: 'Show plan' };
  }
  if (lower === 'web_search' || lower.endsWith('web_search') || lower.includes('__web_search')) {
    return null;
  }
  if (lower === 'web_fetch' || lower.endsWith('web_fetch') || lower.includes('__web_fetch')) {
    const href = _safeExternalToolUrl(_webFetchUrlFromCommand(command));
    return href ? { href, title: 'Open fetched page', external: true } : null;
  }
  if (isCalendarReadTool(lower, args)) {
    const uid = _calendarEventUidFromToolData(command, data || {});
    if (uid) return _target('event', uid, 'Open calendar event');
    const start = args && args.start ? String(args.start).slice(0, 10) : '';
    return /^\d{4}-\d{2}(?:-\d{2})?$/.test(start)
      ? { href: `#event-${start}`, title: 'Open calendar range' }
      : { href: '#calendar', title: 'Open calendar' };
  }

  const targetDefinitions = [
    { test: /(?:^|__)manage_memory$|^(?:save_memory|search_memory)$/, kind: 'memory', title: 'Open memory', fields: ['memory_id', 'id'], fallback: 'memory' },
    { test: /(?:^|__)(?:manage_wiki|find_wiki|write_wiki|organise_wiki|file_to_wiki|wiki_canvas)$/, kind: 'note', title: 'Open wiki page', fields: ['note_id', 'id'], fallback: 'library' },
    { test: /(?:^|__)(?:find|save|control)_automations?$/, kind: 'automation', title: 'Open automation', fields: ['automation_id', 'id'], fallback: 'automations' },
    { test: /(?:^|__)manage_documents$|^(?:create|update|edit)_document$/, kind: 'document', title: 'Open document', fields: ['doc_id', 'document_id', 'id'], fallback: 'documents' },
    { test: /(?:^|__)manage_skills$/, kind: 'skill', title: 'Open skill', fields: ['skill_name', 'name', 'skill_id'], fallback: 'skills' },
    { test: /(?:^|__)manage_research$|^trigger_research$/, kind: 'research', title: 'Open research', fields: ['research_session_id', 'session_id', 'research_id', 'id'], fallback: 'research' },
  ];
  const definition = targetDefinitions.find(item => item.test.test(lower));
  if (definition) {
    for (const field of definition.fields) {
      const candidate = data && data[field] !== undefined ? data[field] : args && args[field];
      const result = _target(definition.kind, candidate, definition.title);
      if (result) return result;
    }
    const fromAnchor = _hashTargetFromText(output, definition.kind);
    if (fromAnchor) return _target(definition.kind, fromAnchor, definition.title);
    if (definition.kind === 'automation') {
      const automationMatch = output.match(/\(([0-9a-f]{8}-[0-9a-f-]{27,})\)/i);
      if (automationMatch) return _target('automation', automationMatch[1], definition.title);
    }
    if (definition.kind === 'note') {
      const noteMatch = output.match(/[-*]\s*\[([A-Za-z0-9_.:@-]{2,160})\]\s+\*\*/);
      if (noteMatch) return _target('note', noteMatch[1], definition.title);
    }
    if (definition.kind === 'memory') {
      const memoryMatch = output.match(/`([A-Za-z0-9_-]{4,160})`/);
      if (memoryMatch) return _target('memory', memoryMatch[1], definition.title);
    }
    return { href: `#${definition.fallback}`, title: `Open ${definition.fallback}` };
  }

  if (lower.includes('read_email') || lower.endsWith('email')) {
    return _emailTarget(args || {}, data) || _target('email', _hashTargetFromText(output, 'email'), 'Open email');
  }
  if (lower === 'generate_image' || lower.endsWith('image_gen') || _VISUAL_MAKERS.has(lower)) {
    return _target('image', data?.image_id || args?.image_id, 'Open image');
  }
  if (lower === 'manage_session' || lower.endsWith('manage_session')) {
    return _target('session', data?.session_id || args?.session_id || _hashTargetFromText(output, 'session'), 'Open session');
  }
  return null;
}

export function renderToolIcon(tool, command, data = null) {
  const icon = getToolIcon(tool, command);
  if (!icon) return '';
  const target = getToolActionTarget(tool, command, data);
  if (!target) return `<span class="agent-thread-tool-icon">${icon}</span>`;
  const href = target.external ? _safeHref(target.href) : uiModule.esc(target.href);
  const externalAttrs = target.external ? ' target="_blank" rel="noopener noreferrer"' : '';
  return `<a class="agent-thread-tool-icon agent-thread-tool-icon-link" href="${href}" title="${uiModule.esc(target.title)}" aria-label="${uiModule.esc(target.title)}"${externalAttrs}>${icon}</a>`;
}

export function _renderAssistantBody(text, metadata) {
  return markdownModule.processWithThinking(text);
}

/** Tool bubble label / summary / header link; live stream and reload both use it. */
export function toolDisplayInfo(tool, command, data = null) {
  const rawTool = String(tool || '');
  const lower = rawTool.toLowerCase();
  let args = null;
  try { args = JSON.parse(command || '{}'); } catch (_) {}
  if (lower === 'web_search' || lower.endsWith('web_search') || lower.includes('__web_search')) {
    const q = _webSearchQueryFromCommand(command);
    return {
      label: '',
      commandHtml: q
        ? `<span class="agent-thread-summary">${uiModule.esc(q)}</span>`
        : '',
    };
  }
  if (lower === 'web_fetch' || lower.endsWith('web_fetch') || lower.includes('__web_fetch')) {
    const url = _webFetchUrlFromCommand(command);
    return {
      label: '',
      headerActionHtml: _toolHeaderLinkHtml(url, 'Open fetched page'),
      commandHtml: url
        ? `<a class="agent-thread-summary agent-thread-summary-link" href="${uiModule.esc(url)}" target="_blank" rel="noopener noreferrer" title="Open ${uiModule.esc(url)}">${uiModule.esc(url)}</a>`
        : '',
    };
  }
  if (isCalendarReadTool(lower, args)) {
    const action = args && args.action ? String(args.action).toLowerCase() : '';
    const summary = args && args.summary ? String(args.summary) : '';
    const start = args && args.start ? String(args.start).slice(0, 10) : '';
    const end = args && args.end ? String(args.end).slice(0, 10) : '';
    const actionLabel = action === 'calendars' ? 'List calendars' : 'Check calendar';
    const rangeSummary = start && end ? `${fmtDate(start) || start} to ${fmtDate(end) || end}` : '';
    return {
      label: actionLabel,
      headerActionHtml: '',
      commandHtml: summary
        ? `<div class="agent-thread-summary">${uiModule.esc(summary)}</div>`
        : rangeSummary
          ? `<div class="agent-thread-summary">${uiModule.esc(rangeSummary)}</div>`
        : '',
    };
  }
  const emailTool = lower.includes('email');
  if (emailTool && (lower.includes('read_email') || lower.endsWith('read_email'))) {
    const uid = args && args.uid ? String(args.uid) : '';
    const folder = args && args.folder ? String(args.folder) : 'INBOX';
    const target = _emailTarget(args || {}, data);
    return {
      label: uid ? `Read email UID ${uid}` : 'Read email',
      headerActionHtml: target
        ? _toolHeaderHashLinkHtml(target.href, 'Open this email')
        : '',
      commandHtml: uid
        ? `<a class="agent-thread-summary agent-thread-summary-link" href="${uiModule.esc(target ? target.href : `#email-${uid}`)}" title="Open this email">UID ${uiModule.esc(uid)} · ${uiModule.esc(folder)}</a>`
        : '',
    };
  }
  if (emailTool && (lower.includes('list_emails') || lower.endsWith('list_emails'))) {
    const max = args && args.max_results ? String(args.max_results) : '';
    const folder = args && args.folder ? String(args.folder) : 'INBOX';
    const bits = [folder, max ? `${max} latest` : 'latest'].filter(Boolean).join(' · ');
    return {
      label: 'Check email',
      commandHtml: `<div class="agent-thread-summary">${uiModule.esc(bits)}</div>`,
    };
  }
  if (emailTool && (lower.includes('search_emails') || lower.endsWith('search_emails'))) {
    const q = args && args.query ? String(args.query) : '';
    return {
      label: 'Search email',
      commandHtml: q ? `<div class="agent-thread-summary">${uiModule.esc(q)}</div>` : '',
    };
  }
  return { label: '', commandHtml: '' };
}

/** True when a tool's raw output is replaced by its card (live and reload). */
export function suppressRawToolOutput(tool, ok, command = null) {
  if (!ok) return false;
  const lower = String(tool || '').toLowerCase();
  if (isCalendarReadTool(lower, command)) return true;
  return (
    lower.includes('email')
    && (
      lower.includes('list_emails')
      || lower.includes('search_emails')
      || lower.includes('read_email')
      || lower.includes('download_attachment')
      || lower.includes('scan_spam')
      || lower.includes('scan_email_unsubscribes')
    )
  );
}

export function buildStoppedIndicator(wrap, metadata) {
  const stoppedIndicator = document.createElement('div');
  stoppedIndicator.className = 'stopped-indicator';
  const stoppedLabel = document.createElement('span');
  const cut = metadata.stopped_by === 'restart';
  stoppedLabel.textContent = cut ? 'Outis restarted; this answer was cut' : metadata.cancelled
    ? 'You stopped this reply'
    : 'Reply interrupted';
  stoppedIndicator.appendChild(stoppedLabel);
  if (Array.isArray(metadata.tool_events) && metadata.tool_events.length) {
    wrap.dataset.stoppedToolTurn = '1';
  }
  if (cut) {
    const again = document.createElement('button');
    again.className = 'continue-btn resume-btn';
    again.innerHTML = '<span class="resume-btn-label">Regenerate</span>';
    again.title = 'Answer your message again';
    again.addEventListener('click', () => window.chatModule?.regenerateFrom?.(stoppedIndicator.closest('.msg')));
    stoppedIndicator.appendChild(again);
  }
  if (!metadata.cancelled && !metadata.resumed && !(cut && !wrap.dataset.raw && !metadata.tool_events?.length)) {
    const continueBtn = document.createElement('button');
    continueBtn.className = 'continue-btn resume-btn';
    continueBtn.title = 'Resume response';
    continueBtn.innerHTML = '<span class="resume-btn-label">Resume</span>' + svgIcon('play-filled', { cls: 'resume-btn-icon' });
    continueBtn.addEventListener('click', () => {
      stoppedIndicator.remove();
      if (window.chatModule) {
        window.chatModule.setHideUserBubble();
        window.chatModule.setPendingContinue(wrap);
        const msgInput = document.getElementById('message');
        if (msgInput) {
          msgInput.value = 'Continue from where you left off.';
          const sb = document.querySelector('.send-btn');
          if (sb) sb.click();
        }
      }
    });
    stoppedIndicator.appendChild(continueBtn);
  }
  return stoppedIndicator;
}

export function _historyToolNode(ev, node = null) {
  const esc = uiModule.esc;
  const ok = (ev.exit_code === 0 || ev.exit_code == null || ev.held === true);
  let outHtml = '';
  if (!suppressRawToolOutput(ev.tool, ok, ev.command) && ev.output && ev.output.trim()) {
    outHtml = `<details class="agent-tool-output" data-raw-output="1"><summary>Output</summary><pre>${esc(ev.output)}</pre></details>`;
  }
  const mediaHtml = toolMediaHtml(ev);
  if (mediaHtml) outHtml += mediaHtml;
  const screenshotSrc = mediaHtml ? '' : safeToolScreenshotSrc(ev.screenshot);
  if (screenshotSrc) {
    outHtml += `<details class="agent-tool-output"><summary>Screenshot</summary><img src="${uiModule.esc(screenshotSrc)}" style="max-width:100%;border-radius:6px;margin-top:6px;border:1px solid var(--border)" /></details>`;
  }
  let evDiffHtml = '';
  if (ev.diff && ev.diff.text) {
    const d = ev.diff;
    const stat = [
      d.new_file ? '<span class="diff-stat-new">new</span>' : '',
      d.added ? `<span class="diff-stat-add">+${d.added}</span>` : '',
      d.removed ? `<span class="diff-stat-del">\u2212${d.removed}</span>` : '',
    ].filter(Boolean).join(' ');
    const rows = diffRowsHtml(unifiedRows(d.text), { header: false, className: 'agent-tool-diff-view', label: `Changes to ${d.file || 'the file'}` });
    evDiffHtml = `<details class="agent-tool-output agent-tool-diff"><summary><span class="diff-file">${esc(d.file || 'diff')}</span> <span class="diff-summary-stats">${stat}</span></summary>${rows}</details>`;
  }
  node = node || document.createElement('div');
  node.className = 'agent-thread-node' + (ok ? '' : ' error') + (node.classList.contains('open') ? ' open' : '');
  if (ev.call_id) node.dataset.callId = String(ev.call_id);
  const evToolInfo = toolDisplayInfo(ev.tool, ev.command, ev);
  const evHeaderAction = evToolInfo.headerActionHtml || '';
  const evToolIcon = renderToolIcon(ev.tool, ev.command, ev);
  const evCmdHtml = evToolInfo.commandHtml || ((ev.command && !(ev.diff && ev.diff.text)) ? toolCallHtml(ev.command) : '');
  const evStatus = toolStatus(ev, ok);
  const evParts = toolDescribeParts(ev, evCmdHtml, outHtml);
  node.innerHTML = `<div class="agent-thread-dot"></div><div class="agent-thread-header"><span class="agent-thread-icon">${evStatus.icon}</span>${evToolIcon}<span class="agent-thread-tool">${esc(evToolInfo.label || ev.tool)}</span>${evHeaderAction}${evParts.askHtml}<span class="agent-thread-status">${evStatus.text}</span><span class="agent-thread-chevron" aria-hidden="true"></span></div><div class="agent-thread-content">${evParts.cmdHtml}${toolReviewHtml(ev)}${evParts.outHtml}${evDiffHtml}</div>`;
  node._toolEvent = ev;
  const approvalDigest = ev.ask_user && ev.ask_user.kind === 'tool_approval' && ev.ask_user.action
    ? String(ev.ask_user.action.digest || '') : '';
  if (approvalDigest) node.dataset.approvalDigest = approvalDigest;
  return node;
}
