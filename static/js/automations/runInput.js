// A run's trigger input (stored, "Run again with this input"), dry-run and replay marks
// (src/automations/run_modes.py). Input is untrusted outside data: always shown as escaped text.

import * as api from './api.js';
import { esc } from './util.js';
import { timeLabel } from './runs.js';

const _cache = new Map();
const _loading = new Set();

/** Chip beside the run status: a dry run is marked everywhere it shows. */
export function runMarksHtml(run) {
  return run?.dry_run
    ? '<span class="automation-chip automation-chip-muted" title="Test (no changes): read-only tools, nothing delivered, not counted in health">Dry run</span>'
    : '';
}

/** Replay note + folded input slot (filled by mountRunInputs). */
export function runInputHtml(run, zone) {
  const out = [];
  if (run?.replay_of) out.push(`<div class="automation-dim">Ran again with the input of an earlier run${run.dry_run ? ' (dry run)' : ''}.</div>`);
  const n = Number(run?.input_count) || 0;
  if (n) {
    out.push(`<details class="automation-advanced" data-keep>
      <summary>Trigger input (${n})</summary>
      <div class="run-input" data-run-input="${esc(run.id)}" data-zone="${esc(zone || '')}">${_itemsHtml(_cache.get(run.id), zone)}</div>
    </details>`);
  }
  return out.join('');
}

/** Buttons for a finished run with stored input; `canStart` = the automation may start now. */
export function runInputActionsHtml(run, { canStart, prompt }) {
  if (!canStart || !(Number(run?.input_count) > 0) || run.status === 'running' || run.status === 'queued') return '';
  return `<button type="button" class="memory-toolbar-btn" data-run-act="rerun" title="Run the current instructions on this run's trigger input">Run again with this input</button>`
    + (prompt ? `<button type="button" class="memory-toolbar-btn" data-run-act="rerun-dry" title="Test (no changes) on this run's trigger input">Test with this input</button>` : '');
}

function _itemsHtml(items, zone) {
  if (!items) return '<div class="automation-dim">Loading…</div>';
  if (!items.length) return '<div class="automation-dim">No input kept.</div>';
  return items.map(i => `<div class="run-input-item">
      <div class="automation-dim">${esc(i.kind === 'webhook' ? 'Webhook call' : `Event ${i.kind}`)}${i.at ? ` · ${timeLabel(i.at, zone)}` : ''}</div>
      <pre class="automation-notes">${esc(i.data || '')}</pre></div>`).join('');
}

/** Fill input slots of open runs (one detail fetch per run, cached). */
export function mountRunInputs(root) {
  root?.querySelectorAll('[data-run-input]').forEach((slot) => {
    const id = slot.dataset.runInput;
    if (_cache.has(id) || _loading.has(id)) return;
    _loading.add(id);
    api.getRun(id).then((out) => {
      _cache.set(id, out?.run?.trigger_input || []);
      document.querySelectorAll(`[data-run-input="${CSS.escape(id)}"]`).forEach(el => {
        el.innerHTML = _itemsHtml(_cache.get(id), el.dataset.zone);
      });
    }).catch(() => {
      slot.innerHTML = '<div class="automation-dim">Couldn\'t load the input.</div>';
    }).finally(() => _loading.delete(id));
  });
}
