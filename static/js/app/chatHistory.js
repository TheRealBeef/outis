import { BRAND_NAME } from '../ui/theme/branding.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import fileHandlerModule from '../chat/fileHandler.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import settingsModule from '../settings/index.js?v=20261027b9';
import spinnerModule from '../ui/widgets/spinner.js';
import { icon } from '../ui/widgets/icons.js';
import { clamp, placeNear } from '../ui/widgets/placement.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { _isForegroundChatBusy } from './composerQueue.js';
import { API_BASE, el } from './env.js';

export function wireChatHistory() {

  const _overflowAttach = el('overflow-attach-btn');
  if (_overflowAttach) _overflowAttach.addEventListener('click', fileHandlerModule.openPicker);
  el('file-input').addEventListener('change', async (e)=>{
    await fileHandlerModule.addFiles(Array.from(e.target.files || []));
    e.target.value = '';
    const ta = el('message');
    if (ta) setTimeout(() => ta.focus(), 100);
  });

  window.addEventListener('paste', async (e)=>{
    if (e.defaultPrevented || e.target?.closest?.('#doc-editor-pane, [contenteditable="true"]')) return;
    if (!e.clipboardData) return;
    let changed = false;
    for (const item of e.clipboardData.items){
      if (item.kind === 'file'){
        const f = item.getAsFile();
        if (f) {
          await fileHandlerModule.addFiles([f]);
          changed = true;
        }
      }
    }
    if (changed) fileHandlerModule.renderAttachStrip();
  });

  const _metaCountEl = el('current-meta-count');
  const _chatHistEl = el('chat-history');
  if (_metaCountEl && _chatHistEl) {
    let _countScheduled = false;
    const _updateMsgCount = () => {
      _countScheduled = false;
      const n = _chatHistEl.querySelectorAll(':scope > .msg').length;
      _metaCountEl.textContent = n ? `· ${n} msg${n === 1 ? '' : 's'}` : '';
    };
    const _scheduleCount = () => {
      if (_countScheduled) return;
      _countScheduled = true;
      requestAnimationFrame(_updateMsgCount);
    };
    new MutationObserver(_scheduleCount).observe(_chatHistEl, { childList: true });
    _updateMsgCount();
  }

  // Follow stream until user scrolls up; bottom re-enables. scrollHistory()'s own scroll events never count as
  // intent.
  const _histBox = el('chat-history');
  let _userScrollAt = 0;
  let _scrollbarDrag = false;
  let _lastHistTop = _histBox.scrollTop;
  const _markUserScroll = () => { _userScrollAt = Date.now(); };
  const _innerScrollsUp = (target) => {
    for (let n = target; n && n !== _histBox && n.nodeType === 1; n = n.parentElement) {
      if (n.scrollTop > 0 && n.scrollHeight > n.clientHeight + 1) {
        const oy = getComputedStyle(n).overflowY;
        if (oy === 'auto' || oy === 'scroll') return true;
      }
    }
    return false;
  };
  _histBox.addEventListener('scroll', () => {
    const box = _histBox;
    const top = box.scrollTop;
    const atBottom = box.scrollHeight - top - box.clientHeight < 80;
    const userUp = top < _lastHistTop - 1 && (_scrollbarDrag || Date.now() - _userScrollAt < 800);
    _lastHistTop = top;
    if (atBottom) uiModule.setAutoScroll(true);
    else if (userUp) uiModule.setAutoScroll(false);
  }, { passive: true });
  el('chat-history').addEventListener('scroll', () => {
    document.querySelectorAll('.ctx-popup, .memory-used-detail, .msg-overflow-menu').forEach(p => p.remove());
    document.querySelectorAll('.memory-used-pill').forEach(p => { p._openDetail = null; });
  }, { passive: true });

  _histBox.addEventListener('wheel', (e) => {
    if (_innerScrollsUp(e.target) && e.deltaY < 0) return;
    _markUserScroll();
    if (e.deltaY < 0) uiModule.setAutoScroll(false);
  }, { passive: true });
  _histBox.addEventListener('touchmove', _markUserScroll, { passive: true });
  _histBox.addEventListener('pointerdown', (e) => {
    if (e.target === _histBox && e.offsetX >= _histBox.clientWidth) { _scrollbarDrag = true; _markUserScroll(); }
  });
  window.addEventListener('pointerup', () => { _scrollbarDrag = false; }, { passive: true });
  document.addEventListener('keydown', (e) => {
    if (!['PageUp', 'ArrowUp', 'Home', ' '].includes(e.key)) return;
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    _markUserScroll();
  }, true);

  el('chat-history').addEventListener('click', (e) => {
    const link = e.target.closest('a.chat-link');
    if (!link) return;
    const href = link.getAttribute('href');
    const isListExpander = /^#(?:notes|skills|memories|events|sessions)-more-/.test(href || '');
    if (href && href.startsWith('#') && !isListExpander && sessionModule) {
      e.preventDefault();
      sessionModule.selectSession(href.slice(1));
    }
  });
}

