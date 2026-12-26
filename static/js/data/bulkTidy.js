import { wikiDialog } from '../vault/wikiGallery.js';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import { topToolWindowZ, Z_LAYERS } from '../ui/window/toolWindowZOrder.js';
import { pickWikiFolder, FOLDER_ICON } from '../vault/folderPicker.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';

const API = '/api/bulk-tidy';
export const BULK_ICON = icon('list-todo', { size: 13 });
export const PEOPLE_ICON = icon('users', { size: 13 });
const UNDO_ICON = icon('undo-2', { size: 12 });
const CLOSE_ICON = icon('x', { size: 12 });


function _post(url, body) {
  return apiJson(url, { method: 'POST', body: body || {} });
}

async function _get(url) {
  try {
    const res = await fetch(url, { credentials: 'same-origin' });
    return res.ok ? await res.json() : null;
  } catch (_) { return null; }
}

/** Run one bulk action: {report, text}. */
export function runBulk(area, op, args) { return _post(`${API}/${area}/${op}`, args); }
/** Put a run back: {undo, text}. */
export function undoBulk(runId) { return _post(`${API}/undo`, { run_id: runId }); }

const _AREA_WORD = { wiki: 'page', documents: 'document' };
const _OP_DONE = { bulk_tag: 'Retagged', bulk_move: 'Moved', archive_old: 'Archived', rehome: 'Re-homed' };
const _plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

function _list(items, cls = '') {
  const shown = items.slice(0, 50).map(c => `<li class="nb-job-page"><span class="nb-job-reason">${_esc(c)}</span></li>`).join('');
  const more = items.length > 50 ? `<li class="nb-job-page"><span class="nb-job-reason">… and ${items.length - 50} more</span></li>` : '';
  return `<ul class="nb-job-pages bulk-tidy-list ${cls}">${shown}${more}</ul>`;
}

// ── after-action popup ──────────────────────────────────────────

function _popupLayer() {
  let layer = document.querySelector('body > .nb-run-popups');
  if (!layer) {
    layer = document.createElement('div');
    layer.className = 'nb-run-popups';
    document.body.appendChild(layer);
  }
  layer.style.zIndex = String(Z_LAYERS.FLOAT_STACK);
  return layer;
}

/** Finished-run result with Undo; onUndone(out) after Undo works. */
export function showBulkResult(report, { onUndone, note = '' } = {}) {
  const layer = _popupLayer();
  const word = (report.op === 'rehome' ? 'file' : _AREA_WORD[report.area]) || 'item';
  const changed = report.changed || [];
  const title = changed.length ? `${_OP_DONE[report.op] || 'Changed'} ${_plural(changed.length, word)}` : 'Nothing changed';
  const pop = document.createElement('div');
  pop.className = 'nb-run-popup bulk-tidy-popup';
  pop.dataset.runId = report.run_id || '';
  pop.setAttribute('role', 'dialog');
  pop.setAttribute('aria-label', title);
  pop.innerHTML = `
    <div class="nb-run-popup-head">
      <strong class="nb-run-popup-title">${_esc(title)}</strong>
      ${report.skipped?.length ? `<span class="nb-run-popup-sum">${report.skipped.length} skipped</span>` : ''}
      <button type="button" class="doc-action-icon-btn nb-run-popup-close" title="Close" aria-label="Close">${CLOSE_ICON}</button>
    </div>
    <div class="draft-card nb-job-card">
      ${changed.length ? _list(changed) : '<p class="bulk-tidy-none">Nothing matched; nothing was written.</p>'}
      ${note ? `<p class="wiki-export-note bulk-tidy-note">${_esc(note)}</p>` : ''}
      ${report.skipped?.length ? `<details class="nb-job-all-steps"><summary>Skipped ${report.skipped.length}</summary>${_list(report.skipped)}</details>` : ''}
      <div class="bulk-tidy-popup-foot">
        <span class="bulk-tidy-status" aria-live="polite"></span>
        ${report.automation_id ? '<button type="button" class="memory-toolbar-btn bulk-tidy-open-automation" title="This run in Running > Activity (Bulk changes)">Open in Automations</button>' : ''}
        ${report.run_id ? `<button type="button" class="memory-toolbar-btn bulk-tidy-undo">${UNDO_ICON}<span>Undo</span></button>` : ''}
      </div>
    </div>`;
  let unreg = () => {};
  const done = () => {
    unreg();
    pop.remove();
    if (!layer.children.length) layer.remove();
  };
  pop.querySelector('.nb-run-popup-close').addEventListener('click', done);
  pop.querySelector('.bulk-tidy-open-automation')?.addEventListener('click', () => { done(); window.automationsModule?.openAutomations?.(report.automation_id); });
  const undoBtn = pop.querySelector('.bulk-tidy-undo');
  const status = pop.querySelector('.bulk-tidy-status');
  undoBtn?.addEventListener('click', async () => {
    undoBtn.disabled = true;
    status.textContent = 'Undoing…';
    try {
      const out = await undoBulk(report.run_id);
      const u = out.undo || {};
      pop.querySelector('.nb-run-popup-title').textContent = `Undone: ${_plural(u.undone || 0, word)} put back`;
      status.textContent = u.conflicts ? `${u.conflicts} changed again since and were left as they are.` : '';
      undoBtn.remove();
      pop.dataset.undone = '1';
      try { onUndone?.(u); } catch (_) { /* caller's refresh */ }
    } catch (err) {
      status.textContent = err.message || 'Undo failed';
      undoBtn.disabled = false;
    }
  });
  layer.appendChild(pop);
  unreg = registerEscapeLayer(done, () => pop.isConnected
    && (parseInt(layer.style.zIndex, 10) || 0) > topToolWindowZ());
  return pop;
}

