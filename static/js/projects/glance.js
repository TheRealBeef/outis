import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { galleryModule, importRetry } from '../ui/boot/lazyModules.js';
import { renderError, errorText } from '../ui/widgets/panelStates.js';
import { picHtml } from '../ui/widgets/picPreview.js';
import { fmtDate, localDay } from '../ui/widgets/fmtTime.js';
import { sparkSvg, statusOf } from './boardFilters.js';
import { day } from './logBits.js';

const PIC = [232, 128], PHOTO = [120, 72];
const RING_R = 15.5, RING_C = 2 * Math.PI * RING_R;
const _known = new Map();
const _open = (r) => ['active', 'paused'].includes(statusOf(r));
const _days = (n) => `${n} day${n === 1 ? '' : 's'}`;

/** Top of a project's Overview: picture, `line` (summary row, HTML), then its numbers in one row. */
export function glanceHtml(r, line) {
  const pic = r.picture ? `<button type="button" class="project-glance-pic" data-sum="pic" data-img="${esc(r.picture.id)}" title="Show it full size" aria-label="Show the picture full size">${picHtml(r.picture, { max: PIC, cls: 'project-card-pic', preview: false })}</button>` : '';
  return `<div class="project-glance">${pic}<div class="project-glance-body">${line}<div class="project-glance-now"></div></div></div>`;
}

function _ring({ open, done }) {
  const total = open + done;
  if (!total) return '';
  const words = open ? `${open} left` : 'All done';
  return `<div class="project-glance-cell"><svg class="project-ring" viewBox="0 0 36 36" width="48" height="48" aria-hidden="true"><circle cx="18" cy="18" r="${RING_R}"/><circle class="is-done" cx="18" cy="18" r="${RING_R}" stroke-dasharray="${(done / total) * RING_C} ${RING_C}" transform="rotate(-90 18 18)"/><text x="18" y="18">${Math.floor((done / total) * 100)}%</text></svg>
    <span class="project-glance-words"><b>${words}</b><span class="project-muted">${done} of ${total} done</span></span></div>`;
}

function _weeks({ activity, progress }) {
  if (![...activity, ...progress].some(Boolean)) return '';
  const moved = progress.filter(Boolean).length;
  const words = `Last ${activity.length} weeks`;
  return `<div class="project-glance-cell is-weeks" title="${words}, ${moved ? `${moved} with progress` : 'none with progress'}">${sparkSvg(activity, progress, { width: 168, height: 32 })}<span class="project-muted">${words}</span></div>`;
}

function _target(r) {
  if (!r.target || !_open(r)) return '';
  const left = Math.round((Date.parse(`${r.target}T12:00Z`) - Date.parse(`${localDay()}T12:00Z`)) / 86400e3);
  const on = fmtDate(r.target, { wall: true, year: true });
  return `<div class="project-glance-cell">${icon('calendar-range', { size: 20 })}<span class="project-glance-words"><b${left < 0 ? ' class="is-late"' : ''}>${left < 0 ? `${_days(-left)} late` : left ? `${_days(left)} left` : 'Due today'}</b><span class="project-muted">Target ${esc(on)}</span></span></div>`;
}

/** Newest album photos and the whole number: {html, total}; null before the first load. */
export function photosOf(r) {
  const g = _known.get(r.id);
  if (!g) return null;
  return { total: g.photos_total, html: g.photos.map(p => `<button type="button" class="project-glance-photo" data-sum="pic" data-img="${esc(p.id)}" title="${esc([p.title, day(p.day)].filter(Boolean).join(', '))}" aria-label="${esc(`Show ${p.title} full size`)}">${picHtml(p, { max: PHOTO, cls: 'project-card-pic', preview: false })}</button>`).join('') };
}

function _paint(slot, r, g, progress) {
  const now = slot.querySelector('.project-glance-now');
  if (!now) return;
  const at = slot.contains(document.activeElement) ? document.activeElement.closest('[data-sum="pic"], [data-board]') : null;
  const cells = (g ? _ring(g.tasks) + _weeks(g) : '') + _target(r) + progress;
  now.innerHTML = cells || !g ? `<div class="project-glance-cells">${cells}</div>` : '';
  if (at && !at.isConnected) slot.querySelector(at.dataset.img ? `[data-img="${CSS.escape(at.dataset.img)}"]` : `[data-board="${at.dataset.board}"]`)?.focus({ preventScroll: true });
}

/** Draw what is known, then load; redraws only when something changed. */
export async function fillGlance(slot, r, progress, { redraw = true, onData = null } = {}) {
  if (redraw) _paint(slot, r, _known.get(r.id), progress);
  const seq = slot._glanceSeq = (slot._glanceSeq || 0) + 1;
  try {
    const g = await apiJson(`/api/projects/${encodeURIComponent(r.id)}/glance`);
    if (seq !== slot._glanceSeq || !slot.isConnected) return;
    const same = JSON.stringify(g) === JSON.stringify(_known.get(r.id));
    _known.set(r.id, g);
    if (!same) _paint(slot, r, g, progress);
    onData?.();
  } catch (error) {
    const cells = slot.querySelector('.project-glance-cells');
    if (seq === slot._glanceSeq && cells && !_known.has(r.id)) renderError(cells, { text: "Couldn't load tasks and activity.", error, compact: true, onRetry: () => fillGlance(slot, r, progress, { onData }) });
  }
}

/** The picture or photo `id` full size, the others of the page one step away. */
export function openPic(r, id) {
  const all = [...(r.picture ? [{ ...r.picture, title: r.name }] : []), ...(_known.get(r.id)?.photos || [])];
  const items = all.map(p => ({ url: p.url.replace('?thumb=1', ''), name: p.title, source: `gallery:${p.id}`, origin: 'gallery' }));
  const index = Math.max(0, all.findIndex(p => p.id === id));
  importRetry(new URL('../gallery/mediaViewer.js', import.meta.url).href)
    .then(m => m.openMediaViewer(items[index], { items, index }))
    .catch(e => uiModule.showError(errorText(e, "Couldn't open the picture")));
}

export function openAlbum(r) { galleryModule.openGalleryAlbum(_known.get(r.id).album); }
