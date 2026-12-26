import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { clampLeft } from '../ui/widgets/placement.js';

function _ensurePopup(id, label) {
  let el = document.getElementById(id);
  if (el) return el;
  el = document.createElement('div');
  el.id = id;
  el.className = 'slash-autocomplete-popup';
  el.setAttribute('role', 'listbox');
  el.setAttribute('aria-label', label || '');
  document.body.appendChild(el);
  return el;
}

function _position(popup, field, p) {
  const r = field.getBoundingClientRect();
  const maxH = Math.min(window.innerHeight * 0.5, p.maxHeight || 300);
  popup.style.maxHeight = maxH + 'px';
  const width = Math.max(p.width?.min || 240, Math.round(Math.min(r.width, p.width?.max || 420)));
  popup.style.width = width + 'px';
  const left = Math.round(r.left);
  popup.style.left = (p.clamp === false ? left : clampLeft(left, width)) + 'px';
  if (r.top > maxH + 20) {
    popup.style.bottom = (window.innerHeight - r.top + 6) + 'px';
    popup.style.top = '';
  } else {
    popup.style.top = (r.bottom + 6) + 'px';
    popup.style.bottom = '';
  }
}

function _render(popup, p, items, sel, m) {
  if (!items.length) {
    popup.innerHTML = `<div class="slash-ac-empty">${_esc(p.empty(m) || '')}</div>`;
    return;
  }
  let html = '';
  let lastCat;
  items.forEach((item, i) => {
    const r = p.row(item) || {};
    if (r.category !== undefined && r.category !== lastCat) {
      html += `<div class="slash-ac-cat">${_esc(r.category || 'Other')}</div>`;
      lastCat = r.category;
    }
    const usage = r.usage && r.usage !== r.token ? ` <span class="slash-ac-usage">${_esc(r.usage)}</span>` : '';
    html += `<div class="slash-ac-row${i === sel ? ' slash-ac-row-sel' : ''}" role="option" aria-selected="${i === sel}" data-idx="${i}">`
      + `<span class="slash-ac-token">${_esc(r.token)}</span>`
      + `<span class="slash-ac-help">${_esc(r.help || '')}</span>${usage}</div>`;
  });
  popup.innerHTML = html;
  popup.querySelector('.slash-ac-row-sel')?.scrollIntoView({ block: 'nearest' });
}

/** Wire one trigger provider to a textarea / input. */
export function attachTriggerPopup(field, provider) {
  const p = { empty: () => null, debounce: 0, refreshOn: [], ...provider };
  let popup = null;
  let visible = false;
  let items = [];
  let sel = 0;
  let match = null;
  let seq = 0;
  let timer = null;
  let escUnreg = null;
  const ac = new AbortController();
  const alive = () => {
    if (field.isConnected) return true;
    ac.abort();
    hide();
    return false;
  };

  function hide() {
    visible = false;
    match = null;
    seq++;
    clearTimeout(timer);
    if (popup) popup.style.display = 'none';
    if (escUnreg) { const u = escUnreg; escUnreg = null; u(); }
  }

  const show = (m, results) => {
    items = Array.isArray(results) ? results : [];
    sel = 0;
    if (!items.length && p.empty(m) == null) { hide(); return; }
    match = m;
    if (!popup) popup = _ensurePopup(p.id, p.label);
    visible = true;
    popup.style.display = 'block';
    // Escape layer (ui.js arbiter runs first).
    if (!escUnreg) escUnreg = registerEscapeLayer(() => { escUnreg = null; dismiss(); }, () => visible);
    _position(popup, field, p);
    _render(popup, p, items, sel, match);
  };

  const dismiss = () => {
    hide();
    try { p.onDismiss?.(); } catch (_) { /* provider's own state */ }
  };

  function refresh() {
    const m = p.match(field);
    if (!m) { hide(); return; }
    match = m;
    clearTimeout(timer);
    const mine = ++seq;
    const run = async () => {
      let results = [];
      try { results = await p.search(m); } catch (_) { results = []; }
      if (mine !== seq) return;
      show(m, results);
    };
    if (p.debounce > 0) timer = setTimeout(run, p.debounce);
    else run();
  }

  const pick = (item) => {
    const m = match;
    if (!m || !item) return;
    p.pick(item, m);
    // Pick's own input event must not reopen.
    hide();
  };

  field.addEventListener('input', refresh);
  for (const ev of p.refreshOn) field.addEventListener(ev, refresh);
  field.addEventListener('blur', () => { setTimeout(() => { if (document.activeElement !== field) hide(); }, 150); });

  document.addEventListener('keydown', (e) => {
    if (!alive()) return;
    if (e.target !== field || !visible || e.isComposing) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      dismiss();
      return;
    }
    if (!items.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      e.stopPropagation();
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      _render(popup, p, items, sel, match);
    } else if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
      if (e.key === 'Enter' && p.passEnter?.(match, items)) { hide(); return; }
      e.preventDefault();
      e.stopPropagation();
      pick(items[sel]);
    }
  }, { capture: true, signal: ac.signal });

  window.addEventListener('resize', () => { if (alive() && visible && popup) _position(popup, field, p); }, { signal: ac.signal });

  document.addEventListener('mousedown', (e) => {
    if (!alive() || !visible || !popup) return;
    const row = e.target.closest?.('.slash-ac-row');
    if (row && popup.contains(row)) {
      e.preventDefault();
      pick(items[Number(row.dataset.idx)]);
    }
  }, { signal: ac.signal });

  return { refresh, hide, isOpen: () => visible };
}

export default { attachTriggerPopup };
