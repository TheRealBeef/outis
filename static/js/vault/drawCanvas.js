/** Drawing canvas and its tools (vault/drawPad.js). */

import { attachColorPicker } from '../ui/theme/colorPicker.js?v=20261027b9';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { icon } from '../ui/widgets/icons.js';
import { safeUrl, IMAGE_OR_PATH } from '../ui/widgets/safeUrl.js';

export function _buildDrawHtml() {
  return `
    <div class="note-form-draw-wrap">
      <canvas class="note-form-canvas" width="600" height="320"></canvas>
      <div class="note-form-draw-toolbar">
        <input type="color" class="note-form-draw-color" title="Stroke colour" value="#222222" />
        <label class="note-form-draw-tool note-form-draw-size-wrap" title="Stroke size">
          <input type="range" class="note-form-draw-size" min="1" max="24" value="3" />
        </label>
        <div class="note-form-draw-be" role="group">
          <button type="button" class="note-form-draw-be-btn note-form-draw-brush active" data-mode="pen" title="Brush">
            ${icon('brush', { size: 20 })}
          </button>
          <button type="button" class="note-form-draw-be-btn note-form-draw-eraser" data-mode="eraser" title="Eraser">
            ${icon('eraser', { size: 22 })}
          </button>
        </div>
        <button type="button" class="note-form-draw-undo" title="Undo" aria-label="Undo">
          ${icon('undo-2', { size: 20 })}
        </button>
        <button type="button" class="note-form-draw-text" title="Add text — click to cycle size" aria-label="Add text">T<span class="note-form-draw-text-badge"></span></button>
        <button type="button" class="note-form-draw-line" title="Line — click to cycle size">
          ${icon('slash', { size: 20 })}
          <span class="note-form-draw-shape-badge"></span>
        </button>
        <button type="button" class="note-form-draw-circle" title="Circle — click to cycle size">
          ${icon('circle', { size: 20 })}
          <span class="note-form-draw-shape-badge"></span>
        </button>
      </div>
    </div>
  `;
}

