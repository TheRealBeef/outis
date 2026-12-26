/** Desktop window tiling: snap zones + ghost preview for dragged modals. Side edges dock beside chat
 * (dockColumns.js); placement remembered per window. Mobile (<=768px) excluded. */

import * as dockCols from './dockColumns.js?v=20261027b9';
import { isWindowShown } from './toolWindowZOrder.js';
import { dockSafeRect, freeRect, clampToFree } from './freeArea.js';

const EDGE_THRESHOLD_PX = 24;
const FRAME_SELECTOR = '.modal, .doc-editor-pane:not(.doc-host-library)';
const HEADER_SELECTOR = '.modal-header, .doc-editor-pane:not(.doc-host-library) > #doc-tab-bar';

let _ghost = null;
let _activeZone = null;
let _tracking = null;

function _isDesktop() { return window.innerWidth > 768; }

function _ensureGhost() {
  if (_ghost) return _ghost;
  _ghost = document.createElement('div');
  _ghost.id = 'tile-ghost';
  document.body.appendChild(_ghost);
  return _ghost;
}

function _hideGhost() {
  if (_ghost) _ghost.classList.remove('visible');
}

function _showGhost(rect) {
  const g = _ensureGhost();
  g.style.left = rect.left + 'px';
  g.style.top  = rect.top  + 'px';
  g.style.width  = rect.width  + 'px';
  g.style.height = rect.height + 'px';
  g.classList.add('visible');
}

function _viewportSafeRect() { return dockSafeRect(); }

function _zoneForPointer(x, y, exclude = null) {
  const safe = _viewportSafeRect();
  const W = safe.right - safe.left;
  const H = safe.bottom - safe.top;

  const area = dockCols.zoneAtPoint(x, y, exclude);
  if (area) return area;

  if (y <= safe.top + EDGE_THRESHOLD_PX)
    return { name: 'maximize', rect: { left: safe.left, top: safe.top, width: W, height: H } };

  if (x <= safe.left + EDGE_THRESHOLD_PX) return dockCols.zoneAt('left', y, exclude);
  if (x >= safe.right - EDGE_THRESHOLD_PX) return dockCols.zoneAt('right', y, exclude);
  return null;
}

function _zoneForContent(content, x, y) {
  const modal = _modalOf(content);
  const zone = _zoneForPointer(x, y, modal || null);
  if (!zone) return null;
  if (modal && modal.id === 'settings-modal' && zone.name !== 'dock-right') return null;
  if (modal && modal.id === 'theme-modal'
      && zone.name !== 'maximize') return null;
  if (modal && modal.id === 'doc-editor-pane' && zone.name === 'maximize') return null;
  return zone;
}

function _applySnap(content, rect, zoneName) {
  const _modal = _modalOf(content);
  if (zoneName === 'maximize' && _modal && typeof window !== 'undefined'
      && window.toolWindows && window.toolWindows.enterFullscreen(_modal)) return;
  const _fromRect = content.getBoundingClientRect();
  if (_modal && dockCols.isDocked(_modal)) {
    const keep = content.dataset._tilePreSnap;
    dockCols.undock(_modal, { restore: false });
    if (keep) content.dataset._tilePreSnap = keep;
  }
  if (_modal) dockCols.rememberPlacement(_modal, { kind: 'tile', zone: zoneName });

  if (!content.dataset._tilePreSnap) {
    content.dataset._tilePreSnap = JSON.stringify({
      position: 'fixed',
      left:   content.style.left || (Math.round(_fromRect.left) + 'px'),
      top:    content.style.top  || (Math.round(_fromRect.top)  + 'px'),
      width:  content.style.width,
      height: content.style.height,
      maxHeight: content.style.maxHeight,
      transform: content.style.transform,
    });
  }
  content.style.transition = 'left 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), top 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), width 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), height 0.22s cubic-bezier(0.34, 1.56, 0.64, 1)';
  // !important: inline sizes + CSS would re-center on release.
  content.style.setProperty('position', 'fixed', 'important');
  content.style.setProperty('left',   rect.left   + 'px', 'important');
  content.style.setProperty('top',    rect.top    + 'px', 'important');
  content.style.setProperty('width',  rect.width  + 'px', 'important');
  content.style.setProperty('height', rect.height + 'px', 'important');
  content.style.setProperty('max-height', rect.height + 'px', 'important');
  content.style.setProperty('margin', '0', 'important');
  content.style.setProperty('transform', 'none', 'important');
  content.dataset._tileZone = zoneName;
  setTimeout(() => { content.style.transition = ''; }, 250);
}

