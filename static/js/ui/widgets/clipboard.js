/** Clipboard write that also works on plain-HTTP LAN access (no `navigator.clipboard` there). */

function _execCopy(text) {
  const doc = document;
  const prev = doc.activeElement;
  const sel = doc.getSelection?.();
  const ranges = sel ? Array.from({ length: sel.rangeCount }, (_, i) => sel.getRangeAt(i)) : [];
  const ta = doc.createElement('textarea');
  ta.value = text;
  ta.setAttribute('readonly', '');
  ta.setAttribute('aria-hidden', 'true');
  ta.style.cssText = 'position:fixed;top:0;left:0;width:1px;height:1px;opacity:0;pointer-events:none;';
  (prev?.closest?.('dialog, [role="dialog"], .modal') || doc.body).appendChild(ta);
  let ok = false;
  try {
    ta.focus({ preventScroll: true });
    ta.select();
    ta.setSelectionRange(0, text.length);
    ok = doc.execCommand('copy');
  } catch (_) {
    ok = false;
  } finally {
    ta.remove();
    try { prev?.focus?.({ preventScroll: true }); } catch (_) { /* gone */ }
    if (sel && ranges.length) {
      try { sel.removeAllRanges(); ranges.forEach(r => sel.addRange(r)); } catch (_) { /* detached */ }
    }
  }
  return ok;
}

/**
 * Copy `text`. Async Clipboard API when the page is a secure context, else (or
 * when it refuses) a hidden-textarea `execCommand('copy')`. Resolves true;
 * rejects when both fail, like `navigator.clipboard.writeText`.
 */
export async function copyText(text) {
  const value = String(text ?? '');
  if (typeof window !== 'undefined' && window.isSecureContext && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch (_) { /* denied / unfocused: try the fallback */ }
  }
  if (_execCopy(value)) return true;
  throw new Error('Copy failed');
}
