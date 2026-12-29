import { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { safeUrl } from '../ui/widgets/safeUrl.js';
import Storage from '../ui/boot/storage.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';

const API_BASE = window.location.origin;

const _safeSignatureDataUrl = (raw) => safeUrl(raw, { allow: ['data:image/png'] });

let _lastUsed = null;
export function getLastUsed() { return _lastUsed; }
export function setLastUsed(sig) { _lastUsed = sig || null; }

class SmoothPad {
  constructor(canvas, opts = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.minWidth = opts.minWidth ?? 1.0;
    this.maxWidth = opts.maxWidth ?? 3.0;
    this.color = opts.color ?? '#111';
    this.bgColor = opts.bgColor ?? '#fff';
    this.minDistance = opts.minDistance ?? 5.0;
    this.emaAlpha = opts.emaAlpha ?? 0.15;
    this.chaikinIters = opts.chaikinIters ?? 4;
    this.tension = opts.tension ?? 0.35;
    this._strokes = [];
    this._current = null;
    this._currentSmoothed = null;
    this._isEmpty = true;
    this._wirePointer();
    this.clear();
  }

  _wirePointer() {
    const c = this.canvas;
    c.style.touchAction = 'none';
    c.addEventListener('pointerdown', (e) => this._onDown(e));
    c.addEventListener('pointermove', (e) => this._onMove(e));
    c.addEventListener('pointerup',   (e) => this._onUp(e));
    c.addEventListener('pointercancel', (e) => this._onUp(e));
    c.addEventListener('pointerleave', (e) => this._onUp(e));
  }

  _toLocal(e) {
    const r = this.canvas.getBoundingClientRect();
    const sx = this.canvas.width / r.width;
    const sy = this.canvas.height / r.height;
    return {
      x: (e.clientX - r.left) * sx,
      y: (e.clientY - r.top) * sy,
      t: performance.now(),
      p: e.pressure && e.pressure > 0 ? e.pressure : 0.5,
    };
  }

  _onDown(e) {
    e.preventDefault();
    this.canvas.setPointerCapture(e.pointerId);
    const raw = this._toLocal(e);
    this._current = { points: [raw] };
    this._currentSmoothed = { ...raw };
    this._strokes.push(this._current);
    this._isEmpty = false;
  }

  _onMove(e) {
    if (!this._current) return;
    e.preventDefault();
    const raw = this._toLocal(e);
    const pts = this._current.points;
    const last = pts[pts.length - 1];
    if (Math.hypot(raw.x - last.x, raw.y - last.y) < this.minDistance) return;
    const a = this.emaAlpha;
    const sm = this._currentSmoothed;
    const smoothed = {
      x: sm.x + a * (raw.x - sm.x),
      y: sm.y + a * (raw.y - sm.y),
      t: raw.t,
      p: sm.p + a * (raw.p - sm.p),
    };
    this._currentSmoothed = smoothed;
    pts.push(smoothed);
    if (pts.length >= 3) {
      this._drawSegment(pts[pts.length - 3], pts[pts.length - 2], pts[pts.length - 1]);
    } else if (pts.length === 2) {
      const [a0, b0] = pts;
      this._strokeLine(a0, b0, this._widthBetween(a0, b0));
    }
  }

  _onUp(e) {
    if (!this._current) return;
    try { this.canvas.releasePointerCapture(e.pointerId); } catch (_) {}
    const stroke = this._current;
    this._current = null;
    this._currentSmoothed = null;
    if (stroke && stroke.points.length >= 2) {
      this._repaintAll();
    }
  }

  _repaintAll() {
    const ctx = this.ctx;
    ctx.fillStyle = this.bgColor;
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    for (const stroke of this._strokes) {
      this._drawStrokeSmooth(stroke.points);
    }
  }

  _chaikinPass(pts) {
    if (pts.length < 3) return pts;
    const out = [pts[0]];
    for (let i = 0; i < pts.length - 1; i++) {
      const a = pts[i], b = pts[i + 1];
      out.push({
        x: a.x * 0.75 + b.x * 0.25,
        y: a.y * 0.75 + b.y * 0.25,
        t: a.t, p: (a.p + b.p) / 2,
      });
      out.push({
        x: a.x * 0.25 + b.x * 0.75,
        y: a.y * 0.25 + b.y * 0.75,
        t: b.t, p: (a.p + b.p) / 2,
      });
    }
    out.push(pts[pts.length - 1]);
    return out;
  }

  _drawStrokeSmooth(pts) {
    if (!pts || pts.length < 2) return;
    if (pts.length === 2) {
      this._strokeLine(pts[0], pts[1], this._widthBetween(pts[0], pts[1]));
      return;
    }
    let smoothed = pts;
    for (let i = 0; i < this.chaikinIters; i++) {
      smoothed = this._chaikinPass(smoothed);
    }
    const ctx = this.ctx;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.strokeStyle = this.color;
    const t = clamp(this.tension, 0.05, 1);
    const padded = [smoothed[0], ...smoothed, smoothed[smoothed.length - 1]];
    for (let i = 1; i < padded.length - 2; i++) {
      const p0 = padded[i - 1];
      const p1 = padded[i];
      const p2 = padded[i + 1];
      const p3 = padded[i + 2];
      const c1 = {
        x: p1.x + ((p2.x - p0.x) / 6) * t * 3,
        y: p1.y + ((p2.y - p0.y) / 6) * t * 3,
      };
      const c2 = {
        x: p2.x - ((p3.x - p1.x) / 6) * t * 3,
        y: p2.y - ((p3.y - p1.y) / 6) * t * 3,
      };
      const w = this._widthBetween(p1, p2);
      ctx.lineWidth = w;
      ctx.beginPath();
      ctx.moveTo(p1.x, p1.y);
      ctx.bezierCurveTo(c1.x, c1.y, c2.x, c2.y, p2.x, p2.y);
      ctx.stroke();
    }
  }

  _widthBetween(a, b) {
    const dt = Math.max(1, b.t - a.t);
    const dist = Math.hypot(b.x - a.x, b.y - a.y);
    const v = dist / dt;
    const k = 1 / (1 + v * 4);
    let w = this.minWidth + (this.maxWidth - this.minWidth) * k;
    const pAvg = (a.p + b.p) / 2;
    w *= 0.6 + 0.8 * pAvg;
    return clamp(w, this.minWidth * 0.8, this.maxWidth * 1.2);
  }

  _strokeLine(a, b, width) {
    const ctx = this.ctx;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.strokeStyle = this.color;
    ctx.lineWidth = width;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
  }

  _drawSegment(p0, p1, p2) {
    const m1 = { x: (p0.x + p1.x) / 2, y: (p0.y + p1.y) / 2 };
    const m2 = { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 };
    const w = this._widthBetween(p1, p2);
    const ctx = this.ctx;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.strokeStyle = this.color;
    ctx.lineWidth = w;
    ctx.beginPath();
    ctx.moveTo(m1.x, m1.y);
    ctx.quadraticCurveTo(p1.x, p1.y, m2.x, m2.y);
    ctx.stroke();
  }

  clear() {
    const ctx = this.ctx;
    ctx.save();
    ctx.fillStyle = this.bgColor;
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.restore();
    this._strokes = [];
    this._current = null;
    this._isEmpty = true;
  }

  undo() {
    if (!this._strokes.length) return;
    this._strokes.pop();
    this._repaintAll();
    this._isEmpty = this._strokes.length === 0;
  }

  isEmpty() { return this._isEmpty; }

  toTrimmedDataUrl(padding = 4) {
    const cw = this.canvas.width;
    const ch = this.canvas.height;
    const ctx = this.ctx;
    const data = ctx.getImageData(0, 0, cw, ch).data;
    let minX = cw, minY = ch, maxX = -1, maxY = -1;
    for (let y = 0; y < ch; y++) {
      for (let x = 0; x < cw; x++) {
        const i = (y * cw + x) * 4;
        if (data[i] < 250 || data[i + 1] < 250 || data[i + 2] < 250) {
          if (x < minX) minX = x;
          if (x > maxX) maxX = x;
          if (y < minY) minY = y;
          if (y > maxY) maxY = y;
        }
      }
    }
    if (maxX < 0) {
      return { dataUrl: this.canvas.toDataURL('image/png'), width: cw, height: ch };
    }
    minX = Math.max(0, minX - padding);
    minY = Math.max(0, minY - padding);
    maxX = Math.min(cw - 1, maxX + padding);
    maxY = Math.min(ch - 1, maxY + padding);
    const w = maxX - minX + 1;
    const h = maxY - minY + 1;
    const off = document.createElement('canvas');
    off.width = w; off.height = h;
    const octx = off.getContext('2d');
    octx.drawImage(this.canvas, minX, minY, w, h, 0, 0, w, h);
    const id = octx.getImageData(0, 0, w, h);
    const px = id.data;
    for (let i = 0; i < px.length; i += 4) {
      if (px[i] > 245 && px[i + 1] > 245 && px[i + 2] > 245) {
        px[i + 3] = 0;
      }
    }
    octx.putImageData(id, 0, 0);
    return { dataUrl: off.toDataURL('image/png'), width: w, height: h };
  }
}

// Shared dialog: X, Escape, backdrop, Tab trap, focus back. Resolves null on dismiss.
function _dialog({ title, body, buttons = [] }) {
  const dlg = styledDialog({
    title, body, buttons, closeButton: true, portal: true,
    classes: { overlay: 'modal sig-modal-overlay', box: 'modal-content', close: 'sig-close close-btn', foot: 'modal-footer sig-modal-foot' },
  });
  dlg.box.style.width = 'min(560px,94vw)';
  if (!buttons.length) dlg.foot.remove();
  return dlg;
}

async function _listSignatures() {
  const r = await fetch(`${API_BASE}/api/signatures`);
  if (!r.ok) return [];
  const data = await r.json();
  return data.signatures || [];
}

async function _saveSignature({ dataUrl, width, height, name }) {
  return apiJson(`${API_BASE}/api/signatures`, { body: { data: dataUrl, width, height, name } });
}

async function _deleteSignature(id) {
  return (await apiJson(`${API_BASE}/api/signatures/${encodeURIComponent(id)}`, { method: 'DELETE' }))?.undo || '';
}

async function _restoreSignature(id, undo) {
  return apiJson(`${API_BASE}/api/signatures/${encodeURIComponent(id)}/restore`, { body: { undo } });
}

const SMOOTH_KEY = 'outis.signature.smoothness';
function _loadSmoothness() {
  const v = parseInt(Storage.get(SMOOTH_KEY) || '', 10);
  return Number.isFinite(v) && v >= 0 && v <= 10 ? v : 7;
}
function _saveSmoothness(v) {
  Storage.set(SMOOTH_KEY, String(v));
}
function _smoothnessToParams(v) {
  return {
    minDistance: 1.0 + v * 0.6,
    emaAlpha: Math.max(0.05, 0.6 - v * 0.055),
    chaikinIters: Math.round(v * 0.6),
  };
}
function _applySmoothness(pad, v) {
  const p = _smoothnessToParams(v);
  pad.minDistance = p.minDistance;
  pad.emaAlpha = p.emaAlpha;
  pad.chaikinIters = p.chaikinIters;
  pad._repaintAll();
}

// ── capture: open the drawing modal, save on confirm ────────────
export function capture(opts = {}) {
  return new Promise((resolve) => {
    const initialSmooth = _loadSmoothness();
    const spacer = document.createElement('span');
    spacer.style.flex = '1';
    const dlg = _dialog({
      title: 'Draw your signature',
      body: `
          <canvas class="sig-canvas" width="900" height="280" data-no-swipe-dismiss></canvas>
          <div style="margin-top:10px;display:flex;align-items:center;gap:10px;font-size:0.78rem;">
            <label for="sig-smoothness" style="white-space:nowrap;opacity:max(0.8, var(--dim-min));">Smoothness</label>
            <input id="sig-smoothness" class="sig-smoothness preset-range" type="range" min="0" max="10" step="1" value="${initialSmooth}" style="flex:1;">
            <span class="sig-smoothness-val" style="width:18px;text-align:right;font-variant-numeric:tabular-nums;opacity:max(0.7, var(--dim-min));">${initialSmooth}</span>
          </div>
          <input class="sig-name" type="text" placeholder="Name (optional, e.g. 'Full' or 'Initials')" style="margin-top:10px;">`,
      buttons: [
        { label: 'Clear', className: 'sig-clear', onClick: () => { pad.clear(); refreshSaveBtn(); } },
        { label: 'Undo', className: 'sig-undo', onClick: () => { pad.undo(); refreshSaveBtn(); } },
        { label: 'Cancel', className: 'sig-cancel', value: null },
        { label: 'Save', className: 'sig-save', kind: 'primary', disabled: true, onClick: () => save() },
      ],
    });
    dlg.foot.style.cssText = 'display:flex;gap:8px;justify-content:flex-end;padding-top:8px;border-top:1px solid var(--border);margin-top:6px;';
    dlg.foot.insertBefore(spacer, dlg.foot.querySelector('.sig-cancel'));
    dlg.done.then(resolve);
    const box = dlg.box;

    const canvas = box.querySelector('.sig-canvas');
    const pad = new SmoothPad(canvas, _smoothnessToParams(initialSmooth));
    const slider = box.querySelector('.sig-smoothness');
    const sliderVal = box.querySelector('.sig-smoothness-val');
    slider.addEventListener('input', () => {
      const v = parseInt(slider.value, 10);
      sliderVal.textContent = String(v);
      _saveSmoothness(v);
      _applySmoothness(pad, v);
    });
    const saveBtn = box.querySelector('.sig-save');
    const nameInput = box.querySelector('.sig-name');

    const refreshSaveBtn = () => { saveBtn.disabled = pad.isEmpty(); };
    canvas.addEventListener('pointerup', refreshSaveBtn);
    canvas.addEventListener('pointerleave', refreshSaveBtn);
    canvas.addEventListener('pointercancel', refreshSaveBtn);

    const save = async () => {
      saveBtn.disabled = true;
      try {
        const trimmed = pad.toTrimmedDataUrl();
        const sig = await _saveSignature({
          dataUrl: trimmed.dataUrl,
          width: trimmed.width,
          height: trimmed.height,
          name: (nameInput.value || '').trim() || 'Signature',
        });
        const out = {
          id: sig.id,
          dataUrl: sig.data_url,
          width: sig.width,
          height: sig.height,
          name: sig.name,
        };
        setLastUsed(out);
        dlg.close(out);
      } catch (e) {
        window.uiModule?.showError?.('Failed to save signature: ' + e.message);
        saveBtn.disabled = false;
      }
    };
  });
}

// ── pick: show saved signatures + new tile ──────────────────────
export function pick(opts = {}) {
  return new Promise(async (resolve) => {
    const sigs = await _listSignatures();
    const tiles = sigs.map((s) => {
      const dataUrl = _safeSignatureDataUrl(s.data_url);
      if (!dataUrl) return '';
      return `
      <div class="sig-tile" data-id="${_esc(s.id)}">
        <img src="${_esc(dataUrl)}"/>
        <div style="margin-top:4px;font-size:0.72rem;color:var(--fg);opacity:max(0.85, var(--dim-min));text-align:center;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${_esc(s.name || '')}</div>
        <button class="sig-tile-del" data-id="${_esc(s.id)}" title="Delete">${CLOSE_ICON}</button>
      </div>
    `;
    }).join('');

    const dlg = _dialog({
      title: 'Choose a signature',
      body: `
          <button class="sig-new-tile confirm-btn confirm-btn-primary" style="width:100%;margin-bottom:12px;padding:8px;">+ Draw new signature</button>
          ${tiles ? `<div style="display:grid;grid-template-columns:repeat(3, 1fr);gap:10px;">${tiles}</div>` : '<div style="opacity:max(0.6, var(--dim-min));font-size:0.8rem;text-align:center;padding:8px 0;">No saved signatures yet — draw one above.</div>'}`,
    });
    const box = dlg.box;
    let drawing = false;
    dlg.done.then((v) => { if (!drawing) resolve(v); });

    box.querySelectorAll('.sig-tile').forEach((tile) => {
      tile.addEventListener('click', (e) => {
        if (e.target.classList.contains('sig-tile-del')) return;
        const id = tile.dataset.id;
        const s = sigs.find((x) => x.id === id);
        if (s) {
          const dataUrl = _safeSignatureDataUrl(s.data_url);
          if (!dataUrl) return;
          const out = { id: s.id, dataUrl, width: s.width, height: s.height, name: s.name };
          setLastUsed(out);
          dlg.close(out);
        }
      });
    });
    box.querySelectorAll('.sig-tile-del').forEach((btn) => {
      btn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const id = btn.dataset.id;
        const s = sigs.find((x) => x.id === id);
        const ui = window.uiModule;
        let undo = '';
        try {
          undo = await _deleteSignature(id);
        } catch (err) {
          ui?.showError?.(`Could not delete the signature: ${err.message || err}`);
          return;
        }
        const tile = btn.closest('.sig-tile');
        const parent = tile?.parentNode;
        const next = tile?.nextSibling;
        tile?.remove();
        const wasLast = getLastUsed()?.id === id;
        if (wasLast) setLastUsed(null);
        const dataUrl = s ? _safeSignatureDataUrl(s.data_url) : null;
        if (!undo || !dataUrl) { ui?.showToast?.('Signature deleted'); return; }
        ui?.undoToastFor?.('Signature deleted', async () => {
            try {
              await _restoreSignature(id, undo);
              if (wasLast) setLastUsed({ id, dataUrl, width: s.width, height: s.height, name: s.name });
              if (tile && dlg.isOpen() && parent?.isConnected) parent.insertBefore(tile, next?.parentNode === parent ? next : null);
              ui?.showToast?.('Restored');
            } catch (err) { ui?.showError?.(`Could not restore the signature: ${err.message || err}`); }
          });
      });
    });
    box.querySelector('.sig-new-tile').onclick = async () => {
      drawing = true;
      dlg.close(null);
      const created = await capture(opts);
      if (created) setLastUsed(created);
      resolve(created);
    };
  });
}

export default { capture, pick, getLastUsed, setLastUsed };
