// LIFO Escape registry for transient layers outside .modal. DOM-free core.

const _stack = [];

/** Register Escape-dismissable layer. */
export function registerEscapeLayer(dismissFn, isActive) {
  if (typeof dismissFn !== 'function') return () => {};
  const entry = { dismissFn, isActive };
  _stack.push(entry);
  return () => {
    const i = _stack.indexOf(entry);
    if (i !== -1) _stack.splice(i, 1);
  };
}

/** Layer that opens and closes repeatedly: call returned `arm()` on each open (one stack entry).
 *  Escape runs `close` while `isOpen()`; `isTarget()` false skips this press, layer kept. */
export function toggledEscapeLayer(close, isOpen, isTarget = null) {
  let unreg = null;
  const arm = () => {
    if (unreg) unreg();
    unreg = registerEscapeLayer(() => { unreg = null; close(); }, () => {
      let open = false;
      try { open = !!isOpen(); } catch { open = false; }
      if (!open) { unreg = null; return false; }
      let ok = true;
      if (typeof isTarget === 'function') { try { ok = isTarget() !== false; } catch { ok = false; } }
      if (!ok) { unreg = null; setTimeout(() => { if (!unreg && isOpen()) arm(); }, 0); }
      return ok;
    });
  };
  return arm;
}

/** Legacy menu name; same stack. */
export function registerMenuDismiss(dismissFn) {
  return registerEscapeLayer(dismissFn);
}

/** Dismiss most recent active layer. */
export function dismissTopEscapeLayer() {
  while (_stack.length) {
    const entry = _stack.pop();
    let active = true;
    try { active = typeof entry.isActive !== 'function' || entry.isActive() !== false; } catch { active = false; }
    if (!active) continue;
    try { entry.dismissFn(); } catch {}
    return true;
  }
  return false;
}

/** Legacy arbiter name. */
export function dismissTopMenu() {
  return dismissTopEscapeLayer();
}

/** Test helper: registered menu count. */
export function _openMenuCount() {
  return _stack.length;
}

/** Tear menu down via `el._dismiss` else remove node. Use instead of `el.remove()` (strands stack entry). */
export function dismissOrRemove(el) {
  if (!el) return;
  if (typeof el._dismiss === 'function') el._dismiss();
  else el.remove();
}

// ── DOM wrapper ── bindMenuDismiss: outside click + Escape -> idempotent `onClose`; also stored on `el._dismiss`.
export function bindMenuDismiss(el, onClose, isOutside) {
  let done = false;
  let unreg = () => {};
  const onDocClick = (ev) => {
    const outside = typeof isOutside === 'function' ? isOutside(ev) : !el.contains(ev.target);
    if (outside) close();
  };
  function close() {
    if (done) return;
    done = true;
    unreg(); unreg = () => {};
    document.removeEventListener('click', onDocClick, true);
    try { if (typeof onClose === 'function') onClose(); } catch {}
  }
  setTimeout(() => { if (!done) document.addEventListener('click', onDocClick, true); }, 0);
  unreg = registerMenuDismiss(close);
  el._dismiss = close;
  return close;
}

// Expanded cards as Escape layers; inactive cards skipped. Optional `isTarget()` skips cards in back windows;
// re-registers next tick.
export function bindExpandedCardDismiss(card, onDismiss, expandedClass = 'doclib-card-expanded', isTarget = null) {
  if (!card || typeof onDismiss !== 'function') return () => {};
  unbindExpandedCardDismiss(card);
  const expanded = () => card.isConnected !== false && !!card.classList?.contains(expandedClass);
  let unreg = null;
  let stopped = false;
  const register = () => {
    if (stopped || unreg || !expanded()) return;
    unreg = registerEscapeLayer(() => { unreg = null; onDismiss(); }, () => {
      if (!expanded()) { unreg = null; return false; }
      let ok = true;
      if (typeof isTarget === 'function') { try { ok = isTarget() !== false; } catch { ok = false; } }
      if (!ok) { unreg = null; setTimeout(register, 0); }
      return ok;
    });
  };
  register();
  const unbind = () => { stopped = true; if (unreg) { const u = unreg; unreg = null; u(); } };
  card._escapeLayerUnregister = unbind;
  return unbind;
}

export function unbindExpandedCardDismiss(card) {
  if (typeof card?._escapeLayerUnregister === 'function') {
    card._escapeLayerUnregister();
    delete card._escapeLayerUnregister;
  }
}
