import { BRAND_NAME } from '../ui/theme/branding.js';
import { documentModule } from '../ui/boot/lazyModules.js';
import sessionModule from '../chat/sessions.js';
import { placeNear } from '../ui/widgets/placement.js';
import { toggledEscapeLayer } from '../ui/window/escMenuStack.js';
import { _showToolSplash, _syncGroupIndicator, _syncResearchIndicator, applyModeToToggles, loadToggleState, saveToggleState, saveToolPref, updatePlusDot } from './composerModes.js';
import { el } from './env.js';
import { setChatDocsButton } from '../chat/docsButton.js';

export function wireComposerToolbar() {

  function bringOpenDocumentToFrontOnMobile() {
    if (window.innerWidth > 768) return false;
    if (!documentModule || !documentModule.isPanelOpen || !documentModule.isPanelOpen()) return false;
    if (!document.body.classList.contains('email-front')) return false;
    document.body.classList.remove('email-front', 'email-doc-split-active');
    document.documentElement.style.removeProperty('--email-doc-split-left-x');
    document.documentElement.style.removeProperty('--email-doc-split-email-w');
    document.documentElement.style.removeProperty('--email-doc-split-right-x');
    const docPane = document.getElementById('doc-editor-pane');
    if (docPane) docPane.style.setProperty('z-index', '10010', 'important');
    const overflow = el('overflow-doc-btn');
    if (overflow) overflow.classList.add('active');
    setChatDocsButton({ active: true });
    const st = loadToggleState(); st.doc = true; saveToggleState(st);
    return true;
  }

  const overflowDocBtn = el('overflow-doc-btn');
  async function toggleChatDocuments() {
    if (!documentModule) return;
    if (bringOpenDocumentToFrontOnMobile()) return;
    if (documentModule.isPanelOpen()) {
      documentModule.closePanel();
      overflowDocBtn?.classList.remove('active');
      const st = loadToggleState(); st.doc = false; saveToggleState(st);
    } else {
      let sessionId = sessionModule.getCurrentSessionId();
      if (!sessionId && sessionModule.hasPendingChat && sessionModule.hasPendingChat()) {
        await sessionModule.materializePendingSession();
        sessionId = sessionModule.getCurrentSessionId();
      }
      if (sessionId) {
        documentModule.loadSessionDocs(sessionId, { forceOpen: true });
      } else {
        documentModule.ensureDocPanel();
      }
      overflowDocBtn?.classList.add('active');
      const st = loadToggleState(); st.doc = true; saveToggleState(st);
    }
  }
  if (overflowDocBtn) overflowDocBtn.addEventListener('click', toggleChatDocuments);
  el('chat-docs-btn')?.addEventListener('click', (e) => { e.stopPropagation(); toggleChatDocuments(); });

  window._syncResearchIndicator = _syncResearchIndicator;
  window._syncGroupIndicator = _syncGroupIndicator;
  document.addEventListener('overflow-state-change', () => updatePlusDot());

  const chatInputBar = document.querySelector('.chat-input-bar');
  const _msgTextarea = el('message');
  if (chatInputBar && _msgTextarea) {
    let _refocusOnBlur = false;
    function _flagRefocus(e) {
      if (e.target.closest('textarea, input')) return;
      // Don't refocus for attach — file picker needs full focus control
      if (e.target.closest('#overflow-attach-btn')) return;
      // Don't refocus for model picker button — focus should go to picker search input
      if (e.target.closest('.model-picker-btn')) return;
      // Tools button: user dismissing keyboard; refocus would bounce it.
      if (e.target.closest('#overflow-plus-btn')) return;
      if (document.activeElement === _msgTextarea) _refocusOnBlur = true;
    }
    chatInputBar.addEventListener('touchstart', _flagRefocus, { passive: true });
    const _overflowMenu = el('overflow-menu');
    if (_overflowMenu) _overflowMenu.addEventListener('touchstart', _flagRefocus, { passive: true });
    const _pickerMenu = document.getElementById('model-picker-menu');
    if (_pickerMenu) _pickerMenu.addEventListener('touchstart', _flagRefocus, { passive: true });
    const _attachStrip = el('attach-strip');
    if (_attachStrip) _attachStrip.addEventListener('touchstart', _flagRefocus, { passive: true });
    _msgTextarea.addEventListener('blur', () => {
      if (_refocusOnBlur) {
        _refocusOnBlur = false;
        setTimeout(() => _msgTextarea.focus(), 0);
      }
    });
    document.addEventListener('touchend', () => { setTimeout(() => { _refocusOnBlur = false; }, 50); }, { passive: true });
  }

  (function initOverflowMenu() {
    const plusBtn = el('overflow-plus-btn');
    const menu = el('overflow-menu');
    if (!plusBtn || !menu) return;

    const ownerWrap = menu.parentElement;
    const pickerWrap = el('model-picker-wrap');
    let _vvReposition = null;
    function positionMenu() {
      placeNear(plusBtn, menu, { side: 'above', flip: false, gap: 8, capHeight: true });
    }
    plusBtn.addEventListener('pointerdown', (e) => { e.preventDefault(); });
    plusBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      const isOpen = !menu.classList.contains('hidden') && !menu.classList.contains('closing');
      if (isOpen) {
        closeOverflowMenu();
        return;
      }
      menu.classList.remove('closing');
      menu.classList.remove('hidden');
      armOverflowEsc();
      plusBtn.classList.add('expanded');
      document.body.appendChild(menu);  // escape the composer's container-type trap
      if (pickerWrap) pickerWrap.style.visibility = 'hidden';
      positionMenu();
      if (window.visualViewport && !_vvReposition) {
        _vvReposition = () => positionMenu();
        window.visualViewport.addEventListener('resize', _vvReposition);
        window.visualViewport.addEventListener('scroll', _vvReposition);
      }
    });
    function closeOverflowMenu() {
      if (menu.classList.contains('hidden')) return;
      if (menu.classList.contains('closing')) return;
      if (_vvReposition && window.visualViewport) {
        window.visualViewport.removeEventListener('resize', _vvReposition);
        window.visualViewport.removeEventListener('scroll', _vvReposition);
        _vvReposition = null;
      }
      menu.classList.add('closing');
      plusBtn.classList.remove('expanded');
      if (pickerWrap) pickerWrap.style.visibility = '';
      setTimeout(() => {
        menu.classList.add('hidden');
        menu.classList.remove('closing');
        if (ownerWrap) ownerWrap.appendChild(menu);
      }, 100);
    }
    menu.querySelectorAll('.overflow-menu-item').forEach(item => {
      item.addEventListener('pointerdown', (e) => { e.preventDefault(); });
      item.addEventListener('click', () => closeOverflowMenu());
    });
    document.addEventListener('click', (e) => {
      if (!menu.contains(e.target) && e.target !== plusBtn) closeOverflowMenu();
    });
    const armOverflowEsc = toggledEscapeLayer(() => closeOverflowMenu(),
      () => !menu.classList.contains('hidden') && !menu.classList.contains('closing'));

    const researchBtn = el('research-toggle-btn');
    if (researchBtn) {
      const st = loadToggleState();
      const resState = st.research || false;
      el('research-toggle').checked = resState;
      researchBtn.classList.toggle('active', resState);
      researchBtn.style.display = resState ? '' : 'none';
      const overflowRes = el('overflow-research-btn');
      if (overflowRes) overflowRes.classList.toggle('active', resState);
      if (resState) {
        const webChk = el('web-toggle');
        if (webChk && !webChk.checked) _syncResearchIndicator(false);
      }

      researchBtn.addEventListener('click', () => {
        const chk = el('research-toggle');
        const turningOn = chk ? !chk.checked : false;
        _syncResearchIndicator(turningOn);
        if (turningOn) {
          _showToolSplash('research');
          const rs = loadToggleState();
          if (rs.mode === 'agent') {
            rs.mode = 'chat';
            saveToggleState(rs);
            applyModeToToggles('chat');
          }
          const webChk = el('web-toggle');
          const webBtn = el('web-toggle-btn');
          if (webChk && !webChk.checked) {
            webChk.checked = true;
            if (webBtn) { webBtn.classList.add('active'); webBtn.setAttribute('aria-pressed', 'true'); }
            saveToolPref('web', 'chat', true);
          }
        }
      });
    }

    updatePlusDot();
  })();

  (function initToolbarOverflow() {
    const inputLeft = document.querySelector('.chat-input-left');
    const overflowMenu = el('overflow-menu');
    const overflowWrapper = document.querySelector('.overflow-wrapper');
    if (!inputLeft || !overflowMenu || !overflowWrapper) return;

    const collapsibleIds = ['bash-toggle-btn', 'web-toggle-btn'];
    const collapsibleBtns = collapsibleIds.map(id => el(id)).filter(Boolean);
    const overflowMirrors = new Map();

    collapsibleBtns.forEach(btn => {
      const mirror = document.createElement('button');
      mirror.type = 'button';
      mirror.className = 'overflow-menu-item toolbar-overflow-mirror';
      mirror.dataset.mirrorOf = btn.id;
      const title = btn.title || btn.id.replace(/-/g, ' ');
      mirror.innerHTML = btn.querySelector('svg').outerHTML + '<span>' + title + '</span>' +
        '<span class="overflow-active-dot"></span>';
      mirror.style.display = 'none';
      mirror.addEventListener('click', () => btn.click());
      overflowMenu.insertBefore(mirror, overflowMenu.firstChild);
      overflowMirrors.set(btn.id, mirror);
    });

    function syncMirrorStates() {
      overflowMirrors.forEach((mirror, btnId) => {
        const btn = el(btnId);
        if (btn) mirror.classList.toggle('active', btn.classList.contains('active'));
      });
      updatePlusDot();
    }

    function checkToolbarOverflow() {
      const inputBottom = inputLeft.parentElement;
      if (!inputBottom) return;
      const rightEl = document.querySelector('.chat-input-right');
      const available = inputBottom.clientWidth -
        (rightEl ? rightEl.offsetWidth : 0) - 16;

      collapsibleBtns.forEach(btn => btn.classList.remove('toolbar-collapsed'));
      overflowMirrors.forEach(m => m.style.display = 'none');

      const prevOverflow = inputLeft.style.overflow;
      inputLeft.style.overflow = 'visible';
      inputLeft.style.flexWrap = 'nowrap';

      void inputLeft.offsetWidth;

      const wrapperWidth = overflowWrapper.offsetWidth + 4;

      const btnWidths = collapsibleBtns.map(btn => btn.offsetWidth + 4);

      let otherWidth = 0;
      Array.from(inputLeft.children).forEach(c => {
        if (c === overflowWrapper) return;
        if (collapsibleBtns.includes(c)) return;
        if (c.offsetWidth) otherWidth += c.offsetWidth + 4;
      });

      let totalWidth = wrapperWidth + otherWidth + btnWidths.reduce((a, b) => a + b, 0);

      const _resChk = el('research-toggle');
      const _researchOn = _resChk && _resChk.checked;
      const _docViewOn = document.body.classList.contains('doc-view');
      if (_researchOn && _docViewOn) {
        collapsibleBtns.forEach(btn => {
          btn.classList.add('toolbar-collapsed');
          const mirror = overflowMirrors.get(btn.id);
          if (mirror) mirror.style.display = '';
        });
        inputLeft.style.overflow = prevOverflow;
        inputLeft.style.flexWrap = '';
        syncMirrorStates();
        return;
      }

      if (totalWidth > available) {
        for (let i = 0; i < collapsibleBtns.length; i++) {
          collapsibleBtns[i].classList.add('toolbar-collapsed');
          const mirror = overflowMirrors.get(collapsibleBtns[i].id);
          if (mirror) mirror.style.display = '';
          totalWidth -= btnWidths[i];
          if (totalWidth <= available) break;
        }
      }

      inputLeft.style.overflow = prevOverflow;
      inputLeft.style.flexWrap = '';
      syncMirrorStates();
    }

    const observer = new MutationObserver(() => syncMirrorStates());
    collapsibleBtns.forEach(btn => {
      observer.observe(btn, { attributes: true, attributeFilter: ['class'] });
    });

    window.addEventListener('resize', () => requestAnimationFrame(checkToolbarOverflow));
    checkToolbarOverflow();
    document.addEventListener('overflow-state-change', () =>
      requestAnimationFrame(checkToolbarOverflow));
    new MutationObserver(() => requestAnimationFrame(checkToolbarOverflow))
      .observe(document.body, { attributes: true, attributeFilter: ['class'] });
    const inputBottom = inputLeft.parentElement;
    if (inputBottom) {
      new ResizeObserver(() => requestAnimationFrame(checkToolbarOverflow)).observe(inputBottom);
    }
    const rightSide = document.querySelector('.chat-input-right');
    if (rightSide) new ResizeObserver(() => requestAnimationFrame(checkToolbarOverflow)).observe(rightSide);
  })();

  (function initModelPickerResponsive() {
    const inputTop = document.querySelector('.chat-input-top');
    const pickerWrap = el('model-picker-wrap');
    if (!inputTop || !pickerWrap) return;

    const PLACEHOLDER_COMPACT_WIDTH = 400;
    const PICKER_HIDE_WIDTH = 220;
    const TOOLBAR_HIDE_WIDTH = 160;
	    const textarea = el('message');
	    const inputBottom = document.querySelector('.chat-input-bottom');
	    const _isMobile = 'ontouchstart' in window || navigator.maxTouchPoints > 0;

	    function setComposerPlaceholder(width) {
	      if (!textarea) return;
	      textarea.setAttribute('placeholder', width < PLACEHOLDER_COMPACT_WIDTH ? 'Message...' : 'Message ' + BRAND_NAME + '...');
	    }

		    function checkPickerOverflow() {
		      const w = inputTop.clientWidth || window.innerWidth || 0;
		      const hasText = !!(textarea && textarea.value && textarea.value.trim());
		      if (_isMobile) {
		        pickerWrap.classList.toggle('picker-auto-hidden', hasText);
		        setComposerPlaceholder(w);
		        return;
		      }
		      pickerWrap.classList.toggle('picker-auto-hidden', w < PICKER_HIDE_WIDTH);
	      setComposerPlaceholder(w);
      if (inputBottom) {
        inputBottom.classList.toggle('toolbar-auto-hidden', w < TOOLBAR_HIDE_WIDTH);
      }
    }

    const ro = new ResizeObserver(() => requestAnimationFrame(checkPickerOverflow));
    ro.observe(inputTop);
    checkPickerOverflow();
  })();

  (function initTTSToggle() {
    const ttsBtn = document.getElementById('overflow-tts-btn');
    if (!ttsBtn) return;
    try {
      const st = loadToggleState();
      if (st.ttsMode) {
        ttsBtn.classList.add('active');
        if (window.aiTTSManager) window.aiTTSManager.autoPlay = true;
      }
    } catch(e) {}

    ttsBtn.addEventListener('click', () => {
      const isActive = !ttsBtn.classList.contains('active');
      ttsBtn.classList.toggle('active', isActive);
      if (window.aiTTSManager) window.aiTTSManager.autoPlay = isActive;
      const s = loadToggleState(); s.ttsMode = isActive; saveToggleState(s);
      updatePlusDot();
    });
  })();
}
