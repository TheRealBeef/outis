import uiModule from './ui/widgets/ui.js?v=20261027b9';
import './workspace/index.js';
import fileHandlerModule from './chat/fileHandler.js?v=20261027b9';
import modelsModule from './models/index.js';
import presetsModule from './chat/presets.js?v=20261027b9';
import searchModule from './search/settings.js';
import chatModule from './chat/index.js?v=20261027b9';
import { adminModule, startLazyModules } from './ui/boot/lazyModules.js';
import searchChatModule from './search/palette.js';
import {
  revealApplicationShellAfterPaint,
  runDeferredRouteOpener,
  settleSessionHydration
} from './ui/boot/startupShell.js';
import markdownModule from './ui/widgets/markdown.js';
import chatRenderer from './chat/renderer.js?v=20261027b9';
import sessionModule from './chat/sessions.js';
import { wireComposer } from './chat/drafts.js';
import { startBackgroundToolJobs } from './chat/backgroundToolJobs.js';
import memoryModule from './memory/index.js';
import './data/housekeepingRuns.js';
import voiceRecorderModule from './speech/voiceRecorder.js';
import censorModule from './chat/censor.js';
import './automations/index.js?v=20261027b9';
import './running/index.js';
import './messages/index.js';
import './data/archiveWindow.js';
import './tasks/index.js?v=20261027b9';
import './entities/index.js?v=20261027b9';
import './trust/review.js';
import './workspace/files.js';
import './tasks/calendarBadge.js';
import './vault/reviewChip.js';
import './settings/index.js?v=20261027b9';
import './ui/window/modalManager.js';
import './ui/widgets/chipScroll.js?v=20260903calendarchips1';
import './ui/widgets/displayMirror.js';
import './ui/widgets/bodyFlags.js';
import './ui/widgets/mobileBulkSelect.js?v=20260910selecthold1';
import './ui/window/tileManager.js?v=20261027b9';
import './ui/window/toolWindowButtons.js';
import './ui/window/chrome.js';
import './ui/window/switchBar.js';
import './ui/window/floatStack.js';
import './ui/boot/appHistory.js';
import './ui/window/appFocus.js';
import './lookout/pane.js';
import './notify/needsYou.js';
import { startFeed } from './notify/feed.js';
import './ui/boot/homeDashboard.js';
import './projects/index.js';
import './chat/mirror.js';
import themeModule from './ui/theme/index.js?v=20261027b9';
import './ui/theme/mode.js';
import './ui/window/layoutCard.js';
import './ui/window/topBar.js';
import './ui/connectionLine.js';
import './chat/floaterClear.js';
import { startPrefsMirror } from './ui/boot/prefsMirror.js';
import './chat/chatSwitcher.js';
import './chat/recentStrip.js';
import groupModule from './chat/group.js';
import * as researchPanelModule from './research/panel.js?v=20261027b9';
import './speech/tts.js';
import { API_BASE, el } from './app/env.js';
import { initForegroundActivityHeartbeat } from './app/heartbeat.js';
import { installFetchGuard } from './app/fetchGuard.js';
import { primeDefaultChat } from './app/defaultChat.js';
import { wireChatHistory, wireExportMenu, initMobileChatPullRefresh } from './app/chatHistory.js';
import { wireModals, wireRenameAndMemory } from './app/modals.js';
import { wireToolLaunchers, wireRouteOpeners, wireUserBar, wireListMenus } from './app/launchers.js';
import { wireModeToggles } from './app/composerModes.js';
import { wireComposerToolbar } from './app/composerToolbar.js';
import { wireIncognito } from './app/incognito.js';
import { wireAppearance } from './app/appearance.js';
import { wireLayout } from './app/layout.js';
import { wireNewChat } from './app/newChat.js';
import { wireComposerInput } from './app/composerInput.js';
import { wireChatSubmit, wireChatDrop } from './app/composerSubmit.js';

window.themeModule = themeModule;
window.sessionModule = sessionModule;
window.uiModule = uiModule;
window.adminModule = adminModule;

initForegroundActivityHeartbeat();
installFetchGuard();
primeDefaultChat();

function initializeEventListeners() {
  wireChatHistory();
  wireExportMenu();
  wireModals();
  wireToolLaunchers();
  wireRouteOpeners();
  wireUserBar();
  wireListMenus();
  wireRenameAndMemory();
  wireModeToggles();
  wireComposerToolbar();
  const _deactivateIncognito = wireIncognito();
  wireAppearance();
  wireLayout();
  wireNewChat({ _deactivateIncognito });
  wireComposer(el('message'), sessionModule);
  wireComposerInput({ _deactivateIncognito });
}

