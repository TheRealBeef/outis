import { styledDialog } from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';

/** Trash source of wiki files (src/data/trash.py). */
export const FILE_TRASH_SOURCE = 'wiki_images';
const USED_SHOWN = 8;
const PAGES_SHOWN = 4;

const _name = p => String(p || '').split('/').pop();

/** Confirm body lines: one per used file, "name: used on A, B and 2 more". Exported for tests. */
export function usageLines(usage, paths) {
  const used = paths.filter(p => (usage?.[p] || []).length);
  const lines = used.slice(0, USED_SHOWN).map((p) => {
    const pages = usage[p].map(x => x.title || _name(x.path).replace(/\.md$/i, ''));
    const more = pages.length > PAGES_SHOWN ? ` and ${pages.length - PAGES_SHOWN} more` : '';
    return `${_name(p)}: used on ${pages.slice(0, PAGES_SHOWN).join(', ')}${more}`;
  });
  if (used.length > USED_SHOWN) lines.push(`and ${used.length - USED_SHOWN} more files`);
  return { used, lines };
}

async function _confirmUsed(paths, usage) {
  const { used, lines } = usageLines(usage, paths);
  if (!used.length) return true;
  const body = document.createElement('div');
  const lead = document.createElement('p');
  lead.id = 'wiki-file-trash-msg';
  lead.textContent = (paths.length === 1 ? 'Wiki pages embed or link this file.'
    : `Wiki pages embed or link ${used.length} of these files.`)
    + ' Those pages show a missing file until it is restored from the Trash.';
  const list = document.createElement('ul');
  list.className = 'wiki-file-trash-used';
  for (const line of lines) {
    const li = document.createElement('li');
    li.textContent = line;
    list.appendChild(li);
  }
  body.append(lead, list);
  const dlg = styledDialog({
    id: 'wiki-file-trash', title: paths.length === 1 ? `Delete ${_name(paths[0])}` : `Delete ${paths.length} files`,
    describedBy: 'wiki-file-trash-msg', body, dismissValue: false, focus: '#wiki-file-trash-cancel',
    buttons: [{ id: 'wiki-file-trash-cancel', label: 'Cancel', value: false },
      { id: 'wiki-file-trash-ok', label: 'Move to Trash', value: true, kind: 'danger' }],
  });
  return (await dlg.done) === true;
}

const _unique = paths => [...new Set((paths || []).filter(Boolean))];

/** true = go ahead: no page uses the files, or the user confirmed the list of pages that do. */
export async function confirmWikiFileTrash(paths) {
  const list = _unique(paths);
  if (!list.length) return false;
  let usage = {};
  try {
    usage = (await apiJson('/api/vault/file/usage', { method: 'POST', body: { paths: list } })).usage || {};
  } catch (_) { /* no list: the Trash still restores */ }
  return _confirmUsed(list, usage);
}

/** Files at `paths` to Trash (after the used-on confirm unless `confirm: false`). null = cancelled / nothing
 *  moved; else {tokens, moved, failed, toast} (toast: the Undo toast text; the caller shows it with its refresh). */
export async function trashWikiFiles(paths, { confirm = true } = {}) {
  const list = _unique(paths);
  if (!list.length) return null;
  if (confirm && !(await confirmWikiFileTrash(list))) return null;
  let out;
  try {
    out = await apiJson('/api/vault/file/delete', { method: 'POST', body: { paths: list }, fallback: 'Delete failed' });
  } catch (e) {
    (window.uiModule?.showError || window.uiModule?.showToast)?.(e.message || 'Delete failed');
    return null;
  }
  const moved = out.moved || [];
  const failed = out.failed || [];
  if (failed.length) window.uiModule?.showToast?.(`${failed.length} file${failed.length === 1 ? '' : 's'} not moved: ${failed[0].error}`, { kind: 'warning' });
  if (!moved.length) return null;
  const tokens = moved.map(m => m.token).filter(Boolean);
  const toast = moved.length === 1 ? `"${_name(moved[0].path)}" moved to Trash` : `${moved.length} files moved to Trash`;
  return { tokens, moved, failed, toast };
}
