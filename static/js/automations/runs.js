import markdownModule from '../ui/widgets/markdown.js';
import * as spinnerModule from '../ui/widgets/spinner.js';
import ticker from '../ui/widgets/ticker.js';
import { esc, fmtDuration, fmtInZone, runStatusIcon, RUN_STATUS_LABELS, plainText, icon } from './util.js';

/** Remote media -> links; run output is untrusted, images could leak. */
export function neutralizeRemoteMedia(html) {
  const src = String(html || '');
  if (typeof document === 'undefined' || !/<(img|source|video|audio|picture)\b/i.test(src)) return src;
  const tpl = document.createElement('template');
  tpl.innerHTML = src;
  const remote = (value) => {
    if (!value) return null;
    try {
      const url = new URL(value, window.location.href);
      if (url.protocol === 'data:' || url.protocol === 'blob:' || url.origin === window.location.origin) return null;
      return url;
    } catch (_) { return { href: '', host: 'invalid address' }; }
  };
  tpl.content.querySelectorAll('img, source, video, audio').forEach(el => {
    const urls = [el.getAttribute('src'), el.getAttribute('poster'),
      ...String(el.getAttribute('srcset') || '').split(',').map(x => x.trim().split(/\s+/)[0])]
      .map(remote).filter(Boolean);
    if (!urls.length) return;
    const url = urls[0];
    const a = document.createElement('a');
    a.className = 'automation-remote-img';
    if (url.href && /^https?:$/.test(url.protocol || '')) {
      a.href = url.href;
      a.target = '_blank';
      a.rel = 'noopener noreferrer nofollow';
    }
    a.title = 'Not loaded automatically: it comes from another site. Opens in a new tab.';
    const alt = el.getAttribute('alt') || '';
    a.innerHTML = `${icon('external', 10)}<span>${esc(alt ? `Image: ${alt}` : 'Remote image')} (${esc(url.host || 'link')}, not loaded)</span>`;
    const target = el.closest('picture') || el;
    target.replaceWith(a);
  });
  return tpl.innerHTML;
}

/** Markdown (with <think> folding) for a run's output; plain <pre> on failure. */
export function outputHtml(text) {
  const raw = String(text || '');
  if (!raw.trim()) return '';
  try {
    return neutralizeRemoteMedia(markdownModule.processWithThinking(markdownModule.squashOutsideCode(raw)));
  } catch (_) {
    return `<pre class="automation-run-pre">${esc(raw)}</pre>`;
  }
}

export function runStatusChip(status) {
  const label = RUN_STATUS_LABELS[status] || status || 'Unknown';
  const bad = status === 'error' || status === 'failed' || status === 'needs_approval';
  return `<span class="automation-chip automation-run-chip${bad ? ' is-bad' : ''}" data-status="${esc(status || '')}">${runStatusIcon(status, 10)}${esc(label)}</span>`;
}

export function deliveryLabel(delivery) {
  const d = String(delivery || '');
  if (!d) return '';
  if (d === 'delivered') return '<span class="automation-run-meta-item" title="Delivered to its output">delivered</span>';
  if (d.startsWith('failed')) return `<span class="automation-run-meta-item is-bad" title="${esc(d)}">delivery failed</span>`;
  return `<span class="automation-run-meta-item" title="${esc(d)}">${esc(d.slice(0, 40))}</span>`;
}

/** "attempt 2 · 12s · 3 steps · 1.2k tokens · delivered" */
export function runMetaHtml(run) {
  const parts = [];
  if ((run.attempt || 1) > 1) parts.push(`<span class="automation-run-meta-item">attempt ${esc(run.attempt)}</span>`);
  const dur = run.duration_ms != null ? fmtDuration(run.duration_ms)
    : (run.started_at && run.finished_at ? fmtDuration(new Date(run.finished_at) - new Date(run.started_at)) : '');
  if (dur) parts.push(`<span class="automation-run-meta-item" title="Duration">${esc(dur)}</span>`);
  let steps = run.steps;
  if (typeof steps === 'string') { try { steps = JSON.parse(steps); } catch (_) { steps = null; } }
  const rounds = steps && typeof steps === 'object' ? steps.rounds : null;
  if (rounds) parts.push(`<span class="automation-run-meta-item">${esc(rounds)} step${rounds === 1 ? '' : 's'}</span>`);
  if (run.tokens_used) {
    const t = Number(run.tokens_used);
    parts.push(`<span class="automation-run-meta-item">${t >= 1000 ? (t / 1000).toFixed(1) + 'k' : t} tokens</span>`);
  }
  const ran = 'ran_model' in run ? run.ran_model : run.model;
  if (ran) {
    const from = run.details && run.details.fallback_from;
    const name = String(ran).split('/').pop();
    parts.push(from
      ? `<span class="automation-run-meta-item is-warn" title="${esc(`${from} failed; ${ran} answered`)}">ran on ${esc(name)} (fallback)</span>`
      : `<span class="automation-run-meta-item" title="${esc(ran)}">ran on ${esc(name)}</span>`);
  }
  const fails = Array.isArray(run.tool_failures) ? run.tool_failures.length : 0;
  if (fails) parts.push(`<span class="automation-run-meta-item is-bad">${fails} tool failure${fails === 1 ? '' : 's'}</span>`);
  const del = deliveryLabel(run.delivery_status);
  if (del) parts.push(del);
  return parts.join('<span class="automation-run-meta-sep" aria-hidden="true">·</span>');
}

