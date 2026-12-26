/** Update `#chat-docs-btn`. `count`: number, or null = has docs, count not loaded yet. */
export function setChatDocsButton({ count, active } = {}) {
  const btn = document.getElementById('chat-docs-btn');
  if (!btn) return;
  if (count !== undefined) {
    const known = count !== null;
    const n = known ? Math.max(0, Number(count) || 0) : 0;
    btn.hidden = known && n === 0;
    const label = btn.querySelector('.chat-docs-count');
    if (label) label.textContent = known ? String(n) : '';
    const title = known ? `Documents (${n})` : 'Documents';
    btn.title = title;
    btn.setAttribute('aria-label', title);
  }
  if (active !== undefined) {
    btn.classList.toggle('active', !!active);
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
  }
}

export function chatHasDocsButton() {
  const btn = document.getElementById('chat-docs-btn');
  return !!btn && !btn.hidden && btn.style.display !== 'none';
}