function startOutisApp() {
  startFeed();
  startPrefsMirror();
  if (window.__outisAppStarted) return;
  window.__outisAppStarted = true;
  const _bumpChatPriority = (ms = 10000) => {
    try {
      window.__outisChatBusyUntil = Math.max(window.__outisChatBusyUntil || 0, Date.now() + ms);
    } catch (_) {}
  };
  _bumpChatPriority(10000);
  document.documentElement.style.setProperty('--line-height', '20px');

  if (window.visualViewport && 'ontouchstart' in window) {
    let _prevVPH = visualViewport.height;
    visualViewport.addEventListener('resize', () => {
      const delta = visualViewport.height - _prevVPH;
      _prevVPH = visualViewport.height;
      if (delta < -50) {
        const hist = document.getElementById('chat-history');
        if (hist) {
          hist.style.scrollBehavior = 'smooth';
          hist.scrollTop = hist.scrollHeight;
          setTimeout(() => { hist.style.scrollBehavior = ''; }, 300);
        }
      }
    });
  }

  try { initializeEventListeners(); } catch(e) { console.error('Event init error:', e); }

  const _inputBottom = document.querySelector('.chat-input-bottom');
  if (_inputBottom) _inputBottom.style.visibility = '';

  fileHandlerModule.init(API_BASE);
  import('./chat/shareTarget.js').then(m => m.initShareTarget())
    .catch(e => console.warn('Share target init failed:', e));
  modelsModule.init(API_BASE);
  presetsModule.init(API_BASE);
  searchModule.init();
  chatModule.init(API_BASE);
  chatModule.initListeners();
  startBackgroundToolJobs({ getSessionId: () => sessionModule.getCurrentSessionId(),
    addMessage: (...args) => chatRenderer.addMessage(...args), base: API_BASE });
  groupModule.init(API_BASE);
  researchPanelModule.init(API_BASE, markdownModule, sessionModule);
  startLazyModules({ sessionId: sessionModule && sessionModule.getCurrentSessionId() });
  if (searchChatModule) {
    searchChatModule.init(API_BASE);
  }

  wireChatSubmit({ _bumpChatPriority });

  wireChatDrop();

  presetsModule.loadPresets(uiModule.showError);

  revealApplicationShellAfterPaint();

  if (sessionModule) {
    sessionModule.initDependencies({
      API_BASE: API_BASE,
      el: el,
      showToast: uiModule.showToast,
      showError: uiModule.showError,
      addMessage: chatModule.addMessage,
      renderContent: markdownModule.renderContent,
      scrollHistory: uiModule.scrollHistoryInstant
    });

    runDeferredRouteOpener();

    settleSessionHydration(() => sessionModule.loadSessions());
  } else {
    console.error('Session module not loaded!');
    settleSessionHydration(null);
  }

  const runNonCriticalStartup = (fn, delay = 4000) => {
    let tries = 0;
    const run = () => {
      const busy = !!window.__outisChatBusy
        || Date.now() < (window.__outisChatBusyUntil || 0)
        || !!document.querySelector('.send-btn[data-mode="streaming"], .send-btn.send-pending');
      if (busy && tries < 12) {
        tries += 1;
        setTimeout(run, 2500);
        return;
      }
      try { fn(); } catch (e) { console.warn('non-critical startup task failed:', e); }
    };
    setTimeout(() => {
      if ('requestIdleCallback' in window) {
        window.requestIdleCallback(run, { timeout: 5000 });
      } else {
        run();
      }
    }, delay);
  };

  // Non-critical warmups; must not compete with first paint, send, switch.
  runNonCriticalStartup(() => {
    modelsModule.refreshModels(false).then(() => {
      try { sessionModule.updateModelPicker(); } catch (_) {}
    }).catch(() => {});
  }, 3500);
  runNonCriticalStartup(() => modelsModule.refreshProviders(), 6500);
	  runNonCriticalStartup(() => memoryModule.loadMemories(), 12000);

	  voiceRecorderModule.setHooks((audioFile) => fileHandlerModule.addFiles([audioFile]), uiModule.showToast, uiModule.showError);
	  voiceRecorderModule.init();
	  if (censorModule) censorModule.init();

	  initMobileChatPullRefresh();

	  const msgEl = document.getElementById('message');
  if (msgEl) msgEl.focus();


  if (window.hljs) {
    console.log('Highlighting all code blocks on page load');
    document.querySelectorAll('pre code:not(.hljs)').forEach(block => {
      window.hljs.highlightElement(block);
    });
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', startOutisApp, { once: true });
} else {
  startOutisApp();
}