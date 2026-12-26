import { esc } from './util.js';

export const RUN_MODES = [
  ['queued', 'Waits and runs next'],
  ['single', 'Is dropped (logged as "Already running")'],
  ['restart', 'Stops the run and starts again'],
];
const _CLOCK = /^([01]?\d|2[0-3]):([0-5]\d)$/;
const _chip = (t) => `<span class="automation-chip" data-rm-time="${esc(t)}">${esc(t)}<button type="button" class="role-chip-remove" data-rm-untime aria-label="Remove ${esc(t)}">×</button></span>`;

function _kind(batch) {
  if (batch?.debounce_seconds) return 'debounce';
  if (batch?.every_minutes) return 'every';
  if (batch?.at?.length) return 'at';
  return '';
}

/** Mount in `box` from the stored automation `src` ({run_mode, trigger_batch}). */
export function mountRunMode(box, src) {
  if (!box) return;
  const mode = src?.run_mode || 'queued';
  const batch = src?.trigger_batch || null;
  const kind = _kind(batch);
  const deb = Number(batch?.debounce_seconds) || 60;
  const debMin = deb % 60 === 0;
  const every = Number(batch?.every_minutes) || 120;
  const everyH = every % 60 === 0;
  box.innerHTML = `
    <label class="automation-form-label" for="automation-form-run-mode">A trigger while it runs</label>
    <select id="automation-form-run-mode" class="automation-form-input" data-rm="mode">${RUN_MODES.map(([v, l]) =>
      `<option value="${v}"${v === mode ? ' selected' : ''}>${esc(l)}</option>`).join('')}</select>
    <label class="automation-day"><input type="checkbox" data-rm="on"${kind ? ' checked' : ''}><span>Collect triggers into one run</span></label>
    <div class="automation-schedule-builder" data-rm-body${kind ? '' : ' hidden'}>
      <label class="automation-builder-field"><span>Run</span><select class="automation-form-input" data-rm="kind">
        <option value="debounce"${kind === 'debounce' || !kind ? ' selected' : ''}>when no trigger came for</option>
        <option value="every"${kind === 'every' ? ' selected' : ''}>this long after the first</option>
        <option value="at"${kind === 'at' ? ' selected' : ''}>at set times</option></select></label>
      <label class="automation-builder-field" data-rm-show="debounce"><span>Quiet for</span><span class="automation-chips">
        <input type="number" class="automation-form-input" data-rm="deb" min="1" value="${debMin ? deb / 60 : deb}" aria-label="Quiet time">
        <select class="automation-form-input" data-rm="deb-unit" aria-label="Unit"><option value="1"${debMin ? '' : ' selected'}>seconds</option><option value="60"${debMin ? ' selected' : ''}>minutes</option></select></span></label>
      <label class="automation-builder-field" data-rm-show="every"><span>Collect for</span><span class="automation-chips">
        <input type="number" class="automation-form-input" data-rm="every" min="1" value="${everyH ? every / 60 : every}" aria-label="Collect time">
        <select class="automation-form-input" data-rm="every-unit" aria-label="Unit"><option value="1"${everyH ? '' : ' selected'}>minutes</option><option value="60"${everyH ? ' selected' : ''}>hours</option></select></span></label>
      <label class="automation-builder-field is-wide" data-rm-show="at"><span>Times (24h)</span><span class="automation-chips" data-rm-times>${(batch?.at || []).map(_chip).join('')}
        <input type="text" class="automation-form-input automation-builder-time" data-rm="new-time" inputmode="numeric" maxlength="5" placeholder="HH:MM" spellcheck="false" aria-label="Add a time">
        <button type="button" class="automation-btn" data-rm-addtime>Add</button></span></label>
      <div class="automation-form-help">One run gets every collected trigger. "Run after every" above still starts it early once that many arrived (2 or more). Kept over a restart.</div>
    </div>`;
  const sync = () => {
    const k = box.querySelector('[data-rm="kind"]').value;
    box.querySelectorAll('[data-rm-show]').forEach(el => { el.hidden = el.dataset.rmShow !== k; });
  };
  box.querySelector('[data-rm="on"]').addEventListener('change', (e) => {
    box.querySelector('[data-rm-body]').hidden = !e.target.checked;
  });
  box.querySelector('[data-rm="kind"]').addEventListener('change', sync);
  box.addEventListener('click', (e) => {
    if (e.target.closest('[data-rm-addtime]')) {
      const input = box.querySelector('[data-rm="new-time"]');
      const m = _CLOCK.exec(input.value.trim());
      if (!m) { input.focus(); return; }
      const t = `${m[1].padStart(2, '0')}:${m[2]}`;
      if (!box.querySelector(`[data-rm-time="${t}"]`)) input.insertAdjacentHTML('beforebegin', _chip(t));
      input.value = '';
    } else if (e.target.closest('[data-rm-untime]')) {
      e.target.closest('[data-rm-time]')?.remove();
    }
  });
  sync();
}

/** {run_mode, trigger_batch} (null clears); throws (err.field) on a bad number or no time. */
export function readRunMode(box) {
  if (!box || !box.querySelector('[data-rm="mode"]')) return {};
  const mode = box.querySelector('[data-rm="mode"]').value;
  const out = { run_mode: mode === 'queued' ? null : mode, trigger_batch: null };
  if (!box.querySelector('[data-rm="on"]').checked) return out;
  const kind = box.querySelector('[data-rm="kind"]').value;
  const num = (key, unitKey, name) => {
    const el = box.querySelector(`[data-rm="${key}"]`);
    const n = Number(el.value);
    if (!Number.isInteger(n) || n < 1) throw Object.assign(new Error(`${name} must be a whole number of 1 or more.`), { field: el });
    return n * Number(box.querySelector(`[data-rm="${unitKey}"]`).value);
  };
  if (kind === 'debounce') out.trigger_batch = { debounce_seconds: num('deb', 'deb-unit', 'Quiet time') };
  else if (kind === 'every') out.trigger_batch = { every_minutes: num('every', 'every-unit', 'Collect time') };
  else {
    const times = [...box.querySelectorAll('[data-rm-time]')].map(c => c.dataset.rmTime);
    if (!times.length) throw Object.assign(new Error('Add at least one time to collect until.'), { field: box.querySelector('[data-rm="new-time"]') });
    out.trigger_batch = { at: times };
  }
  return out;
}
