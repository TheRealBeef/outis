/** System review quality block. Rate per area this week vs earlier weeks, worst
 * examples, notes on what went wrong (written by the weekly review; Dismiss drops one). Data: GET
 * /api/lookout/quality. */

const NOTES_SHOWN = 5;

let _q = null;
let _all = false;
let _loading = false;
let _hooks = { render: () => {}, post: null, toast: () => {}, esc: s => String(s ?? '') };

export function initQuality(hooks) { _hooks = { ..._hooks, ...hooks }; }

const pct = v => (v === null || v === undefined) ? '-' : `${Math.round(Number(v) * 100)}%`;

export async function loadQuality() {
  if (_loading) return;
  _loading = true;
  try {
    const q = await fetch('/api/lookout/quality', { credentials: 'same-origin' }).then(r => (r.ok ? r.json() : null));
    _q = q || { areas: [], worst: [], notes: [] };
  } catch (e) {
    console.warn('lookout quality', e);
    _q = _q || { areas: [], worst: [], notes: [] };
  } finally {
    _loading = false;
  }
  _hooks.render();
}

function _noteRow(n) {
  const esc = _hooks.esc;
  const links = (n.links || []).filter(l => String(l.href || '').startsWith('#'))
    .map(l => `<a href="${esc(l.href)}" class="lookout-quality-link">${esc(l.label || 'open')}</a>`).join(' ');
  return `<div class="lookout-card lookout-quality-note" data-note="${esc(n.id)}">`
    + `<div class="lookout-meta">${esc(n.area || '')} · ${esc(n.signal || '')}${n.week ? ` · ${esc(n.week)}` : ''}</div>`
    + `<div class="lookout-text">${esc(n.went_wrong || '')}</div>`
    + (n.asked ? `<div class="lookout-meta">Asked: ${esc(String(n.asked).slice(0, 240))}</div>` : '')
    + (n.should ? `<div class="lookout-meta">Should have: ${esc(n.should)}</div>` : '')
    + '<div class="lookout-actions">' + (links ? `<span class="lookout-meta">${links}</span>` : '')
    + `<button type="button" class="lookout-dismiss lookout-note-dismiss" data-note="${esc(n.id)}">Dismiss</button>`
    + '</div></div>';
}

export function qualityHtml() {
  const esc = _hooks.esc;
  if (!_q) {
    if (!_loading) setTimeout(loadQuality, 0);
    return '<div class="lookout-meta lookout-quality">Loading quality…</div>';
  }
  let html = '<div class="lookout-quality">';
  html += '<div class="lookout-lead">Quality by area, last 7 days</div>';
  const areas = _q.areas || [];
  if (!areas.length) {
    html += '<div class="lookout-meta">No agent turns or quality signals in the last 7 days.</div>';
  } else {
    html += '<div class="lookout-quality-table" role="table">'
      + '<div class="lookout-quality-row lookout-meta" role="row"><span>Area</span><span>Turns</span><span>Signals</span><span>Rate</span><span>Before</span></div>'
      + areas.map(a => {
        const worse = a.before !== null && a.before !== undefined && a.rate !== null && a.rate > a.before;
        const kinds = Object.entries(a.signals || {}).map(([k, n]) => `${k.replace(/_/g, ' ')} ${n}`).join(', ');
        return `<div class="lookout-quality-row" role="row" title="${esc(kinds)}"><span>${esc(a.area)}</span>`
          + `<span>${Number(a.turns) || 0}</span><span>${Number(a.total) || 0}</span>`
          + `<span class="${worse ? 'lookout-pane-warn' : ''}">${pct(a.rate)}</span><span>${pct(a.before)}</span></div>`;
      }).join('') + '</div>';
  }
  const worst = (_q.worst || []).slice(0, 5);
  if (worst.length) {
    html += '<ul class="lookout-text lookout-quality-worst">' + worst.map(s => `<li>${esc(s.area)}: ${esc(s.detail)}`
      + (s.link ? ` <a href="${esc(s.link)}" class="lookout-quality-link">open</a>` : '') + '</li>').join('') + '</ul>';
  }
  const notes = _q.notes || [];
  if (notes.length) {
    html += `<div class="lookout-lead">What went wrong (${notes.length} note${notes.length === 1 ? '' : 's'})</div>`
      + (_all ? notes : notes.slice(0, NOTES_SHOWN)).map(_noteRow).join('');
    if (notes.length > NOTES_SHOWN) {
      html += `<button type="button" class="lookout-dismiss lookout-notes-toggle">${_all ? 'Show fewer notes' : `Show all ${notes.length} notes`}</button>`;
    }
  }
  return html + '</div>';
}

/** True when the click was ours. */
export function qualityClick(btn) {
  if (btn.classList.contains('lookout-notes-toggle')) { _all = !_all; _hooks.render(); return true; }
  if (btn.classList.contains('lookout-note-dismiss')) {
    const id = btn.dataset.note;
    btn.disabled = true;
    _hooks.post(`/api/lookout/quality/notes/${encodeURIComponent(id)}/dismiss`, {})
      .then(() => {
        if (_q) _q = { ..._q, notes: (_q.notes || []).filter(n => n.id !== id) };
        _hooks.toast('Note dismissed');
        _hooks.render();
      })
      .catch(e => { btn.disabled = false; _hooks.toast(e.userMessage || 'Lookout could not dismiss the note.'); });
    return true;
  }
  return false;
}
