function _areas() {
  return (typeof window !== 'undefined' && window.odyDockAreas) || null;
}

function _isDesktop() { return typeof window !== 'undefined' && window.innerWidth > 768; }

/** Dock `modal` into `side` area. Returns true when docked. */
export function applyEdgeDock(modal, side = 'right', opts = {}) {
  if (!modal || !_isDesktop()) return false;
  const areas = _areas();
  if (!areas) return false;
  try { return !!areas.dockEdge(modal, side, { transient: !!(opts && opts.transient) }); } catch (_) { return false; }
}

/** Email beside document: transient dock across from it. Returns true when docked. */
export function dockBesideDocument(modal) {
  if (!modal || !_isDesktop()) return false;
  const areas = _areas();
  if (!areas) return false;
  try {
    if (areas.isDocked(modal)) return true;
    if (modal.classList.contains('tool-fullscreen')) window.toolWindows?.exitFullscreen?.(modal, { remember: false });
    modal.classList.remove('email-lib-fullscreen');
    const doc = document.getElementById('doc-editor-pane');
    const docArea = (doc && areas.sideOf(doc)) || areas.homeArea(areas.DOC_KEY);
    let side = docArea === 'left' ? 'right' : 'left';
    const chatArea = areas.chatArea?.() || null;
    if (docArea === areas.CENTER) side = chatArea === 'right' ? 'left' : 'right';
    if (areas.dockEdge(modal, side, { transient: true })) return true;
    return !!(docArea === areas.CENTER && chatArea && chatArea !== side
      && areas.dockEdge(modal, chatArea, { transient: true }));
  } catch (_) { return false; }
}

export function applyRightDock(modal) {
  return applyEdgeDock(modal, 'right');
}

/** Undock `modal`; floats at pre-dock spot. */
export function clearRightDock(modal) {
  const areas = _areas();
  if (!modal || !areas) return;
  try { if (areas.isDocked(modal)) areas.undock(modal, { restore: true }); } catch (_) {}
}