function _unsnap(content) {
  const zone = content.dataset._tileZone || '';
  if (zone.startsWith('dock-')) {
    const modal = _modalOf(content);
    if (modal && dockCols.undock(modal, { restore: true })) return;
  }
  const pre = content.dataset._tilePreSnap;
  if (!pre) return;
  // Clear !important props first; Object.assign can't override.
  ['position', 'left', 'top', 'width', 'height', 'max-height', 'margin', 'transform']
    .forEach(p => content.style.removeProperty(p));
  try {
    const r = JSON.parse(pre);
    Object.assign(content.style, r);
  } catch {}
  if (!content.style.position) content.style.position = 'fixed';
  delete content.dataset._tilePreSnap;
  delete content.dataset._tileZone;
}

function _findDragTarget(e) {
  const header = e.target.closest(HEADER_SELECTOR);
  if (!header) return null;
  if (e.target.closest('button, input, select, textarea, a, label, [draggable="true"]')) return null;
  const modal = header.closest(FRAME_SELECTOR);
  if (!modal) return null;
  return _contentOfFrame(modal);
}

function _contentOfFrame(frame) {
  if (!frame) return null;
  if (frame.classList && frame.classList.contains('doc-editor-pane')) return frame;
  if (frame.children) {
    for (const c of frame.children) {
      if (c.classList?.contains('modal-content')) return c;
    }
  }
  return frame.querySelector ? frame.querySelector('.modal-content') : null;
}

document.addEventListener('pointerdown', (e) => {
  if (!_isDesktop()) return;
  const content = _findDragTarget(e);
  if (!content) return;

  if (content.dataset._tileZone) {
    _tracking = { content, startX: e.clientX, startY: e.clientY, willUnsnap: true };
  } else {
    _tracking = { content, startX: e.clientX, startY: e.clientY, willUnsnap: false };
  }
});

document.addEventListener('pointermove', (e) => {
  if (!_tracking) return;
  if (!_isDesktop()) return;
  const dx = e.clientX - _tracking.startX;
  const dy = e.clientY - _tracking.startY;
  if (Math.hypot(dx, dy) < 6) return;
  _tracking.moved = true;

  if (_tracking.willUnsnap) {
    _unsnap(_tracking.content);
    _tracking.willUnsnap = false;
  }

  const zone = _zoneForContent(_tracking.content, e.clientX, e.clientY);
  if (zone) {
    _showGhost(zone.rect);
    _activeZone = zone;
  } else {
    _hideGhost();
    _activeZone = null;
  }
});

function _modalOf(content) {
  if (!content) return null;
  if (content.classList && content.classList.contains('doc-editor-pane')) return content;
  return (content.closest && content.closest(FRAME_SELECTOR)) || null;
}

function _dockIntoZone(content, zone) {
  const modal = _modalOf(content);
  if (!modal) return false;
  return dockCols.dock(modal, zone.area || zone.side, zone.index, { tab: zone.tab ?? null });
}

document.addEventListener('pointerup', () => {
  if (!_tracking) return;
  const t = _tracking;
  _tracking = null;
  _hideGhost();
  if (_activeZone && _isDesktop()) {
    if (_activeZone.name.startsWith('dock-')) _dockIntoZone(t.content, _activeZone);
    else _applySnap(t.content, _activeZone.rect, _activeZone.name);
  } else if (t.moved && _isDesktop() && !t.content.dataset._tileZone) {
    const modal = _modalOf(t.content);
    if (modal) {
      requestAnimationFrame(() => {
        const r = t.content.getBoundingClientRect();
        dockCols.rememberPlacement(modal, {
          kind: 'float',
          rect: { left: Math.round(r.left), top: Math.round(r.top), width: Math.round(r.width), height: Math.round(r.height) },
        });
      });
    }
  }
  _activeZone = null;
});

