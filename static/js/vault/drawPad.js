import { _buildDrawHtml, _wireCanvas } from './drawCanvas.js';
import { wikiDialog } from './wikiGallery.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { localDateTimeInput } from '../ui/widgets/fmtTime.js';

export const DRAWING_MARKER = 'data-outis-drawing';
const EDIT_ICON = icon('pen-tool', { size: 13 });

const HEX = /^#[0-9a-f]{6}$/i;
const _num = (n) => (Number.isFinite(Number(n)) ? Math.round(Number(n) * 10) / 10 : 0);
const _xml = (t) => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

/** One op as SVG markup (erase ops are masks, handled by vectorSvg). */
function _opSvg(op) {
  const c = HEX.test(op.c || '') ? op.c : 'currentColor';
  const w = _num(op.w) || 3;
  if (op.t === 'pen') {
    const pts = (op.p || []).map(([x, y]) => `${_num(x)} ${_num(y)}`);
    if (!pts.length) return '';
    const d = `M${pts[0]}` + (pts.length > 1 ? ' L' + pts.slice(1).join(' L') : ' l0 0');
    return `<path d="${d}" stroke="${c}" stroke-width="${w}"/>`;
  }
  if (op.t === 'line') return `<line x1="${_num(op.x1)}" y1="${_num(op.y1)}" x2="${_num(op.x2)}" y2="${_num(op.y2)}" stroke="${c}" stroke-width="${w}"/>`;
  if (op.t === 'circle') return `<circle cx="${_num(op.cx)}" cy="${_num(op.cy)}" r="${_num(op.r)}" stroke="${c}" stroke-width="${w}"/>`;
  if (op.t === 'text') return `<text x="${_num(op.x)}" y="${_num(op.y)}" font-size="${_num(op.s)}" fill="${c}" stroke="none" font-family="sans-serif" dominant-baseline="hanging">${_xml(op.text || '')}</text>`;
  return '';
}

/** Vector ops -> drawing SVG (transparent; an eraser stroke masks what was drawn before it). */
export function vectorSvg(ops, w, h, { bgPng = '' } = {}) {
  let body = bgPng ? `<image width="${w}" height="${h}" href="${bgPng}"/>` : '';
  const defs = [];
  (ops || []).forEach((op, i) => {
    if (op.t !== 'erase') { body += _opSvg(op); return; }
    const pts = (op.p || []).map(([x, y]) => `${_num(x)} ${_num(y)}`);
    if (!pts.length) return;
    const d = `M${pts[0]}` + (pts.length > 1 ? ' L' + pts.slice(1).join(' L') : ' l0 0');
    defs.push(`<mask id="e${i}" maskUnits="userSpaceOnUse" x="0" y="0" width="${w}" height="${h}"><rect width="${w}" height="${h}" fill="#fff"/><path d="${d}" stroke="#000" stroke-width="${_num(op.w) || 3}" fill="none" stroke-linecap="round" stroke-linejoin="round"/></mask>`);
    body = `<g mask="url(#e${i})">${body}</g>`;
  });
  const meta = JSON.stringify(ops || []).replace(/&/g, '\\u0026').replace(/</g, '\\u003c').replace(/>/g, '\\u003e');
  return `<svg xmlns="http://www.w3.org/2000/svg" ${DRAWING_MARKER}="2" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}">`
    + `<metadata id="outis-drawing-ops">${meta}</metadata>`
    + (defs.length ? `<defs>${defs.join('')}</defs>` : '')
    + `<g fill="none" stroke-linecap="round" stroke-linejoin="round">${body}</g></svg>`;
}

/** Drawing SVG text -> its vector ops, or null (not ours / an older raster drawing). */
export function drawingOps(svgText) {
  const text = String(svgText || '');
  const root = (/<svg\b[^>]*>/i.exec(text) || [''])[0];
  if (!root.includes(DRAWING_MARKER)) return null;
  const m = /<metadata id="outis-drawing-ops">([\s\S]*?)<\/metadata>/.exec(text);
  if (!m) return null;
  try { const ops = JSON.parse(m[1]); return Array.isArray(ops) ? ops : null; } catch (_) { return null; }
}