export function toolFailuresHtml(list) {
  if (!Array.isArray(list) || !list.length) return '';
  const items = list.map(f => {
    const tool = typeof f === 'object' && f ? (f.tool || f.name || 'tool') : 'tool';
    const err = typeof f === 'object' && f ? (f.error || f.reason || '') : String(f);
    return `<li><code>${esc(tool)}</code> ${esc(String(err).slice(0, 400))}</li>`;
  }).join('');
  return `<div class="automation-run-failures"><div class="automation-section-label">Tool failures</div><ul>${items}</ul></div>`;
}

/** A live "running 1m 12s" counter, ticked by startTicker() on the shared ticker. */
export function elapsedHtml(startIso) {
  const start = startIso ? new Date(startIso).getTime() : NaN;
  if (isNaN(start)) return '';
  return `<span class="automation-elapsed" data-since="${start}">${esc(fmtDuration(Date.now() - start))}</span>`;
}

const _ELAPSED = '.automation-elapsed[data-since]';
/** Register the drawn run counters with the shared ticker. */
export function startTicker() {
  ticker.scan(document, _ELAPSED);
}
export function stopTicker() {
  const modal = document.getElementById('automations-modal');
  if (modal) ticker.drop(modal, _ELAPSED);
}
/** Freeze counters on stale data (failed poll). */
export function freezeTickers() {
  document.querySelectorAll(`#automations-modal ${_ELAPSED}`).forEach(el => { ticker.remove(el); el.removeAttribute('data-since'); });
}

/** Replace [data-spin] placeholders with spinner. */
export function mountSpinners(root) {
  root.querySelectorAll('[data-spin]').forEach(slot => {
    try {
      const wp = spinnerModule.createWhirlpool(12);
      wp.element.classList.add('automation-spin');
      wp.element.style.margin = '0';
      slot.replaceWith(wp.element);
    } catch (_) { slot.remove(); }
  });
}

export function timeLabel(iso, zone) {
  return esc(fmtInZone(iso, zone, { seconds: false }));
}

/** Runs that went wrong (red row). A stopped run (Stop, pre-emption, restart) is not one. */
export function isBadRun(run) {
  return ['error', 'failed', 'needs_approval', 'partial'].includes(run?.status || '')
    || String(run?.delivery_status || '').startsWith('failed');
}

/** Runs whose row says why: failures and stopped runs (Retry offered too). */
export function saysWhy(run) {
  return isBadRun(run) || run?.status === 'aborted';
}

/** One-line reason under failed / partial / stopped run header. */
export function runReasonHtml(run) {
  if (!saysWhy(run)) return '';
  const del = String(run.delivery_status || '');
  const text = run.error || (del.startsWith('failed') ? `Not delivered: ${del.replace(/^failed:?\s*/, '')}` : '')
    || (Array.isArray(run.tool_failures) && run.tool_failures[0]
      ? `${run.tool_failures[0].tool || 'tool'}: ${run.tool_failures[0].error || ''}` : '');
  let line = plainText(text, 180);
  if (/No model\/endpoint configured/i.test(line)) line = 'No model is set up for automations — pick one on the automation or the Automations & jobs role in Settings › Roles.';
  return line ? `<div class="automation-run-reason">${esc(line)}</div>` : '';
}

export function runRecord(run) {
  const rec = run?.details?.record;
  return rec && typeof rec === 'object' ? rec : null;
}

export function canUndoRecord(run) {
  const rec = runRecord(run);
  return !!rec && !rec.undone && (rec.undo || []).length > 0 && !['running', 'queued'].includes(run.status || '');
}

