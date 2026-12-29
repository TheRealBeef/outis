// Project page, inner views: Project settings, and the full editor of one section (a card's Open, "+ Add").
import { mdToHtml } from '../ui/widgets/markdown.js';
import { wikiLinksToLabels } from '../ui/widgets/wikiLinkText.js';
import { esc } from '../ui/widgets/escape.js';
import { icon } from '../ui/widgets/icons.js';
import { renderSummaryBlock } from './board.js';
import { renderSpotBar } from './spot.js';
import { renderSections, setSection } from './sections.js';
import { renderCode } from './code.js';
import { renderLinks } from './links.js';
import { mountWeeklyReview } from './weeklyReview.js';
import { box, fail } from './pageData.js';

const TITLES = { settings: 'Project settings', build: 'Parts and money', place: 'People, place and links', media: 'Photos, measurements and specs', code: 'Code' };
export const INNER = Object.keys(TITLES);

const _head = (key) => `<div class="project-doc-bar"><button type="button" class="memory-toolbar-btn" data-act="inner-back">${icon('chevron-left', { size: 12 })}<span>Back</span></button><h6 class="project-inner-title">${TITLES[key]}</h6></div>`;

/** `ctx`: {pid, detail(), writable, projects(), openChat(sid), openProject(pid), reload(), actions(): [{label, icon, danger, action}]}. */
export function renderInner(body, key, ctx) {
  if (key === 'settings') _settings(body, ctx); else _section(body, key, ctx);
  body.querySelector('[data-act="inner-back"]').focus({ preventScroll: true });
}

function _links(slot, ctx) {
  const d = ctx.detail();
  renderLinks(slot, { pid: ctx.pid, tags: d.nav?.tags || [], projects: ctx.projects(), writable: ctx.writable, open: (pid) => ctx.openProject(pid), onChange: () => ctx.reload() });
}

const FIELDS = { Place: 'place', Dates: 'place', Specs: 'media' };  // parts edited in their section's own fields

/** "+ Add: <part>": its form open and in view. */
function _show(body, part) {
  if (!part) return;
  const head = [...body.querySelectorAll('h6')].find(h => h.textContent.startsWith(part) && !h.closest('.project-doc-bar'));
  const box = head ? head.closest('section') : part === 'Links' ? body.querySelector('[data-box="links"]') : body;
  const fields = FIELDS[part] && `[data-form="${FIELDS[part]}:fields"]`;
  // the form may be open already, left with Back
  if (fields) { if (!body.querySelector(`${fields}:not(button)`)) body.querySelector(`button${fields}`)?.click(); }
  else if (part !== 'Links') box.querySelector('[data-act="row-add"], [data-act="fields-edit"]')?.click();
  const now = part === 'Links' ? box : body;
  const field = part === 'Dates' ? now.querySelector('input[type="date"]') : now.querySelector('.project-main-edit input, .project-main-edit textarea, .project-sec-editing input, .project-links-slot input');
  (field || box).scrollIntoView({ block: 'center' });
  field?.focus({ preventScroll: true });
}

function _section(body, key, ctx) {
  body.innerHTML = `<div class="project-inner">${_head(key)}<div class="project-section-slot"></div>${key === 'place' ? box('links', 'Tags and links', { body: '<div class="project-links-slot"></div>' }) : ''}</div>`;
  const slot = body.querySelector('.project-section-slot');
  const draw = () => {
    if (!slot.isConnected) return;
    if (key === 'code') renderCode(slot, { pid: ctx.pid, writable: ctx.writable });
    else renderSections(slot, { pid: ctx.pid, writable: ctx.writable, only: key, onReady: () => _show(body, ctx.part) });
  };
  if (ctx.writable && !ctx.detail().sections.includes(key)) turnOn(ctx, key).then(draw);
  else draw();
  if (key === 'place') _links(body.querySelector('.project-links-slot'), ctx);
}

export async function turnOn(ctx, key) {
  try {
    const data = await setSection(ctx.pid, key, true);
    ctx.detail().sections = data.on;
  } catch (e) { fail(e, 'The section was not switched on'); }
}

function _settings(body, ctx) {
  const d = ctx.detail();
  const st = d.state || {};
  const md = (text, none) => (String(text || '').trim() ? `<div class="project-md">${mdToHtml(wikiLinksToLabels(text))}</div>` : `<p class="project-muted">${none}</p>`);
  const open = st.path ? '<button type="button" class="project-box-link" data-act="open-page">Open page</button>' : '';
  body.innerHTML = `<div class="project-inner">${_head('settings')}
    <div class="project-cols">
      <div class="project-col">
        ${box('card', 'Summary and card', { body: '<div class="project-summary-slot"></div>' })}
        ${st.local ? '' : box('rules', 'Rules', { links: open, body: `${md(st.rules, "No rules. Rules here apply to this project's chats only; write them on the page (Open page).")}${st.preferences ? `<h6>Preferences</h6>${md(st.preferences, '')}` : ''}` })}
      </div>
      <div class="project-col">
        ${box('spot', 'Category, status and folder', { body: '<div class="project-spot-slot"></div>' })}
        ${box('sections', 'Sections', { body: '<p class="project-muted">What this project keeps. Switching one off hides it; nothing is deleted.</p><div class="project-section-slot"></div>' })}
        ${box('links', 'Tags and links', { body: '<div class="project-links-slot"></div>' })}
        ${d.one_off || !ctx.writable ? '' : box('weekly', 'Weekly next steps', { body: '<div class="project-review-slot"></div>' })}
        ${box('page', 'This project', { body: `<div class="project-page-acts">${ctx.actions().map((a, n) => `<button type="button" class="memory-toolbar-btn${a.danger ? ' is-danger' : ''}" data-page-act="${n}">${a.icon}<span>${esc(a.label)}</span></button>`).join('')}</div>` })}
      </div>
    </div></div>`;
  const $ = (s) => body.querySelector(s);
  const spot = () => { if ($('.project-spot-slot')) renderSpotBar($('.project-spot-slot'), { pid: ctx.pid, detail: ctx.detail(), writable: ctx.writable, onChange: async () => { await ctx.reload(); spot(); } }); };
  if (ctx.writable) renderSummaryBlock($('.project-summary-slot'), { pid: ctx.pid, project: d, writable: true, form: true, onChange: () => ctx.reload() });
  else $('[data-box="card"]').remove();
  spot();
  renderSections($('.project-section-slot'), { pid: ctx.pid, writable: ctx.writable, only: 'bar', onOn: (on) => { ctx.detail().sections = on; ctx.reload(); } });
  _links($('.project-links-slot'), ctx);
  if (!d.one_off && ctx.writable) mountWeeklyReview($('.project-review-slot'), { pid: ctx.pid, writable: ctx.writable, openChat: ctx.openChat });
  const acts = ctx.actions();
  $('.project-page-acts').addEventListener('click', (e) => { const b = e.target.closest('[data-page-act]'); if (b) acts[Number(b.dataset.pageAct)].action(); });
}