function _reclampAll(animate = false) {
  document.querySelectorAll('.modal-content[data-_tile-zone]').forEach(c => {
    const name = c.dataset._tileZone;
    if (!name) return;
    const safe = _viewportSafeRect();
    const W = safe.right - safe.left, H = safe.bottom - safe.top;
    let r;
    switch (name) {
      case 'fullscreen':
      case 'maximize':
      case 'top-half':
        c.dataset._tileZone = 'maximize';
        r = { left: safe.left, top: safe.top, width: W, height: H };
        break;
      case 'left-half':      r = { left: safe.left, top: safe.top, width: W/2, height: H }; break;
      case 'right-half':     r = { left: safe.left + W/2, top: safe.top, width: W/2, height: H }; break;
      case 'bottom-half':
        _unsnap(c);
        return;
      case 'top-left':       r = { left: safe.left, top: safe.top, width: W/2, height: H/2 }; break;
      case 'top-right':      r = { left: safe.left + W/2, top: safe.top, width: W/2, height: H/2 }; break;
      case 'bottom-left':    r = { left: safe.left, top: safe.top + H/2, width: W/2, height: H/2 }; break;
      case 'bottom-right':   r = { left: safe.left + W/2, top: safe.top + H/2, width: W/2, height: H/2 }; break;
      default: return;
    }
    if (animate) {
      c.style.transition = 'left 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), top 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), width 0.22s cubic-bezier(0.34, 1.56, 0.64, 1), height 0.22s cubic-bezier(0.34, 1.56, 0.64, 1)';
      setTimeout(() => { c.style.transition = ''; }, 250);
    }
    c.style.setProperty('left', r.left + 'px', 'important');
    c.style.setProperty('top',  r.top  + 'px', 'important');
    c.style.setProperty('width', r.width + 'px', 'important');
    c.style.setProperty('height', r.height + 'px', 'important');
    c.style.setProperty('max-height', r.height + 'px', 'important');
  });
}

let _reclampPending = false;
function _reclampAllThrottled(animate) {
  if (_reclampPending) return;
  _reclampPending = true;
  requestAnimationFrame(() => {
    try { _reclampAll(animate); } finally { _reclampPending = false; }
  });
}

window.addEventListener('resize', () => { _reclampAllThrottled(false); dockCols.relayout(); });



export function previewZoneAt(x, y, target = null) {
  if (!_isDesktop()) { _hideGhost(); _activeZone = null; return null; }
  const content = target && target.querySelector ? (_contentOfFrame(target) || target) : null;
  const zone = content ? _zoneForContent(content, x, y) : _zoneForPointer(x, y);
  if (zone) { _showGhost(zone.rect); _activeZone = zone; }
  else { _hideGhost(); _activeZone = null; }
  return zone;
}

export function clearPreview() {
  _hideGhost();
  _activeZone = null;
}

export function _zoneForPointerForTests(x, y) {
  return _zoneForPointer(x, y);
}

export function _zoneForContentForTests(content, x, y) {
  return _zoneForContent(content, x, y);
}

export function snapModalToZone(modal, zone) {
  if (!modal || !zone) return;
  const content = modal.querySelector ? (_contentOfFrame(modal) || modal) : modal;
  if (!content) return;
  if (zone.name === 'fullscreen' || zone.name === 'top-half') {
    const safe = _viewportSafeRect();
    zone = {
      name: 'maximize',
      rect: {
        left: safe.left,
        top: safe.top,
        width: safe.right - safe.left,
        height: safe.bottom - safe.top,
      },
    };
  }
  if (modal.id === 'settings-modal' && zone.name !== 'dock-right') return;
  if (zone.name && zone.name.startsWith('dock-')) {
    dockCols.dock(modal, zone.area || zone.side || zone.name.slice(5), zone.index || 0, { tab: zone.tab ?? null });
    return;
  }
  _applySnap(content, zone.rect, zone.name);
}


const _isVisible = (el) => isWindowShown(el);

function _maximizeRect() {
  const safe = _viewportSafeRect();
  return { left: safe.left, top: safe.top, width: safe.right - safe.left, height: safe.bottom - safe.top };
}

function _docBesideDockedChat(modal) {
  if (!dockCols.isChatDocked || !dockCols.isChatDocked()) return false;
  if (dockCols.dock(modal, dockCols.CENTER, 0)) return true;
  modal.classList.add('doc-windowed');
  const f = freeRect();
  const w = Math.min(760, f.width - 120), h = Math.round(f.height * 0.72);
  Object.assign(modal.style, {
    position: 'fixed', left: f.left + Math.round((f.width - w) / 2) + 'px', top: f.top + Math.round((f.height - h) / 3) + 'px',
    width: w + 'px', height: h + 'px', margin: '0', transform: 'none',
  });
  return true;
}

