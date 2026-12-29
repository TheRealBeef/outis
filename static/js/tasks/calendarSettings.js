/** Calendar settings dialog. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { errorText } from '../ui/widgets/panelStates.js';
import { attachColorPicker } from '../ui/theme/colorPicker.js?v=20261027b9';
import { smallDialog } from '../ui/window/shell.js';
import { openSettingsPage } from '../settings/toolSettings.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { esc as _e } from '../ui/widgets/escape.js';
import Storage from '../ui/boot/storage.js';
import { calState } from './calendarState.js';
import { API_BASE, _fetchCalendars, _syncCaldav, LS_KEY } from './calendarData.js';
import { _render } from './calendarRender.js';


function _calendarSettingsColor(color) {
  return /^#[0-9a-f]{6}$/i.test(String(color || '')) ? String(color).toLowerCase() : '#5b8abf';
}

// smallDialog handles Escape, backdrop, Tab trap, focus.
export let _calSettingsDlg = null;
const _CAL_SETTINGS_ICON = svgIcon('calendar-days', { size: 14 });
export async function _showCalSettings() {
  if (_calSettingsDlg?.isOpen()) { _calSettingsDlg.close(); _calSettingsDlg = null; return; }

  const cals = calState._calendars;

  const dlg = smallDialog({
    id: 'cal-settings-panel', title: 'Calendar settings', className: 'cal-settings-dialog',
    portal: true, icon: _CAL_SETTINGS_ICON,
    body: `
      <div class="cal-settings-body" style="display:flex;flex-direction:column;gap:16px;">
        <div>
          <div style="font-size:var(--text-xs);opacity:max(0.5, var(--dim-min));margin-bottom:6px;">Subscribed calendars</div>
          <div style="font-size:calc(10px * var(--font-scale));opacity:max(0.6, var(--dim-min));margin-bottom:6px;">Read-only layers (CalDAV, imported .ics). Your own items are tasks.</div>
          ${cals.length ? '' : '<div class="cal-settings-empty" style="font-size:var(--text-xs);opacity:max(0.7, var(--dim-min));">None yet: import an .ics file below or connect CalDAV.</div>'}
          <div id="cal-settings-list" style="display:flex;flex-direction:column;gap:4px;">
            ${cals.map(c => `
              <div class="cal-settings-row" data-id="${_e(c.href)}" style="display:flex;align-items:center;gap:8px;padding:6px 8px;border-radius:6px;background:color-mix(in srgb, var(--fg) 4%, transparent);">
                <input type="text" value="${_e(c.name)}" class="cal-s-name" style="flex:1;min-width:0;background:none;border:1px solid ${_calendarSettingsColor(c.color)};border-radius:4px;padding:3px 6px;color:var(--fg);font-size:var(--text-sm);" />
                <input type="color" value="${_calendarSettingsColor(c.color)}" class="cal-s-color" title="Calendar colour" aria-label="Calendar colour for ${_e(c.name)}" style="width:24px;height:24px;border:none;background:none;cursor:pointer;padding:0;border-radius:50%;overflow:hidden;flex-shrink:0;" />
                <button class="cal-s-del" title="Remove this calendar" aria-label="Remove ${_e(c.name)}" style="background:none;border:none;color:var(--accent);opacity:max(0.75, var(--dim-min));cursor:pointer;padding:2px;display:flex;">${svgIcon('trash-2', { size: 13 })}</button>
              </div>
            `).join('')}
          </div>
        </div>
        <div style="border-top:1px solid var(--border);padding-top:12px;">
          <div style="font-size:var(--text-xs);opacity:max(0.5, var(--dim-min));margin-bottom:6px;">Import calendar</div>
          <div style="font-size:calc(10px * var(--font-scale));opacity:max(0.6, var(--dim-min));margin-bottom:6px;">An .ics file becomes a read-only calendar here. Google Calendar, Apple Calendar and Outlook all export .ics files.</div>
          <div class="cal-settings-actions" style="gap:8px;align-items:center;">
            <span id="cal-import-status" style="font-size:var(--text-xs);opacity:max(0.6, var(--dim-min));"></span>
            <label class="memory-toolbar-btn" style="cursor:pointer;">
              ${svgIcon('upload', { size: 11, attrs: 'style="margin-right:3px;"' })}
              <span>Import .ics</span>
              <input type="file" accept=".calendar,.ics,.ical" id="cal-import-file" style="display:none;" />
            </label>
          </div>
        </div>
        <div style="border-top:1px solid var(--border);padding-top:12px;">
          <div style="font-size:var(--text-xs);opacity:max(0.5, var(--dim-min));margin-bottom:6px;">Export calendar</div>
          <div style="font-size:calc(10px * var(--font-scale));color:var(--color-muted);margin-bottom:6px;">Download a calendar as .ics for backup or to import into another app.</div>
          <div class="cal-settings-actions" style="gap:6px;align-items:center;flex-wrap:wrap;">
            ${cals.map(c => `
              <button class="memory-toolbar-btn cal-s-export-chip" data-id="${_e(c.href)}" title="Download ${_e(c.name)}.ics" style="cursor:pointer;">
                ${svgIcon('download', { size: 11, attrs: 'style="margin-right:3px;"' })}
                <span>${_e(c.name)}</span>
              </button>
            `).join('')}
          </div>
        </div>
        <div style="border-top:1px solid var(--border);padding-top:12px;">
          <div style="font-size:var(--text-xs);opacity:max(0.5, var(--dim-min));margin-bottom:6px;">Week starts on</div>
          <div class="cal-week-start-toggle" role="group" aria-label="Week starts on">
            <button id="cal-wstart-mon" class="cal-week-start-btn ${!calState._weekStartSun ? 'active' : ''}" type="button" aria-pressed="${!calState._weekStartSun}">Monday</button>
            <button id="cal-wstart-sun" class="cal-week-start-btn ${calState._weekStartSun ? 'active' : ''}" type="button" aria-pressed="${calState._weekStartSun}">Sunday</button>
          </div>
        </div>
        <div style="border-top:1px solid var(--border);padding-top:12px;">
          <div style="font-size:var(--text-xs);opacity:max(0.5, var(--dim-min));margin-bottom:6px;">Sync</div>
          <div style="font-size:calc(10px * var(--font-scale));color:var(--color-muted);margin-bottom:6px;">Pulls events from your CalDAV server. To connect or change CalDAV credentials, open <a href="#" id="cal-settings-open-caldav" style="color:var(--accent);text-decoration:none;font-weight:600;">Settings → Integrations</a>.</div>
          <div class="cal-settings-actions" style="gap:8px;align-items:center;flex-wrap:wrap;">
            <span id="cal-settings-sync-status" class="cal-settings-sync-status"></span>
            <button class="memory-toolbar-btn" id="cal-settings-sync-now" style="cursor:pointer;">
              ${svgIcon('refresh-cw', { size: 11, attrs: 'style="margin-right:3px;"' })}
              <span>Sync now</span>
            </button>
          </div>
        </div>
      </div>`,
  });
  _calSettingsDlg = dlg;
  if (dlg.closeBtn) {
    dlg.closeBtn.id = 'cal-settings-close';
    dlg.closeBtn.setAttribute('aria-label', 'Close calendar settings');
  }
  dlg.overlay.dataset.noMinimize = 'true';
  const overlay = dlg.box;
  const cleanup = () => dlg.close();

  const _monBtn = overlay.querySelector('#cal-wstart-mon');
  const _sunBtn = overlay.querySelector('#cal-wstart-sun');
  const _applyWeekStartActive = () => {
    _monBtn?.classList.toggle('active', !calState._weekStartSun);
    _sunBtn?.classList.toggle('active', calState._weekStartSun);
    _monBtn?.setAttribute('aria-pressed', (!calState._weekStartSun).toString());
    _sunBtn?.setAttribute('aria-pressed', calState._weekStartSun.toString());
  };
  const _announceWeekStart = () => {
    const ev = new CustomEvent('outis:cal-week-start', { detail: calState._weekStartSun ? 'sun' : 'mon' });
    ev.source = 'calendar';
    window.dispatchEvent(ev);
  };
  _monBtn?.addEventListener('click', () => {
    calState._weekStartSun = false;
    Storage.set('cal-week-start', 'mon');
    _applyWeekStartActive();
    if (calState._open) _render();
    _announceWeekStart();
  });
  _sunBtn?.addEventListener('click', () => {
    calState._weekStartSun = true;
    Storage.set('cal-week-start', 'sun');
    _applyWeekStartActive();
    if (calState._open) _render();
    _announceWeekStart();
  });

  overlay.querySelectorAll('.cal-settings-row').forEach(row => {
    const id = row.dataset.id;
    const colorInput = row.querySelector('.cal-s-color');
    const nameInput = row.querySelector('.cal-s-name');
    const delBtn = row.querySelector('.cal-s-del');

    let saveTimer;
    const save = () => {
      clearTimeout(saveTimer);
      saveTimer = setTimeout(async () => {
        await fetch(`${API_BASE}/api/calendar/calendars/${id}?name=${encodeURIComponent(nameInput.value)}&color=${encodeURIComponent(colorInput.value)}`, { method: 'PUT' });
        if (uiModule?.showToast) uiModule.showToast(`Saved “${nameInput.value || 'calendar'}”`);
        const c = calState._calendars.find(c => c.href === id);
        if (c) { c.name = nameInput.value; c.color = colorInput.value; }
        for (const uid of Object.keys(calState._allEvents)) {
          if (calState._allEvents[uid].calendar_href === id) {
            calState._allEvents[uid].color = colorInput.value;
            calState._allEvents[uid].calendar = nameInput.value;
          }
        }
        Storage.remove(LS_KEY);
        calState._fetchedRanges = [];
        _render();
      }, 300);
    };
    const syncNameColor = () => {
      nameInput.style.borderColor = colorInput.value;
    };
    colorInput.addEventListener('input', () => {
      syncNameColor();
      save();
    });
    nameInput.addEventListener('change', save);
    try { attachColorPicker(colorInput); } catch (_) {}

    delBtn.addEventListener('click', async () => {
      const name = nameInput.value;
      if (!await window.styledConfirm(`Remove the calendar "${name}"? Its events leave Outis; a CalDAV calendar comes back on the next sync while its account stays.`, { confirmText: 'Remove', danger: true })) return;
      await fetch(`${API_BASE}/api/calendar/calendars/${id}`, { method: 'DELETE' });
      row.remove();
      calState._allEvents = {}; calState._fetchedRanges = []; Storage.remove(LS_KEY);
      calState._calendars = calState._calendars.filter(c => c.href !== id);
      _render();
    });
  });

  overlay.querySelector('#cal-import-file').addEventListener('change', async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const status = overlay.querySelector('#cal-import-status');
    status.textContent = 'Importing...';
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await fetch(`${API_BASE}/api/calendar/import`, { method: 'POST', body: fd, credentials: 'same-origin' });
      let data = null, raw = '';
      try { data = await res.clone().json(); } catch (_) { raw = await res.text().catch(() => ''); }
      if (res.ok && data && data.ok) {
        status.textContent = `${data.imported} events in the read-only calendar "${data.calendar}"` + (data.skipped ? ` (${data.skipped} skipped)` : '');
        calState._allEvents = {}; calState._fetchedRanges = []; Storage.remove(LS_KEY);
        await _fetchCalendars();
        _render();
      } else {
        const reason = (data && (data.detail || data.error)) || raw.slice(0, 200) || `HTTP ${res.status}`;
        status.textContent = `Import failed: ${reason}`;
        console.error('Calendar import failed', res.status, data || raw);
      }
    } catch (err) {
      status.textContent = errorText(err, 'The import failed.');
      console.error('Calendar import threw', err);
    }
    e.target.value = '';
  });

  overlay.querySelectorAll('.cal-s-export-chip').forEach(chip => {
    chip.addEventListener('click', () => {
      window.open(`${API_BASE}/api/calendar/export/${chip.dataset.id}`, '_blank');
    });
  });

  overlay.querySelector('#cal-settings-sync-now')?.addEventListener('click', async (e) => {
    const btn = e.currentTarget;
    const status = overlay.querySelector('#cal-settings-sync-status');
    btn.disabled = true;
    status.classList.remove('is-error');
    status.textContent = 'Syncing…';
    const data = await _syncCaldav(true) || {};
    if (data.errors && data.errors.length) {
      status.classList.add('is-error');
      status.textContent = `Sync failed: ${data.errors[0]}`;
    } else {
      status.classList.remove('is-error');
      const parts = [];
      if (data.events) parts.push(`${data.events} events`);
      if (data.deleted) parts.push(`${data.deleted} removed`);
      status.textContent = parts.length ? `Synced — ${parts.join(', ')}` : 'Synced — no changes';
      calState._allEvents = {}; calState._fetchedRanges = [];
      Storage.remove(LS_KEY);
      await _fetchCalendars();
      _render();
      const reopenWith = !!document.getElementById('cal-settings-panel');
      cleanup();
      if (reopenWith) _showCalSettings();
    }
    btn.disabled = false;
  });

  overlay.querySelector('#cal-settings-open-caldav')?.addEventListener('click', (e) => {
    e.preventDefault();
    cleanup();
    openSettingsPage('integrations');
  });
}
