import { makeWindowResizable } from './resize.js';

const SNAP_PX = 6;
const UNSNAP_PX = 24;

export function makeWindowDraggable(modal, options = {}) {
  const content = options.content;
  const header = options.header;
  if (!content || !header) return;
  const fsClass = options.fsClass || null;
  const onEnterFullscreen = options.onEnterFullscreen || null;
  const onExitFullscreen = options.onExitFullscreen || null;
  const enableFullscreen = false;
  const onDragEnd = options.onDragEnd || null;
  const onDragStart = options.onDragStart || null;
  const skipSelector = options.skipSelector || 'button, input, select';
  const mobileSkip = (typeof options.mobileSkip === 'number') ? options.mobileSkip : 768;
  const enableTouch = options.enableTouch !== false;

  header.style.cursor = 'move';
  header.style.userSelect = 'none';

  const _inToolFullscreen = () => !!(modal && (modal.classList.contains('tool-fullscreen')
    || (modal.parentElement && modal.parentElement.classList.contains('tool-fullscreen'))));

  if (options.enableResize !== false) {
    const _isDocked = () => !!(modal && (modal.classList.contains('modal-col-docked')
      || (modal.closest && modal.closest('.modal-col-docked'))));
    makeWindowResizable(content, {
      modal,
      mobileSkip,
      minWidth: options.minWidth,
      minHeight: options.minHeight,
      isLocked: () => (fsClass && modal && modal.classList.contains(fsClass))
        || _inToolFullscreen()
        || _isDocked(),
      storageKey: options.resizeStorageKey !== undefined ? options.resizeStorageKey
        : (modal && modal.id ? 'winsize-' + modal.id
          : (content.id ? 'winsize-' + content.id : null)),
    });
  }

  header.addEventListener('dblclick', (event) => {
    if (mobileSkip > 0 && window.innerWidth <= mobileSkip) return;
    if (skipSelector && event.target.closest(skipSelector)) return;
    if (event.target.closest('button, input, select, textarea, a, [contenteditable="true"]')) return;
    if (typeof content._resetWindowGeometry !== 'function') return;
    if (!content._resetWindowGeometry()) return;
    event.preventDefault();
    event.stopPropagation();
  });

  let dragging = false;
  let startX = 0, startY = 0;
  let startLeft = 0, startTop = 0;
  let snapHint = null;
  let movedDuringDrag = false;
  const MOVE_THRESHOLD = 4;

  const _showSnapHint = (on) => {
    if (!on) {
      if (snapHint) { snapHint.remove(); snapHint = null; }
      return;
    }
    if (snapHint) return;
    snapHint = document.createElement('div');
    snapHint.className = 'modal-snap-hint';
    snapHint.style.cssText =
      'position:fixed;left:0;top:0;right:0;bottom:0;' +
      'background:color-mix(in srgb, var(--accent-primary) 12%, transparent);' +
      'border:2px dashed color-mix(in srgb, var(--accent-primary) 60%, transparent);' +
      'z-index:9998;pointer-events:none;';
    document.body.appendChild(snapHint);
  };

  const _enterFs = () => {
    if (!onEnterFullscreen) return;
    if (fsClass && modal && modal.classList.contains(fsClass)) return;
    onEnterFullscreen();
  };
  const _exitFs = (cx, cy) => {
    if (!onExitFullscreen) return;
    if (fsClass && modal && !modal.classList.contains(fsClass)) return;
    onExitFullscreen(cx, cy);
    const r = content.getBoundingClientRect();
    startX = cx; startY = cy;
    startLeft = r.left; startTop = r.top;
    _measureKeep(r);
  };

  const _isFullscreen = () => fsClass && modal && modal.classList.contains(fsClass);

  const KEEP_PX = 160;
  let keepRight = 0;
  let headerH = 0;
  const _measureKeep = (rect) => {
    const btns = header.querySelectorAll('.close-btn, .modal-close, .modal-close-btn');
    const x = btns.length ? btns[btns.length - 1].getBoundingClientRect() : null;
    keepRight = x && x.width ? Math.max(0, x.right - rect.left) : Math.min(rect.width, KEEP_PX);
    headerH = header.getBoundingClientRect().height || 32;
  };
  const _clamp = (v, lo, hi, start) => {
    if (v > hi && v > start) return Math.max(hi, start);
    if (v < lo && v < start) return Math.min(lo, start);
    return v;
  };
  const _clampedPos = (left, top) => {
    const vw = window.innerWidth, vh = window.innerHeight;
    return {
      left: _clamp(left, Math.min(0, KEEP_PX - keepRight), vw - keepRight - 4, startLeft),
      top: _clamp(top, 0, vh - headerH, startTop),
    };
  };

  const _startDrag = (cx, cy) => {
    dragging = true;
    if (modal) modal.classList.add('modal-dragging');
    try {
      content.getAnimations()
        .filter(a => a.playState !== 'finished')
        .forEach(a => a.cancel());
    } catch (_) {}
    const rect = content.getBoundingClientRect();
    if (onDragStart) {
      try { onDragStart({ rect, cx, cy }); } catch (_) {}
    }
    startX = cx; startY = cy;
    startLeft = rect.left; startTop = rect.top;
    _measureKeep(rect);
    if (_inToolFullscreen()) return;
    content.style.position = 'fixed';
    content.style.left = startLeft + 'px';
    content.style.top = startTop + 'px';
    content.style.transform = 'none';
    content.style.margin = '0';
  };

  const _onMove = (cx, cy) => {
    if (!dragging) return;
    if (_inToolFullscreen()) {
      if (Math.hypot(cx - startX, cy - startY) < 8) return;
      try { window.toolWindows?.exitFullscreenForDrag?.(modal, cx, cy); } catch (_) {}
      if (_inToolFullscreen()) return;
      const r = content.getBoundingClientRect();
      startX = cx; startY = cy;
      startLeft = r.left; startTop = r.top;
      _measureKeep(r);
      movedDuringDrag = true;
    }
    if (_isFullscreen()) {
      if (cy > UNSNAP_PX) _exitFs(cx, cy);
      return;
    }
    if (Math.abs(cx - startX) > MOVE_THRESHOLD || Math.abs(cy - startY) > MOVE_THRESHOLD) {
      movedDuringDrag = true;
    }
    const pos = _clampedPos(startLeft + cx - startX, startTop + cy - startY);
    content.style.left = pos.left + 'px';
    content.style.top = pos.top + 'px';
    const inTopBand = cy <= SNAP_PX;
    _showSnapHint(enableFullscreen && inTopBand);
  };

  const _onEnd = (cx, cy) => {
    if (!dragging) return;
    dragging = false;
    if (modal) modal.classList.remove('modal-dragging');
    _showSnapHint(false);
    if (enableFullscreen && typeof cy === 'number' && cy <= SNAP_PX) {
      _enterFs();
      return;
    }
    if (onDragEnd) {
      const r = content.getBoundingClientRect();
      try { onDragEnd({ rect: r }); } catch (_) {}
    }
  };

  header.addEventListener('mousedown', (e) => {
    if (mobileSkip > 0 && window.innerWidth <= mobileSkip) return;
    if (skipSelector && e.target.closest(skipSelector)) return;
    e.preventDefault();
    movedDuringDrag = false;
    _startDrag(e.clientX, e.clientY);
    const onMove = (ev) => _onMove(ev.clientX, ev.clientY);
    const onUp = (ev) => {
      _onEnd(ev.clientX, ev.clientY);
      document.removeEventListener('mousemove', onMove);
      document.removeEventListener('mouseup', onUp);
      if (movedDuringDrag) {
        const swallow = (clickEv) => {
          clickEv.stopPropagation();
          clickEv.preventDefault();
        };
        header.addEventListener('click', swallow, { capture: true, once: true });
        setTimeout(() => header.removeEventListener('click', swallow, { capture: true }), 50);
      }
    };
    document.addEventListener('mousemove', onMove);
    document.addEventListener('mouseup', onUp);
  });

  if (enableTouch) {
    header.addEventListener('touchstart', (e) => {
      if (mobileSkip > 0 && window.innerWidth <= mobileSkip) return;
      if (skipSelector && e.target.closest(skipSelector)) return;
      const t = e.touches[0];
      if (!t) return;
      movedDuringDrag = false;
      _startDrag(t.clientX, t.clientY);
      const onMove = (ev) => {
        const tt = ev.touches[0];
        if (tt) _onMove(tt.clientX, tt.clientY);
      };
      const onEnd = (ev) => {
        const tt = (ev.changedTouches && ev.changedTouches[0]) || null;
        _onEnd(tt ? tt.clientX : null, tt ? tt.clientY : null);
        document.removeEventListener('touchmove', onMove);
        document.removeEventListener('touchend', onEnd);
        document.removeEventListener('touchcancel', onEnd);
      };
      document.addEventListener('touchmove', onMove, { passive: true });
      document.addEventListener('touchend', onEnd);
      document.addEventListener('touchcancel', onEnd);
    }, { passive: true });
  }
}
