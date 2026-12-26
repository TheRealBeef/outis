import { clamp } from '../ui/widgets/placement.js';


export const NOTE_MAX = 300;
export const ITEMS_MAX = 8;
const PARTS_MAX = 6;
const PROBE_GRID = 24;
const ITEM_MIN_SHARE = 0.01;
const TIP_SHARE = 0.015, TIP_MIN_PX = 6;
const DETAIL_PAD = 0.15;
const DETAIL_TIP_SHARE = 0.2;
const DETAIL_TARGET_PX = 768, DETAIL_MAX_SCALE = 4, DETAIL_MAX_PX = 1024;
export const IMAGES_MAX = 8;

const r2 = (n) => Math.round(Number(n) * 100) / 100;

/** Seconds as "5.20 s". */
export function secs(t) { return `${(Number(t) || 0).toFixed(2)} s`; }

/** Normalised box from two corners, clamped into w x h; null when smaller than 2 px. */
export function boxFrom(x0, y0, x1, y1, w, h) {
  const cl = (v, hi) => clamp(v, 0, hi);
  const ax = cl(Math.min(x0, x1), w), ay = cl(Math.min(y0, y1), h);
  const bx = cl(Math.max(x0, x1), w), by = cl(Math.max(y0, y1), h);
  if (bx - ax < 2 || by - ay < 2) return null;
  return [Math.round(ax), Math.round(ay), Math.round(bx - ax), Math.round(by - ay)];
}

/** The `point` reference {kind, id, label}: id = compact JSON the server reads (refs.py, point_ref.py). */
export function pointRef({ source = '', name = '', time = null, frame = null, fps = null, width, height,
  box = null, arrow = null, note = '', image = '', items = null, detail = null, dropped = false }) {
  const data = { src: String(source || ''), name: String(name || '').slice(0, 120) };
  if (time !== null && time !== undefined) data.t = r2(time);
  if (Number.isInteger(frame)) data.f = frame;
  if (fps) data.fps = r2(fps);
  data.size = [Math.round(width), Math.round(height)];
  if (box) data.box = box.map(Math.round);
  if (arrow) data.arrow = arrow.map(Math.round);
  const n = String(note || '').replace(/\s+/g, ' ').trim().slice(0, NOTE_MAX);
  if (n) data.note = n;
  if (image) data.img = image;
  if (items && items.length) data.items = items.slice(0, ITEMS_MAX).map(it => [it.id, Math.round(it.share * 100), it.parts]);
  if (detail) data.det = [detail.name, ...detail.rect, detail.scale];
  if (dropped) data.det_left = 1;
  const what = data.t !== undefined ? `Frame ${secs(data.t)}` : 'Image';
  const label = n ? `${what}: ${n}` : `${what} of ${data.name || 'media'}`;
  return { kind: 'point', id: JSON.stringify(data), label: label.slice(0, 200) };
}

function _accent() {
  const v = getComputedStyle(document.documentElement).getPropertyValue('--red').trim();
  return v || 'red';
}

/** Draw the marks onto a canvas holding the frame at natural size. */
export function drawMarks(canvas, { box = null, arrow = null } = {}) {
  const ctx = canvas.getContext('2d');
  const lw = Math.max(2, Math.round(Math.max(canvas.width, canvas.height) / 320));
  ctx.save();
  ctx.strokeStyle = _accent();
  ctx.fillStyle = ctx.strokeStyle;
  ctx.lineWidth = lw;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  if (box) ctx.strokeRect(box[0], box[1], box[2], box[3]);
  if (arrow) {
    const [x1, y1, x2, y2] = arrow;
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    const a = Math.atan2(y2 - y1, x2 - x1), head = lw * 5;
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - head * Math.cos(a - 0.45), y2 - head * Math.sin(a - 0.45));
    ctx.lineTo(x2 - head * Math.cos(a + 0.45), y2 - head * Math.sin(a + 0.45));
    ctx.closePath(); ctx.fill();
  }
  ctx.restore();
  return canvas;
}

/** Area the drawn items are read from: the box, else a small square round the arrow tip; null = none. */
export function probeRect({ box = null, arrow = null, width, height }) {
  if (box) return { rect: box, where: 'box' };
  if (!arrow) return null;
  const r = Math.max(TIP_MIN_PX, Math.round(Math.max(width, height) * TIP_SHARE));
  const x = clamp(arrow[2] - r, 0, width), y = clamp(arrow[3] - r, 0, height);
  return { rect: [x, y, Math.min(width, arrow[2] + r) - x, Math.min(height, arrow[3] + r) - y], where: 'tip' };
}

