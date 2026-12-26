import { btn, el } from '../ui/widgets/dom.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { errorText, renderError, renderLoading } from '../ui/widgets/panelStates.js';
import { clamp } from '../ui/widgets/placement.js';

const DRAFT_PREFIX = 'outis-plan-draft-';
const STEP_RE = /^\s*(?:[-*]|\d+[.)])\s+\[[ xX]\]\s+\S/m;
const BTN = 'memory-toolbar-btn draft-card-btn';

const _toast = (text, opts) => window.uiModule?.showToast?.(text, opts);

/** Is `path` a chat plan's page? */
export function isPlanPath(path) { return /^Plans\//i.test(String(path || '')); }

/** Vault path of a plan's page; written on the server when missing. */
export async function planPagePath(plan) {
  if (plan?.note?.path) return plan.note.path;
  const out = await apiJson(`/api/plans/${encodeURIComponent(plan.id)}/note`, { method: 'POST', body: {}, fallback: 'The plan could not be opened' });
  return out.page.path;
}

/**
 * Editor of the plan page at `path` (or of `plan`): an element at once, its text loads into it.
 * `onClose(saved)` once it is done. Element: `flush()` saves in the background (host going away),
 * `planChanged(plan)` tells of a newer plan, `dirty()`. Text that could not be saved comes back on the next open.
 */
export function planTextEditor({ path = '', plan = null, onClose } = {}) {
  const form = el('div', 'plan-edit plan-text-edit draft-card-form');
  form.setAttribute('role', 'group');
  form.setAttribute('aria-label', 'Edit the plan');
  let page = null;
  let ta = null;
  let saveBtn = null;
  let closed = false;
  let busy = null;
  let stale = null;
  let err = null;

  const key = () => DRAFT_PREFIX + path;
  const dirty = () => !!ta && ta.value !== page.body;
  form.dirty = dirty;

  function finish(saved) {
    if (closed) return;
    closed = true;
    onClose?.(saved);
  }

  /** The plan moved on: the newer text, and a choice; the typed text stays in its box. */
  function showNewer(disk, line) {
    const now = el('pre', 'plan-text-now', disk.body || '');
    now.tabIndex = 0;
    now.setAttribute('aria-label', 'The plan as it is now');
    const row = el('div', 'draft-card-actions');
    row.append(
      btn('Use the current plan', BTN, () => { page = { ...page, ...disk }; ta.value = page.body; Storage.remove(key()); stale.hidden = true; ta.focus(); }, { span: true }),
      btn('Save my text over it', BTN, () => { page = { ...page, hash: disk.hash }; stale.hidden = true; save(true); }, { span: true }));
    stale.replaceChildren(el('div', 'draft-card-note', line), now, row);
    stale.hidden = false;
    stale.scrollIntoView?.({ block: 'nearest' });
  }

  async function _put(force) {
    const body = ta.value;
    if (body === page.body && !force) { Storage.remove(key()); return 'same'; }
    if (!STEP_RE.test(body)) { err.textContent = 'A plan needs at least one step, written as "- [ ] step".'; return ''; }
    err.textContent = '';
    try {
      const out = await apiJson('/api/vault/page', { method: 'PUT', body: { path: page.path, body, hash: page.hash || '' }, fallback: 'The plan was not saved' });
      page = { ...page, body, hash: out.hash || page.hash, path: out.path || page.path };
      Storage.remove(key());
      window.dispatchEvent(new CustomEvent('outis:vault-page-saved', { detail: { id: page.id, path: page.path, type: 'plan' } }));
      return 'saved';
    } catch (e) {
      if (e.status !== 409) { err.textContent = errorText(e, 'The plan was not saved'); return ''; }
      let disk = null;
      try { disk = await _read(page.path); } catch (_) { /* shown below without its text */ }
      if (disk) showNewer(disk, 'The plan changed while you edited it, so your text is not saved yet. This is the plan now:');
      else err.textContent = 'The plan changed while you edited it, and could not be read again. Your text is still here.';
      return '';
    }
  }

  async function save(force = false) {
    if (busy) return busy;
    saveBtn.disabled = true;
    busy = _put(force);
    const out = await busy;
    busy = null;
    saveBtn.disabled = false;
    if (out) { if (out === 'saved') _toast('Plan saved'); finish(out === 'saved'); }
    return out;
  }

  form.flush = async () => {
    closed = true;
    if (!dirty()) return;
    if (busy) { await busy; return; }
    const out = await _put(false);
    if (out === 'saved') _toast('Plan saved');
    else _toast('The plan was not saved. Your text is kept: choose Edit on the plan to get it back.', { kind: 'warning' });
  };

  form.planChanged = async (next) => {
    if (!page || busy || (plan && next && next.id !== plan.id)) return;
    let disk = null;
    try { disk = await _read(page.path); } catch (_) { return; }
    if (closed || disk.hash === page.hash) return;
    if (!dirty()) { page = { ...page, ...disk }; ta.value = page.body; return; }
    if (disk.body === page.body) { page.hash = disk.hash; return; }
    showNewer(disk, 'The plan changed while you edit it. This is the plan now:');
  };

  async function load() {
    renderLoading(form, 'Opening the plan…');
    try {
      if (!path) path = await planPagePath(plan);
      page = await _read(path);
    } catch (e) {
      renderError(form, { text: "Couldn't open the plan.", error: e, onRetry: load });
      form.appendChild(btn('Close', BTN, () => finish(false), { span: true }));
      return;
    }
    if (closed) return;
    const kept = Storage.getJSON(key(), null);
    ta = el('textarea', 'draft-card-input plan-text');
    ta.spellcheck = true;
    ta.setAttribute('aria-label', 'Plan text');
    ta.value = page.body;
    ta.addEventListener('input', () => {
      if (dirty()) Storage.setJSON(key(), { text: ta.value, hash: page.hash }); else Storage.remove(key());
    });
    const actions = el('div', 'draft-card-actions');
    saveBtn = btn('Save', BTN + ' draft-card-save', () => save(), { span: true, title: 'Save and close (Ctrl+Enter or Esc)' });
    actions.append(saveBtn, btn('Close without saving', BTN, () => { ta.value = page.body; Storage.remove(key()); finish(false); }, { span: true }));
    stale = el('div', 'plan-edit-stale');
    stale.hidden = true;
    stale.setAttribute('role', 'status');
    err = el('div', 'draft-card-error');
    err.setAttribute('role', 'alert');
    const help = el('div', 'draft-card-note', 'Tick, add, remove or reorder the steps; the plan follows.');
    form.replaceChildren(help, ta, actions, stale, err);
    if (kept?.text && kept.text !== page.body) {
      ta.value = kept.text;
      help.textContent = 'Your unsaved text from before is back. Save it, or close without saving to drop it.';
      if (kept.hash && kept.hash !== page.hash) {
        const disk = page;
        page = { ...page, hash: kept.hash };
        showNewer(disk, 'The plan changed since you wrote this. This is the plan now:');
      }
    }
    ta.rows = clamp(ta.value.split('\n').length + 1, 6, 28);
    ta.focus({ preventScroll: true });
    ta.setSelectionRange(0, 0);
  }

  form.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); if (ta) save(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (ta) save(); else finish(false); }
  });
  form.requestClose = () => { if (ta) save(); else finish(false); };
  load();
  return form;
}

async function _read(path) {
  const p = await apiJson(`/api/vault/page?path=${encodeURIComponent(path)}`, { fallback: 'The plan could not be opened' });
  if (!p.plan) throw new Error('This page is not a plan.');
  return { path: p.path, id: p.id, body: p.body || '', hash: p.hash || '' };
}

export default { planTextEditor, planPagePath, isPlanPath };
