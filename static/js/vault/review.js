import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';

export const REVIEW_ICON = icon('circle-check', { size: 13 });

/** Slice = {kind: folder | tag | moc | entity | project | query | paths | due, value, name?}. Opens the project. */
export async function startReview(slice, btn = null) {
  if (btn) btn.disabled = true;
  try {
    const data = await apiJson('/api/projects/review', { method: 'POST', body: slice, fallback: 'Review failed' });
    const name = data.slice?.name || '';
    const alone = data.tab === 'review';
    window.uiModule?.showToast?.((alone ? { started: `${data.pages} to go through. Stop any time; Review… carries on where you left off.`,
      opened: `Back at your review of ${name}.` } : { started: `Review of ${name} started: the lead reads the slice, then writes a brief for your Start.`,
      resumed: `Review of ${name} resumed.`, opened: `Review of ${name} is at work.` })[data.action] || 'Review');
    const m = await import('../projects/index.js');
    await m.openProject(data.project_id, data.tab || 'overview');
    return data;
  } catch (e) {
    window.uiModule?.showToast?.('Review: ' + (e.message || e));
    return null;
  } finally {
    if (btn && btn.isConnected) btn.disabled = false;
  }
}

/** Slice for a page opened in the editor: MOC, entity, project page, else that one page. */
export function pageSlice(page) {
  const fm = page?.frontmatter || {};
  const path = String(page?.path || '');
  if (fm.moc === true || String(fm.moc).toLowerCase() === 'true') return { kind: 'moc', value: path };
  if (page?.entity || /^Entities\//i.test(path)) return { kind: 'entity', value: path.replace(/^.*\//, '').replace(/\.md$/i, '') };
  if (/^pj-[0-9a-f]{12}$/.test(String(fm.project || ''))) return { kind: 'project', value: String(fm.project), name: path.replace(/^.*\//, '').replace(/\.md$/i, '') };
  return { kind: 'paths', value: [path] };
}

export default { startReview, pageSlice, REVIEW_ICON };
