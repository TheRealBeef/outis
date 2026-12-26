import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { subscribe, touches } from '../ui/live.js';
import { debounce } from '../ui/widgets/timing.js';
import { fmtWhen } from '../ui/widgets/fmtTime.js';
import { openWindow } from '../ui/window/registry.js';
import { blockColour } from './colours.js';
import { pivotOf, stackOrder } from './layers.js';

export const svg = (name, size = 13) => icon(name, { size });

/** "changed 14:05" / "changed 12 Nov, 14:05"; '' without a time. */
export function changedText(at) {
  const when = at ? fmtWhen(at) : '';
  return when ? `changed ${when}` : '';
}

/** Card head: icon, title, meta line (counts, last change). */
export function cardHead(iconName, title, meta, metaTitle = '') {
  return `<div class="sb-card-head">${svg(iconName, 14)}<span class="sb-card-title">${esc(title)}</span>
    <span class="sb-card-meta"${metaTitle ? ` title="${esc(metaTitle)}"` : ''}>${esc(meta.filter(Boolean).join(' · '))}</span></div>`;
}

/**
 * One chat card per `key` in `root` (a newer one replaces the older), appended at the end. `paint(card, latest)`
 * draws it (latest = null: the payload as the turn showed it); `fetchLatest()` gets the current state, called when
 * a live ping in `area` touches `scope` (and once at once unless `fresh` is false); `onClick(event, card)` handles
 * clicks; `slot` (a placeholder put in the history while this module loaded) is where it goes, unless a card
 * for the same key already sits later in the chat. Returns the card.
 */
export function mountChatCard(root, { key, kind, area, scope, paint, fetchLatest, onClick, fresh = true, slot = null }) {
  if (!root || !key) return null;
  const same = [...root.querySelectorAll('.sb-card')].filter(n => n.dataset.key === key);
  const later = slot?.isConnected && same.find(n => slot.compareDocumentPosition(n) & Node.DOCUMENT_POSITION_FOLLOWING);
  if (later) { slot.remove(); return later; }
  same.forEach(n => { n._sbOff?.(); n.remove(); });
  const card = document.createElement('div');
  card.className = 'sb-card';
  card.dataset.key = key;
  card.dataset.card = kind;
  paint(card, null);
  if (onClick) card.addEventListener('click', (e) => onClick(e, card));
  const refresh = debounce(async () => {
    if (!card.isConnected) { card._sbOff?.(); return; }
    try {
      const latest = await fetchLatest();
      if (latest) paint(card, latest);
    } catch (_) { /* keep what it shows */ }
  }, 400);
  card._refresh = refresh;
  card._sbOff = subscribe(area, (ping) => {
    if (!card.isConnected) { card._sbOff?.(); return; }
    if (touches(ping, `${scope?.kind}:${scope?.id}`, scope?.id)) refresh();
  });
  if (slot?.isConnected) slot.replaceWith(card);
  else root.appendChild(card);
  if (fresh) refresh();
  return card;
}

function _key(c) { return `storyboard:${c.scope?.kind}:${c.scope?.id}:${c.board}`; }

function _query(c) {
  return c.scope?.kind === 'project' ? { project: c.scope.id, board: c.board } : { chat: c.scope?.id || c.session_id, board: c.board };
}

/** Panels of a full board doc in the card's compact form. */
export function sketchPanels(doc) {
  return (doc?.panels || []).slice(0, 12).map(p => ({ id: p.id, title: p.title || '', duration: p.duration,
    blocks: stackOrder(p.blocks || []).slice(0, 40).map(b => {
      const [px, py] = pivotOf(b);
      return [b.kind, b.x, b.y, b.w, b.h, b.rotate || 0, b.style?.colour || '',
        [(px - b.x) / Math.max(1, b.w) * 100, (py - b.y) / Math.max(1, b.h) * 100]];
    }) }));
}