export function wireExportMenu() {
  const exportDlBtn = el('export-dl-btn');
  // ── Unified popup dismissal ── closeAllPopups(): toggled menus lose .open, body menus removed; modals
  // untouched.
  window.closeAllPopups = function closeAllPopups(except) {
    document.querySelectorAll(
      '.export-dropdown-menu.open, .overflow-menu.open, .model-picker-menu.open, .doc-overflow-menu.open'
    ).forEach(m => { if (m !== except) m.classList.remove('open'); });
    document.querySelectorAll(
      '.skill-kebab-menu, .automation-dropdown, .doclib-card-dropdown, .email-card-dropdown, .msg-overflow-menu'
    ).forEach(m => { if (m !== except) m.remove(); });
  };
  document.addEventListener('click', (e) => {
    if (e.target.closest('#top-bar .top-bar-btn, .dock-stripe-btn, .section-header-flex')) {
      window.closeAllPopups();
    }
  });

  const exportMenu = el('export-dropdown-menu');
  if (exportDlBtn && exportMenu) {
    if (!el('export-settings-btn')) {
      const settingsItem = document.createElement('div');
      settingsItem.className = 'export-dropdown-item';
      settingsItem.id = 'export-settings-btn';
      settingsItem.classList.add('export-settings-text-only');
      settingsItem.innerHTML = '<span class="dropdown-icon">' + icon('settings', { size: 14 }) + '</span><span>Settings</span>';
      const deleteItem = exportMenu.querySelector('#export-delete-btn');
      if (deleteItem) exportMenu.insertBefore(settingsItem, deleteItem);
      else exportMenu.appendChild(settingsItem);
      settingsItem.addEventListener('click', async (e) => {
        e.stopPropagation();
        exportMenu.classList.remove('open');
        if (window.chatModule?.openContextSettings
            && await window.chatModule.openContextSettings()) return;
        settingsModule.open();
      });
    }
    const openExportMenuFrom = (anchorEl, { align = 'right' } = {}) => {
      if (exportMenu.classList.contains('open')) {
        exportMenu.classList.remove('open');
      } else {
        if (exportMenu.parentElement !== document.body) document.body.appendChild(exportMenu);
        exportMenu.classList.add('open');
        placeNear(anchorEl || exportDlBtn, exportMenu, { align: align === 'left' ? 'start' : 'end' });
        armExportEsc();
      }
    };
    const armExportEsc = toggledEscapeLayer(() => exportMenu.classList.remove('open'),
      () => exportMenu.classList.contains('open'));
    exportDlBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      openExportMenuFrom(exportDlBtn);
    });
    document.addEventListener('click', () => exportMenu.classList.remove('open'));
    const currentMeta = el('current-meta');
    if (currentMeta) {
      currentMeta.style.cursor = 'pointer';
      currentMeta.addEventListener('click', (e) => {
        const incognitoChk = el('incognito-toggle');
        const mobile = window.matchMedia && window.matchMedia('(max-width: 768px)').matches;
        if (mobile && incognitoChk && incognitoChk.checked) {
          e.preventDefault();
          e.stopPropagation();
          const incognitoBtnForTitle = el('incognito-btn');
          if (incognitoBtnForTitle) incognitoBtnForTitle.click();
          return;
        }
        e.stopPropagation();
        openExportMenuFrom(currentMeta, { align: 'left' });
      });
    }
  }

  function _serializeChatTranscript() {
    const box = document.getElementById('chat-history');
    if (!box) return '';
    const parts = [];
    for (const child of box.children) {
      if (child.classList?.contains('msg')) {
        const isUser = child.classList.contains('msg-user');
        let label;
        if (isUser) {
          label = 'User';
        } else {
          const roleEl = child.querySelector('.role');
          const ts = roleEl?.querySelector('.role-timestamp');
          let raw = roleEl ? roleEl.textContent : '';
          if (ts) raw = raw.replace(ts.textContent, '');
          label = (raw || '').trim() || 'Assistant';
        }
        const body = child.querySelector('.body');
        const text = (child.dataset?.raw || body?.dataset?.raw || body?.innerText || body?.textContent || '').trim();
        if (text) parts.push(`${label}: ${text}`);
      } else if (child.classList?.contains('agent-thread')) {
        const lines = ['[Tool calls]'];
        for (const n of child.querySelectorAll('.agent-thread-node')) {
          const tool = n.querySelector('.agent-thread-tool')?.textContent?.trim() || 'tool';
          const cmd = n.querySelector('.agent-thread-cmd')?.textContent?.trim() || '';
          const output = n.querySelector('.agent-tool-output pre')?.textContent?.trim() || '';
          const status = n.classList.contains('error') ? 'failed' : 'done';
          let line = `- ${tool} [${status}]`;
          if (cmd) line += `\n  cmd: ${cmd}`;
          if (output) {
            const truncated = output.length > 2000 ? output.slice(0, 2000) + '…' : output;
            line += `\n  out: ${truncated}`;
          }
          lines.push(line);
        }
        parts.push(lines.join('\n'));
      }
    }
    return parts.join('\n\n');
  }

  async function _wholeChat() {
    if (await sessionModule.loadWholeHistory()) return true;
    uiModule.showToast('Could not load the older messages. Try again.');
    return false;
  }

  const exportCopyBtn = el('export-copy-btn');
  if (exportCopyBtn) {
    exportCopyBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      exportMenu.classList.remove('open');
      if (!await _wholeChat()) return;
      const transcript = _serializeChatTranscript();
      if (!transcript.trim()) { uiModule.showToast('Nothing to copy yet'); return; }
      await uiModule.copyToClipboard(transcript);
    });
  }

  const exportPdfBtn = el('export-pdf-btn');
  if (exportPdfBtn) {
    exportPdfBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      exportMenu.classList.remove('open');
      if (!await _wholeChat()) return;
      const meta = sessionModule.getSessions().find(s => s.id === sessionModule.getCurrentSessionId());
      const sessionName = meta ? meta.name : BRAND_NAME + ' Chat';
      const originalTitle = document.title;
      document.title = sessionName;
      const chatHistory = document.getElementById('chat-history');
      if (chatHistory) chatHistory.dataset.printTitle = sessionName;
      document.querySelectorAll('#chat-history details:not([open])').forEach(d => {
        d.setAttribute('open', '');
        d.dataset.printOpened = '1';
      });
      window.print();
      document.title = originalTitle;
      document.querySelectorAll('#chat-history details[data-print-opened]').forEach(d => {
        d.removeAttribute('open');
        d.removeAttribute('data-print-opened');
      });
    });
  }

  const exportDeleteBtn = el('export-delete-btn');
  if (exportDeleteBtn) {
    exportDeleteBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      exportMenu.classList.remove('open');
      if (sessionModule?.deleteCurrentSessionFromTopMenu) {
        await sessionModule.deleteCurrentSessionFromTopMenu();
      }
    });
  }

  const exportRenameBtn = el('export-rename-btn');
  if (exportRenameBtn) {
    exportRenameBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      exportMenu.classList.remove('open');
      let sid = sessionModule.getCurrentSessionId();
      const hasPending = sessionModule.hasPendingChat && sessionModule.hasPendingChat();
      if (!sid && !hasPending) return;
      const meta = sid ? sessionModule.getSessions().find(s => s.id === sid) : null;
      const currentName = meta?.name || '';
      const metaEl = el('current-meta');
      if (!metaEl) return;

      const input = document.createElement('input');
      input.type = 'text';
      input.value = currentName;
      input.className = 'session-rename-input';
      input.style.cssText = 'font-size:inherit;background:transparent;border:none;border-bottom:1px solid var(--accent);color:var(--fg);outline:none;width:100%;padding:0;';
      const origText = metaEl.textContent;
      metaEl.textContent = '';
      metaEl.appendChild(input);
      input.focus();
      input.select();

      const commit = async () => {
        const newName = input.value.trim();
        if (newName && newName !== currentName) {
          if (!sid && sessionModule.materializePendingSession) {
            try { await sessionModule.materializePendingSession(); sid = sessionModule.getCurrentSessionId(); } catch (_) {}
          }
          if (!sid) { metaEl.textContent = newName; return; }
          const fd = new FormData();
          fd.append('name', newName);
          await fetch(`${API_BASE}/api/session/${sid}`, { method: 'PATCH', body: fd });
          const _m = sessionModule.getSessions().find(s => s.id === sid);
          if (_m) _m.name = newName;
          metaEl.textContent = newName;
          uiModule.showToast('Renamed');
          sessionModule.loadSessions();
        } else {
          metaEl.textContent = origText;
        }
      };
      input.addEventListener('blur', commit);
      input.addEventListener('keydown', (ev) => {
        if (ev.key === 'Enter') { ev.preventDefault(); input.blur(); }
        if (ev.key === 'Escape') { input.removeEventListener('blur', commit); metaEl.textContent = origText; }
      });
    });
  }
}