export function _wireCanvas(container, initialImageUrl, opts = {}) {
  const canvas = container.querySelector('.note-form-canvas');
  if (!canvas) return;
  const resolveThemeColor = (expression, fallback) => {
    const probe = document.createElement('span');
    probe.style.color = expression;
    probe.style.position = 'fixed';
    probe.style.visibility = 'hidden';
    document.body.appendChild(probe);
    const resolved = getComputedStyle(probe).color || fallback;
    probe.remove();
    return resolved;
  };
  const colorToHex = (color, fallback) => {
    try {
      const probe = document.createElement('canvas');
      probe.width = probe.height = 1;
      const probeCtx = probe.getContext('2d');
      probeCtx.fillStyle = color;
      probeCtx.fillRect(0, 0, 1, 1);
      const [r, g, b] = probeCtx.getImageData(0, 0, 1, 1).data;
      return `#${[r, g, b].map(v => v.toString(16).padStart(2, '0')).join('')}`;
    } catch { return fallback; }
  };
  const surfaceColor = resolveThemeColor('var(--panel, var(--bg))', '#282c34');
  const surfaceColorHex = colorToHex(surfaceColor, '#282c34');
  const highlightColor = colorToHex(
    resolveThemeColor('var(--accent)', '#e06c75'),
    '#e06c75',
  );
  const colorInput = container.querySelector('.note-form-draw-color');
  if (colorInput) colorInput.value = highlightColor;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const cssW = canvas.width;
  const cssH = canvas.height;
  canvas.style.width = '100%';
  canvas.style.maxWidth = cssW + 'px';
  canvas.style.height = 'auto';
  canvas.style.aspectRatio = cssW + ' / ' + cssH;
  canvas.width = cssW * dpr;
  canvas.height = cssH * dpr;
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  ctx.fillStyle = surfaceColor;
  ctx.fillRect(0, 0, cssW, cssH);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  const safeInitialImageUrl = safeUrl(initialImageUrl, { allow: IMAGE_OR_PATH });
  if (safeInitialImageUrl) {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => { try { ctx.drawImage(img, 0, 0, cssW, cssH); } catch {} };
    img.src = safeInitialImageUrl;
    const wrap = container.querySelector('.note-form-draw-wrap');
    if (wrap && !wrap.querySelector('.note-form-draw-bg-rm')) {
      const rm = document.createElement('button');
      rm.type = 'button';
      rm.className = 'note-form-draw-bg-rm';
      rm.title = 'Clear photo (regular draw)';
      rm.innerHTML = CLOSE_ICON;
      rm.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        ctx.fillStyle = surfaceColor;
        ctx.fillRect(0, 0, cssW, cssH);
        canvas._bgCleared = true;
        _ops.length = 0;
        rm.remove();
      });
      wrap.appendChild(rm);
    }
  }

  if (colorInput) attachColorPicker(colorInput);
  const sizeInput = container.querySelector('.note-form-draw-size');
  const beSeg = container.querySelector('.note-form-draw-be');
  const brushBtn = container.querySelector('.note-form-draw-brush');
  const eraserBtn = container.querySelector('.note-form-draw-eraser');
  const textBtn = container.querySelector('.note-form-draw-text');
  const lineBtn = container.querySelector('.note-form-draw-line');
  const circleBtn = container.querySelector('.note-form-draw-circle');
  const undoBtn = container.querySelector('.note-form-draw-undo');
  let mode = 'pen';
  let drawing = false;
  let last = null;
  const TEXT_SIZES = { 's': 16, 'm': 26, 'l': 40 };
  const SHAPE_WIDTHS = { 's': 2, 'm': 5, 'l': 10 };
  let _shapeSnapshot = null;

  const _ops = [];
  const _opsUndo = [];
  const _r = (n) => Math.round(n * 10) / 10;
  let _curOp = null;
  let _shapeEnd = null;
  const _canvasUndoStack = [];
  const UNDO_LIMIT = 30;
  const _syncUndoButton = () => {
    const available = _canvasUndoStack.length > 0;
    undoBtn?.classList.toggle('has-undo', available);
    undoBtn?.toggleAttribute('disabled', !available);
    undoBtn?.setAttribute('aria-disabled', available ? 'false' : 'true');
  };
  const _markCanvasDirty = () => container.dispatchEvent(new Event('input', { bubbles: true }));
  const _snapshot = () => {
    try {
      const w = canvas.width, h = canvas.height;
      _canvasUndoStack.push(ctx.getImageData(0, 0, w, h));
      _opsUndo.push(_ops.length);
      if (_canvasUndoStack.length > UNDO_LIMIT) { _canvasUndoStack.shift(); _opsUndo.shift(); }
      _syncUndoButton();
    } catch {}
  };
  const _undo = () => {
    const prev = _canvasUndoStack.pop();
    if (!prev) { _syncUndoButton(); return; }
    const n = _opsUndo.pop();
    if (n !== undefined) _ops.length = Math.min(_ops.length, n);
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.putImageData(prev, 0, 0);
    ctx.restore();
    _markCanvasDirty();
    _syncUndoButton();
  };

  const _pos = (e) => {
    const r = canvas.getBoundingClientRect();
    const sx = cssW / r.width;
    const sy = cssH / r.height;
    const t = e.touches ? e.touches[0] : e;
    return { x: (t.clientX - r.left) * sx, y: (t.clientY - r.top) * sy };
  };
  const _begin = (e) => {
    if (mode.startsWith('text-')) {
      e.preventDefault?.();
      e.stopPropagation?.();
      _openTextInput(e);
      return;
    }
    _snapshot();
    last = _pos(e);
    drawing = true;
    _shapeEnd = null;
    _curOp = null;
    if (mode.startsWith('line-') || mode.startsWith('circle-')) {
      try { _shapeSnapshot = ctx.getImageData(0, 0, canvas.width, canvas.height); } catch {}
      return;
    }
    ctx.beginPath();
    ctx.moveTo(last.x, last.y);
    const erasing = mode === 'eraser';
    _curOp = { t: erasing ? 'erase' : 'pen', c: erasing ? '' : (colorInput?.value || highlightColor),
      w: Number(sizeInput?.value || 3) * (erasing ? 2.5 : 1), p: [[_r(last.x), _r(last.y)]] };
    _ops.push(_curOp);
  };

  let _activeTextInput = null;
  const _openTextInput = (e) => {
    if (_activeTextInput) { try { _activeTextInput.blur(); } catch {} }
    const r = canvas.getBoundingClientRect();
    const t = e.touches ? e.touches[0] : e;
    const px = t.clientX - r.left;
    const py = t.clientY - r.top;
    const logical = _pos(e);
    const sizeKey = mode.startsWith('text-') ? mode.slice(-1) : 'm';
    const sizeCss = TEXT_SIZES[sizeKey] || TEXT_SIZES.m;
    const wrap = container.querySelector('.note-form-draw-wrap');
    if (!wrap) return;
    if (getComputedStyle(wrap).position === 'static') wrap.style.position = 'relative';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'note-form-draw-textinput';
    input.placeholder = 'type then Enter';
    const color = colorInput?.value || '#222';
    const maxW = Math.max(120, Math.floor(r.width - px - 4));
    input.style.cssText = [
      'position:absolute',
      `left:${px}px`,
      `top:${Math.max(0, py - sizeCss * 0.7)}px`,
      `font:${sizeCss}px Arial, sans-serif`,
      `color:${color}`,
      'background:#ffffff',
      'border:2px solid var(--accent)',
      'border-radius:4px',
      'outline:none',
      'padding:2px 6px',
      'min-width:120px',
      `max-width:${maxW}px`,
      'z-index:1000',
      'box-shadow:0 2px 8px rgba(0,0,0,0.25)',
      'pointer-events:auto',
    ].join(';');
    wrap.appendChild(input);
    _activeTextInput = input;
    input.focus();
    requestAnimationFrame(() => { if (document.activeElement !== input) input.focus(); });
    let committed = false;
    const commit = () => {
      if (committed) return;
      committed = true;
      const text = input.value;
      if (_activeTextInput === input) _activeTextInput = null;
      input.remove();
      if (!text) return;
      _snapshot();
      ctx.save();
      ctx.globalCompositeOperation = 'source-over';
      ctx.fillStyle = color;
      const sx = cssW / r.width;
      const logicalSize = sizeCss * sx;
      ctx.font = `${logicalSize}px sans-serif`;
      ctx.textBaseline = 'top';
      ctx.fillText(text, logical.x, logical.y - logicalSize * 0.7);
      ctx.restore();
      _ops.push({ t: 'text', c: color, s: _r(logicalSize), x: _r(logical.x), y: _r(logical.y - logicalSize * 0.7), text });
      _markCanvasDirty();
    };
    input.addEventListener('blur', commit);
    input.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }
      else if (ev.key === 'Escape') { input.value = ''; input.blur(); }
    });
  };
  const _move = (e) => {
    if (!drawing) return;
    e.preventDefault?.();
    const p = _pos(e);
    if (mode.startsWith('line-') || mode.startsWith('circle-')) {
      if (_shapeSnapshot) {
        ctx.save();
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.putImageData(_shapeSnapshot, 0, 0);
        ctx.restore();
      }
      ctx.globalCompositeOperation = 'source-over';
      ctx.strokeStyle = colorInput?.value || '#222';
      const sizeKey = mode.slice(-1);
      ctx.lineWidth = SHAPE_WIDTHS[sizeKey] || SHAPE_WIDTHS.m;
      ctx.beginPath();
      if (mode.startsWith('line-')) {
        ctx.moveTo(last.x, last.y);
        ctx.lineTo(p.x, p.y);
      } else {
        const dx = p.x - last.x;
        const dy = p.y - last.y;
        const radius = Math.hypot(dx, dy);
        ctx.arc(last.x, last.y, radius, 0, Math.PI * 2);
      }
      ctx.stroke();
      _shapeEnd = p;
      return;
    }
    const erasing = mode === 'eraser';
    ctx.globalCompositeOperation = 'source-over';
    ctx.strokeStyle = erasing ? surfaceColor : (colorInput?.value || highlightColor);
    ctx.lineWidth = Number(sizeInput?.value || 3) * (erasing ? 2.5 : 1);
    ctx.lineTo(p.x, p.y);
    ctx.stroke();
    last = p;
    _curOp?.p.push([_r(p.x), _r(p.y)]);
  };
  const _end = () => {
    if (drawing && _shapeEnd && last && (mode.startsWith('line-') || mode.startsWith('circle-'))) {
      const c = colorInput?.value || '#222';
      const w = SHAPE_WIDTHS[mode.slice(-1)] || SHAPE_WIDTHS.m;
      if (mode.startsWith('line-')) _ops.push({ t: 'line', c, w, x1: _r(last.x), y1: _r(last.y), x2: _r(_shapeEnd.x), y2: _r(_shapeEnd.y) });
      else _ops.push({ t: 'circle', c, w, cx: _r(last.x), cy: _r(last.y), r: _r(Math.hypot(_shapeEnd.x - last.x, _shapeEnd.y - last.y)) });
    }
    _curOp = null;
    _shapeEnd = null;
    if (drawing) _markCanvasDirty();
    drawing = false; last = null; _shapeSnapshot = null;
  };

  canvas.addEventListener('mousedown', _begin);
  canvas.addEventListener('mousemove', _move);
  window.addEventListener('mouseup', _end);
  // Non-passive: text mode must preventDefault (iOS blur)
  canvas.addEventListener('touchstart', (e) => { if (mode.startsWith('text-')) e.preventDefault(); _begin(e); }, { passive: false });
  canvas.addEventListener('touchmove', _move, { passive: false });
  canvas.addEventListener('touchend', _end);
  canvas.addEventListener('touchcancel', _end);

  let _preEraseColor = null;
  const _setMode = (next) => {
    const wasEraser = mode === 'eraser';
    mode = next;
    const isEraser = next === 'eraser';
    const isPen = next === 'pen';
    const isText = next.startsWith('text-');
    if (isEraser && !wasEraser && colorInput) {
      _preEraseColor = colorInput.value;
      colorInput.value = surfaceColorHex;
    } else if (!isEraser && wasEraser && colorInput && _preEraseColor) {
      colorInput.value = _preEraseColor;
      _preEraseColor = null;
    }
    const isLine = next.startsWith('line-');
    const isCircle = next.startsWith('circle-');
    beSeg?.classList.toggle('is-eraser', isEraser);
    brushBtn?.classList.toggle('active', isPen);
    eraserBtn?.classList.toggle('active', isEraser);
    textBtn?.classList.toggle('active', isText);
    lineBtn?.classList.toggle('active', isLine);
    circleBtn?.classList.toggle('active', isCircle);
    const tBadge = textBtn?.querySelector('.note-form-draw-text-badge');
    if (tBadge) tBadge.textContent = isText ? next.slice(-1).toUpperCase() : '';
    const lBadge = lineBtn?.querySelector('.note-form-draw-shape-badge');
    if (lBadge) lBadge.textContent = isLine ? next.slice(-1).toUpperCase() : '';
    const cBadge = circleBtn?.querySelector('.note-form-draw-shape-badge');
    if (cBadge) cBadge.textContent = isCircle ? next.slice(-1).toUpperCase() : '';
    const _sz = next.slice(-1);
    [textBtn, lineBtn, circleBtn].forEach(b => b?.classList.remove('size-s', 'size-m', 'size-l'));
    if (isText && /[sml]/.test(_sz)) textBtn?.classList.add('size-' + _sz);
    if (isLine && /[sml]/.test(_sz)) lineBtn?.classList.add('size-' + _sz);
    if (isCircle && /[sml]/.test(_sz)) circleBtn?.classList.add('size-' + _sz);
    canvas.style.cursor = isText ? 'text' : 'crosshair';
  };
  brushBtn?.addEventListener('click', () => _setMode('pen'));
  eraserBtn?.addEventListener('click', () => _setMode('eraser'));
  const _cycle = (prefix) => {
    const seq = ['s', 'm', 'l'];
    if (!mode.startsWith(prefix)) return prefix + 's';
    const cur = mode.slice(-1);
    const next = seq[seq.indexOf(cur) + 1];
    return next ? prefix + next : 'pen';
  };
  textBtn?.addEventListener('click', () => _setMode(_cycle('text-')));
  lineBtn?.addEventListener('click', () => _setMode(_cycle('line-')));
  circleBtn?.addEventListener('click', () => _setMode(_cycle('circle-')));
  undoBtn?.addEventListener('click', () => _undo());
  _syncUndoButton();

  const _drawOp = (op) => {
    ctx.save();
    ctx.globalCompositeOperation = 'source-over';
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    const col = op.t === 'erase' ? surfaceColor : op.c;
    ctx.strokeStyle = col;
    ctx.fillStyle = col;
    ctx.lineWidth = op.w || 3;
    ctx.beginPath();
    if (op.t === 'pen' || op.t === 'erase') {
      const pts = op.p || [];
      if (pts.length) { ctx.moveTo(pts[0][0], pts[0][1]); for (const [x, y] of pts.slice(1)) ctx.lineTo(x, y); if (pts.length === 1) ctx.lineTo(pts[0][0], pts[0][1]); }
      ctx.stroke();
    } else if (op.t === 'line') { ctx.moveTo(op.x1, op.y1); ctx.lineTo(op.x2, op.y2); ctx.stroke(); }
    else if (op.t === 'circle') { ctx.arc(op.cx, op.cy, op.r, 0, Math.PI * 2); ctx.stroke(); }
    else if (op.t === 'text') { ctx.font = `${op.s}px sans-serif`; ctx.textBaseline = 'top'; ctx.fillText(op.text, op.x, op.y); }
    ctx.restore();
  };
  for (const op of (Array.isArray(opts.ops) ? opts.ops : [])) { _ops.push(op); _drawOp(op); }
  canvas._cssW = cssW;
  canvas._cssH = cssH;
  canvas._ops = _ops;
  return canvas;
}