function _thumbs(c, panels) {
  const w = c.width || 1920; const h = c.height || 1080;
  return panels.map((p, i) => {
    const blocks = (p.blocks || []).filter(b => b[0] !== 'group').map(([kind, x, y, bw, bh, rot, col, piv]) =>
      `<span class="sb-mini-b" style="left:${(x / w) * 100}%;top:${(y / h) * 100}%;width:${(bw / w) * 100}%;height:${(bh / h) * 100}%;background:${blockColour({ kind, style: { colour: col } })};transform:rotate(${Number(rot) || 0}deg)${Array.isArray(piv) ? `;transform-origin:${Number(piv[0]) || 0}% ${Number(piv[1]) || 0}%` : ''}"></span>`).join('');
    return `<button type="button" class="sb-card-thumb" data-sb-card-panel="${i}" title="${esc(`Open panel ${i + 1}${p.title ? `: ${p.title}` : ''}`)}">
      <span class="sb-mini" style="aspect-ratio:${w} / ${h}">${blocks}</span><span class="sb-card-cap">${i + 1}${p.title ? ` ${esc(p.title)}` : ''}</span></button>`;
  }).join('');
}

function _paint(card, c, latest) {
  const now = latest || null;
  const panels = now ? sketchPanels(now.doc) : (c.panels || []);
  const count = now ? (now.doc?.panels || []).length : (c.panel_count || panels.length);
  const newer = now && now.hash && now.hash !== c.version;
  const title = (now?.doc?.title) || c.title || c.board;
  card.dataset.version = (now?.hash) || c.version || '';
  card.innerHTML = `
    ${cardHead('layout-template', `Storyboard: ${title}`, [`${count} panel${count === 1 ? '' : 's'}`, changedText(now?.updated_at || c.updated_at)], `Board ${c.board}`)}
    ${newer ? `<div class="sb-card-note" role="status">${svg('info', 12)}<span>Changed since the agent showed it (version ${esc(c.version)}); this is the latest.</span></div>` : ''}
    <div class="sb-card-strip">${_thumbs(c, panels)}</div>
    <div class="sb-card-actions">
      <button type="button" class="memory-toolbar-btn" data-sb-card-act="open" title="Edit the storyboard beside this card">${svg('square-pen', 12)}<span>Edit</span></button>
      <button type="button" class="memory-toolbar-btn" data-sb-card-act="full" title="Open in the Storyboard window">${svg('maximize-2', 12)}<span>Open storyboard</span></button>
      <span class="sb-card-hint">Rearrange it, then Send to agent.</span>
    </div>`;
}

/** Add (or replace) the card for `c` at the end of `root`. Returns the card element. */
export function renderStoryboardCard(root, c, { slot = null } = {}) {
  if (!root || !c || !c.board) { slot?.remove(); return null; }
  return mountChatCard(root, {
    key: _key(c), kind: 'storyboard', area: 'storyboard', scope: c.scope, fresh: c.fresh !== false, slot,
    paint: (card, latest) => _paint(card, c, latest),
    fetchLatest: async () => {
      const st = await apiJson('/api/storyboard/state', { query: _query(c) });
      return st?.board?.doc ? st.board : null;
    },
    onClick: (e, card) => {
      const t = e.target.closest?.('[data-sb-card-act], [data-sb-card-panel]');
      if (!t) return;
      const q = _query(c);
      const panel = t.dataset.sbCardPanel != null ? Number(t.dataset.sbCardPanel) : undefined;
      if (t.dataset.sbCardAct === 'full') {
        openWindow('storyboard', { chat: q.chat || '', project: q.project || '', board: c.board, panel });
        return;
      }
      import('./editor.js').then(m => m.openBoardEditor(card, c, panel))
        .catch(err => window.uiModule?.showError?.(`Could not open the storyboard: ${err.message || err}`));
    },
  });
}

export default { renderStoryboardCard, sketchPanels, mountChatCard };
