import { wikiDialog } from './wikiGallery.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { throwIfNotOk } from '../ui/boot/http.js';

export const EXPORT_ICON = icon('upload', { size: 13 });

const PARTS = [
  ['wiki', 'Wiki pages', 'Every page outside the folders below, with Attachments/', true],
  ['memory', 'Memory', 'Memory/', false],
  ['entities', 'Entities', 'Entities/', false],
  ['research', 'Research', 'Research/', false],
  ['daily', 'Daily notes', 'Daily/', false],
  ['templates', 'Templates', 'Templates/', false],
  ['manual', 'App manual', 'Manual/', false],
];

function _ui() { return window.uiModule || {}; }

async function _get(url) {
  try {
    const res = await fetch(url, { credentials: 'same-origin' });
    return res.ok ? await res.json() : null;
  } catch (_) { return null; }
}

function _folders(items, prefix = '', out = []) {
  for (const it of items || []) {
    const isFolder = it.type === 'folder' || it.kind === 'folder' || Array.isArray(it.children);
    if (!isFolder) continue;
    const path = it.path || (prefix ? `${prefix}/${it.name}` : it.name);
    if (path) out.push(path);
    _folders(it.children, path, out);
  }
  return out;
}

function _filename(res) {
  const cd = res.headers.get('Content-Disposition') || '';
  const m = cd.match(/filename="?([^";]+)"?/);
  return m ? m[1] : 'wiki-export.zip';
}

/** Ask for parts, download zip. */
export async function openExportDialog() {
  const dlg = wikiDialog({ title: 'Export the wiki', className: 'wiki-export-dialog' });
  dlg.body.innerHTML = `
    <div class="wiki-export-filter wiki-export-format" role="radiogroup" aria-label="Format">
      <label><input type="radio" name="format" value="obsidian" checked> Obsidian folder</label>
      <label><input type="radio" name="format" value="okf"> OKF bundle</label>
    </div>
    <p class="wiki-export-note" data-format="obsidian">A zip of a plain Obsidian folder: the markdown files with their properties and [[links]], and their attachments. History, the index and the trash are never included.</p>
    <p class="wiki-export-note" data-format="okf" hidden>A zip of an Open Knowledge Format bundle for other agents: [[links]] become markdown links, every page gets a type, an index.md per folder and a log.md are added, with a conformance report. Untrusted pages are marked, nothing is marked verified.</p>
    <div class="wiki-export-parts">
      ${PARTS.map(([key, label, title, on]) => `<label title="${_esc(title)}"><input type="checkbox" name="part" value="${key}"${on ? ' checked' : ''}> ${_esc(label)}</label>`).join('')}
    </div>
    <div class="wiki-export-filter">
      <label>Folder <select class="wiki-dialog-input wiki-export-folder" aria-label="Only this folder"><option value="">All folders</option></select></label>
      <label>Tag <select class="wiki-dialog-input wiki-export-tag" aria-label="Only pages with this tag"><option value="">Any tag</option></select></label>
    </div>`;
  dlg.foot.innerHTML = `
    <span class="wiki-dialog-hint wiki-export-status" aria-live="polite"></span>
    <button type="button" class="confirm-btn confirm-btn-secondary wiki-export-cancel">Cancel</button>
    <button type="button" class="confirm-btn confirm-btn-primary wiki-export-go">Export</button>`;
  const folderSel = dlg.body.querySelector('.wiki-export-folder');
  const tagSel = dlg.body.querySelector('.wiki-export-tag');
  const status = dlg.foot.querySelector('.wiki-export-status');
  const go = dlg.foot.querySelector('.wiki-export-go');
  dlg.foot.querySelector('.wiki-export-cancel').addEventListener('click', () => dlg.close(null));
  const parts = () => [...dlg.body.querySelectorAll('input[name="part"]:checked')].map(i => i.value);
  const format = () => dlg.body.querySelector('input[name="format"]:checked')?.value || 'obsidian';
  const sync = () => {
    for (const p of dlg.body.querySelectorAll('.wiki-export-note[data-format]')) p.hidden = p.dataset.format !== format();
    go.disabled = !folderSel.value && !parts().length;
  };
  dlg.body.addEventListener('change', sync);
  sync();

  _get('/api/vault/tree').then((tree) => {
    const paths = [...new Set(_folders(tree?.items))].sort((a, b) => a.localeCompare(b));
    folderSel.insertAdjacentHTML('beforeend', paths.map(p => `<option value="${_esc(p)}">${_esc(p)}</option>`).join(''));
  });
  _get('/api/vault/tags').then((tags) => {
    const names = (tags?.items || []).map(t => (typeof t === 'string' ? t : t.tag || t.name)).filter(Boolean);
    tagSel.insertAdjacentHTML('beforeend', names.map(t => `<option value="${_esc(t)}">#${_esc(t)}</option>`).join(''));
  });

  go.addEventListener('click', async () => {
    go.disabled = true;
    status.textContent = 'Preparing the zip...';
    try {
      const res = await fetch('/api/vault/export', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ include: parts(), folder: folderSel.value || null, tag: tagSel.value || null, format: format() }),
      });
      await throwIfNotOk(res, 'Export failed');
      const name = _filename(res);
      const count = res.headers.get('X-Export-Files');
      const report = res.headers.get('X-Export-Report');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      dlg.close({ name, files: Number(count || 0) });
      _ui().showToast?.(`Exported ${count || 'the'} file${count === '1' ? '' : 's'} as ${name}${report ? `: ${report}` : ''}`);
    } catch (err) {
      status.textContent = err.message || 'Export failed';
      go.disabled = false;
    }
  });
  return dlg.done;
}

