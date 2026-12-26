import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { relTime } from '../ui/widgets/relTime.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';

const CI_WORDS = { success: 'CI passing', failure: 'CI failing', running: 'CI running', cancelled: 'CI cancelled', none: 'No CI runs', unknown: 'CI unknown' };

function _el(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

/** CI words for a `board.ci` / overview `ci` object. */
export function ciText(ci) {
  if (!ci) return '';
  let text = CI_WORDS[ci.state] || `CI ${ci.state}`;
  if (ci.state === 'failure' && ci.streak > 1) text += ` (${ci.streak} in a row)`;
  return text;
}

/** Card chip for `board.ci` (null when no CI state). */
export function ciChip(ci) {
  if (!ci || !ci.state || ci.state === 'none') return null;
  const warn = ci.state === 'failure';
  const title = [ci.branch, ci.run ? `run #${ci.run}` : '', ci.title, ci.checked_at ? `checked ${relTime(ci.checked_at)}` : ''].filter(Boolean).join(' · ');
  const ciUrl = safeUrl(ci.url, { allow: WEB });
  const tag = ciUrl ? 'a' : 'span';
  const link = ciUrl ? ` href="${esc(ciUrl)}" target="_blank" rel="noopener noreferrer"` : '';
  return _el(`<${tag} class="project-badge project-ci-chip${warn ? ' project-badge-warn' : ''}" data-ci="${esc(ci.state)}" title="${esc(title)}"${link}>${esc(ciText(ci))}</${tag}>`);
}

export function milestoneText(m) {
  if (!m) return '';
  if (m.source === 'forge') return `${m.title}: ${m.done}/${m.total}`;
  return `${m.title}: ${fmtDate(m.due, { year: true })}`;
}

/** Card chip for `board.milestone` (null when none). */
export function milestoneChip(m) {
  if (!m) return null;
  const due = m.source === 'forge' && m.due ? `due ${fmtDate(m.due, { year: true })}` : '';
  const mUrl = safeUrl(m.url, { allow: WEB });
  const tag = mUrl ? 'a' : 'span';
  const link = mUrl ? ` href="${esc(mUrl)}" target="_blank" rel="noopener noreferrer"` : '';
  return _el(`<${tag} class="project-badge project-milestone-chip" title="${esc(due || 'Project date')}"${link}>${esc(milestoneText(m))}</${tag}>`);
}

function _depsHtml(d, err) {
  if (!d) return `<p class="project-muted">${err ? esc(err) : 'Dependencies not checked yet (weekly).'}</p>`;
  const head = `${d.pinned} pinned of ${d.packages} package${d.packages === 1 ? '' : 's'}${d.files?.length ? ` in ${esc(d.files.join(', '))}` : ''} · checked ${esc(relTime(d.checked_at))}`;
  const out = (d.outdated || []).map(o => `<li>${esc(o.name)} ${esc(o.pinned)} &rarr; ${esc(o.latest)}</li>`).join('');
  const vul = (d.vulns || []).map(v => `<li class="project-status-warn">${esc(v.name)} ${esc(v.version)}: ${safeUrl(v.link, { allow: WEB }) ? `<a href="${esc(safeUrl(v.link, { allow: WEB }))}" target="_blank" rel="noopener noreferrer">${esc(v.id)}</a>` : esc(v.id)}${v.fixed_in?.length ? ` · fixed in ${esc(v.fixed_in[0])}` : ''}${v.summary ? ` <span class="project-muted">${esc(v.summary)}</span>` : ''}</li>`).join('');
  return `<p class="project-muted">${head}${err ? ` · <span class="project-status-warn">${esc(err)}</span>` : ''}</p>
    ${vul ? `<details class="lead-report-fold" open><summary class="project-status-warn">${d.vulns.length} security finding${d.vulns.length === 1 ? '' : 's'}</summary><ul class="project-forge-list">${vul}</ul></details>` : ''}
    ${out ? `<details class="lead-report-fold"><summary class="project-muted">${d.outdated.length} outdated</summary><ul class="project-forge-list">${out}</ul></details>` : ''}
    ${!vul && !out && d.pinned ? '<p class="project-muted">All pinned packages current, no known findings.</p>' : ''}`;
}

function _draw(el, ctx, data) {
  const ci = data.ci;
  const ciLine = ci
    ? `<span class="project-repo-line"><span class="project-ci-slot"></span>${ci.run ? `<span class="project-muted">#${ci.run} ${esc(ci.title || '')}</span>` : ''}<span class="project-muted">${ci.checked_at ? `checked ${esc(relTime(ci.checked_at))}` : ''}</span>${ci.error ? `<span class="project-muted project-status-warn">${esc(ci.error)}</span>` : ''}</span>`
    : `<p class="project-muted">${data.watch?.ci === false ? 'CI watch is off (Settings > Integrations > Git forge).' : 'Not checked yet.'}</p>`;
  const ms = (data.milestones || []).map(m => `<li>${esc(milestoneText(m))}${m.source === 'forge' && m.due ? ` <span class="project-muted">due ${esc(fmtDate(m.due, { year: true }))}</span>` : ''}${m.source === 'project' && m.finished ? ' <span class="project-muted">done</span>' : ''}</li>`).join('');
  el.innerHTML = `
    <div class="project-forge">
      <div class="project-doc-bar">${ciLine}
        ${ctx.writable ? `<span class="project-doc-actions"><button type="button" class="memory-toolbar-btn" data-act="forge-check">${icon('refresh-cw', { size: 12 })}<span>Check now</span></button><button type="button" class="memory-toolbar-btn" data-act="forge-deps">${icon('shield-check', { size: 12 })}<span>Check dependencies</span></button></span>` : ''}
      </div>
      <h6>Milestones</h6>
      ${ms ? `<ul class="project-forge-list">${ms}</ul>` : '<p class="project-muted">No open milestones.</p>'}
      <h6>Dependencies</h6>
      ${_depsHtml(data.deps, data.deps_error)}
    </div>`;
  const chip = ciChip(ci);
  if (chip) el.querySelector('.project-ci-slot')?.append(chip);
  const run = async (btn, deps) => {
    btn.disabled = true;
    try {
      const out = await apiJson(`/api/projects/${encodeURIComponent(ctx.pid)}/forge/check`, { method: 'POST', body: { deps } });
      if (el.isConnected) _draw(el, ctx, out);
    } catch (err) { uiModule.showError(errorText(err)); btn.disabled = false; }
  };
  el.querySelector('[data-act="forge-check"]')?.addEventListener('click', (e) => run(e.currentTarget, false));
  el.querySelector('[data-act="forge-deps"]')?.addEventListener('click', (e) => run(e.currentTarget, true));
}

/** Overview (Code section): CI, milestones, dependencies of the linked repo. `ctx`: {pid, writable}. */
export function mountForgeBits(el, ctx) {
  if (!el || !ctx?.pid) return;
  apiJson(`/api/projects/${encodeURIComponent(ctx.pid)}/forge`).then(d => { if (el.isConnected) _draw(el, ctx, d); })
    .catch(e => { if (el.isConnected) el.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`; });
}
