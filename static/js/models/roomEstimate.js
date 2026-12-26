// Room estimator widget: what a model's NInfer start takes on the GPU (server: POST
// /api/model-hosts/{id}/estimate, src/models/room_estimate.py). Three blocks: Model (fixed by the model and its
// settings), Context (KV: context x lanes, KV type), Leftover (with experts in host RAM and the automatic cache:
// the expert cache); a line per block lists the parts it sums, the other reserves by where they sit, each MiB
// once; each with its ± error bar (hover / focus: the settings that move it). The verdict uses Model + Context +
// bar, unless the engine's own numbers (`engine_check`) decide it; the most context that fits with these settings,
// "since the last start" lines, host RAM, notes. Live: updateRoomEstimate on each field change (debounced; an
// older answer never replaces a newer one). mountRoomEstimate(el, { host, model, profile }) host = endpoint id,
// profile = full or partial updateRoomEstimate(el, profile) profile merged over the mounted one

import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { loadingHtml, errorHtml, errorText } from '../ui/widgets/panelStates.js';

const DEBOUNCE_MS = 150;
const STATE = new WeakMap();

const fmtMib = (n) => (n == null ? '?' : `${Math.round(n).toLocaleString()} MiB`);
const fmtGib = (n) => (n == null ? '?' : (Math.abs(n) >= 1024 ? `${(n / 1024).toFixed(1)} GiB` : fmtMib(n)));
const fmtK = (n) => (n == null ? '?' : `${Math.round(n / 1000)}k`);
const SOURCE = { measured: 'measured (this exact config)', learned: 'solved from earlier starts', estimated: 'engine figure' };
const BLOCK_HELP = {
  model: 'Fixed by the model and its settings: weights, drafter, vision tower, workspace, CUDA graphs, per-request state, snapshots',
  context: 'Grows with the context window, concurrent requests and the KV type',
  leftover: 'Free GPU memory with these settings',
};
const CACHE_HELP = 'Experts in host RAM, automatic cache: the GPU memory the start leaves holds the most routed experts';
const WITHIN = [
  ['outside', 'In use before the start (not in the bar)'],
  ['verdict', 'Kept by the verdict'],
  ['transient', 'Only while the server starts'],
  ['expert_cache', 'Inside the expert cache'],
  ['kept_free', 'Kept free'],
];

function partTitle(p) {
  return `${p.label}: ${fmtMib(p.mib)} (${p.source_text || SOURCE[p.source] || p.source})${p.detail ? `\n${p.detail}` : ''}`;
}

function bar(b) {
  return b.error_mib ? ` ±${fmtGib(b.error_mib)}` : '';
}

function blockTitle(b) {
  const help = b.expert_cache ? `${CACHE_HELP}${b.measured_mib ? `; ${fmtGib(b.measured_mib)} at the last start of these settings` : ''}` : BLOCK_HELP[b.key];
  const lines = [`${b.label}: ${fmtGib(b.mib)}${bar(b)}`, help || ''];
  if ((b.settings || []).length) lines.push(`Moved by: ${b.settings.join(', ')}`);
  if ((b.unmeasured || []).length) lines.push(`Not yet measured (engine figures): ${b.unmeasured.join(', ')}`);
  return lines.filter(Boolean).join('\n');
}

function segHtml(b, scale) {
  const w = Math.max(0, (b.mib / scale) * 100);
  return `<span class="room-seg" data-part="${esc(b.key)}" tabindex="0" role="listitem"
    style="width:${w.toFixed(2)}%" title="${esc(blockTitle(b))}" aria-label="${esc(blockTitle(b))}"></span>`;
}

function legendHtml(b) {
  return `<li class="room-key" data-part="${esc(b.key)}" title="${esc(blockTitle(b))}">
    <span class="room-swatch" aria-hidden="true"></span><span class="room-key-label">${esc(b.label)}</span>
    <span class="room-key-mib">${esc(fmtGib(b.mib))}${esc(bar(b))}</span>${(b.unmeasured || []).length ? '<span class="room-key-est">partly engine figures</span>' : ''}</li>`;
}