function _part(p) {
  return String(p || '').replace(/(-(line|m|z\d+))+$/, '');
}

/** Drawn items (data-outis-id) visible in `rect` [x, y, w, h] of a paused, baked SVG frame document whose
 *  viewport is the media's own pixels: front-most first (paint order), each with the share of the rect it covers
 *  (hit tests on a grid; hidden twins, opacity ~0, display / visibility off left out) and the parts hit. */
export function itemsUnder(doc, rect, { cap = ITEMS_MAX, grid = PROBE_GRID } = {}) {
  const view = doc.defaultView;
  const alpha = new Map();
  const shown = (el) => {
    if (!el || el.nodeType !== 1 || el.localName === 'body' || el.localName === 'html') return 1;
    if (alpha.has(el)) return alpha.get(el);
    const cs = view.getComputedStyle(el);
    let a = (cs.display === 'none' || cs.visibility !== 'visible') ? 0 : parseFloat(cs.opacity);
    if (!Number.isFinite(a)) a = 1;
    if (a > 0) a *= shown(el.parentElement);
    alpha.set(el, a);
    return a;
  };
  const [x, y, w, h] = rect;
  const n = Math.max(2, Math.min(grid, Math.round(Math.max(w, h) / 2)));
  const hits = new Map();
  let total = 0;
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < n; j++) {
      const px = x + (i + 0.5) * w / n, py = y + (j + 0.5) * h / n;
      total += 1;
      const seen = new Set();
      for (const el of doc.elementsFromPoint(px, py)) {
        const owner = el.closest?.('[data-outis-id]');
        if (!owner || shown(el) < 0.05) continue;
        const id = owner.getAttribute('data-outis-id');
        let rec = hits.get(id);
        if (!rec) { rec = { count: 0, parts: new Set(), front: owner }; hits.set(id, rec); }
        const part = _part(el.closest('[data-part]')?.getAttribute('data-part'));
        if (part && owner.contains(el.closest('[data-part]'))) rec.parts.add(part);
        if (rec.front !== owner && (rec.front.compareDocumentPosition(owner) & Node.DOCUMENT_POSITION_FOLLOWING)) rec.front = owner;
        if (!seen.has(id)) { seen.add(id); rec.count += 1; }
      }
    }
  }
  const out = [...hits.entries()].filter(([, r]) => r.count >= total * ITEM_MIN_SHARE).map(([id, r]) => ({ id, share: r.count / total, parts: [...r.parts].slice(0, PARTS_MAX), front: r.front }));
  out.sort((a, b) => (a.front === b.front ? b.share - a.share
    : (a.front.compareDocumentPosition(b.front) & Node.DOCUMENT_POSITION_FOLLOWING ? 1 : -1)));
  return out.slice(0, cap).map(({ id, share, parts }) => ({ id, share: Math.round(share * 100) / 100, parts }));
}

/** Detail crop of a point: the box padded DETAIL_PAD each side (or a square round the arrow tip), clamped to the
 *  frame; `scale` > 1 when small (long side towards DETAIL_TARGET_PX, at most DETAIL_MAX_SCALE x and
 *  DETAIL_MAX_PX); null without marks. rect = [x, y, w, h] in media pixels. */
export function detailRect({ box = null, arrow = null, width, height }) {
  let x0, y0, x1, y1;
  if (box) {
    const px = box[2] * DETAIL_PAD, py = box[3] * DETAIL_PAD;
    [x0, y0, x1, y1] = [box[0] - px, box[1] - py, box[0] + box[2] + px, box[1] + box[3] + py];
  } else if (arrow) {
    const half = Math.max(TIP_MIN_PX, Math.min(width, height) * DETAIL_TIP_SHARE / 2);
    [x0, y0, x1, y1] = [arrow[2] - half, arrow[3] - half, arrow[2] + half, arrow[3] + half];
  } else return null;
  x0 = Math.round(clamp(x0, 0, width)); y0 = Math.round(clamp(y0, 0, height));
  x1 = Math.round(clamp(x1, 0, width)); y1 = Math.round(clamp(y1, 0, height));
  const w = x1 - x0, h = y1 - y0;
  if (w < 2 || h < 2) return null;
  const long = Math.max(w, h);
  const want = clamp(DETAIL_TARGET_PX / long, 1, DETAIL_MAX_SCALE);
  const scale = Math.max(1, Math.min(want, DETAIL_MAX_PX / long));
  return { rect: [x0, y0, w, h], scale: Math.round(scale * 100) / 100 };
}