// ── the dialog: form -> preview -> confirm ──────────────────────

/** ops: [{op, label, render(form) -> html, args(form) -> {..} | string (error)}]. onDone(report) after real run. */
function _bulkDialog({ title, area, ops, intro = '', onDone, onUndone, startOp = '' }) {
  const dlg = wikiDialog({ title, className: 'bulk-tidy-dialog' });
  dlg.box.dataset.area = area;
  let current = ops.find(o => o.op === startOp) || ops[0];
  let lastArgs = null;
  let lastReport = null;
  const finish = (rep, note = '') => {
    dlg.close(rep);
    showBulkResult(rep, { onUndone, note });
    try { onDone?.(rep); } catch (_) { /* caller's refresh */ }
  };

  const showForm = () => {
    dlg.box.classList.remove('bulk-tidy-wide');
    dlg.box.dataset.op = current.op;
    dlg.body.innerHTML = `
      ${intro ? `<p class="wiki-export-note">${_esc(intro)}</p>` : ''}
      <div class="bulk-tidy-ops" role="radiogroup" aria-label="What to do"${ops.length < 2 ? ' hidden' : ''}>
        ${ops.map(o => `<button type="button" role="radio" class="memory-toolbar-btn bulk-tidy-op${o === current ? ' active' : ''}" aria-checked="${o === current}" data-op="${o.op}">${_esc(o.label)}</button>`).join('')}
      </div>
      <form class="bulk-tidy-form wiki-export-filter">${current.render()}</form>`;
    dlg.foot.innerHTML = `
      <span class="wiki-dialog-hint bulk-tidy-status" aria-live="polite">Preview first: nothing changes until you confirm.</span>
      <button type="button" class="confirm-btn confirm-btn-secondary bulk-tidy-cancel">Cancel</button>
      <button type="button" class="confirm-btn confirm-btn-primary bulk-tidy-preview">Preview</button>`;
    dlg.body.querySelectorAll('.bulk-tidy-op').forEach(b => b.addEventListener('click', () => {
      current = ops.find(o => o.op === b.dataset.op) || current;
      showForm();
    }));
    current.wire?.(dlg.body.querySelector('.bulk-tidy-form'));
    dlg.foot.querySelector('.bulk-tidy-cancel').addEventListener('click', () => dlg.close(null));
    dlg.foot.querySelector('.bulk-tidy-preview').addEventListener('click', preview);
    dlg.body.querySelector('.bulk-tidy-form').addEventListener('submit', (e) => e.preventDefault());
    dlg.body.querySelector('.bulk-tidy-form').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); preview(); }
    });
    dlg.body.querySelector('.bulk-tidy-form input, .bulk-tidy-form select')?.focus();
  };

  const preview = async () => {
    const status = dlg.foot.querySelector('.bulk-tidy-status');
    const btn = dlg.foot.querySelector('.bulk-tidy-preview');
    const args = current.args(dlg.body.querySelector('.bulk-tidy-form'));
    if (typeof args === 'string') { status.textContent = args; return; }
    btn.disabled = true;
    status.textContent = current.busy || 'Checking…';
    try {
      const out = await runBulk(area, current.op, { ...args, dry_run: true });
      if (!dlg.box.isConnected) return;
      lastArgs = args;
      lastReport = out.report || {};
      showPreview(lastReport, out.text || '');
    } catch (err) {
      status.textContent = err.message || 'Preview failed';
      btn.disabled = false;
    }
  };

  const showPreview = (report) => {
    const n = (report.changed || []).length;
    const word = _AREA_WORD[area] || 'item';
    dlg.body.innerHTML = `
      <p class="bulk-tidy-headline"><strong>${n ? `${_esc(current.label)}: ${_plural(n, word)} ${_esc(current.previewVerb || 'would change')}` : 'Nothing would change'}</strong></p>
      ${n ? _list(report.changed, 'bulk-tidy-preview-list') : '<p class="wiki-export-note">No match for that selection.</p>'}
      ${report.skipped?.length ? `<p class="wiki-export-note">Skipped ${report.skipped.length}: ${_esc(report.skipped.slice(0, 5).join('; '))}</p>` : ''}`;
    dlg.foot.innerHTML = `
      <span class="wiki-dialog-hint bulk-tidy-status" aria-live="polite">${n ? 'Nothing has changed yet.' : ''}</span>
      <button type="button" class="confirm-btn confirm-btn-secondary bulk-tidy-back">Back</button>
      <button type="button" class="confirm-btn confirm-btn-primary bulk-tidy-confirm"${n ? '' : ' disabled'}>${_esc(current.confirm || 'Confirm')}</button>`;
    dlg.foot.querySelector('.bulk-tidy-back').addEventListener('click', showForm);
    const go = dlg.foot.querySelector('.bulk-tidy-confirm');
    go.addEventListener('click', async () => {
      if (current.run) { dlg.close(null); current.run(lastArgs, lastReport); return; }
      const status = dlg.foot.querySelector('.bulk-tidy-status');
      go.disabled = true;
      status.textContent = 'Working…';
      try {
        const out = await runBulk(area, current.op, { ...lastArgs, dry_run: false });
        finish({ ...(out.report || {}), automation_id: out.run?.automation_id });
      } catch (err) {
        status.textContent = err.message || 'Failed';
        go.disabled = false;
      }
    });
    (n ? go : dlg.foot.querySelector('.bulk-tidy-back')).focus();
  };

  showForm();
  return dlg.done;
}