function headline(r, left) {
  if (r.fits == null) return { cls: 'unknown', text: r.budget_mib == null ? 'GPU size not known yet' : 'Unknown' };
  const eng = r.engine_check;  // the engine's own refusal numbers win over the blocks
  if (!r.fits && eng?.short_mib) return { cls: 'wont_fit', text: `Won't fit · ${fmtGib(eng.short_mib)} short (engine numbers)` };
  if (!r.fits) return { cls: 'wont_fit', text: `Won't fit${left && left.mib < 0 ? ` · ${fmtGib(-left.mib)} over` : ''}` };
  if (left?.expert_cache) return { cls: 'fits', text: `Fits · expert cache ${fmtGib(left.mib)}` };
  return { cls: 'fits', text: `Fits${left ? ` · ${fmtGib(left.mib)} left over` : ''}` };
}

const reserveTitle = (p) => `${p.label}: ${fmtMib(p.mib)}${p.setting ? ` (setting ${p.setting})` : ''}${p.basis ? `; ${p.basis}` : ''}${p.detail ? `\n${p.detail}` : ''}`;
const spanOf = (title, text) => `<span title="${esc(title)}">${esc(text)}</span>`;

/** One line per bar block: the parts it sums (each MiB once); the workspace lists what it holds. */
function blockPartsHtml(r, b, res) {
  const parts = Object.fromEntries((r.parts || []).map(p => [p.key, p]));
  const shown = (b.parts || []).map(k => parts[k]).filter(Boolean);
  if (!shown.length) return '';
  const inner = res.filter(x => x.within === 'workspace');
  const items = shown.map(p => {
    const line = res.find(x => x.key === p.key && (x.within === 'model' || x.within === 'context'));
    const title = `${partTitle(p)}${line?.setting ? `\nsetting ${line.setting}` : ''}${line?.detail && line.detail !== p.detail ? `\n${line.detail}` : ''}`;
    let text = `${p.label} ${fmtGib(p.mib)}`;
    if (p.key === 'workspace' && (inner.length || line?.lent_mib)) {
      const sub = inner.map(x => `${x.label.toLowerCase()} ${fmtGib(x.mib)}`).join(', ');
      const lent = line?.lent_mib ? `${fmtGib(line.lent_mib)} of it lent to the expert cache between prompts` : '';
      text += ` (${[sub ? `holds ${sub}` : '', lent].filter(Boolean).join('; ')})`;
    }
    return spanOf(title, text);
  });
  return `<div class="admin-toggle-sub room-reserves" data-block="${esc(b.key)}">${esc(b.label)} ${esc(fmtGib(b.mib))}: ${items.join(' · ')}</div>`;
}

