import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { windowByKey, openWindow } from '../../ui/window/registry.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { apiJson } from '../../ui/boot/http.js';
import { _safeHref } from './toolCards.js';
import { CHAT_ABOUT_ICON, REPORT_ICON, SEARCH_ICON, _lazy, _open } from './shared.js';

/** Collapsible sources box (research and web search). */
export function buildSourcesBox(sources, type, expanded) {
  var esc = uiModule.esc;
  var id = 'sources-' + Date.now() + '-' + Math.random().toString(36).substr(2, 5);
  var count = sources.length;
  var label = type === 'research' ? 'Research sources' : 'Web sources';
  var lines = '';
  for (var i = 0; i < count; i++) {
    var s = sources[i];
    var domain = '';
    try { domain = new URL(s.url).hostname.replace('www.', ''); } catch(e) { domain = s.url; }
    var title = esc(s.title || domain || '');
    var safeUrl = _safeHref(s.url);
    lines += '<a href="' + safeUrl + '" target="_blank" rel="noopener noreferrer" class="source-link">'
      + '<span class="source-num">' + (i + 1) + '</span>'
      + '<span class="source-title">' + title + '</span>'
      + '<span class="source-domain">' + esc(domain) + '</span>'
      + '</a>';
  }
  var arrow = expanded ? 'down' : 'right';
  var expandedClass = expanded ? ' expanded' : '';
  return '<div class="sources-section">'
    + '<div class="sources-header" data-sources-id="' + id + '">'
    + '<div class="sources-header-left">' + SEARCH_ICON + '<span>' + count + ' ' + label + '</span></div>'
    + '<span class="sources-toggle" id="' + id + '-toggle" data-arrow="' + arrow + '"></span>'
    + '</div>'
    + '<div class="sources-content' + expandedClass + '" id="' + id + '">'
    + '<div class="sources-content-inner">' + lines + '</div>'
    + '</div></div>';
}

/**
 * Collapsible "Raw collected findings" section.
 * @param {Array<{url, title, summary}>} findings
 * @param {boolean} [expanded=false]
 */
export function buildFindingsBox(findings, expanded) {
  if (!findings || !findings.length) return '';
  var esc = uiModule.esc;
  var id = 'findings-' + Date.now() + '-' + Math.random().toString(36).substr(2, 5);
  var count = findings.length;
  var lines = '';
  for (var i = 0; i < count; i++) {
    var f = findings[i];
    var domain = '';
    try { domain = new URL(f.url).hostname.replace('www.', ''); } catch(e) { domain = f.url; }
    var title = esc(f.title || domain || '');
    var summary = esc(f.summary || '');
    var safeUrl = _safeHref(f.url);
    lines += '<div class="finding-item">'
      + '<a href="' + safeUrl + '" target="_blank" rel="noopener noreferrer" class="source-link">'
      + '<span class="source-num">' + (i + 1) + '</span>'
      + '<span class="source-title">' + title + '</span>'
      + '<span class="source-domain">' + esc(domain) + '</span>'
      + '</a>'
      + '<div class="finding-summary">' + summary + '</div>'
      + '</div>';
  }
  var FINDINGS_ICON = svgIcon('file-text', { size: null });
  var arrow = expanded ? 'down' : 'right';
  var expandedClass = expanded ? ' expanded' : '';
  return '<div class="sources-section">'
    + '<div class="sources-header" data-sources-id="' + id + '">'
    + '<div class="sources-header-left">' + FINDINGS_ICON + '<span>' + count + ' Raw collected findings</span></div>'
    + '<span class="sources-toggle" id="' + id + '-toggle" data-arrow="' + arrow + '"></span>'
    + '</div>'
    + '<div class="sources-content' + expandedClass + '" id="' + id + '">'
    + '<div class="sources-content-inner">' + lines + '</div>'
    + '</div></div>';
}

/** Append report button + continue research prompt. */
export function appendReportButton(container, sessionId) {
  _appendReportButton(container, sessionId);
  _appendContinuePrompt(container);
}

