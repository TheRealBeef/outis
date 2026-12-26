const PHONE_MAX = 768;

function _frameOf(pane) {
  if (!pane) return null;
  return pane.closest('.modal-content') || pane;
}

function _headerOf(frame) {
  return frame.querySelector(':scope > .modal-header') || frame.querySelector(':scope > #doc-tab-bar');
}

/** Mount `panel` as a drawer of the open document's window. */
export function placeDocDrawer(panel) {
  if (!panel) return;
  if (panel.id) document.querySelectorAll(`[id="${panel.id}"]`).forEach((el) => { if (el !== panel) el.remove(); });
  const pane = document.getElementById('doc-editor-pane');
  const frame = window.innerWidth > PHONE_MAX ? _frameOf(pane) : null;
  panel.style.left = '';
  panel.style.right = '';
  if (!frame || !frame.isConnected) {
    panel.classList.remove('doc-drawer-in-window');
    panel.style.top = '';
    panel.style.bottom = '';
    if (panel.parentElement !== document.body) document.body.appendChild(panel);
    return;
  }
  if (getComputedStyle(frame).position === 'static') frame.style.position = 'relative';
  if (panel.parentElement !== frame) frame.appendChild(panel);
  const header = _headerOf(frame);
  const top = header && header.offsetParent === frame ? header.offsetTop + header.offsetHeight : 0;
  panel.style.top = `${top}px`;
  const foot = pane.querySelector('#doc-actions-footer');
  const fr = foot && foot.offsetParent ? foot.getBoundingClientRect() : null;
  panel.style.bottom = fr && fr.height ? `${Math.max(0, frame.getBoundingClientRect().bottom - fr.top)}px` : '';
  panel.classList.add('doc-drawer-in-window');
}
