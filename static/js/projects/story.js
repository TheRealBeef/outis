import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { esc } from '../ui/widgets/escape.js';
import { mdToHtml } from '../ui/widgets/markdown.js';
import { renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { apiJson } from '../ui/boot/http.js';
import { btn, day, entryMenu, fail, moreBtn, rowHtml, send } from './logBits.js';
import { openWikiPath } from './spot.js';

const S = { host: null, ctx: null, data: null, seq: 0 };
const PARTS = [['tried', 'What I tried', 'Nothing logged as tried or made yet.'], ['failed', "What didn't work", 'Nothing logged. What failed is often what others can use most.'],
  ['decisions', 'Decisions and why', 'No decision logged yet.'], ['result', 'Result', 'No progress logged yet.'], ['ideas', 'Ideas that came out of it', 'No ideas logged yet.'], ['notes', 'Also logged', '']];
const _path = (rest) => `/${encodeURIComponent(S.ctx.pid)}${rest}`;

function _partHtml(d, [key, title, none]) {
  if (!d[key].length && (!none || (d.project.topic && key !== 'ideas'))) return '';
  const rows = d[key].map((e, n) => rowHtml(e, {
    where: e.from_name && e.from !== d.project.id ? esc(e.from_name) : '',
    tail: S.ctx.writable && e.line ? moreBtn('entry', `data-part="${key}" data-n="${n}"`, 'Fix, move or remove') : '' }));
  return `<section><h6>${key === 'result' && !d.finished ? 'Result so far' : title}</h6>${rows.join('') || `<p class="project-muted">${none}</p>`}</section>`;
}

function _html(d) {
  const w = S.ctx.writable;
  const gap = (g) => `<li><span>${esc(g.text)}</span>${g.day ? `<span class="project-muted">${esc(day(g.day))}</span>` : ''}${w ? `<span class="log-btns">${g.kind === 'photo' ? btn('photo', 'Add photo', { ic: 'image-plus' }) : btn('answer', 'Answer', { attrs: `data-key="${esc(g.key)}"` })}${btn('skip', 'Skip', { attrs: `data-key="${esc(g.key)}"` })}</span>` : ''}</li>`;
  const photos = d.photos.map(p => `<img class="project-card-pic" src="${esc(p.url)}" alt="${esc(p.title)}" title="${esc([p.title, day(p.day)].filter(Boolean).join(', '))}" loading="lazy">`).join('');
  return `<div class="log-story"><div class="log-story-main">
      <section><h6>Why</h6>${d.why ? `<div class="project-md">${mdToHtml(d.why)}</div>` : '<p class="project-muted">Not written yet.</p>'}</section>${PARTS.map(p => _partHtml(d, p)).join('')}</div>
    <aside class="log-story-side">
      ${w ? btn('draft', d.drafting ? 'Writing the draft…' : d.drafts.length ? 'Draft again' : 'Draft write-up', { ic: 'sparkles', primary: true, attrs: d.drafting ? 'disabled ' : '', title: "The agent writes a page from this story into the project's wiki folder. Earlier drafts stay." }) : ''}
      ${d.error ? `<p class="project-status-warn">${esc(d.error)}</p>` : ''}
      ${d.drafts.length ? `<section><h6>Drafts</h6><ul>${d.drafts.map(x => `<li><button type="button" class="project-card-link" data-pg="page" data-path="${esc(x.path)}">${esc(x.title)}</button><span class="project-muted">${esc(day(x.drafted, { year: true }))}</span></li>`).join('')}</ul></section>` : ''}
      <section><h6>Missing for a write-up</h6>${d.gaps.length ? `<ul>${d.gaps.map(gap).join('')}</ul>` : '<p class="project-muted">Nothing stands out. A draft may bring up questions.</p>'}</section>
      <section><h6>Best photos${d.photo_total > d.photos.length ? ` (${d.photos.length} of ${d.photo_total})` : ''}</h6>${photos ? `<div class="log-photos">${photos}</div>` : '<p class="project-muted">No photos in its album yet.</p>'}
        ${w ? btn('photo', 'Add photos', { ic: 'image-plus' }) : ''}</section>
    </aside></div>`;
}

async function _load() {
  const seq = ++S.seq, { host } = S;
  try {
    const d = await send('GET', _path('/story'));
    if (seq !== S.seq || !host.isConnected) return;
    S.data = d;
    host.innerHTML = _html(d);
  } catch (error) {
    if (seq === S.seq && host.isConnected) renderError(host, { text: "Couldn't load the story.", error, onRetry: _load });
  }
}

/** Photos go into the project's Gallery album (made when there is none). */
function _addPhotos() {
  const album = _path('/sections/media/album');
  const input = Object.assign(document.createElement('input'), { type: 'file', accept: 'image/*', multiple: true });
  input.addEventListener('change', async () => {
    let done = 0;
    try {
      const { media } = await send('POST', album, {});
      for (const file of input.files) {
        const form = new FormData();
        form.append('file', file);
        form.append('album_id', media.album_id);
        const out = await apiJson('/api/gallery/upload', { form });
        if (out.duplicate) uiModule.showToast(`${file.name} is in the Gallery already; add it to the project's album there.`);
        else done += 1;
      }
    } catch (e) { fail(e, 'Photo not added'); }
    if (done) uiModule.showToast(done === 1 ? 'Photo added' : `${done} photos added`);
    _load();
  });
  input.click();
}

async function _post(rest, body) {
  try { await send('POST', _path(rest), body); } catch (e) { fail(e); }
  _load();
}

const ACT = {
  entry: (el) => {
    const e = S.data[el.dataset.part][el.dataset.n];
    entryMenu(el, e.from || S.ctx.pid, e, { projects: S.ctx.projects, onDone: _load, openChat: S.ctx.openChat });
  },
  page: (el) => openWikiPath(el.dataset.path),
  photo: _addPhotos,
  skip: (el) => _post('/story/gap', { key: el.dataset.key, skip: true }),
  answer: async (el) => {
    const { key } = el.dataset;
    const text = await uiModule.styledPrompt(S.data.gaps.find(x => x.key === key).text, { title: 'Answer', multiline: true, maxLength: 500 });
    if (text) _post('/story/gap', { key, text });
  },
  draft: () => _post('/story/draft', {}),
};

/** `ctx`: {pid, writable, projects(), openChat(sid)}. */
export function mountStory(host, ctx) {
  Object.assign(S, { host, ctx, data: null });
  renderLoading(host, 'Loading the story…');
  host.addEventListener('click', (e) => { const el = e.target.closest('[data-pg]'); if (el && !el.disabled) ACT[el.dataset.pg]?.(el); });
  return _load();
}

export function refreshStory() { if (S.host?.isConnected) _load(); }