function _appendContinuePrompt(container) {
  var wrap = document.createElement('div');
  wrap.className = 'continue-research-wrap';
  wrap.innerHTML =
    '<div class="continue-research-hint">'
    + svgIcon('search', { size: 13 })
    + '<span>Dig deeper? Activate Research again and type a follow-up question to continue this research.</span>'
    + '</div>';
  container.appendChild(wrap);
}
export function _appendReportButton(container, sessionId) {
  var apiBase = window.API_BASE || '';

  var wrap = document.createElement('div');
  wrap.className = 'report-btn-wrap';

  var btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'view-report-btn';
  btn.innerHTML = REPORT_ICON + ' Open Visual Report';

  var reportUrl = apiBase + '/api/research/report/' + sessionId;
  btn.addEventListener('click', function() {
    window.open(reportUrl, '_blank');
  });
  wrap.appendChild(btn);

  var chatBtn = document.createElement('button');
  chatBtn.type = 'button';
  chatBtn.className = 'view-report-btn chat-about-btn';
  chatBtn.innerHTML = CHAT_ABOUT_ICON + ' Discuss';
  chatBtn.addEventListener('click', async function() {
    if (chatBtn.disabled) return;
    var origLabel = chatBtn.innerHTML;
    chatBtn.disabled = true;
    chatBtn.innerHTML = CHAT_ABOUT_ICON + ' Creating…';
    try {
      var payload = await apiJson(apiBase + '/api/research/spinoff/' + sessionId, { method: 'POST' });
      if (window.sessionModule && payload.session_id) {
        await window.sessionModule.loadSessions().catch(() => {});
        await window.sessionModule.selectSession(payload.session_id);
      }
    } catch (e) {
      chatBtn.disabled = false;
      chatBtn.innerHTML = origLabel;
      uiModule.showError('Could not start follow-up chat: ' + e.message);
    }
  });
  wrap.appendChild(chatBtn);

  container.appendChild(wrap);
}

export function resolveDocumentPlaceholderLinks(text, metadata) {
  if (!text || !metadata || !Array.isArray(metadata.tool_events)) return text;
  const docEvents = metadata.tool_events.filter(ev => ev && ev.doc_id);
  if (!docEvents.length) return text;
  return String(text).replace(/#document-(\d+)\b/g, (match, num) => {
    const idx = Number(num) - 1;
    const ev = Number.isInteger(idx) && idx >= 0 ? docEvents[idx] : null;
    return ev && ev.doc_id ? `#document-${ev.doc_id}` : match;
  });
}

