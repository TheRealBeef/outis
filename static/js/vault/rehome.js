import { wikiDialog } from './wikiGallery.js';
import { runBulk, showBulkResult } from '../data/bulkTidy.js';
import { loadingHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';

export const REHOME_ICON = icon('paperclip', { size: 13 });
const PROGRESS_URL = '/api/bulk-tidy/wiki/rehome/progress';
const POLL_MS = 1000;
const STALL_MS = 60000;

const _plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

function _list(items) {
  const shown = items.slice(0, 50).map(c => `<li class="nb-job-page"><span class="nb-job-reason">${_esc(c)}</span></li>`).join('');
  const more = items.length > 50 ? `<li class="nb-job-page"><span class="nb-job-reason">… and ${items.length - 50} more</span></li>` : '';
  return `<ul class="nb-job-pages bulk-tidy-list bulk-tidy-preview-list">${shown}${more}</ul>`;
}

/** Follow the run's progress until ``stop()``; ``onLine(text)`` per poll. Stalled = no step for STALL_MS. */
function _watch(onLine) {
  let last = -1;
  let since = Date.now();
  let timer = null;
  let live = true;
  const poll = async () => {
    if (!live) return;
    try {
      const res = await fetch(PROGRESS_URL, { credentials: 'same-origin' });
      const p = res.ok ? await res.json() : null;
      if (p && p.state === 'running') {
        if (p.done !== last) { last = p.done; since = Date.now(); }
        const stalled = p.stalled || Date.now() - since > STALL_MS;
        onLine(stalled ? `Stalled at ${p.done}/${p.total}: no progress for a minute. It may still finish; the result shows in Running > Activity.`
          : `Re-homing ${p.done}/${p.total}…`);
      }
    } catch (_) { /* next poll */ }
    if (live) timer = setTimeout(poll, POLL_MS);
  };
  timer = setTimeout(poll, POLL_MS);
  return () => { live = false; clearTimeout(timer); };
}

/** Re-home attachments of ``folder`` ('' = the whole wiki) or ``paths``. onDone() after the run or its Undo. */
export async function openRehome({ folder = '', paths = null, onDone } = {}) {
  const where = folder ? `${folder}/` : (paths?.length ? _plural(paths.length, 'page') : 'the wiki');
  const dlg = wikiDialog({ title: `Re-home attachments: ${where}`, className: 'bulk-tidy-dialog' });
  const args = folder ? { folder } : (paths?.length ? { paths } : {});
  dlg.body.innerHTML = loadingHtml('Checking which files belong to which notes…');
  let report;
  try {
    report = (await runBulk('wiki', 'rehome', { ...args, dry_run: true })).report || {};
  } catch (err) {
    dlg.body.innerHTML = errorHtml({ text: err.message || 'Preview failed' });
    return dlg.done;
  }
  if (!dlg.box.isConnected) return dlg.done;
  const changed = report.changed || [];
  const unlinked = report.unlinked || [];
  dlg.body.innerHTML = `
    <p class="wiki-export-note">Each file goes into the attachments folder of the note that links it (<code>Folder/Attachments/Note/</code>), or the shared folder a note or its folder's map names in <code>attachments:</code>. A file several notes link is copied for each; files no page links stay where they are.</p>
    <p class="bulk-tidy-headline"><strong>${changed.length ? `${_plural(changed.length, 'file')} would move or be copied; ${_plural((report.pages || []).length, 'page')} relinked` : 'Every linked file is already beside its note'}</strong></p>
    ${changed.length ? _list(changed) : ''}
    ${unlinked.length ? `<details class="nb-job-all-steps"><summary>${_plural(unlinked.length, 'file')} no page links (left as they are)</summary>${_list(unlinked)}</details>` : ''}
    ${report.skipped?.length ? `<p class="wiki-export-note">Skipped ${report.skipped.length}: ${_esc(report.skipped.slice(0, 5).join('; '))}</p>` : ''}`;
  dlg.foot.innerHTML = `
    <span class="wiki-dialog-hint bulk-tidy-status" aria-live="polite">${changed.length ? 'Nothing has changed yet; one Undo puts it all back.' : ''}</span>
    <button type="button" class="confirm-btn confirm-btn-secondary bulk-tidy-cancel">${changed.length ? 'Cancel' : 'Close'}</button>
    <button type="button" class="confirm-btn confirm-btn-primary bulk-tidy-confirm"${changed.length ? '' : ' disabled'}>Re-home</button>`;
  dlg.foot.querySelector('.bulk-tidy-cancel').addEventListener('click', () => dlg.close(null));
  const go = dlg.foot.querySelector('.bulk-tidy-confirm');
  go.addEventListener('click', async () => {
    const status = dlg.foot.querySelector('.bulk-tidy-status');
    go.disabled = true;
    status.textContent = 'Working…';
    const stop = _watch((line) => { status.textContent = line; });
    try {
      const out = await runBulk('wiki', 'rehome', { ...args, dry_run: false });
      stop();
      dlg.close(out.report);
      showBulkResult({ ...(out.report || {}), automation_id: out.run?.automation_id }, { onUndone: () => onDone?.() });
      try { onDone?.(); } catch (_) { /* caller's refresh */ }
    } catch (err) {
      stop();
      status.textContent = err.message || 'Failed';
      go.disabled = false;
    }
  });
  (changed.length ? go : dlg.foot.querySelector('.bulk-tidy-cancel')).focus();
  return dlg.done;
}