export function canUndoWholeRecord(run) {
  return canUndoRecord(run) && !runRecord(run).step_undo_only;
}

function _itemLine(it, rec, open) {
  const was = it.before && it.after ? `${it.before} → ${it.after}` : (it.before || it.after || '');
  const step = Number.isInteger(it.step) ? (rec.undo || [])[it.step] : null;
  const one = !step ? '' : (step.undone ? ' <span class="automation-dim">(undone)</span>'
    : (open ? ` <button type="button" class="doc-action-icon-btn" data-act="undo-item" data-step="${esc(it.step)}" title="Put back this change" aria-label="Undo this change">${icon('revert', 10)}</button>` : ''));
  return `<li><code>${esc(it.change)}</code> ${esc(it.label)}${was ? ` <span class="automation-dim">${esc(was)}</span>` : ''}${one}</li>`;
}

function _skipText(x) {
  if (!x || typeof x !== 'object') return String(x ?? '');
  return [x.op, x.titles || (x.targets || []).join(', '), x.why ? `(${x.why})` : ''].filter(Boolean).join(' ');
}

const _VERDICT = { keep: 'kept', report: 'reported', undo: 'undone' };

const _REVIEW = { accept: 'accepted', reject: 'rejected', edit: 'edited', unreviewed: 'not reviewed' };
function _reviewCounts(rows) {
  const n = {};
  (rows || []).forEach((r) => { n[r.verdict] = (n[r.verdict] || 0) + 1; });
  return Object.keys(_REVIEW).filter(k => n[k]).map(k => `${n[k]} ${_REVIEW[k]}`).join(', ');
}
function _reviewRows(rows) {
  const keep = (rows || []).filter(r => r.verdict === 'reject' || r.verdict === 'edit');
  return keep.length ? `<ul class="automation-run-nb-pages">${keep.map(r => `<li class="automation-dim">review ${esc(_REVIEW[r.verdict])}: ${esc(r.reason || '')}</li>`).join('')}</ul>` : '';
}
function _reviewHtml(rec) {
  const hr = (rec.organise || {}).hunk_review;
  if (!hr || !(hr.reviewed || hr.unreviewed || hr.off)) return '';
  const bits = [['accepted', hr.accepted], ['rejected', hr.rejected], ['edited', hr.edited], ['not reviewed', hr.unreviewed]]
    .filter(([, v]) => v).map(([k, v]) => `${v} ${k}`);
  if (hr.tokens) bits.push(`~${Math.round(hr.tokens / 1000)}k tokens`);
  if (hr.off) bits.push(hr.off);
  const refused = (rec.skipped || []).filter(x => (x.review || []).some(r => r.verdict === 'reject'));
  return `<div class="automation-section-label">Change review</div><div class="automation-dim">${esc(bits.join(' · ') || 'nothing to review')}</div>`
    + (refused.length ? `<ul class="automation-run-nb-pages">${refused.slice(0, 8).map(x => `<li><code>${esc(x.op)}</code> ${esc(x.titles || '')} <span class="automation-dim">not applied: ${esc((x.review.find(r => r.verdict === 'reject') || {}).reason || x.why || '')}</span></li>`).join('')}</ul>` : '');
}