export function _activateEntityAnchor(e, forcedAnchor = null) {
  let _t = e.target;
  while (_t && _t.nodeType === Node.TEXT_NODE) _t = _t.parentElement;
  const a = forcedAnchor || (_t && _t.closest && _t.closest('a[href]'));
  if (!a) return;
  const rawHref = a.getAttribute('href') || '';
  let href = rawHref;
  try {
    const parsed = new URL(rawHref, window.location.origin);
    if (parsed.origin === window.location.origin && parsed.pathname === window.location.pathname) {
      href = parsed.hash || rawHref;
    }
  } catch (_) {}
  if (!href.startsWith('#')) return;
  if (href === '#plan') {
    e.preventDefault();
    e.stopPropagation();
    window.planRail?.open?.();
    return;
  }
  const barePanel = href.match(/^#([a-z]+)$/);
  if (barePanel && windowByKey(barePanel[1])) {
    e.preventDefault();
    e.stopPropagation();
    openWindow(barePanel[1]);
    return;
  }
  if (/^#open=library(?:&|$)/.test(href)) {
    e.preventDefault();
    e.stopPropagation();
    window.libraryModule?.openFromHash?.(href);
    return;
  }
  let m = href.match(/^#(session|document|note|memory|image|email|event|automation|todo|entity|skill|research|audio)-(.+)$/);
  if (!m) {
    const bareSession = href.match(/^#([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$/i);
    if (bareSession) m = ['session', 'session', bareSession[1]];
  }
  if (!m) return;
  e.preventDefault();
  e.stopPropagation();
  const [, kind, rawId] = m;
  let id = rawId;
  try { id = decodeURIComponent(String(rawId || '').replace(/\+/g, ' ')); } catch (_) {}
  if (kind === 'session') {
    const fallback = () => {
      try {
        if (window.sessionModule && typeof window.sessionModule.selectSession === 'function') {
          return window.sessionModule.selectSession(id, { showLoading: true, immediateLoading: true });
        }
      } catch (_) {}
      try { window.location.hash = id; } catch (_) {}
    };
    try {
      a.classList.add('is-loading');
      a.setAttribute('aria-busy', 'true');
    } catch {}
    import('../sessions.js').then(mod => {
      const fn = mod.selectSession || (mod.default && mod.default.selectSession);
      if (fn) return fn(id, { showLoading: true, immediateLoading: true });
      return fallback();
    }).catch(() => {
      return fallback();
    }).finally(() => {
      try {
        a.classList.remove('is-loading');
        a.removeAttribute('aria-busy');
      } catch {}
    });
  } else if (kind === 'document') {
    _open(() => _lazy('document'), mod => {
      const open = mod.loadDocument
        || mod.openDocument
        || (mod.default && (mod.default.loadDocument || mod.default.openDocument));
      const page = Number(a.dataset?.page) || 0;
      if (page && mod.openDocumentAtPage) mod.openDocumentAtPage(id, page);
      else if (open) open(id);
    }, 'the document');
  } else if (kind === 'note') {
    _open(() => _lazy('library'), mod => {
      mod.openPage(null, id);
      try {
        if (/^#note-/.test(window.location.hash || '')) {
          history.replaceState(null, '', window.location.pathname + window.location.search);
        }
      } catch (_) {}
    }, 'the page');
  } else if (kind === 'memory') {
    _open(() => import('../../memory/index.js'), mod => {
      const open = mod.openMemory || (mod.default && mod.default.openMemory);
      if (open) open(id);
    }, 'the memory');
  } else if (kind === 'image') {
    _open(() => _lazy('gallery'), mod => {
      const open = mod.openGalleryImage || (mod.default && mod.default.openGalleryImage);
      if (open) open(id);
    }, 'the image');
  } else if (kind === 'email') {
    _open(() => _lazy('email'), mod => {
      const open = mod.openEmailLibrary || (mod.default && mod.default.openEmailLibrary);
      if (!open) return;
      const parts = String(id || '').split(':');
      if (parts.length >= 2 && /^\d+$/.test(parts[1])) {
        const opts = { folder: parts[0] || 'INBOX', uid: parts[1] };
        const account = parts.slice(2).join(':');
        if (account) opts.account_id = account;
        open(opts);
      } else {
        open({ uid: id });
      }
    }, 'the email');
  } else if (kind === 'event') {
    _open(() => _lazy('calendar'), mod => {
      const open = mod.openCalendarTo || (mod.default && mod.default.openCalendarTo);
      if (open) open(id);
    }, 'the event');
  } else if (kind === 'automation') {
    import('../../automations/index.js?v=20261027b9').then(mod => {
      const open = mod.openAutomations || (mod.default && mod.default.openAutomations);
      if (open) open(id);
      else openWindow('automations');
    }).catch(() => openWindow('automations'));
  } else if (kind === 'todo') {
    window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: { id } }));
  } else if (kind === 'entity') {
    window.dispatchEvent(new CustomEvent('outis:open-entity', { detail: { id } }));
  } else if (kind === 'skill') {
    _open(() => import('../../skills/index.js?v=20261027b9'), mod => {
      const open = mod.openSkill || (mod.default && mod.default.openSkill);
      if (open) open(id);
    }, 'the skill');
  } else if (kind === 'research') {
    _open(() => import('../../research/panel.js?v=20261027b9'), mod => {
      const open = mod.openPanel || (mod.default && mod.default.openPanel);
      if (open) open(id);
    }, 'Research');
  } else if (kind === 'audio') {
    if (!/^[0-9a-f]{32}$/.test(id)) return;
    const next = a.nextElementSibling;
    if (next && next.classList && next.classList.contains('tts-audio-player')) {
      next.remove();
      return;
    }
    const player = document.createElement('audio');
    player.className = 'tts-audio-player';
    player.controls = true;
    player.preload = 'auto';
    player.src = `/api/tts/audio/${id}`;
    player.style.display = 'block';
    player.style.maxWidth = '100%';
    player.style.marginTop = '6px';
    a.insertAdjacentElement('afterend', player);
    player.play().catch(() => {});
  }
}
