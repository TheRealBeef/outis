const FOCUSABLE = 'a[href], button, input, textarea, select, summary, [contenteditable="true"], [tabindex]:not([tabindex="-1"])';

export function focusableIn(container) {
  if (!container) return [];
  return [...container.querySelectorAll(FOCUSABLE)]
    .filter((el) => !el.disabled && el.type !== 'hidden' && el.offsetParent !== null);
}

export function trapTab(root, content) {
  if (!root) return () => {};
  const handler = (e) => {
    if (e.key !== 'Tab') return;
    const box = content || root.querySelector('.modal-content') || root;
    const items = focusableIn(box);
    if (!items.length) { e.preventDefault(); return; }
    const first = items[0];
    const last = items[items.length - 1];
    if (!box.contains(document.activeElement)) { e.preventDefault(); first.focus(); return; }
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  };
  root.addEventListener('keydown', handler);
  return () => root.removeEventListener('keydown', handler);
}

export default { trapTab, focusableIn };