/** Organise run record: numbers, lenses, jury, ops with own Undo. */
export function organiseHtml(rec, open) {
  const o = rec.organise || {};
  const parts = [];
  const names = Object.fromEntries((o.lenses || []).map(l => [l.id, l.name]));
  const stats = [['applied', o.applied], ['skipped', o.skipped], ['dropped', o.dropped], ['failed', o.failed],
    ['clusters', o.clusters], ['folder indexes', o.indexed]].filter(([, v]) => v);
  if (stats.length || o.tokens) {
    parts.push(`<div class="automation-dim">${esc(stats.map(([k, v]) => `${v} ${k}`).join(' · '))}${o.tokens ? ` · ~${esc(Math.round(o.tokens / 1000))}k tokens` : ''}</div>`);
  }
  const rv = rec.review;
  if (rv && rv.verdict) {
    const serious = (rv.serious || []).length ? ` · seriously worse: ${(rv.serious || []).join(', ')}` : '';
    parts.push(`<div class="automation-section-label">Review jury</div><div><code>${esc(_VERDICT[rv.verdict] || rv.verdict)}</code> ${esc(rv.reason || rv.note || '')}<span class="automation-dim">${esc(serious)}</span></div>`);
    if ((rv.lines || []).length) {
      parts.push(`<details class="automation-run-org-metrics"><summary class="automation-dim">Metrics before → after</summary><ul class="automation-run-nb-pages">${rv.lines.map(l => `<li class="automation-dim">${esc(l)}</li>`).join('')}</ul></details>`);
    }
  }
  const lenses = (o.lenses || []).filter(l => l.calls);
  if (lenses.length) {
    parts.push(`<div class="automation-section-label">Perspectives</div><div class="automation-dim">${lenses.map(l =>
      esc(`${l.name}: ${l.ops} op${l.ops === 1 ? '' : 's'} in ${l.calls} call${l.calls === 1 ? '' : 's'}${l.ok < l.calls ? ` (${l.calls - l.ok} failed)` : ''}`)).join(' · ')}</div>`);
  }
  const review = _reviewHtml(rec);
  if (review) parts.push(review);
  if ((o.findings || []).length) {
    parts.push(`<div class="automation-section-label">Findings</div><ul class="automation-run-nb-pages">${o.findings.slice(0, 8).map(f => `<li>${esc(f)}</li>`).join('')}</ul>`);
  }
  const ops = rec.ops || [];
  const byOp = new Map();
  const loose = [];
  (rec.items || []).forEach((it) => { if (Number.isInteger(it.op)) { if (!byOp.has(it.op)) byOp.set(it.op, []); byOp.get(it.op).push(it); } else loose.push(it); });
  if (ops.length) {
    parts.push(`<div class="automation-section-label">Changes (${ops.length})</div><ul class="automation-run-nb-pages automation-run-org-ops">${ops.map((op) => {
      const by = (op.proposed_by || []).map(p => names[p] || String(p).replace(/^persona:/, '')).join(', ');
      const undo = op.undone ? ' <span class="automation-dim">(undone)</span>'
        : (open ? ` <button type="button" class="doc-action-icon-btn" data-act="undo-op" data-op="${esc(op.n)}" title="Put back this change" aria-label="Undo this change">${icon('revert', 10)}</button>` : '');
      const its = byOp.get(op.n) || [];
      return `<li><code>${esc(op.op)}</code> ${esc(op.titles || '')}${op.reason ? ` <span class="automation-dim">${esc(op.reason)}</span>` : ''}${by ? ` <span class="automation-dim">· ${esc(by)}</span>` : ''}${op.trust && op.trust !== 'trusted' ? ' <span class="automation-dim">· untrusted</span>' : ''}${(op.re_resolved || []).length ? ` <span class="automation-dim">· after change ${esc(op.re_resolved.join(', '))}</span>` : ''}${(op.review || []).length ? ` <span class="automation-dim">· review: ${esc(_reviewCounts(op.review))}</span>` : ''}${undo}${_reviewRows(op.review)}${its.length ? `<ul class="automation-run-nb-pages">${its.map(it => _itemLine(it, rec, false)).join('')}</ul>` : ''}</li>`;
    }).join('')}</ul>`);
  }
  if (loose.length) {
    parts.push(`<div class="automation-section-label">${ops.length ? 'Other changes' : 'Changes'} (${loose.length + (rec.more || 0)})</div><ul class="automation-run-nb-pages">${loose.map(it => _itemLine(it, rec, open)).join('')}${rec.more ? `<li class="automation-dim">… and ${esc(rec.more)} more</li>` : ''}</ul>`);
  }
  return parts;
}

const _HARVEST_KIND = { chats: 'chat', documents: 'document', notes: 'daily note', research: 'research', email: 'email' };

function _refOpen(ref) {
  if (!/^(chat|doc|note|research|email):./.test(String(ref || ''))) return '';
  return ` <button type="button" class="doc-action-icon-btn" data-act="open-ref" data-ref="${esc(ref)}" title="Open where this came from" aria-label="Open ${esc(ref)}">${icon('external', 10)}</button>`;
}

function _refLabel(source, ref) {
  return `<code>${esc(_HARVEST_KIND[source] || source || 'item')}</code>`
    + (String(ref || '').startsWith('email:') ? ` <span class="automation-dim">${esc(ref)}</span>` : '');
}

function _harvestItemLine(it, rec, open) {
  const step = Number.isInteger(it.step) ? (rec.undo || [])[it.step] : null;
  const one = !step ? '' : (step.undone ? ' <span class="automation-dim">(undone)</span>'
    : (open ? ` <button type="button" class="doc-action-icon-btn" data-act="undo-item" data-step="${esc(it.step)}" title="Put back this change" aria-label="Undo this change">${icon('revert', 10)}</button>` : ''));
  return `<li><code>${esc(it.change)}</code> ${esc(it.label)}${one}</li>`;
}

