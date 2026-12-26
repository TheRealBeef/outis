import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import Storage from '../ui/boot/storage.js';
import themeModule from '../ui/theme/index.js?v=20261027b9';
import sessionModule from './sessions.js';
import { once as tabsOnce } from '../ui/boot/tabs.js';

const NOTIFY_ONCE_MS = 5000;

document.addEventListener('outis:tool-approval', () => {
  const sendButton = document.querySelector('.send-btn');
  const chatForm = document.getElementById('chat-form');
  if (!sendButton || !chatForm) return;

  const interceptApprovalClick = (event) => {
    if (event.isTrusted) return;
    sendButton.removeEventListener('click', interceptApprovalClick, true);
    event.preventDefault();
    event.stopImmediatePropagation();
    if (chatForm.requestSubmit) chatForm.requestSubmit();
    else chatForm.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  };

  sendButton.addEventListener('click', interceptApprovalClick, true);
  // Fail-safe cleanup if synthetic click never comes.
  setTimeout(() => {
    sendButton.removeEventListener('click', interceptApprovalClick, true);
  }, 60000);
}, true);

var _lastUI = { sig: '', at: 0 };

/** Handle ui_control SSE event (AI-driven UI). */
export function handleUIControl(uiData) {
  var uiEvent = uiData.ui_event || uiData;
  var esc = uiModule.esc;
  var sig = JSON.stringify([uiEvent,uiData.panel || '', uiData.view || '',
    uiData.toggle_name || '', uiData.state, uiData.theme_name || '', uiData.layout_name || '', uiData.model || '']);
  var now = Date.now();
  if (_lastUI.sig === sig && now - _lastUI.at < 2000) return;
  _lastUI.sig = sig;
  _lastUI.at = now;

  try {
    if (uiEvent === 'toggle' || uiData.ui_event === 'toggle') {
      var toggleMap = {
        web: 'web-toggle', bash: 'bash-toggle',
        research: 'research-toggle', incognito: 'incognito-toggle',
      };
      var btnMap = {
        web: 'web-toggle-btn', bash: 'bash-toggle-btn',
      };
      var chkId = toggleMap[uiData.toggle_name];
      var btnId = btnMap[uiData.toggle_name];
      if (chkId) {
        var chk = document.getElementById(chkId);
        if (chk) chk.checked = !!uiData.state;
      }
      if (btnId) {
        var btn = document.getElementById(btnId);
        if (btn) btn.classList.toggle('active', !!uiData.state);
      }
      var ts = Storage.getJSON(Storage.KEYS.TOGGLES, {});
      ts[uiData.toggle_name] = !!uiData.state;
      Storage.setJSON(Storage.KEYS.TOGGLES, ts);

    } else if (uiEvent === 'switch_model' || uiData.ui_event === 'switch_model') {
      var modelDisplay = document.querySelector('.current-model-name, #current-model');
      if (modelDisplay) modelDisplay.textContent = uiData.model;

    } else if (uiEvent === 'set_theme' || uiData.ui_event === 'set_theme') {
      var tm = themeModule;
      if (tm && tm.THEMES && tm.applyColors && tm.save) {
        var themeName = uiData.theme_name;
        var customThemes = tm.getCustomThemes ? tm.getCustomThemes() : {};
        var colors = tm.THEMES[themeName] || customThemes[themeName] || uiData.colors;
        if (colors && tm.applyThemeByName) {
          tm.applyThemeByName(themeName, colors);
        } else if (colors) {
          tm.applyColors(colors);
          tm.save(themeName, colors);
          var grid = document.getElementById('themeGrid');
          if (grid) {
            grid.querySelectorAll('.theme-swatch').forEach(function(s) { s.classList.remove('active'); });
            var sw = grid.querySelector('[data-theme="' + themeName + '"]');
            if (sw) sw.classList.add('active');
          }
        }
      }

    } else if (uiEvent === 'set_layout' || uiData.ui_event === 'set_layout') {
      if (window.odyLayouts && uiData.layout_name) window.odyLayouts.apply(uiData.layout_name);

    } else if (uiEvent === 'create_theme' || uiData.ui_event === 'create_theme') {
      var tm2 = themeModule;
      if (tm2 && tm2.applyColors && tm2.save) {
        var colors2 = uiData.colors;
        var name = uiData.theme_name || 'custom';
        if (colors2) {
          tm2.applyColors(colors2);
          tm2.save(name, colors2);
          var bg = uiData.bg || null;
          var opts = {};
          if (bg) {
            if (bg.pattern && tm2.applyBgPattern) { tm2.applyBgPattern(bg.pattern); opts.bgPattern = bg.pattern; }
            if (bg.effectColor && tm2.applyBgEffectColor) { tm2.applyBgEffectColor(bg.effectColor); opts.bgEffectColor = bg.effectColor; }
            if (bg.effectIntensity != null && tm2.applyBgEffectIntensity) { tm2.applyBgEffectIntensity(bg.effectIntensity); opts.bgEffectIntensity = bg.effectIntensity; }
            if (bg.effectSize != null && tm2.applyBgEffectSize) { tm2.applyBgEffectSize(bg.effectSize); opts.bgEffectSize = bg.effectSize; }
            if (bg.effectSpeed != null && tm2.applyBgEffectSpeed) { tm2.applyBgEffectSpeed(bg.effectSpeed); opts.bgEffectSpeed = bg.effectSpeed; }
            if (bg.frosted != null && tm2.applyFrostedGlass) { tm2.applyFrostedGlass(bg.frosted); opts.frosted = bg.frosted; }
          }
          if (tm2.currentLook) opts = Object.assign(tm2.currentLook(), opts);
          // Server-named preset, own id; never replaces another.
          if (uiData.preset_id) opts.id = uiData.preset_id;
          var stored2 = tm2.saveAgentPreset ? tm2.saveAgentPreset(name, colors2, opts) : null;
          if (stored2 && stored2 !== 'limit' && tm2.applyThemeByName) tm2.applyThemeByName(stored2, colors2);
        }
      }

    } else if (uiEvent === 'highlight' || uiData.ui_event === 'highlight') {
      document.querySelectorAll('.outis-highlight').forEach(function(e) { e.classList.remove('outis-highlight'); });
      document.querySelectorAll('.outis-hl-label').forEach(function(e) { e.remove(); });
      var target = document.querySelector(uiData.selector);
      if (target) {
        target.classList.add('outis-highlight');
        target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        if (uiData.label) {
          var lbl = document.createElement('div');
          lbl.className = 'outis-hl-label';
          lbl.textContent = uiData.label;
          if (!target.style.position) target.style.position = 'relative';
          target.appendChild(lbl);
        }
      }

    } else if (uiEvent === 'clear_highlight' || uiData.ui_event === 'clear_highlight') {
      document.querySelectorAll('.outis-highlight').forEach(function(e) { e.classList.remove('outis-highlight'); });
      document.querySelectorAll('.outis-hl-label').forEach(function(e) { e.remove(); });

    } else if (uiEvent === 'research_started' || uiData.ui_event === 'research_started') {
      var rsid = uiData.research_session_id || uiData.session_id;
      if (rsid) {
        import('../research/jobs.js?v=20261027b9').then(function(mod) {
          var fn = mod.adoptSession || (mod.default && mod.default.adoptSession);
          if (fn) fn(rsid);
        }).catch(function(){});
      }

    } else if (uiEvent === 'open_panel' || uiData.ui_event === 'open_panel') {
      var panel = uiData.panel;
      if (panel === 'documents' || panel === 'library') {
        import('../ui/boot/lazyModules.js').then(function(L) { return L.loaded('document'); }).then(function(mod) {
          var fn = mod.openLibrary || (mod.default && mod.default.openLibrary);
          if (fn) fn({ tab: panel === 'library' ? (uiData.view || 'wiki') : 'documents' });
        }).catch(function(){});
      } else if (panel === 'gallery') {
        import('../ui/boot/lazyModules.js').then(function(L) { return L.loaded('gallery'); }).then(function(mod) {
          var fn = mod.openGallery || (mod.default && mod.default.openGallery);
          if (fn) fn();
        }).catch(function(){});
      } else if (panel === 'calendar') {
        import('../ui/boot/lazyModules.js').then(function(L) { return L.loaded('calendar'); }).then(function(mod) {
          var viewFn = mod.openCalendarView || (mod.default && mod.default.openCalendarView);
          var fn = mod.openCalendar || (mod.default && mod.default.openCalendar);
          if (viewFn && (uiData.view || uiData.target_date)) viewFn(uiData.view || 'month', uiData.target_date || '');
          else if (fn) fn();
        }).catch(function(){});
      } else if (panel === 'email') {
        import('../ui/boot/lazyModules.js').then(function(L) { return L.loaded('email'); }).then(function(mod) {
          var fn = mod.openEmailLibrary || (mod.default && mod.default.openEmailLibrary);
          if (fn) fn();
        }).catch(function(){});
      } else if (panel === 'settings') {
        var _openSettings = function() {
          import('../settings/index.js?v=20261027b9').then(function(mod) {
            var fn = mod.open || (mod.default && mod.default.open);
            if (fn) fn();
          }).catch(function(){});
        };
        if (uiData.settings_tab || (uiData.setting_keys && uiData.setting_keys.length)) {
          import('../settings/toolPages.js?v=20261027b9').then(function(mod) {
            return mod.openSetting({ keys: uiData.setting_keys || [], tab: uiData.settings_tab || '' });
          }).catch(_openSettings);
        } else _openSettings();
      } else if (panel) {
        var key = panel === 'themes' ? 'theme' : panel;
        import('../ui/window/registry.js').then(function(mod) {
          if (mod.openWindow) mod.openWindow(key, key === 'tasks' && uiData.view ? { view: uiData.view } : {});
        }).catch(function(){});
      }

    }
  } catch(e) {
    console.warn('ui_control handler error:', e);
  }
}

/** Notify when research completes (browser notification). */
export function notifyResearchComplete(sessionId, query, stoppedReason) {
  var isHidden = document.hidden;
  var isOtherSession = sessionModule && sessionModule.getCurrentSessionId() !== sessionId;
  if (!isHidden && !isOtherSession) return;
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  var stopped = typeof stoppedReason === 'string';
  var body = query ? 'Research on "' + query.substring(0, 60) + '" is ready' : 'Your research has completed';
  if (stopped) body = (query ? query.substring(0, 60) + '\n' : '') + 'Stopped early' + (stoppedReason ? ': ' + stoppedReason : '');
  tabsOnce('notify:research-' + sessionId, NOTIFY_ONCE_MS).then(function(first) {
    if (!first) return;
    var notification = new Notification(stopped ? 'Research stopped early' : 'Research Complete', {
      body: body,
      tag: 'research-' + sessionId,
    });
    notification.onclick = function() {
      window.focus();
      if (isOtherSession && sessionModule) {
        sessionModule.selectSession(sessionId);
      }
      notification.close();
    };
    setTimeout(function() { notification.close(); }, 10000);
  });
}

const chatStream = {
  handleUIControl,
  notifyResearchComplete,
};

export default chatStream;
