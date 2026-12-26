import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';

const _base = () => window.location.origin + '/api/memory/folded';

/** Folded atoms of page ``pageId`` ([] on any failure). */
export async function loadAbsorbed(pageId) {
  if (!pageId) return [];
  try {
    const res = await fetch(`${_base()}?page=${encodeURIComponent(pageId)}`, { credentials: 'same-origin' });
    if (!res.ok) return [];
    const data = await res.json();
    return Array.isArray(data?.folded) ? data.folded : [];
  } catch (_) { return []; }
}

/** Toast text for one leftover mention ``{path, title, where}``. Exported for tests. */
export function leftoverText(item) {
  const where = item?.where === 'summary' ? 'in its summary' : 'in a "was" note';
  return `Still mentioned on ${item?.title || item?.path || 'a page'} (${where})`;
}

/** One toast per page that still mentions a deleted / forgotten memory, each with Open. */
export function showLeftovers(list) {
  for (const item of Array.isArray(list) ? list : []) {
    if (!item?.path) continue;
    uiModule.showToast(leftoverText(item), {
      action: 'Open', onAction: () => window.libraryModule?.openPage?.(item.path),
    });
  }
}

/** Remove the atom's lines from the page; toast with Undo. ``onDone`` after delete and after Undo. */
export async function deleteAbsorbed(atom, onDone) {
  try {
    const out = await apiJson(`${_base()}/${encodeURIComponent(atom.id)}/delete`, { method: 'POST' });
    await onDone?.();
    showLeftovers(out.leftovers);
    if (!out.job) { uiModule.showToast('Its line is no longer on the page'); return; }
    uiModule.undoToastFor(`Removed its line from ${out.path}`, async () => {
        await fetch(`${_base()}/${encodeURIComponent(atom.id)}/undo`, {
          method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ job: out.job }),
        });
        await onDone?.();
      });
  } catch (e) { uiModule.showError(`Could not delete: ${e.message || e}`); }
}

/** Forget for good (lines, page history, Trash, index); asks first, no Undo. */
export async function forgetAbsorbed(atom, onDone) {
  const ok = await uiModule.styledConfirm(
    'Forget this memory for good? Its line leaves the page and the page history; no Undo.',
    { confirmText: 'Forget', title: 'Forget memory', danger: true });
  if (!ok) return;
  try {
    const out = await apiJson(`${_base()}/${encodeURIComponent(atom.id)}/forget`, { method: 'POST' });
    await onDone?.();
    uiModule.showToast('Forgotten');
    showLeftovers(out?.leftovers);
  } catch (_) { uiModule.showError('Could not forget it'); }
}

/** Confirmation text for deleting a page that absorbed ``list``; '' when none. Exported for tests. */
export function absorbedDeleteText(list) {
  if (!list?.length) return '';
  const lines = list.map(a => `- ${a.text}${a.as_of ? ` (as of ${a.as_of})` : ''}`).join('\n');
  return `This page holds ${list.length} folded memor${list.length === 1 ? 'y' : 'ies'}:\n${lines}\n\n`
    + 'They go to the Trash with the page (Undo brings both back). To erase one for good, use Forget on the page card first.';
}

/** True when the page may go: asked only when it absorbed memories. */
export async function confirmPageDelete(pageId) {
  const text = absorbedDeleteText(await loadAbsorbed(pageId));
  if (!text) return true;
  return (await uiModule.styledConfirm(text, { title: 'Delete page', confirmText: 'Move to Trash', danger: true })) === true;
}

export default { loadAbsorbed, deleteAbsorbed, forgetAbsorbed, absorbedDeleteText, confirmPageDelete, leftoverText, showLeftovers };
