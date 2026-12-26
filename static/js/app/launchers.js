import Storage from '../ui/boot/storage.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import modelsModule from '../models/index.js';
import { calendarModule, galleryModule } from '../ui/boot/lazyModules.js';
import { deferRouteOpener } from '../ui/boot/startupShell.js';
import sessionModule from '../chat/sessions.js';
import { runHousekeeping, progressCount } from '../data/housekeepingRuns.js';
import automationsModule from '../automations/index.js?v=20261027b9';
import todosModule from '../tasks/index.js?v=20261027b9';
import entitiesModule from '../entities/index.js?v=20261027b9';
import * as researchPanelModule from '../research/panel.js?v=20261027b9';
import spinnerModule from '../ui/widgets/spinner.js';
import { getSettings } from '../ui/boot/appConfig.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { registerOpener, openWindow } from '../ui/window/registry.js';
import { API_BASE, el } from './env.js';

function _toggleResearch() { researchPanelModule.toggle(); }

async function _toggleStudio({ tab } = {}) {
  if (!galleryModule) return;
  if (tab) { galleryModule.openStudio({ tab }); return; }
  const Modals = await import('../ui/window/modalManager.js');
  if (!Modals.toggle('gallery-modal')) {
    if (galleryModule.isStudioOpen()) galleryModule.closeStudio();
    else galleryModule.openStudio();
  }
}

function _toggleAutomations() {
  if (!automationsModule) return;
  automationsModule.isAutomationsOpen() ? automationsModule.closeAutomations() : automationsModule.openAutomations();
}

async function _toggleTasks({ view } = {}) {
  // A view (deep link: board / matrix / gantt / calendar) opens on it, never toggles shut
  if (view) { await todosModule.openTodos({ view }); return; }
  const Modals = await import('../ui/window/modalManager.js');
  if (!Modals.toggle('todos-modal')) {
    todosModule.isTodosOpen() ? todosModule.closeTodos() : todosModule.openTodos();
  }
}

async function _toggleEntities() {
  const Modals = await import('../ui/window/modalManager.js');
  if (!Modals.toggle('entities-modal')) {
    entitiesModule.isEntitiesOpen() ? entitiesModule.closeEntities() : entitiesModule.openEntities();
  }
}

function _openLibraryWindow({ view } = {}) { sessionModule?.openLibrary(view); }

/** Openers for windows whose open logic lives here. */
export function registerWindowOpeners() {
  registerOpener('research', _toggleResearch);
  registerOpener('library', _openLibraryWindow);
  registerOpener('studio', _toggleStudio);
  registerOpener('automations', _toggleAutomations);
  registerOpener('tasks', _toggleTasks);
  registerOpener('entities', _toggleEntities);
}

export function wireToolLaunchers() {
  registerWindowOpeners();
}

export function wireRouteOpeners() {
  const urlPath = window.location.pathname;
  const _routeOpen = {
    '/calendar': () => calendarModule && calendarModule.openCalendar(),
    '/email':    () => {
      try { window.newChat?.(); } catch (_) {}
      openWindow('email');
      const _goFullscreen = () => {
        const modal = document.getElementById('email-lib-modal');
        if (!modal) return false;
        modal.classList.add('email-lib-fullscreen');
        return true;
      };
      _goFullscreen();
      requestAnimationFrame(_goFullscreen);
      setTimeout(_goFullscreen, 50);
      setTimeout(_goFullscreen, 200);
    },
    '/memory':   () => openWindow('memory'),
    '/skills':   () => openWindow('skills'),
    '/gallery':  () => openWindow('gallery'),
    '/studio':   () => openWindow('studio'),
    '/tasks':    () => openWindow('tasks'),
    '/automations': () => openWindow('automations'),
    '/library':  () => sessionModule && sessionModule.openLibrary && sessionModule.openLibrary(),
  };
  const _opener = _routeOpen[urlPath];
  deferRouteOpener(urlPath, _opener);
}