/** Import options. ``onChoose(restore)`` runs in the click, so it may open the file picker. */
export function openImportDialog(onChoose) {
  const dlg = wikiDialog({ title: 'Import into the wiki', className: 'wiki-export-dialog wiki-import-dialog' });
  dlg.body.innerHTML = `
    <p class="wiki-export-note" data-mode="inbox">.md / .txt files, or a zip of them, go into Inbox/&lt;name&gt;/ and a Tidy files them. Images and attachments in the zip go to the wiki media folder; links to them keep working.</p>
    <p class="wiki-export-note" data-mode="restore" hidden>Pages and files go back to their paths in the zip (a wiki Export); no Tidy. Nothing already there is replaced: the imported copy gets a number. Pages come in untrusted. The full backup, with history and trust, is Settings &gt; Data.</p>
    <div class="wiki-export-filter">
      <label><input type="checkbox" class="wiki-import-restore"> Restore paths as exported</label>
    </div>`;
  dlg.foot.innerHTML = `
    <button type="button" class="confirm-btn confirm-btn-secondary wiki-import-bibtex" title="A .bib file or pasted BibTeX: one literature page per entry in References/">BibTeX…</button>
    <button type="button" class="confirm-btn confirm-btn-secondary wiki-import-cancel">Cancel</button>
    <button type="button" class="confirm-btn confirm-btn-primary wiki-import-go">Choose files</button>`;
  dlg.foot.querySelector('.wiki-import-bibtex').addEventListener('click', () => {
    dlg.close(null);
    import('./bibtexImport.js').then(m => m.openBibtexImport());
  });
  const box = dlg.body.querySelector('.wiki-import-restore');
  box.addEventListener('change', () => {
    for (const p of dlg.body.querySelectorAll('.wiki-export-note[data-mode]')) p.hidden = (p.dataset.mode === 'restore') !== box.checked;
  });
  dlg.foot.querySelector('.wiki-import-cancel').addEventListener('click', () => dlg.close(null));
  dlg.foot.querySelector('.wiki-import-go').addEventListener('click', () => {
    const restore = box.checked;
    onChoose?.(restore);
    dlg.close({ restore });
  });
  return dlg.done;
}

const wikiExport = { openExportDialog, openImportDialog };
export default wikiExport;
