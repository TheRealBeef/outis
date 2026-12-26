import uiModule, { styledPrompt } from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';

export const TAG_ICON = icon('tag', { size: 14 });

/** Parse typed tags (spaces / commas, # dropped); server cleans. */
export function parseTags(text) {
  return String(text || '').split(/[\s,]+/).map(t => t.replace(/^#+/, '')).filter(Boolean);
}

/** Small escaped chips for meta line. */
export function tagChipsHtml(tags) {
  if (!Array.isArray(tags) || !tags.length) return '';
  return tags.map(t => `<span class="vault-tag-chip item-tag-chip">#${uiModule.esc(String(t))}</span>`).join(' ');
}

/**
 * Prompt for tags, save via ``save(tags) -> saved tags``; ``after()`` on save and Undo.
 * Returns saved tags, or null when cancelled / unchanged / failed.
 */
export async function editTags(before, { title = 'Tags', save, after } = {}) {
  const old = Array.isArray(before) ? [...before] : [];
  const typed = await styledPrompt('Tags, separated by spaces or commas:', {
    title, defaultValue: old.join(' '), placeholder: 'garden planning', maxLength: 400,
  });
  if (typed === null) return null;
  let now;
  try {
    now = await save(parseTags(typed));
  } catch (_) {
    uiModule.showToast('Tags not saved');
    return null;
  }
  if ((now || []).join(' ') === old.join(' ')) return null;
  after?.();
  uiModule.undoToastFor(now.length ? 'Tags saved' : 'Tags cleared', async () => {
      try { await save(old); after?.(); } catch (_) { uiModule.showToast('Tags not restored'); }
    });
  return now;
}

/** [[tag, count], ...] most used first, then name. */
export function tagCounts(items) {
  const counts = new Map();
  for (const it of items || []) {
    for (const t of (Array.isArray(it?.tags) ? it.tags : [])) counts.set(t, (counts.get(t) || 0) + 1);
  }
  return [...counts.entries()].sort((a, b) => (b[1] - a[1]) || String(a[0]).localeCompare(String(b[0])));
}

/** Tag picker under `anchor`: All + tags with counts; ``onPick('')`` = All. */
export async function openTagPicker(anchor, { counts = [], current = '', allLabel = 'All', onPick } = {}) {
  const { openContextMenu } = await import('../ui/widgets/contextMenu.js');
  const r = anchor?.getBoundingClientRect?.() || { left: 0, bottom: 0 };
  const items = [{ label: allLabel, checked: !current, action: () => onPick?.('') }];
  if (counts.length) items.push({ separator: true });
  else items.push({ hint: true, label: 'No tags yet (menu > Tags).' });
  for (const [tag, n] of counts) {
    items.push({ label: '#' + tag, icon: TAG_ICON, checked: tag === current, shortcut: String(n), action: () => onPick?.(tag) });
  }
  return openContextMenu(items, { x: r.left, y: r.bottom + 2, returnFocus: anchor });
}