export function wireUserBar() {
  const chatsArchivedBtn = el('chats-archived-btn');
  if (chatsArchivedBtn) {
    chatsArchivedBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      openWindow('archive', { kind: 'chats' });
    });
  }

  fetch(`${API_BASE}/api/auth/status`, { credentials: 'same-origin' })
    .then(r => r.json())
    .then(d => {
      window._isAdmin = !!d.is_admin;
      if (d.auth_disabled) document.querySelectorAll('[data-needs-signin]').forEach(n => { n.hidden = true; });
      if (d.privileges) {
        window._userPrivileges = d.privileges;
        const p = d.privileges;
        if (!p.can_use_bash) {
          const bashToggle = document.getElementById('bash-toggle');
          if (bashToggle) bashToggle.closest('.chat-input-toggle')?.style.setProperty('display', 'none');
          const bashBtn = document.getElementById('bash-toggle-btn');
          if (bashBtn) bashBtn.style.display = 'none';
        }
        if (!p.can_use_documents) {
          const docBtn = document.getElementById('overflow-doc-btn');
          if (docBtn) docBtn.style.display = 'none';
          const docsBtn = document.getElementById('chat-docs-btn');
          if (docsBtn) docsBtn.style.display = 'none';
        }
        if (!p.can_use_research) {
          const resBtn = document.getElementById('research-toggle-btn');
          if (resBtn) resBtn.style.display = 'none';
          const resOverflow = document.getElementById('overflow-research-btn');
          if (resOverflow) resOverflow.style.display = 'none';
        }

      }
    })
    .catch(() => {});
}

