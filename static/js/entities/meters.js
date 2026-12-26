import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { fmtWhen } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { copyText } from '../ui/widgets/clipboard.js';
import { showToast, styledConfirm } from '../ui/widgets/ui.js?v=20261027b9';

const ORIGIN = () => window.location.origin;
const enc = encodeURIComponent;
const HISTORY_ROWS = 10;

const call = (path, opts = {}) => apiJson(`${ORIGIN()}${path}`, opts);
export const meterApi = {
  list: (entityId) => call(`/api/entities/${enc(entityId)}/meters`, { fallback: 'Could not load meters' }).then(d => d.meters || []),
  create: (entityId, body) => call(`/api/entities/${enc(entityId)}/meters`, { method: 'POST', body, fallback: 'Could not add the meter' }),
  update: (id, body) => call(`/api/meters/${enc(id)}`, { method: 'PATCH', body, fallback: 'Could not save the meter' }),
  remove: (id) => call(`/api/meters/${enc(id)}`, { method: 'DELETE', fallback: 'Could not remove the meter' }),
  reading: (id, value) => call(`/api/meters/${enc(id)}/reading`, { method: 'POST', body: { value }, fallback: 'Could not save the reading' }),
  serviced: (id, value) => call(`/api/meters/${enc(id)}/serviced`, { method: 'POST', body: value == null ? {} : { value }, fallback: 'Could not mark it serviced' }),
  history: (id) => call(`/api/meters/${enc(id)}/history?limit=${HISTORY_ROWS}`, { fallback: 'Could not load the history' }).then(d => d.history || []),
  token: (id, on = true) => call(`/api/meters/${enc(id)}/webhook-token`, { method: 'POST', body: { on }, fallback: 'Could not change the webhook' }),
};