function _restorePlacement(modal) {
  if (!_isDesktop()) return;
  const content = _contentOfFrame(modal);
  if (!content || content.dataset._tileZone || dockCols.isDocked(modal)) return;
  let p = dockCols.placementFor(modal);
  const isDoc = modal.classList && modal.classList.contains('doc-editor-pane');
  if (!p) {
    if (isDoc) {
      if (dockCols.isChatDocked && dockCols.isChatDocked() && dockCols.dock(modal, dockCols.CENTER, 0)) return;
      if (!dockCols.dock(modal, 'right', 99) && !_docBesideDockedChat(modal)) modal.classList.remove('doc-windowed');
    } else if (dockCols.dockByDefault) {
      dockCols.dockByDefault(modal);
    }
    return;
  }
  if (p.kind === 'area') {
    if (!dockCols.redock(modal) && isDoc && !_docBesideDockedChat(modal)) modal.classList.remove('doc-windowed');
    return;
  }
  if (p.kind === 'tile' && p.zone === 'maximize') {
    if (window.toolWindows) return;
    _applySnap(content, _maximizeRect(), 'maximize');
    return;
  }
  if (p.kind === 'float' && !p.rect && isDoc) {
    const f = freeRect();
    p = { kind: 'float', rect: { width: Math.min(760, f.width - 120), height: Math.round(f.height * 0.72) } };
    p.rect.left = f.left + Math.round((f.width - p.rect.width) / 2);
    p.rect.top = f.top + Math.round((f.height - p.rect.height) / 3);
  }
  if (p.kind === 'float' && p.rect) {
    const fit = clampToFree({
      left: p.rect.left, top: p.rect.top,
      width: (isDoc && p.rect.width) || content.offsetWidth,
      height: (isDoc && p.rect.height) || content.offsetHeight,
    });
    const { left, top, width: w, height: h } = fit;
    content.style.position = 'fixed';
    content.style.left = left + 'px';
    content.style.top = top + 'px';
    content.style.margin = '0';
    content.style.transform = 'none';
    if (isDoc) {
      modal.classList.add('doc-windowed');
      content.style.width = w + 'px';
      content.style.height = h + 'px';
    }
  } else if (isDoc) {
    modal.classList.remove('doc-windowed');
  }
}

const _seenVisible = new WeakMap();

function _onModalVisibility(el) {
  const vis = _isVisible(el);
  const was = _seenVisible.get(el) || false;
  if (!vis && !was && dockCols.isDocked(el)) { dockCols.undock(el, { restore: false }); return; }
  if (vis === was) return;
  _seenVisible.set(el, vis);
  if (vis) {
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (_isVisible(el)) _restorePlacement(el);
    }));
  } else if (dockCols.isDocked(el)) {
    dockCols.undock(el, { restore: false });
  }
}

function _watchModals() {
  if (!document.body) { requestAnimationFrame(_watchModals); return; }
  const mo = new MutationObserver((records) => {
    for (const r of records) {
      const t = r.target;
      if (t && t.nodeType === 1 && t.matches && t.matches(FRAME_SELECTOR)) _onModalVisibility(t);
      if (r.type === 'childList') {
        r.removedNodes && r.removedNodes.forEach((n) => {
          if (n.nodeType !== 1) return;
          if (!n.isConnected && n.matches && n.matches(FRAME_SELECTOR) && dockCols.isDocked(n)) {
            dockCols.undock(n, { restore: false });
          }
          if (!n.isConnected) _seenVisible.delete(n);
        });
        r.addedNodes && r.addedNodes.forEach((n) => {
          if (n.nodeType === 1 && n.matches && n.matches(FRAME_SELECTOR)) _onModalVisibility(n);
        });
      }
    }
  });
  mo.observe(document.body, { attributes: true, attributeFilter: ['class', 'style'], subtree: true, childList: true });
  document.querySelectorAll(FRAME_SELECTOR).forEach((el) => _seenVisible.set(el, _isVisible(el)));
}

if (typeof MutationObserver !== 'undefined' && typeof document !== 'undefined' && document.querySelectorAll) {
  dockCols.setSafeRectProvider(_viewportSafeRect);
  if (typeof window !== 'undefined') window.odyTileManager = { previewZoneAt, clearPreview, snapModalToZone, restorePlacement: _restorePlacement, showGhost: _showGhost };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => { _watchModals(); dockCols.loadServerLayout(); });
  } else {
    _watchModals();
    dockCols.loadServerLayout();
  }
}

export {};