/** Drawing SVG text -> its PNG data URL; '' when the SVG is not one of ours. */
export function drawingPng(svgText) {
  const text = String(svgText || '');
  const root = (/<svg\b[^>]*>/i.exec(text) || [''])[0];
  if (!root.includes(DRAWING_MARKER)) return '';
  return (/href="(data:image\/png;base64,[A-Za-z0-9+/=]+)"/.exec(text) || [])[1] || '';
}

function _stamp() {
  return localDateTimeInput().replace('T', ' ').replace(':', '');
}

/**
 * Open the pad. `page` = page path (new drawing goes beside it); `path` + `svgText` = edit that drawing.
 * Resolves {path, embed} after Save, null on Cancel.
 */
export function openDrawPad({ page = '', path = '', svgText = '' } = {}) {
  const dlg = wikiDialog({ title: path ? 'Edit drawing' : 'Draw', className: 'wiki-draw-dialog' });
  dlg.body.innerHTML = _buildDrawHtml();
  const ops = path ? drawingOps(svgText) : null;
  const legacyPng = path && !ops ? drawingPng(svgText) : '';
  const canvas = _wireCanvas(dlg.body, legacyPng || null, { ops: ops || [] });
  dlg.foot.innerHTML = `<span class="wiki-dialog-hint">${path ? 'Saved over the same file; the page shows it at once.' : 'Saved as an SVG in the page\'s attachments folder and put in at the cursor.'}</span>
    <button type="button" class="confirm-btn confirm-btn-secondary" data-act="cancel">Cancel</button>
    <button type="button" class="confirm-btn confirm-btn-primary" data-act="save">Save drawing</button>`;
  let busy = false;
  dlg.foot.addEventListener('click', async (e) => {
    const act = e.target.closest('button[data-act]')?.dataset.act;
    if (!act || busy) return;
    if (act === 'cancel') { dlg.close(null); return; }
    busy = true;
    const btn = e.target.closest('button');
    btn.disabled = true;
    try {
      const svg = vectorSvg(canvas._ops || [], canvas._cssW || 600, canvas._cssH || 320,
        { bgPng: legacyPng && !canvas._bgCleared ? legacyPng : '' });
      const fd = new FormData();
      fd.append('file', new Blob([svg], { type: 'image/svg+xml' }), path ? path.split('/').pop() : `Drawing ${_stamp()}.svg`);
      if (page) fd.append('page', page);
      if (path) fd.append('path', path);
      const out = await apiJson('/api/vault/drawing', { method: 'POST', form: fd, fallback: 'The drawing was not saved' });
      dlg.close(out);
    } catch (err) {
      (window.uiModule?.showError || window.uiModule?.showToast)?.(errorText(err, 'The drawing was not saved'));
      busy = false;
      btn.disabled = false;
    }
  });
  return dlg.done;
}

/** An embedded .svg: when it is a draw pad drawing, an "Edit drawing" corner button calling onEdit(svgText). */
export async function markDrawing(box, url, onEdit) {
  let text = '';
  try {
    const res = await fetch(url, { credentials: 'same-origin' });
    if (!res.ok) return;
    text = await res.text();
  } catch (_) { return; }
  if ((!drawingOps(text) && !drawingPng(text)) || !box.isConnected || box.querySelector(':scope > .cm-vdraw-edit')) return;
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'cm-vzoom cm-vdraw-edit';
  b.title = 'Edit drawing';
  b.setAttribute('aria-label', 'Edit drawing');
  b.innerHTML = EDIT_ICON;
  b.addEventListener('mousedown', (e) => { e.preventDefault(); e.stopPropagation(); });
  b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); onEdit(text); });
  box.appendChild(b);
}
