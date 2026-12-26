import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as api from './api.js';
import { undoToast } from '../data/trash.js';
import { S } from './state.js';
import { esc } from './util.js';

const DEFAULT_DAYS = 30;
const DEFAULT_KEEP = 20;

function _automationOptions(selected) {
  const automations = [...(S.automations || [])].filter(t => t && t.id)
    .sort((a, b) => String(a.name || '').localeCompare(String(b.name || '')));
  const known = automations.some(t => t.id === selected);
  return `<option value=""${known ? '' : ' selected'} disabled>Choose an automation</option>`
    + automations.map(t => `<option value="${esc(t.id)}"${t.id === selected ? ' selected' : ''}>${esc(t.name || 'Automation')}</option>`).join('');
}

/**
* Open dialog for `automationId`, or ask which automation.
* Resolves to {count, batch_id} or null.
*/
export function openClearOldRuns({ automationId = '', automationName = '', onDone = null } = {}) {
  const pick = !automationId;
  const box = document.createElement('div');
  box.className = 'automation-clear-runs';
  box.innerHTML = `
    <p class="automation-form-help" id="automation-clear-runs-desc">Cleared runs go to the Trash (Undo or restore them there). The latest run always stays.</p>
    ${pick ? `<label class="automation-form-label" for="automation-clear-runs-automation">Automation</label>
      <select id="automation-clear-runs-automation" class="automation-form-input">${_automationOptions('')}</select>` : ''}
    <div role="radiogroup" aria-label="Which runs">
      <label class="automation-check automation-choice"><input type="radio" name="automation-clear-runs-mode" value="older" checked>
        <span><span>Older than <input type="number" id="automation-clear-runs-days" class="automation-form-input automation-clear-runs-n" min="1" max="3650" value="${DEFAULT_DAYS}" aria-label="Days"> days</span></span></label>
      <label class="automation-check automation-choice"><input type="radio" name="automation-clear-runs-mode" value="keep">
        <span><span>All but the last <input type="number" id="automation-clear-runs-keep" class="automation-form-input automation-clear-runs-n" min="1" max="1000" value="${DEFAULT_KEEP}" aria-label="Runs to keep"> runs</span></span></label>
    </div>
    <div class="automation-clear-runs-count automation-dim" id="automation-clear-runs-count" aria-live="polite"></div>`;
  let result = null;
  let seq = 0;
  let timer = null;
  const q = (sel) => box.querySelector(sel);
  const tid = () => (pick ? q('#automation-clear-runs-automation')?.value : automationId) || '';
  const tname = () => (pick ? (S.byId.get(tid())?.name || 'this automation') : (automationName || 'this automation'));
  const mode = () => q('input[name="automation-clear-runs-mode"]:checked')?.value || 'older';
  const value = () => {
    const el = mode() === 'older' ? q('#automation-clear-runs-days') : q('#automation-clear-runs-keep');
    const n = parseInt(el?.value, 10);
    return Number.isFinite(n) && n > 0 ? n : null;
  };
  const dlg = uiModule.styledDialog({
    id: 'automation-clear-runs-overlay', title: 'Clear old runs', describedBy: 'automation-clear-runs-desc',
    body: box, portal: true, closeButton: true,
    buttons: [
      { id: 'automation-clear-runs-cancel', label: 'Cancel', value: null },
      { id: 'automation-clear-runs-ok', label: 'Move to Trash', kind: 'danger', onClick: (d) => _go(d) },
    ],
  });
  const okBtn = dlg.foot.querySelector('#automation-clear-runs-ok');
  const countEl = q('#automation-clear-runs-count');

  async function _count() {
    const id = tid();
    const n = value();
    const my = ++seq;
    if (!id || !n) { countEl.textContent = !id ? 'Pick an automation.' : 'Enter a number of 1 or more.'; okBtn.disabled = true; return; }
    countEl.textContent = 'Counting...';
    okBtn.disabled = true;
    try {
      const out = await api.clearOldRuns(id, { mode: mode(), value: n, dry_run: true });
      if (my !== seq) return;
      const c = Number(out.count || 0);
      countEl.textContent = c ? `${c} run${c === 1 ? '' : 's'} of ${tname()} will go to the Trash.` : 'No runs to clear.';
      okBtn.disabled = !c;
    } catch (e) {
      if (my !== seq) return;
      countEl.textContent = e.message || 'Could not count the runs.';
    }
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(_count, 200); };
  box.addEventListener('input', later);
  box.addEventListener('change', later);
  box.addEventListener('focusin', (e) => {
    const radio = e.target.closest('.automation-choice')?.querySelector('input[type="radio"]');
    if (radio && e.target.type === 'number' && !radio.checked) { radio.checked = true; later(); }
  });

  async function _go(d) {
    const id = tid();
    const n = value();
    if (!id || !n) return;
    okBtn.disabled = true;
    try {
      const out = await api.clearOldRuns(id, { mode: mode(), value: n });
      result = out;
      d.close(out);
      const c = Number(out.count || 0);
      if (c && out.batch_id) {
        undoToast(`${c} run${c === 1 ? '' : 's'} of ${tname()} moved to the Trash`, 'automation_runs', out.batch_id,
          { onRestored: () => { try { onDone?.(null); } catch (_) { /* caller's refresh */ } } });
      } else {
        uiModule.showToast('No runs to clear');
      }
      try { onDone?.(out); } catch (_) { /* caller's refresh */ }
    } catch (e) {
      okBtn.disabled = false;
      countEl.textContent = e.message || 'Could not clear the runs.';
    }
  }

  _count();
  return dlg.done.then(() => result);
}