export function initMobileChatPullRefresh() {
	    const historyEl = document.getElementById('chat-history');
	    const container = document.getElementById('chat-container');
	    if (!historyEl || !container || !('ontouchstart' in window || navigator.maxTouchPoints > 0)) return;

	    const THRESHOLD = 72;
	    const MAX_PULL = 104;
	    let startY = 0;
	    let pullY = 0;
	    let tracking = false;
	    let refreshing = false;
	    let spinner = null;
	    const indicator = document.createElement('div');
	    indicator.className = 'chat-pull-refresh';
	    indicator.setAttribute('aria-hidden', 'true');
	    indicator.innerHTML = '<div class="chat-pull-refresh-spinner"></div>';
	    container.prepend(indicator);
	    const spinnerMount = indicator.querySelector('.chat-pull-refresh-spinner');
	    try {
	      spinner = spinnerModule.createWhirlpool(18);
	      spinnerMount.replaceChildren(spinner.element);
	    } catch (_) {}

	    function setPull(px, active = false) {
	      pullY = clamp(px, 0, MAX_PULL);
	      const pct = Math.min(1, pullY / THRESHOLD);
	      indicator.style.setProperty('--pull-refresh-y', `${pullY}px`);
	      indicator.style.setProperty('--pull-refresh-progress', `${pct}`);
	      indicator.classList.toggle('is-visible', active || refreshing || pullY > 2);
	      indicator.classList.toggle('is-ready', pct >= 1 && !refreshing);
	      indicator.classList.toggle('is-refreshing', refreshing);
	    }

	    async function runRefresh() {
	      if (refreshing) return;
	      if (_isForegroundChatBusy()) {
	        setPull(0, false);
	        return;
	      }
	      refreshing = true;
	      setPull(THRESHOLD, true);
	      const safetyTimer = setTimeout(() => {
	        refreshing = false;
	        setPull(0, false);
	      }, 8000);
	      try {
	        const sid = sessionModule && sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId();
	        if (sid && sessionModule.selectSession) {
	          await sessionModule.selectSession(sid, { showLoading: false, immediateLoading: true });
	        } else if (sessionModule && sessionModule.loadSessions) {
	          await sessionModule.loadSessions();
	        }
	      } catch (err) {
	        console.warn('pull refresh failed:', err);
	      } finally {
	        clearTimeout(safetyTimer);
	        refreshing = false;
	        setPull(0, false);
	      }
	    }

	    historyEl.addEventListener('touchstart', (e) => {
	      if (refreshing || window.innerWidth > 768) return;
	      if (document.querySelector('.modal:not(.hidden)')) return;
	      if (historyEl.scrollTop > 0) return;
	      if (e.target && e.target.closest && e.target.closest('.chat-input-bar, textarea, input, button, select, a')) return;
	      tracking = true;
	      startY = e.touches[0].clientY;
	      setPull(0, false);
	    }, { passive: true });

	    historyEl.addEventListener('touchmove', (e) => {
	      if (!tracking || refreshing) return;
	      const dy = e.touches[0].clientY - startY;
	      if (dy <= 0) {
	        setPull(0, false);
	        return;
	      }
	      if (historyEl.scrollTop <= 0) {
	        e.preventDefault();
	        setPull(dy * 0.62, true);
	      }
	    }, { passive: false });

	    historyEl.addEventListener('touchend', () => {
	      if (!tracking) return;
	      tracking = false;
	      if (pullY >= THRESHOLD) runRefresh();
	      else setPull(0, false);
	    }, { passive: true });

	    historyEl.addEventListener('touchcancel', () => {
	      tracking = false;
	      if (!refreshing) setPull(0, false);
	    }, { passive: true });
}