export function wireListMenus() {
  const sortBtn = el('session-sort-btn');
  const sortDropdown = el('session-sort-dropdown');
  if (sortBtn && sortDropdown) {
    sortBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      sortDropdown.style.display = sortDropdown.style.display === 'block' ? 'none' : 'block';
      if (sortDropdown.style.display === 'block') armSortEsc();
    });
    document.addEventListener('click', () => { sortDropdown.style.display = 'none'; });
    // Escape closes it too
    const armSortEsc = toggledEscapeLayer(() => { sortDropdown.style.display = 'none'; sortBtn.focus(); },
      () => sortDropdown.style.display === 'block');
    sortDropdown.addEventListener('click', (e) => e.stopPropagation());

    sortDropdown.querySelectorAll('.sort-option').forEach(opt => {
      opt.addEventListener('click', () => {
        const mode = opt.dataset.sort;
        const current = sessionModule.getSortMode();
        if (current === mode) {
          sessionModule.setSortMode(null);
          sortDropdown.style.display = 'none';
          uiModule.showToast('Manual order');
        } else {
          sessionModule.setSortMode(mode);
          sortDropdown.style.display = 'none';
          uiModule.showToast(`Sorted: ${opt.textContent.trim().toLowerCase()}`);
        }
        _syncSortChecks();
      });
    });

    function _syncSortChecks() {
      const current = sessionModule.getSortMode();
      sortDropdown.querySelectorAll('.sort-option').forEach(o => {
        const check = o.querySelector('.sort-check') || document.createElement('span');
        check.className = 'sort-check';
        check.style.cssText = 'float:right;font-size:var(--text-xl);line-height:1;position:relative;top:1px;color:var(--accent);opacity:' + (o.dataset.sort === current ? '1' : '0');
        check.textContent = '\u2022';
        if (!o.querySelector('.sort-check')) o.appendChild(check);
      });
      if (sortBtn) sortBtn.classList.toggle('active', !!current);
    }
    sortBtn.addEventListener('click', _syncSortChecks);
    _syncSortChecks();

    async function _runTidy(step = '') {
      const btnIcon = sortBtn.querySelector('.sort-icon');
      if (btnIcon) btnIcon.style.display = 'none';
      const wp = spinnerModule.create('', 'clean', 'whirlpool');
      const wpEl = wp.createElement();
      wpEl.style.cssText = 'width:13px;height:13px;display:inline-block;vertical-align:middle;margin-top:-5px;';
      sortBtn.appendChild(wpEl);
      wp.start();
      sortDropdown.style.display = 'none';
      try {
        const refresh = async () => { if (sessionModule) await sessionModule.loadSessions(); };
        const { runTidy } = await import('../data/windowTidy.js');
        const run = await runTidy('chats', step, { onDone: refresh });
        if (run && (run.record?.items || []).some(i => i.change === 'moved')) {
          sessionModule.setSortMode(null);
          _syncSortChecks();
        }
        await refresh();
      } catch (e) {
        uiModule.showError('Tidy: ' + e.message);
      } finally {
        wp.destroy();
        if (wpEl.parentNode) wpEl.parentNode.removeChild(wpEl);
        if (btnIcon) btnIcon.style.display = '';
      }
    }

    const autoSortBtn = el('auto-sort-sessions-btn');
    if (autoSortBtn) autoSortBtn.addEventListener('click', () => _runTidy());
    import('../data/windowTidy.js').then(({ tidyInfo, tidyTitle }) => tidyInfo('chats').then((info) => {
      if (autoSortBtn && info) autoSortBtn.title = tidyTitle(info);
    })).catch(() => { /* title stays */ });
    el('chats-tidy-steps-btn')?.addEventListener('click', async (e) => {
      e.stopPropagation();
      const [{ tidyInfo }, { openContextMenu }] = await Promise.all([import('../data/windowTidy.js'), import('../ui/widgets/contextMenu.js')]);
      const info = await tidyInfo('chats').catch(() => null);
      const r = e.currentTarget.getBoundingClientRect();
      sortDropdown.style.display = 'none';
      openContextMenu([{ label: 'All steps', action: () => _runTidy() }, { separator: true },
        ...(info?.steps || []).map(st => ({ label: `Only: ${st.label}`, action: () => _runTidy(st.key) }))],
      { x: r.left, y: r.bottom, keyboard: e.detail === 0 });
    });

    async function _runHarvest() {
      sortDropdown.style.display = 'none';
      const { pickChat } = await import('../chat/picker.js');
      const pick = await pickChat({ title: 'Harvest a chat', hint: 'What it holds that is new goes to memories, entities, skills and the wiki; the chat itself is only archived when nothing is left in it.', allowNew: false });
      if (!pick?.id) return;
      const btnIcon = sortBtn.querySelector('.sort-icon');
      if (btnIcon) btnIcon.style.display = 'none';
      const wp = spinnerModule.create('', 'clean', 'whirlpool');
      const wpEl = wp.createElement();
      wpEl.style.cssText = 'width:13px;height:13px;display:inline-block;vertical-align:middle;margin-top:-5px;';
      sortBtn.appendChild(wpEl);
      wp.start();
      const busy = `Harvesting "${pick.name}"`;
      const origTitle = sortBtn.title;
      sortBtn.setAttribute('aria-busy', 'true');
      sortBtn.setAttribute('aria-label', busy);
      sortBtn.title = busy;
      let status = el('harvest-sessions-status');
      if (!status) {
        status = document.createElement('span');
        status.id = 'harvest-sessions-status';
        status.className = 'a11y-visually-hidden';
        status.setAttribute('role', 'status');
        sortBtn.insertAdjacentElement('afterend', status);
      }
      status.textContent = busy;
      try {
        const refresh = async () => { if (sessionModule) await sessionModule.loadSessions(); };
        await runHousekeeping('organise_harvest', { session_id: pick.id }, {
          onDone: refresh, onUndone: refresh,
          onProgress: (run) => {
            const n = progressCount(run);
            sortBtn.title = run.result || busy;
            status.textContent = run.result || (n ? `${busy}: ${n}` : busy);
          },
        });
        status.textContent = `Harvest of "${pick.name}" finished`;
      } catch (e) {
        status.textContent = `Harvest of "${pick.name}" failed`;
        uiModule.showError('Harvest: ' + e.message);
      } finally {
        wp.destroy();
        if (wpEl.parentNode) wpEl.parentNode.removeChild(wpEl);
        if (btnIcon) btnIcon.style.display = '';
        sortBtn.removeAttribute('aria-busy');
        sortBtn.removeAttribute('aria-label');
        sortBtn.title = origTitle;
      }
    }
    const harvestBtn = el('harvest-sessions-btn');
    if (harvestBtn) harvestBtn.addEventListener('click', () => _runHarvest());
  }

  const modelSortBtn = el('model-sort-btn');
  const modelSortDropdown = el('model-sort-dropdown');
  if (modelSortBtn && modelSortDropdown) {
    modelSortBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      modelSortDropdown.style.display = modelSortDropdown.style.display === 'block' ? 'none' : 'block';
    });
    document.addEventListener('click', () => { modelSortDropdown.style.display = 'none'; });
    modelSortDropdown.addEventListener('click', (e) => e.stopPropagation());
    modelSortDropdown.querySelectorAll('.sort-option').forEach(opt => {
      opt.addEventListener('click', () => {
        const mode = opt.dataset.sort;
        Storage.set('outis-model-sort', mode);
        if (modelsModule) modelsModule.refreshModels();
        modelSortDropdown.style.display = 'none';
        uiModule.showToast('Models sorted: ' + opt.textContent.trim().toLowerCase());
      });
    });
  }

  window._initSettingsReady = getSettings()
    .then(settings => {
      const ttsOff = settings.tts_enabled !== true;
      const overflowTts = el('overflow-tts-btn');
      if (overflowTts) {
        overflowTts.hidden = ttsOff;
        overflowTts.style.display = ttsOff ? 'none' : '';
      }
    })
    .catch(() => {});

}
