import * as api from './api.js';
import { esc, addDays } from './util.js';
import { fmtDate } from '../ui/widgets/fmtTime.js';
import { renderError, emptyHtml } from '../ui/widgets/panelStates.js';

function _level(n, max) {
  if (!n) return 0;
  if (max <= 4) return Math.min(4, n);
  return Math.min(4, Math.ceil((n / max) * 4));
}

function _labelCols(text) { return Math.ceil((String(text).length * 6.5 + 6) / 14); }

function _weekday(day) { return new Date(`${day}T00:00:00Z`).getUTCDay(); }

/** Heatmap HTML: one column per week (Monday first), one cell per day. */
export function heatmapHtml(stats) {
  const counts = new Map((stats.completed || []).map(c => [c.day, c.count]));
  const max = Math.max(0, ...counts.values());
  const lead = (_weekday(stats.start) + 6) % 7;
  const cells = [];
  for (let i = 0; i < lead; i++) cells.push('<span class="todo-heat-cell todo-heat-pad" aria-hidden="true"></span>');
  const months = [];
  let col = 0, lastMonth = '';
  for (let day = stats.start, i = lead; day <= stats.end; day = addDays(day, 1), i++) {
    const n = counts.get(day) || 0;
    col = Math.floor(i / 7);
    const month = day.slice(0, 7);
    if (month !== lastMonth && day.slice(8) <= '07') {
      const text = fmtDate(day, { day: false });
      // a label that would run into the one before is skipped
      const prev = months[months.length - 1];
      if (!prev || col - prev[0] >= _labelCols(prev[1])) months.push([col, text]);
      lastMonth = month;
    }
    const label = `${fmtDate(day, { year: true })}: ${n ? `${n} completed` : 'nothing completed'}`;
    cells.push(`<span class="todo-heat-cell" data-level="${_level(n, max)}" data-day="${day}" title="${esc(label)}"></span>`);
  }
  const weeks = col + 1;
  const monthRow = months.map(([c, m]) => `<span class="todo-heat-month" style="grid-column:${c + 1}">${esc(m)}</span>`).join('');
  return `<div class="todo-heat-scroll">
      <div class="todo-heat-months" style="grid-template-columns:repeat(${weeks}, var(--todo-heat-cell))" aria-hidden="true">${monthRow}</div>
      <div class="todo-heat" role="img" style="grid-template-columns:repeat(${weeks}, var(--todo-heat-cell))"
        aria-label="${esc(`${stats.total} tasks completed from ${fmtDate(stats.start, { year: true })} to ${fmtDate(stats.end, { year: true })}`)}">${cells.join('')}</div>
    </div>
    <div class="todo-heat-legend" aria-hidden="true">Less ${[0, 1, 2, 3, 4].map(l => `<span class="todo-heat-cell" data-level="${l}"></span>`).join('')} More</div>`;
}

function _tile(value, label, hint = '') {
  return `<div class="todo-stat"${hint ? ` title="${esc(hint)}"` : ''}><span class="todo-stat-value">${esc(String(value))}</span><span class="todo-stat-label">${esc(label)}</span></div>`;
}

export function statsHtml(stats) {
  const days = (n) => `${n} day${n === 1 ? '' : 's'}`;
  const tiles = [
    _tile(stats.today, 'Completed today'),
    _tile(stats.week, 'Last 7 days'),
    _tile(days(stats.streak?.current || 0), 'Current streak', 'Days in a row with at least one task completed'),
    _tile(days(stats.streak?.best || 0), 'Best streak', `Longest run in the last ${stats.days} days`),
    _tile(stats.open, 'Open'),
    _tile(stats.overdue, 'Overdue'),
  ].join('');
  const lists = (stats.lists || []).map(l => `<tr data-list="${esc(l.id)}" tabindex="0" role="link" title="Open ${esc(l.name)}">
      <th scope="row">${esc(l.name)}${l.closed ? ' <span class="todo-meta-text">(archived)</span>' : ''}</th>
      <td>${l.open}</td><td class="${l.overdue ? 'todo-stat-late' : ''}">${l.overdue}</td><td>${l.done}</td></tr>`).join('');
  return `<div class="todo-stats">
    <div class="todo-stat-tiles">${tiles}</div>
    <section class="todo-stats-section" aria-label="Completed per day">
      <div class="todo-group-head">Completed per day<span class="todo-group-count">${stats.total} in ${stats.days} days</span></div>
      ${heatmapHtml(stats)}
    </section>
    <section class="todo-stats-section" aria-label="Lists">
      <div class="todo-group-head">Lists</div>
      ${lists ? `<table class="todo-stats-lists"><thead><tr><th scope="col">List</th><th scope="col">Open</th><th scope="col">Overdue</th><th scope="col">Done (${stats.days} days)</th></tr></thead>
        <tbody>${lists}</tbody></table>` : emptyHtml({ text: 'No tasks yet.', compact: true })}
    </section>
    ${stats.wont_do ? `<div class="todo-hint">Won't do in this time: ${stats.wont_do} (not counted as completed).</div>` : ''}
  </div>`;
}

/** Draw the Stats view in `box`; h.openList(id) opens a list from its row. */
export async function renderStats(box, h = {}) {
  let stats;
  try { stats = await api.stats(); } catch (error) {
    renderError(box, { text: "Couldn't load the stats.", error, onRetry: () => renderStats(box, h) });
    return;
  }
  if (!box.isConnected) return;
  box.innerHTML = statsHtml(stats);
  const scroll = box.querySelector('.todo-heat-scroll');
  if (scroll) scroll.scrollLeft = scroll.scrollWidth;
  const open = (row) => { if (row?.dataset.list) h.openList?.(row.dataset.list); };
  box.querySelector('.todo-stats-lists')?.addEventListener('click', (e) => open(e.target.closest('tr[data-list]')));
  box.querySelector('.todo-stats-lists')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') open(e.target.closest('tr[data-list]'));
  });
}

