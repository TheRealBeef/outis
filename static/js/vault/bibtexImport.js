import { wikiDialog } from './wikiGallery.js';
import { errorHtml } from '../ui/widgets/panelStates.js';
import { apiJson } from '../ui/boot/http.js';

export function resultText(out) {
  const n = (out.created || []).length, k = (out.skipped || []).length;
  let msg = n ? `Imported ${n} reference${n === 1 ? '' : 's'} into ${out.folder}/` : 'No new references';
  if (k) msg += `; ${k} already in the wiki`;
  if ((out.problems || []).length) msg += `; ${out.problems.length} entr${out.problems.length === 1 ? 'y' : 'ies'} not read`;
  return msg;
}

/** Dialog; resolves the import result or null. ``onDone(result)`` after a successful import. */
export function openBibtexImport({ onDone } = {}) {
  const dlg = wikiDialog({ title: 'Import BibTeX', className: 'wiki-export-dialog wiki-bibtex-dialog' });
  dlg.body.innerHTML = `
    <p class="wiki-export-note">One literature page per entry goes into References/ (citekey, authors, year, title, DOI, link as properties). Entries whose citekey is already in the wiki are skipped. Pages come in untrusted.</p>
    <label class="wiki-bibtex-file"><span>.bib file</span> <input type="file" accept=".bib,.bibtex,.txt,text/plain" class="wiki-bibtex-input"></label>
    <textarea class="wiki-dialog-input wiki-bibtex-text" rows="8" spellcheck="false" placeholder="…or paste BibTeX entries here (@article{key, …})" aria-label="BibTeX text"></textarea>
    <div class="wiki-bibtex-out" aria-live="polite"></div>`;
  dlg.foot.innerHTML = `
    <button type="button" class="confirm-btn confirm-btn-secondary wiki-bibtex-cancel">Cancel</button>
    <button type="button" class="confirm-btn confirm-btn-primary wiki-bibtex-go">Import</button>`;
  const file = dlg.body.querySelector('.wiki-bibtex-input');
  const text = dlg.body.querySelector('.wiki-bibtex-text');
  const out = dlg.body.querySelector('.wiki-bibtex-out');
  const go = dlg.foot.querySelector('.wiki-bibtex-go');
  dlg.foot.querySelector('.wiki-bibtex-cancel').addEventListener('click', () => dlg.close(null));
  go.addEventListener('click', async () => {
    const fd = new FormData();
    if (file.files && file.files[0]) fd.append('file', file.files[0]);
    else if (text.value.trim()) fd.append('text', text.value);
    else { out.innerHTML = errorHtml({ text: 'Choose a .bib file or paste BibTeX.', compact: true }); return; }
    go.disabled = true;
    out.textContent = 'Importing…';
    try {
      const res = await apiJson('/api/vault/import/bibtex', { method: 'POST', form: fd, fallback: 'Import failed' });
      dlg.close(res);
      const ui = window.uiModule;
      const msg = resultText(res);
      if (res.job && ui?.undoToastFor) {
        ui.undoToastFor(msg, async () => {
          try {
            const u = await apiJson('/api/vault/undo', { body: { job: res.job }, fallback: 'Undo failed' });
            ui.showToast(`Import undone (${u.undone || 0} page${u.undone === 1 ? '' : 's'})`);
          } catch (err) { ui.showError?.(`Could not undo the import: ${err.message || err}`); }
        }, { replay: { kind: 'vault-undo', args: { job: res.job } } });
      } else ui?.showToast?.(msg);
      onDone?.(res);
    } catch (err) {
      go.disabled = false;
      out.innerHTML = errorHtml({ text: err.message || 'Import failed', compact: true });
    }
  });
  return dlg.done;
}

const bibtexImport = { openBibtexImport, resultText };
export default bibtexImport;