function render(el) {
  const st = STATE.get(el);
  const r = st?.room;
  if (!r) return;
  const blocks = r.blocks || [];
  if (!(r.parts || []).length || !blocks.length) {
    el.dataset.verdict = 'unknown';
    el.innerHTML = `<div class="room-head"><strong>Unknown</strong></div>${(r.notes || []).map(n => `<div class="admin-toggle-sub">${esc(n)}</div>`).join('')}`;
    return;
  }
  const by = Object.fromEntries(blocks.map(b => [b.key, b]));
  const left = by.leftover;
  const budget = r.budget_mib;
  const used = (by.model?.mib || 0) + (by.context?.mib || 0);
  const scale = Math.max(budget || 0, used) || 1;
  const h = headline(r, left);
  el.dataset.verdict = h.cls;
  const over = budget != null && used > budget;
  const ctx = r.max_context_that_fits;
  const bounds = r.max_context_host_ram != null
    ? ` (host RAM ${fmtK(r.max_context_host_ram)}, GPU ${r.max_context_gpu != null ? fmtK(r.max_context_gpu) : '?'})` : '';
  const sub = [
    budget != null ? `GPU ${fmtGib(r.gpu_total_mib)}, ${fmtGib(r.reserve_mib)} in use by others and the driver` : 'GPU size not known yet',
    ctx != null ? `most context that fits with these settings: ${fmtK(ctx)}${bounds}` : '',
  ].filter(Boolean).join(' · ');
  const shown = blocks.filter(b => b.key !== 'leftover' || b.mib > 0);
  const res = r.reserves || [];
  const perBlock = blocks.filter(b => b.key !== 'leftover').map(b => blockPartsHtml(r, b, res)).join('');
  const groups = WITHIN.map(([w, label]) => {
    const rows = res.filter(x => x.within === w);
    return rows.length ? `<div class="admin-toggle-sub room-reserves" data-within="${w}">${esc(label)}: ${rows.map(x => spanOf(reserveTitle(x), `${x.label} ${fmtGib(x.mib)}`)).join(' · ')}</div>` : '';
  }).join('');
  const inCache = Object.fromEntries(res.filter(x => x.within === 'host_cache').map(x => ['host_cache', x]));
  const hostRows = (r.host_parts || []).map(p => spanOf(partTitle(p) + (inCache[p.key] ? `\n${reserveTitle(inCache[p.key])}` : ''),
    `${p.label} ${fmtGib(p.mib)}${inCache[p.key] ? ` (${fmtGib(inCache[p.key].mib)} pinned at start)` : ''}`));
  const keep = res.find(x => x.within === 'host');
  if (keep && hostRows.length) hostRows.push(spanOf(reserveTitle(keep), `${keep.label} ${fmtGib(keep.mib)}`));
  const host = hostRows.length ? `<div class="admin-toggle-sub room-host">Host RAM: ${hostRows.join(' · ')}</div>` : '';
  const reserves = perBlock + groups;
  const starts = (n) => `${n} measured start${n === 1 ? '' : 's'}`;
  const basis = r.confidence === 'estimated' ? 'Engine figures: each start of this model measures them'
    : r.confidence === 'measured' ? 'Measured: these exact settings started before'
      : r.observations ? `${r.confidence === 'solved' ? 'Solved' : 'Partly solved'} from ${starts(r.observations)}` : '';
  const changes = (r.changes || []).length
    ? `<div class="admin-toggle-sub room-changes-head">Since the last start</div><ul class="ms-notes room-changes">${r.changes.map(c => `<li>${esc(c.text)}</li>`).join('')}</ul>` : '';
  el.innerHTML = `<div class="room-head"><strong class="room-verdict">${esc(h.text)}</strong></div>
    <div class="room-bar${over ? ' is-over' : ''}" role="list" aria-label="GPU memory: model, context, leftover">${shown.map(b => segHtml(b, scale)).join('')}${over ? `<span class="room-budget" style="left:${((budget / scale) * 100).toFixed(2)}%" title="GPU ${esc(fmtGib(budget))} available"></span>` : ''}</div>
    <ul class="room-legend">${blocks.map(legendHtml).join('')}</ul>
    <div class="admin-toggle-sub room-sub">${esc(sub)}</div>
    ${changes}
    ${reserves}
    ${host}
    ${(r.notes || []).length ? `<ul class="ms-notes">${r.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul>` : ''}
    ${basis ? `<div class="admin-toggle-sub room-basis">${esc(basis)}</div>` : ''}`;
}

async function fetchRoom(el) {
  const st = STATE.get(el);
  if (!st) return;
  const seq = ++st.seq;
  el.classList.add('is-stale');
  try {
    const out = await apiJson(`/api/model-hosts/${encodeURIComponent(st.host)}/estimate`,
      { body: { model: st.model || '', profile: st.profile || {} }, fallback: 'No estimate.' });
    if (STATE.get(el) !== st || seq !== st.seq) return;
    st.room = out;
    render(el);
  } catch (err) {
    if (STATE.get(el) !== st || seq !== st.seq) return;
    el.dataset.verdict = 'unknown';
    el.innerHTML = errorHtml({ text: errorText(err, 'No estimate.'), compact: true });
  } finally {
    if (STATE.get(el) === st && seq === st.seq) el.classList.remove('is-stale');
  }
}

export function mountRoomEstimate(el, { host, model, profile } = {}) {
  if (!el) return;
  const old = STATE.get(el);
  if (old?.timer) clearTimeout(old.timer);
  STATE.set(el, { host, model: model || profile?.model || '', profile: { ...(profile || {}) }, seq: 0, timer: null, room: null });
  el.classList.add('room-estimate');
  el.innerHTML = loadingHtml('Estimating…');
  fetchRoom(el);
}

export function updateRoomEstimate(el, profile) {
  const st = el && STATE.get(el);
  if (!st) return;
  st.profile = { ...st.profile, ...(profile || {}) };
  if (profile?.model) st.model = profile.model;
  el.classList.add('is-stale');
  clearTimeout(st.timer);
  st.timer = setTimeout(() => fetchRoom(el), DEBOUNCE_MS);
}

export function roomEstimateOf(el) {
  return (el && STATE.get(el)?.room) || null;
}
