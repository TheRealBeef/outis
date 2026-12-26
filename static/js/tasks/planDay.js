import * as api from './api.js';
import { esc, icon } from './util.js';
import { fmtTime } from '../ui/widgets/fmtTime.js';

function _clock(hhmm) {
  if (!hhmm) return '';
  const [h, m] = hhmm.split(':').map(Number);
  const d = new Date();
  d.setHours(h, m, 0, 0);
  return fmtTime(d);
}

/**
 * Mount the plan card in `host`. h: {ui, error(e), changed(), openTask(id)}.
 * Returns {start(), clear(), busy()}.
 */
export function mountPlanDay(host, h) {
  let draft = null;
  let busy = false;

  const render = () => {
    if (!host) return;
    if (busy && !draft) {
      host.hidden = false;
      host.innerHTML = `<div class="todo-plan-card" aria-busy="true"><div class="todo-plan-head">${icon('plan', 13)}<span>Planning your day…</span></div></div>`;
      return;
    }
    if (!draft) { host.hidden = true; host.innerHTML = ''; return; }
    host.hidden = false;
    const rows = draft.plan.map((s, i) => `<li class="todo-plan-step" data-id="${esc(s.id)}">
        <span class="todo-plan-n">${i + 1}</span>
        <span class="todo-plan-time">${esc(_clock(s.time))}</span>
        <button type="button" class="todo-plan-title" data-act="plan-open">${esc(s.title)}</button>
        ${s.why ? `<span class="todo-plan-why">${esc(s.why)}</span>` : ''}
      </li>`).join('');
    host.innerHTML = `<div class="todo-plan-card" role="region" aria-label="Suggested plan for today">
      <div class="todo-plan-head">${icon('plan', 13)}<span>Suggested plan</span><span class="todo-hint">Draft: nothing changes until you apply it</span></div>
      ${draft.note ? `<p class="todo-plan-note">${esc(draft.note)}</p>` : ''}
      ${rows ? `<ol class="todo-plan-steps">${rows}</ol>` : '<p class="todo-hint">Nothing due today or overdue.</p>'}
      <div class="todo-plan-actions">
        ${rows ? `<button type="button" class="memory-toolbar-btn" data-act="plan-apply"${busy ? ' disabled' : ''}>${icon('check', 12)}<span>Apply</span></button>` : ''}
        <button type="button" class="memory-toolbar-btn" data-act="plan-dismiss">${icon('x', 12)}<span>Dismiss</span></button>
      </div>
    </div>`;
  };

  host?.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-act]');
    if (!btn || !draft) return;
    if (btn.dataset.act === 'plan-dismiss') { draft = null; render(); return; }
    if (btn.dataset.act === 'plan-open') { h.openTask(btn.closest('[data-id]').dataset.id); return; }
    if (btn.dataset.act !== 'plan-apply' || busy) return;
    busy = true; render();
    let out;
    try { out = await api.applyPlan(draft.plan); } catch (err) { busy = false; render(); h.error(err); return; }
    busy = false; draft = null; render();
    h.changed();
    const n = out?.changed || 0;
    if (!out?.run) { h.ui.showToast('The plan changed nothing'); return; }
    h.ui.undoToastFor(`Planned ${n} task${n === 1 ? '' : 's'}`, async () => {
      try { await api.undoTaskRun(out.run.id); h.ui.showToast('Put back'); } catch (err) { h.error(err); }
      h.changed();
    });
  });

  return {
    async start() {
      if (busy) return;
      busy = true; draft = null; render();
      try { draft = await api.planDay(); } catch (err) { h.error(err); draft = null; }
      busy = false; render();
    },
    clear() { draft = null; busy = false; render(); },
    busy: () => busy,
  };
}
