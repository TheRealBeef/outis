/** Stable semantic ordering for item-level action menus. */
import { icon } from './icons.js';
const COMMON_ACTION_ORDER = [
  { rank: 200, pattern: /^(rename|change name)\b/i },
  { rank: 650, pattern: /^select\b/i },
  { rank: 400, pattern: /^(favorite|unfavorite|favourite|unfavourite|pin|unpin)\b/i },
  { rank: 500, pattern: /^(copy|clone|duplicate)\b/i },
  { rank: 550, pattern: /^(export|download)\b/i },
  { rank: 900, pattern: /^(delete|remove|hide|dismiss|clear from list|move to trash|move to spam)\b/i },
  { rank: 700, pattern: /^(move to archive|archive|unarchive|restore)\b/i },
  { rank: 600, pattern: /^(move(?! to (?:archive|trash|spam)\b)|add to folder)\b/i },
  { rank: 1000, pattern: /^cancel\b/i },
];

export const SELECT_ICON = 'circle-dot';
export const SELECT_MENU_ICON = icon(SELECT_ICON, { size: 14, cls: 'memory-select-btn-icon' });

export function actionMenuRank(item) {
  if (Number.isFinite(item?.menuOrder)) return item.menuOrder;
  const value = String(typeof item?.action === 'string' ? item.action : (item?.label || '')).trim();
  return COMMON_ACTION_ORDER.find(entry => entry.pattern.test(value))?.rank ?? 100;
}

export function orderActionMenuItems(items) {
  return items
    .map((item, index) => ({ item, index, rank: actionMenuRank(item) }))
    .sort((a, b) => a.rank - b.rank || a.index - b.index)
    .map(entry => entry.item);
}