function _isHarvest(rec) {
  return (rec.items || []).some(it => it && it.ref) || (rec.retry || []).length > 0 || (rec.gave_up || []).length > 0;
}

export function harvestHtml(rec, open) {
  const parts = [];
  const groups = new Map();
  const loose = [];
  (rec.items || []).forEach((it) => {
    if (!it.ref) { loose.push(it); return; }
    if (!groups.has(it.ref)) groups.set(it.ref, { source: it.source, name: String(it.after || '').replace(/^[a-z]+: /, ''), items: [] });
    groups.get(it.ref).items.push(it);
  });
  const n = (rec.items || []).length + (rec.more || 0);
  if (groups.size) {
    parts.push(`<div class="automation-section-label">Changes (${n}) from ${groups.size} item${groups.size === 1 ? '' : 's'}</div><ul class="automation-run-nb-pages automation-run-harvest">${[...groups].map(([ref, g]) =>
      `<li>${_refLabel(g.source, ref)} ${esc(g.name)}${_refOpen(ref)}<ul class="automation-run-nb-pages">${g.items.map(it => _harvestItemLine(it, rec, open)).join('')}</ul></li>`).join('')}${rec.more ? `<li class="automation-dim">… and ${esc(rec.more)} more</li>` : ''}</ul>`);
  }
  if (loose.length) {
    parts.push(`<div class="automation-section-label">${groups.size ? 'Other changes' : 'Changes'} (${loose.length})</div><ul class="automation-run-nb-pages">${loose.map(it => _itemLine(it, rec, open)).join('')}</ul>`);
  }
  const retry = rec.retry || [];
  if (retry.length) {
    parts.push(`<div class="automation-section-label">To try again next run (${retry.length})</div><ul class="automation-run-nb-pages">${retry.map(r =>
      `<li>${_refLabel(r.source, r.ref)} ${esc(String(r.item || '').replace(/^[a-z]+ /, ''))}${_refOpen(r.ref)} <span class="automation-dim">try ${esc(r.try)} of ${esc(r.of)}: ${esc(r.why)}</span></li>`).join('')}</ul>`);
  }
  const gave = rec.gave_up || [];
  if (gave.length) {
    parts.push(`<div class="automation-section-label">Given up until it changes (${gave.length})</div><ul class="automation-run-nb-pages">${gave.map(g =>
      `<li>${_refLabel(g.source, g.ref)} ${esc(String(g.item || '').replace(/^[a-z]+ /, ''))}${_refOpen(g.ref)} <span class="automation-dim">${esc(g.why)}${g.tries ? '' : ' (refused, not retried)'}</span></li>`).join('')}</ul>`);
  }
  return parts;
}

export function recordHtml(run) {
  const rec = runRecord(run);
  if (!rec) return '';
  const items = rec.items || [];
  const open = canUndoRecord(run);
  let parts = [];
  if (rec.organise || (rec.ops || []).length) {
    parts = organiseHtml(rec, open);
  } else if (_isHarvest(rec)) {
    parts = harvestHtml(rec, open);
  } else if (items.length) {
    const n = items.length + (rec.more || 0);
    parts.push(`<div class="automation-section-label">Changes (${n})</div><ul class="automation-run-nb-pages">${items.map(it => _itemLine(it, rec, open)).join('')}${rec.more ? `<li class="automation-dim">… and ${esc(rec.more)} more</li>` : ''}</ul>`);
  }
  if ((rec.skipped || []).length) parts.push(`<div class="automation-dim">Skipped: ${esc(rec.skipped.slice(0, 5).map(_skipText).join('; '))}${rec.skipped.length > 5 ? ` (+${rec.skipped.length - 5})` : ''}</div>`);
  if ((rec.dropped || []).length) parts.push(`<div class="automation-dim">Dropped by the plan: ${esc(rec.dropped.slice(0, 5).map(_skipText).join('; '))}${rec.dropped.length > 5 ? ` (+${rec.dropped.length - 5})` : ''}</div>`);
  if (rec.undone) {
    parts.push(`<div class="automation-dim">Undone${rec.undone.by === 'review' ? ' by the review jury' : (rec.undone.by === 'tasks' ? ' from Tasks' : '')}: ${esc(rec.undone.undone || 0)} change(s) put back${rec.undone.conflicts ? `; ${esc(rec.undone.conflicts)} changed again since and left as they are` : ''}.</div>`);
  }
  return parts.length ? `<div class="automation-run-notebook">${parts.join('')}</div>` : '';
}