const _field = (label, html, hint = '') => `<label class="bulk-tidy-field"><span>${_esc(label)}</span>${html}</label>${hint ? `<span class="wiki-export-note">${_esc(hint)}</span>` : ''}`;
const _input = (name, value = '', ph = '', extra = '') => `<input class="wiki-dialog-input" name="${name}" value="${_esc(value)}" placeholder="${_esc(ph)}" autocomplete="off" spellcheck="false" ${extra}>`;
const _val = (form, name) => (form.elements[name]?.value || '').trim();
const _tags = s => s.split(/[\s,]+/).map(t => t.replace(/^#/, '').trim()).filter(Boolean);

function _fillDatalist(form, id, values) {
  const dl = form.querySelector(`#${id}`);
  if (dl) dl.innerHTML = values.map(v => `<option value="${_esc(v)}"></option>`).join('');
}

function _vaultFolders(items, prefix = '', out = []) {
  for (const it of items || []) {
    const isFolder = it.type === 'folder' || it.kind === 'folder' || Array.isArray(it.children);
    if (!isFolder) continue;
    const path = it.path || (prefix ? `${prefix}/${it.name}` : it.name);
    if (path) out.push(path);
    _vaultFolders(it.children, path, out);
  }
  return out;
}

let _seq = 0;


const _PICK_KEY = { wiki: 'paths', documents: 'document_ids' };

const _tagOp = (word) => ({
  op: 'bulk_tag', label: 'Tag', confirm: 'Retag',
  render: () => `${_field('Add tags', _input('add', '', 'e.g. home, todo'))}
    ${_field('Remove tags', _input('remove', '', 'e.g. draft'))}`,
  args: (form) => {
    const add = _tags(_val(form, 'add'));
    const remove = _tags(_val(form, 'remove'));
    if (!add.length && !remove.length) return `Name a tag to add to or remove from the ${word}s.`;
    return { add_tags: add, remove_tags: remove };
  },
});

function _wikiMove() {
  const dl = `bulk-wiki-folders-${++_seq}`;
  return {
    op: 'bulk_move', label: 'Move', confirm: 'Move',
    render: () => `${_field('Move into', `<span class="bulk-tidy-pickrow">${_input('to', '', 'Folder, e.g. Home/Garden', `list="${dl}"`)}<button type="button" class="confirm-btn confirm-btn-secondary bulk-tidy-pick" title="Choose the folder from the wiki tree">${FOLDER_ICON}<span>Choose</span></button></span><datalist id="${dl}"></datalist>`, 'Links to the moved pages are updated.')}`,
    wire: (form) => {
      _get('/api/vault/tree').then((tree) => {
        if (form.isConnected) _fillDatalist(form, dl, [...new Set(_vaultFolders(tree?.items))].sort((a, b) => a.localeCompare(b)));
      });
      form.querySelector('.bulk-tidy-pick')?.addEventListener('click', async (e) => {
        e.preventDefault();
        const to = form.elements.to;
        const got = await pickWikiFolder({ title: 'Move the pages into', current: to.value.trim().replace(/^\/+|\/+$/g, ''), noRoot: true, okText: 'Choose' });
        if (got) { to.value = got; to.dispatchEvent(new Event('input', { bubbles: true })); to.focus(); }
      });
    },
    args: (form) => {
      const to = _val(form, 'to').replace(/^\/+|\/+$/g, '');
      if (!to) return 'Name the folder to move the pages into.';
      return { to_folder: to, new_folder: true };
    },
  };
}

function _wikiHarvest(onDone) {
  return {
    op: 'bulk_harvest', label: 'Harvest entities', confirm: 'Harvest', previewVerb: 'to read',
    render: () => '<span class="wiki-export-note">People and organisations the pages name become entities (what the pages say about them goes on their entity page); each page links them. It runs in the background; pages harvested before and unchanged are skipped. Every change can be undone in Activity.</span>',
    args: () => ({}),
    run: (_args, report) => harvestWikiPages({ paths: report?.changed || [] }, { onDone }),
  };
}

function _docsMove() {
  const dl = `bulk-doc-folders-${++_seq}`;
  return {
    op: 'bulk_move', label: 'Move to folder', confirm: 'Move',
    render: () => `${_field('Into folder', `${_input('to', '', 'Folder name (made if missing)', `list="${dl}"`)}<datalist id="${dl}"></datalist>`)}`,
    wire: (form) => {
      _get('/api/document/folders?area=library').then((out) => {
        if (!form.isConnected) return;
        _fillDatalist(form, dl, [...new Set((out?.folders || []).filter(f => !f.archived).map(f => f.name).filter(Boolean))]
          .sort((a, b) => a.localeCompare(b)));
      });
    },
    args: (form) => {
      const to = _val(form, 'to');
      return to ? { folder: to } : 'Name the folder to move the documents into.';
    },
  };
}

const _TITLES = { wiki: 'wiki pages', documents: 'documents' };

/** One bulk action on the picked items (``ids``: page paths / document ids): form, preview, confirm,
 * result with Undo. ``op``: bulk_tag | bulk_move | bulk_harvest. Resolves when the dialog closes. */
export function openBulkOp(area, op, ids, { onDone } = {}) {
  const picked = [...(ids || [])].filter(Boolean);
  const word = _AREA_WORD[area] || 'item';
  const made = area === 'wiki' ? { bulk_tag: _tagOp(word), bulk_move: _wikiMove(), bulk_harvest: _wikiHarvest(onDone) }[op]
    : area === 'documents' ? { bulk_move: _docsMove() }[op] : null;
  if (!made || !picked.length) return Promise.resolve(null);
  const args = made.args;
  const def = { ...made, args: (form) => { const a = args(form); return typeof a === 'string' ? a : { ...a, [_PICK_KEY[area]]: picked }; } };
  return _bulkDialog({
    title: `${made.label}: ${_plural(picked.length, word)}`,
    area,
    intro: `${_plural(picked.length, `picked ${word}`)} (${_TITLES[area]}). Preview first: every change can be undone.`,
    onDone,
    onUndone: onDone,
    ops: [def],
  });
}

/** Select-bar action spec (list kit ``select.actions``) for a bulk op. */
export function bulkSelectAction(area, op, { key, label, icon: ico, title, onDone, ids = x => x } = {}) {
  return {
    key: key || op, label, icon: ico, title,
    run: async (picked) => { await openBulkOp(area, op, ids(picked), { onDone }); return undefined; },
  };
}

/** Harvest entities over wiki pages ({paths} or {folder}): background organise_harvest run, popup at the end. */
export async function harvestWikiPages(params, { onDone, onProgress } = {}) {
  const { runHousekeeping } = await import('./housekeepingRuns.js');
  window.uiModule?.showToast?.('Harvest entities started; it runs in the background (Running > Activity).');
  try {
    await runHousekeeping('organise_harvest', params, { onDone, onUndone: onDone, onProgress });
  } catch (e) {
    window.uiModule?.showToast?.('Harvest entities: ' + (e.message || e));
  }
}


const bulkTidy = { openBulkOp, bulkSelectAction, showBulkResult, runBulk, undoBulk, harvestWikiPages, BULK_ICON };
if (typeof window !== 'undefined') window.bulkTidy = bulkTidy;
export default bulkTidy;