function _detailCanvas(frame, det, marks) {
  const [x, y, w, h] = det.rect;
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w * det.scale));
  c.height = Math.max(1, Math.round(h * det.scale));
  const ctx = c.getContext('2d');
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(frame, x, y, w, h, 0, 0, c.width, c.height);
  const k = det.scale, sh = (v, o) => (v - o) * k;
  const box = marks.box ? [sh(marks.box[0], x), sh(marks.box[1], y), marks.box[2] * k, marks.box[3] * k] : null;
  const arrow = marks.arrow ? [sh(marks.arrow[0], x), sh(marks.arrow[1], y), sh(marks.arrow[2], x), sh(marks.arrow[3], y)] : null;
  return drawMarks(c, { box, arrow });
}

function _png(canvas) {
  return new Promise((resolve, reject) => canvas.toBlob(b => (b ? resolve(b) : reject(new Error('no PNG'))), 'image/png'));
}

/** File name of a pointed-out frame. */
export function pointFileName(name, time, n = 1) {
  const slug = String(name || 'media').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'media';
  const at = time === null || time === undefined ? '' : `-${(Number(time) || 0).toFixed(2).replace('.', '_')}s`;
  return `point-${slug}${at}-${n}.png`;
}

/** {file, detail, ref, refAlone} for the current frame of `driver` with `marks` and `note`: the marked frame,
 *  its detail crop (null without marks) and the reference with / without the crop. SVG frames also list the
 *  drawn items under the box (itemsUnder). */
export async function composePoint(driver, item, { box = null, arrow = null, note = '', n = 1 } = {}) {
  const W = driver.width, H = driver.height;
  const probe = driver.kind === 'svg' ? probeRect({ box, arrow, width: W, height: H }) : null;
  const canvas = await driver.grab(probe ? { probe: (doc) => itemsUnder(doc, probe.rect) } : {});
  const det = detailRect({ box, arrow, width: W, height: H });
  const detCanvas = det ? _detailCanvas(canvas, det, { box, arrow }) : null;
  drawMarks(canvas, { box, arrow });
  const timed = driver.duration > 0;
  const time = timed ? driver.time : null;
  const frame = timed && driver.frames ? driver.frameAt(driver.time) + 1 : null;
  const image = pointFileName(item.name, time, n);
  const file = new File([await _png(canvas)], image, { type: 'image/png', lastModified: Date.now() });
  let detail = null;
  if (detCanvas) {
    const name = image.replace(/\.png$/, '-detail.png');
    detail = new File([await _png(detCanvas)], name, { type: 'image/png', lastModified: Date.now() });
  }
  const base = { source: item.source, name: item.name, time, frame, fps: driver.frames ? driver.fps : null,
    width: W, height: H, box, arrow, note, image, items: canvas.probed || null };
  const ref = pointRef({ ...base, detail: detail ? { name: detail.name, rect: det.rect, scale: det.scale } : null });
  const refAlone = pointRef({ ...base, dropped: !!detail });
  return { file, detail, ref, refAlone };
}

/** Put a point in the open chat's composer (chip + PNGs). {ok, why: 'refs' | 'images', dropped: detail crop left
 *  out to stay within IMAGES_MAX}. */
export async function deliverPoint({ file, detail = null, ref, refAlone = null }) {
  const fh = (await import('../chat/fileHandler.js?v=20261027b9')).default;
  const refs = window.contextRefs || await import('../chat/contextRefs.js');
  const have = fh.getPendingCount();
  if (have + 1 > IMAGES_MAX) return { ok: false, why: 'images' };
  const both = !!detail && have + 2 <= IMAGES_MAX;
  if (!refs.addRef(both || !refAlone ? ref : refAlone)) return { ok: false, why: 'refs' };
  await fh.addFiles(both ? [file, detail] : [file], { skipCrop: true });
  return { ok: true, dropped: !!detail && !both };
}

/** Where points go: chat media = the open chat; elsewhere ask once per viewer (the picker), then that chat. */
export async function pointTarget(origin, remembered) {
  if (origin === 'chat') return { ok: true };
  if (remembered) return remembered;
  const { pickChat, startNewChat, openChat } = await import('../chat/picker.js');
  const pick = await pickChat({ title: 'Point out in which chat?', hint: 'The marked frame and your note go in that chat\'s message box; send them when you are ready.' });
  if (!pick) return null;
  if (pick.isNew) {
    if (!(await startNewChat())) return null;
  } else if (!pick.isCurrent) {
    await openChat(pick.id);
  }
  return { ok: true, name: pick.isNew ? 'the new chat' : pick.name };
}
