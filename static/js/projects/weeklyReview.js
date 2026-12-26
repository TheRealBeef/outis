import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { relTime } from '../ui/widgets/relTime.js';
import { upgradeDateFields } from '../ui/widgets/dateField.js';

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

function _url(pid) { return `/api/projects/${encodeURIComponent(pid)}/review`; }

function _draw(el, ctx, st) {
  const on = !!st.enabled;
  const w = ctx.writable;
  const days = DAYS.map((d, i) => `<option value="${i}"${i === st.day ? ' selected' : ''}>${d}s</option>`).join('');
  const when = on && st.next_run ? `Next ${esc(relTime(st.next_run))}` : '';
  const last = st.last_run ? `Last ${esc(relTime(st.last_run))}` : '';
  el.innerHTML = `
    <div class="project-repo-setup project-review-line">
      <label class="project-new-switch"><span class="admin-switch"><input type="checkbox" data-f="on"${on ? ' checked' : ''}${w ? '' : ' disabled'}><span class="admin-slider"></span></span><span>Weekly next steps</span></label>
      ${on && w ? `<select class="settings-select" data-f="day" aria-label="Review day">${days}</select>
        <input class="settings-select" data-f="time" type="time" value="${esc(st.time || '08:00')}" aria-label="Review time">` : ''}
      <span class="project-muted">${[when, last].filter(Boolean).join(' · ') || 'Updates the card, proposes next steps as tasks you approve, adds a Log line'}</span>
      ${on && w && st.automation_id ? `<button type="button" class="memory-toolbar-btn" data-act="run">${icon('play', { size: 12 })}<span>Run now</span></button>` : ''}
      ${st.chat_id && ctx.openChat ? `<button type="button" class="memory-toolbar-btn" data-act="chat">${icon('message-square', { size: 12 })}<span>Review chat</span></button>` : ''}
    </div>`;
  const save = async (body) => {
    try {
      const out = await apiJson(_url(ctx.pid), { method: 'PUT', body });
      if (el.isConnected) _draw(el, ctx, out);
    } catch (err) { uiModule.showError(errorText(err)); if (el.isConnected) _draw(el, ctx, st); }
  };
  el.querySelector('[data-f="on"]')?.addEventListener('change', (e) => save({ enabled: e.currentTarget.checked }));
  el.querySelector('[data-f="day"]')?.addEventListener('change', (e) => save({ enabled: true, day: Number(e.currentTarget.value) }));
  el.querySelector('[data-f="time"]')?.addEventListener('change', (e) => { if (e.currentTarget.value) save({ enabled: true, time: e.currentTarget.value }); });
  el.querySelector('[data-act="chat"]')?.addEventListener('click', () => ctx.openChat(st.chat_id));
  upgradeDateFields(el);
  el.querySelector('[data-act="run"]')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      await apiJson(`/api/automations/${encodeURIComponent(st.automation_id)}/run`, { method: 'POST' });
      uiModule.showToast('Weekly next steps started; its next steps arrive in the review chat');
    } catch (err) { uiModule.showError(errorText(err)); btn.disabled = false; }
  });
}

/** Mount the review line into `el` (Overview). `ctx`: {pid, writable, openChat?(sid)}. */
export function mountWeeklyReview(el, ctx) {
  if (!el || !ctx?.pid) return;
  apiJson(_url(ctx.pid)).then(st => { if (el.isConnected) _draw(el, ctx, st); })
    .catch(e => { if (el.isConnected) el.innerHTML = `<p class="project-muted">${esc(errorText(e))}</p>`; });
}