/** 12,345 / 12.5 (no trailing zeros). */
export function fmtNum(v) {
  if (v === null || v === undefined || v === '') return '';
  const n = Number(v);
  if (!Number.isFinite(n)) return String(v);
  return n.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

/** "Due", "Due soon: 400 km left", "Next at 130,000 km" or '' (no rule). */
export function dueText(m) {
  const unit = m.unit ? ` ${m.unit}` : '';
  if (m.due === 'due') return 'Service due';
  if (m.due === 'soon') return `Service due soon: ${fmtNum(m.left)}${unit} left`;
  if (m.due === 'ok' && m.due_at != null) return `Next service at ${fmtNum(m.due_at)}${unit}`;
  return '';
}

function _meterHtml(m) {
  const unit = m.unit ? ` ${esc(m.unit)}` : '';
  const value = m.value != null ? `${esc(fmtNum(m.value))}${unit}` : '<span class="todo-hint">No reading yet</span>';
  const due = dueText(m);
  const rule = m.every ? `every ${esc(fmtNum(m.every))}${unit}${m.margin ? `, ${esc(fmtNum(m.margin))}${unit} early` : ''}` : '';
  return `<li class="entity-fact entity-meter" data-meter="${esc(m.id)}" data-due="${esc(m.due || 'none')}">
    <div class="entity-meter-head">
      <span class="entity-fact-text"><strong>${esc(m.name)}</strong> ${value}</span>
      ${m.value_at ? `<span class="todo-hint">${esc(fmtWhen(m.value_at))}</span>` : ''}
      ${due ? `<span class="entity-meter-due">${esc(due)}</span>` : ''}
    </div>
    <div class="entity-meter-actions">
      <input class="todo-input entity-meter-input" type="number" step="any" data-act="meter-reading" placeholder="New reading" aria-label="New reading for ${esc(m.name)}">
      ${m.every ? `<button type="button" class="memory-toolbar-btn" data-act="meter-serviced">Mark serviced</button>` : ''}
      <button type="button" class="memory-toolbar-btn" data-act="meter-history" aria-expanded="false">History</button>
      <button type="button" class="memory-toolbar-btn" data-act="meter-rule">${m.every ? 'Rule' : 'Add service rule'}</button>
      <button type="button" class="memory-toolbar-btn" data-act="meter-webhook" title="A URL a device or script can post readings to">${m.webhook ? 'New webhook URL' : 'Webhook URL'}</button>
      <button type="button" class="todo-icon-btn" data-act="meter-remove" title="Remove meter" aria-label="Remove meter ${esc(m.name)}">${icon('x', 11)}</button>
    </div>
    ${rule ? `<span class="todo-hint">Service ${rule}${m.serviced_value != null ? `; last at ${esc(fmtNum(m.serviced_value))}${unit}${m.serviced_at ? ` (${esc(fmtWhen(m.serviced_at))})` : ''}` : ''}</span>` : ''}
    <div class="entity-meter-rule" hidden>
      <input class="todo-input entity-meter-input" type="number" step="any" min="0" data-rule="every" value="${m.every ?? ''}" placeholder="Every (${esc(m.unit || 'units')})" aria-label="Service every">
      <input class="todo-input entity-meter-input" type="number" step="any" min="0" data-rule="margin" value="${m.margin ?? ''}" placeholder="Remind this early" aria-label="Remind this many units early">
      <button type="button" class="memory-toolbar-btn" data-act="meter-rule-save">Save rule</button>
    </div>
    <ul class="entity-list entity-meter-history" hidden></ul>
  </li>`;
}

function _historyHtml(rows, m) {
  if (!rows.length) return '<li class="todo-hint">No readings yet.</li>';
  const unit = m.unit ? ` ${esc(m.unit)}` : '';
  return rows.map(r => `<li class="entity-meter-row"><span>${r.kind === 'service' ? 'Serviced at ' : ''}${esc(fmtNum(r.value))}${unit}</span>
    <span class="todo-hint">${esc(fmtWhen(r.at))} · ${esc(r.source)}${r.note ? ` · ${esc(r.note)}` : ''}</span></li>`).join('');
}

const _ADD_HTML = `<div class="entity-meter-add">
  <input class="todo-input" data-new="name" placeholder="Meter, e.g. Mileage" aria-label="Meter name">
  <input class="todo-input entity-meter-input" data-new="unit" placeholder="Unit, e.g. km" aria-label="Unit">
  <input class="todo-input entity-meter-input" type="number" step="any" data-new="value" placeholder="Reading" aria-label="Current reading">
  <button type="button" class="memory-toolbar-btn" data-act="meter-add">Add meter</button>
</div>`;

/** Draw the meters of entity `entityId` into `host`; `onChanged()` after a write. */
export async function mountMeters(host, entityId, { onChanged = () => {} } = {}) {
  if (!host || !entityId) return;
  let meters = [];
  const draw = () => {
    host.innerHTML = `<ul class="entity-list entity-meters">${meters.map(_meterHtml).join('') || '<li class="todo-hint">No meters yet.</li>'}</ul>${_ADD_HTML}`;
  };
  const load = async () => {
    try { meters = await meterApi.list(entityId); } catch (err) { host.innerHTML = `<span class="todo-hint">${esc(err.message || "Couldn't load meters.")}</span>`; return; }
    draw();
  };
  const done = async (msg) => { if (msg) showToast(msg); await load(); onChanged(); };
  const fail = (err) => showToast(err?.message || 'Something went wrong', { kind: 'error' });
  const meterOf = (el) => meters.find(m => m.id === el.closest('[data-meter]')?.dataset.meter);

  host.addEventListener('keydown', async (e) => {
    if (e.key !== 'Enter') return;
    const input = e.target.closest('[data-act="meter-reading"]');
    if (!input || input.value.trim() === '') return;
    e.preventDefault();
    const m = meterOf(input);
    try { await meterApi.reading(m.id, Number(input.value)); } catch (err) { fail(err); return; }
    await done('Reading saved');
  });
  host.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]');
    if (!btn || btn.tagName === 'INPUT') return;
    const act = btn.dataset.act;
    if (act === 'meter-add') {
      const v = k => host.querySelector(`[data-new="${k}"]`)?.value.trim() || '';
      if (!v('name')) { host.querySelector('[data-new="name"]')?.focus(); return; }
      try { await meterApi.create(entityId, { name: v('name'), unit: v('unit'), value: v('value') === '' ? null : Number(v('value')) }); } catch (err) { fail(err); return; }
      await done('Meter added');
      return;
    }
    const m = meterOf(btn);
    if (!m) return;
    const li = btn.closest('[data-meter]');
    if (act === 'meter-serviced') {
      const typed = li.querySelector('[data-act="meter-reading"]')?.value.trim();
      try { await meterApi.serviced(m.id, typed ? Number(typed) : null); } catch (err) { fail(err); return; }
      await done('Marked serviced');
    } else if (act === 'meter-history') {
      const list = li.querySelector('.entity-meter-history');
      const open = list.hidden;
      list.hidden = !open;
      btn.setAttribute('aria-expanded', String(open));
      if (open) {
        list.innerHTML = '<li class="todo-hint">Loading…</li>';
        try { list.innerHTML = _historyHtml(await meterApi.history(m.id), m); } catch (err) { list.innerHTML = `<li class="todo-hint">${esc(err.message || "Couldn't load the history.")}</li>`; }
      }
    } else if (act === 'meter-rule') {
      const box = li.querySelector('.entity-meter-rule');
      box.hidden = !box.hidden;
      if (!box.hidden) box.querySelector('[data-rule="every"]')?.focus();
    } else if (act === 'meter-rule-save') {
      const val = k => li.querySelector(`[data-rule="${k}"]`).value.trim();
      try { await meterApi.update(m.id, { every: val('every') === '' ? null : Number(val('every')), margin: val('margin') === '' ? null : Number(val('margin')) }); } catch (err) { fail(err); return; }
      await done('Rule saved');
    } else if (act === 'meter-webhook') {
      if (m.webhook && !await styledConfirm('Make a new webhook URL? The old one stops working.', { title: 'New webhook URL', confirmText: 'Make new URL' })) return;
      let out;
      try { out = await meterApi.token(m.id, true); } catch (err) { fail(err); return; }
      const url = `${ORIGIN()}${out.webhook_path || ''}`;
      const copied = await copyText(url).catch(() => false);
      showToast(copied ? 'Webhook URL copied. POST {"value": n} to it.' : `Webhook URL: ${url}`, { duration: 8000 });
      await load();
    } else if (act === 'meter-remove') {
      if (!await styledConfirm(`Remove the meter ${m.name} and its history?`, { title: 'Remove meter', confirmText: 'Remove', danger: true })) return;
      try { await meterApi.remove(m.id); } catch (err) { fail(err); return; }
      await done('Meter removed');
    }
  });
  await load();
}

export default { mountMeters, meterApi, fmtNum, dueText };
