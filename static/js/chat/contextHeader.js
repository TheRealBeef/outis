// Context fill pill and popup above the chat (context use, skill/memory injection, generation settings).
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { registerEscapeLayer } from '../ui/window/escMenuStack.js';
import sessionModule from './sessions.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { placeNear, clamp } from '../ui/widgets/placement.js';
import { chatState } from './chatState.js';
import { _hashSessionCandidate } from './turn/support.js';

function _fmtContextNumber(n) {
  const v = Number(n || 0);
  return v ? v.toLocaleString() : '?';
}

const _CONTEXT_PARTS = [
  ['system', 'System prompt'],
  ['tools', 'Tool schemas'],
  ['injected', 'Context blocks'],
  ['summary', 'Compaction summary'],
  ['messages', 'Conversation'],
];
const _INJECTED_PARTS = [
  ['always', 'Always-on pages'],
  ['atoms', 'Memories'],
  ['sections', 'Wiki sections'],
  ['howto', 'Skills'],
  ['entities', 'Entities'],
  ['related', 'Related'],
  ['other', 'Other (web, files, date)'],
];

function _tok(n) { return `${Number(n).toLocaleString()}~`; }

function _fitParts(total, parts, restKey) {
  const out = parts.map(p => ({ ...p, tokens: Math.max(0, Math.round(Number(p.tokens) || 0)) }));
  let diff = total - out.reduce((s, p) => s + p.tokens, 0);
  if (diff > 0) {
    const rest = out.find(p => p.key === restKey);
    if (rest) rest.tokens += diff;
    diff = 0;
  }
  for (const p of [...out].sort((a, b) => b.tokens - a.tokens)) {
    if (diff >= 0) break;
    const cut = Math.min(p.tokens, -diff);
    p.tokens -= cut;
    diff += cut;
  }
  return out.filter(p => p.tokens > 0);
}

function _contextChildren(key, total, d) {
  if (key === 'injected' && d.usage_injected) {
    return _fitParts(total, _INJECTED_PARTS.map(([k, label]) => ({ key: k, label, tokens: d.usage_injected[k] })), 'other');
  }
  const trail = d.usage_trail || {};
  const work = Number(trail.tokens || 0);
  if (key === 'messages' && work > 0) {
    const think = Math.min(work, Number(trail.thinking || 0));
    return _fitParts(total, [
      { key: 'chat', label: 'Chat messages', tokens: total - work },
      { key: 'work', label: 'Earlier tool work', tokens: work - think },
      { key: 'thinking', label: 'Earlier thinking', tokens: think },
    ], 'chat');
  }
  return [];
}

function _contextBreakdownGroups(d) {
  const b = (d && d.breakdown) || {};
  const toolCount = Number((d && d.usage_tool_count) || 0);
  const groups = _CONTEXT_PARTS
    .filter(([key]) => Number(b[key] || 0) > 0)
    .map(([key, label]) => {
      const tokens = Number(b[key]);
      const children = _contextChildren(key, tokens, d || {});
      return {
        key, tokens,
        label: key === 'tools' && toolCount > 0 ? `${label} (${toolCount})` : label,
        children: children.length > 1 ? children : [],
      };
    });
  const free = Number((d && d.context_length) || 0) - Number((d && d.used_tokens) || 0);
  if (groups.length && Number((d && d.context_length) || 0) > 0 && free > 0) {
    groups.push({ key: 'free', label: 'Free', tokens: free, children: [] });
  }
  return groups;
}

function _contextBreakdownRows(d) {
  return _contextBreakdownGroups(d).map(g => [g.label, g.key === 'free' ? Number(g.tokens).toLocaleString() : _tok(g.tokens)]);
}

function _contextCacheRow(d) {
  const c = (d && d.usage_cache) || null;
  const input = Number((c && c.input) || 0);
  const cached = Math.min(input, Number((c && c.cached) || 0));
  if (!input) return null;
  return ['Cached, last turn', `${Math.round(cached / input * 100)}% of ${input.toLocaleString()}`];
}

function _contextRowEl(label, value, cls = 'chat-context-popup-row', tag = 'div') {
  const row = document.createElement(tag);
  row.className = cls;
  const a = document.createElement('span');
  a.textContent = label;
  const b = document.createElement('span');
  b.textContent = value;
  row.appendChild(a);
  row.appendChild(b);
  return row;
}

function _contextBreakdownEl(d) {
  const frag = document.createDocumentFragment();
  _contextBreakdownGroups(d).forEach(g => {
    const value = g.key === 'free' ? Number(g.tokens).toLocaleString() : _tok(g.tokens);
    if (!g.children.length) {
      const row = _contextRowEl(g.label, value);
      row.dataset.ctxPart = g.key;
      frag.appendChild(row);
      return;
    }
    const fold = document.createElement('details');
    fold.className = 'fold chat-context-popup-group';
    fold.dataset.ctxPart = g.key;
    fold.appendChild(_contextRowEl(g.label, value, 'chat-context-popup-row', 'summary'));
    g.children.forEach(c => {
      const row = _contextRowEl(c.label, _tok(c.tokens), 'chat-context-popup-row chat-context-popup-child');
      row.dataset.ctxPart = c.key;
      fold.appendChild(row);
    });
    frag.appendChild(fold);
  });
  return frag;
}

function _contextRecordDate(iso) {
  const t = iso ? new Date(iso) : null;
  if (!t || Number.isNaN(t.getTime())) return '';
  return fmtDateTime(t);
}

function _contextBasisLabel(d) {
  if (!d) return '';
  const at = _contextRecordDate(d.usage_at);
  const when = at ? `, ${at}` : '';
  if (d.usage_basis === 'last_prompt') return `last prompt sent${when}`;
  if (d.usage_basis === 'last_prompt_adjusted') return `last prompt${when}, adjusted for chat changes`;
  return 'estimate';
}

function _contextPillTitle(d) {
  const pct = Number(d.context_percent || 0);
  const lines = [`Context: ${_fmtContextNumber(d.used_tokens)} / ${_fmtContextNumber(d.context_length)} tokens (${pct}%)`];
  _contextBreakdownRows(d).forEach(([label, value]) => lines.push(`  ${label}: ${value}`));
  const cacheRow = _contextCacheRow(d);
  if (cacheRow) lines.push(`${cacheRow[0]}: ${cacheRow[1]}`);
  lines.push(`(${_contextBasisLabel(d)})`);
  lines.push('Click for chat settings');
  return lines.join('\n');
}

function _contextColorClass(pct) {
  const n = Number(pct || 0);
  if (n >= 85) return 'danger';
  if (n >= 70) return 'warn';
  return '';
}

function _contextRingColor(pct) {
  const n = Number(pct || 0);
  if (n >= 85) return 'var(--red)';
  if (n >= 70) return '#ff9900';
  return 'var(--green)';
}

function _contextRingMarkup(pct, { includeLabel = true, labelId = '' } = {}) {
  const value = clamp(Number(pct || 0), 0, 100);
  const r = 6;
  const stroke = 1.5;
  const circ = 2 * Math.PI * r;
  const fill = circ * (value / 100);
  const label = value.toFixed(value >= 10 ? 0 : 1);
  const idAttr = labelId ? ` id="${labelId}"` : '';
  return `<svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
        <circle cx="7" cy="7" r="${r}" fill="none" stroke="var(--border)" stroke-width="${stroke}" opacity="0.3"/>
        <circle cx="7" cy="7" r="${r}" fill="none" stroke="var(--ctx-stroke)" stroke-width="${stroke}"
          stroke-dasharray="${fill} ${circ - fill}" stroke-dashoffset="${circ * 0.25}"
          stroke-linecap="round" transform="rotate(-90 7 7)"/>
      </svg>${includeLabel ? `<span class="ctx-ring-pct"${idAttr}>${label}%</span>` : ''}`;
}

function _renderContextHeaderRing(pill, pct) {
  const value = clamp(Number(pct || 0), 0, 100);
  pill.style.setProperty('--ctx-color', _contextRingColor(value));
  pill.innerHTML = _contextRingMarkup(value);
  _syncSendButtonRing(value);
}

const _SEND_CTX_SEP = '\n';
function _sendCtxLine(btn) {
  const left = btn.dataset.ctxLeft;
  return left === undefined ? '' : `${left}% context left`;
}
function _withSendCtxLine(btn) {
  const base = String(btn.getAttribute('title') || '').split(_SEND_CTX_SEP).filter(l => !/% context left$/.test(l)).join(_SEND_CTX_SEP);
  const line = _sendCtxLine(btn);
  const next = line ? (base ? `${base}${_SEND_CTX_SEP}${line}` : line) : base;
  if (next !== (btn.getAttribute('title') || '')) btn.setAttribute('title', next);
}
function _sendButtonEl() {
  const btn = document.querySelector('.send-btn');
  if (btn && !btn._ctxTitleObserver) {
    btn._ctxTitleObserver = new MutationObserver(() => _withSendCtxLine(btn));
    btn._ctxTitleObserver.observe(btn, { attributes: true, attributeFilter: ['title'] });
  }
  return btn;
}
function _syncSendButtonRing(pct) {
  const btn = _sendButtonEl();
  if (!btn) return;
  if (pct === null) {
    btn.classList.remove('ctx-ring');
    delete btn.dataset.ctxLeft;
  } else {
    const value = clamp(Number(pct || 0), 0, 100);
    btn.classList.add('ctx-ring');
    btn.style.setProperty('--ctx-pct', String(value));
    btn.style.setProperty('--ctx-color', _contextRingColor(value));
    btn.dataset.ctxLeft = (100 - value).toFixed(value > 90 ? 1 : 0);
  }
  _withSendCtxLine(btn);
}

export function _liveSessionModule() {
  return (window.sessionModule && window.sessionModule.getCurrentSessionId)
    ? window.sessionModule
    : sessionModule;
}

async function _resolveCurrentSessionId({ adopt = false } = {}) {
  const sm = _liveSessionModule();
  const current = sm && sm.getCurrentSessionId && sm.getCurrentSessionId();
  if (current) return current;
  const activeRowId = document.querySelector('.list-item.active-session[data-session-id], .session-item.active[data-session-id]')?.dataset?.sessionId || '';
  const hashId = _hashSessionCandidate();
  const lastSelectedId = String(window.__outisLastSelectedSessionId || '').trim();
  const targetId = activeRowId || hashId || lastSelectedId;
  if (!targetId) {
    if (adopt && sm?.hasPendingChat?.() && sm?.materializePendingSession) {
      try {
        await sm.materializePendingSession();
      } catch (_) {}
      return (sm.getCurrentSessionId && sm.getCurrentSessionId()) || '';
    }
    return '';
  }
  if (!adopt) return targetId;
  try {
    window.__outisComposerUserEdited = true;
    if (sm && sm.selectSession) {
      await sm.selectSession(targetId, { showLoading: false });
    } else if (sm && sm.setCurrentSessionId) {
      sm.setCurrentSessionId(targetId);
    } else if (sessionModule && sessionModule.selectSession) {
      await sessionModule.selectSession(targetId, { showLoading: false });
    }
  } catch (_) {}
  return (sm && sm.getCurrentSessionId && sm.getCurrentSessionId()) || targetId;
}

function _closeContextHeaderPopup() {
  chatState._contextHeaderPopupCleanup?.();
  chatState._contextHeaderPopupCleanup = null;
  chatState._contextHeaderCardCleanup?.();
  chatState._contextHeaderCardCleanup = null;
  const effort = document.getElementById('reasoning-effort-wrap');
  const effortHome = document.getElementById('reasoning-effort-home');
  if (effort && effortHome) {
    effort.querySelector('#reasoning-effort-menu')?.classList.add('hidden');
    effort.querySelector('#reasoning-effort-btn')?.setAttribute('aria-expanded', 'false');
    effortHome.appendChild(effort);
  }
  document.querySelectorAll('.chat-context-popup').forEach(el => el.remove());
  const pill = document.getElementById('chat-context-pill');
  if (pill) pill.classList.remove('open');
  const meta = document.getElementById('current-meta');
  if (meta) meta.classList.remove('open');
  chatState._contextHeaderAnchorEl = null;
}

function _positionContextHeaderPopup(popup, anchorEl) {
  const anchor = anchorEl || document.getElementById('chat-context-pill') || document.getElementById('current-meta');
  if (!anchor) return;
  document.body.appendChild(popup);
  placeNear(anchor, popup, { align: 'center', gap: 8 });
}

function _showContextHeaderPopup(anchorEl = null) {
  const pill = document.getElementById('chat-context-pill');
  if (!pill || pill.hidden || !chatState._contextHeaderData) return;
  const wasOpen = pill.classList.contains('open');
  const sameAnchor = anchorEl && chatState._contextHeaderAnchorEl === anchorEl;
  if (wasOpen && (!anchorEl || sameAnchor)) return;
  _closeContextHeaderPopup();
  chatState._contextHeaderAnchorEl = anchorEl || pill;

  const d = chatState._contextHeaderData;
  const pct = Number(d.context_percent || 0);
  const colorClass = _contextColorClass(pct);
  const modelShort = String(d.model || 'Unknown').split('/').pop();
  const popup = document.createElement('div');
  popup.className = `chat-context-popup ${colorClass}`.trim();

  const title = document.createElement('div');
  title.className = 'chat-context-popup-title';
  title.textContent = 'Chat Context';
  popup.appendChild(title);

  const bar = document.createElement('div');
  bar.className = 'chat-context-popup-bar';
  const fill = document.createElement('div');
  fill.className = 'chat-context-popup-fill';
  fill.style.width = `${clamp(pct, 0, 100)}%`;
  bar.appendChild(fill);
  popup.appendChild(bar);

  const rows = [
    ['Used', `${_fmtContextNumber(d.used_tokens)} / ${_fmtContextNumber(d.context_length)}`],
    ['Usage', `${pct}%`],
    ['Window model', modelShort],
    ['Messages', `${Number(d.messages || 0).toLocaleString()}`],
  ];
  const cacheRow = _contextCacheRow(d);
  if (cacheRow) rows.push(cacheRow);
  rows.forEach(([label, value]) => popup.appendChild(_contextRowEl(label, value)));
  popup.appendChild(_contextBreakdownEl(d));

	    const memoryOn = d.memory_extraction_enabled !== false;
	    const memoryRow = document.createElement('div');
	    memoryRow.className = 'chat-context-toggle-row';
	    const memoryCopy = document.createElement('div');
	    memoryCopy.className = 'chat-context-toggle-copy';
	    const memoryLabel = document.createElement('span');
	    memoryLabel.textContent = 'Memory extraction';
	    const memoryState = document.createElement('span');
	    memoryState.className = 'chat-context-toggle-state';
	    memoryState.textContent = memoryOn ? 'On' : 'Off';
	    memoryCopy.appendChild(memoryLabel);
	    memoryCopy.appendChild(memoryState);
	    const memoryToggle = document.createElement('button');
	    memoryToggle.type = 'button';
	    memoryToggle.className = `chat-context-toggle${memoryOn ? ' active' : ''}`;
	    memoryToggle.setAttribute('role', 'switch');
	    memoryToggle.setAttribute('aria-label', 'Memory extraction for this chat');
	    memoryToggle.setAttribute('aria-checked', memoryOn ? 'true' : 'false');
	    memoryToggle.addEventListener('click', async (e) => {
	      e.preventDefault();
	      e.stopPropagation();
	      await _setChatMemoryExtraction(!memoryToggle.classList.contains('active'), memoryToggle, memoryState);
	    });
	    memoryRow.appendChild(memoryCopy);
  memoryRow.appendChild(memoryToggle);
  popup.appendChild(memoryRow);

  const memoryInjectionOn = d.memory_injection_enabled !== false;
  const memoryInjectionRow = document.createElement('div');
  memoryInjectionRow.className = 'chat-context-toggle-row';
  const memoryInjectionCopy = document.createElement('div');
  memoryInjectionCopy.className = 'chat-context-toggle-copy';
  const memoryInjectionLabel = document.createElement('span');
  memoryInjectionLabel.textContent = 'Memory injection';
  const memoryInjectionState = document.createElement('span');
  memoryInjectionState.className = 'chat-context-toggle-state';
  memoryInjectionState.textContent = memoryInjectionOn ? 'On' : 'Off';
  memoryInjectionCopy.appendChild(memoryInjectionLabel);
  memoryInjectionCopy.appendChild(memoryInjectionState);
  const memoryInjectionToggle = document.createElement('button');
  memoryInjectionToggle.type = 'button';
  memoryInjectionToggle.className = `chat-context-toggle${memoryInjectionOn ? ' active' : ''}`;
  memoryInjectionToggle.setAttribute('role', 'switch');
  memoryInjectionToggle.setAttribute('aria-label', 'Memory injection for this chat');
  memoryInjectionToggle.setAttribute('aria-checked', memoryInjectionOn ? 'true' : 'false');
  memoryInjectionToggle.addEventListener('click', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    await _setChatMemoryInjection(!memoryInjectionToggle.classList.contains('active'), memoryInjectionToggle, memoryInjectionState);
  });
  memoryInjectionRow.appendChild(memoryInjectionCopy);
  memoryInjectionRow.appendChild(memoryInjectionToggle);
  popup.appendChild(memoryInjectionRow);

  const skillsOn = d.skill_injection_enabled !== false;
  const skillsRow = document.createElement('div');
  skillsRow.className = 'chat-context-toggle-row';
  const skillsCopy = document.createElement('div');
  skillsCopy.className = 'chat-context-toggle-copy';
  const skillsLabel = document.createElement('span');
  skillsLabel.textContent = 'Skills in this chat';
  const skillsState = document.createElement('span');
  skillsState.className = 'chat-context-toggle-state';
  skillsState.textContent = skillsOn ? 'On' : 'Off';
  skillsCopy.appendChild(skillsLabel);
  skillsCopy.appendChild(skillsState);
  const skillsToggle = document.createElement('button');
  skillsToggle.type = 'button';
  skillsToggle.className = `chat-context-toggle${skillsOn ? ' active' : ''}`;
  skillsToggle.setAttribute('role', 'switch');
  skillsToggle.setAttribute('aria-label', 'Skills in this chat');
  skillsToggle.setAttribute('aria-checked', skillsOn ? 'true' : 'false');
  skillsToggle.addEventListener('click', async (e) => {
    e.preventDefault();
    e.stopPropagation();
    await _setChatSkillInjection(!skillsToggle.classList.contains('active'), skillsToggle, skillsState);
  });
  skillsRow.appendChild(skillsCopy);
  skillsRow.appendChild(skillsToggle);
  popup.appendChild(skillsRow);


  const effort = document.getElementById('reasoning-effort-wrap');
  if (effort) popup.appendChild(effort);

  const addGenerationSlider = (label, value, min, max, step, formatter, key) => {
    const row = document.createElement('div');
    row.className = 'chat-context-threshold-row';
    row.innerHTML = `<div class="chat-context-threshold-top"><span>${label}</span><span>${formatter(value)}</span></div>`;
    const input = document.createElement('input');
    Object.assign(input, { type: 'range', min: String(min), max: String(max), step: String(step), value: String(value), className: 'chat-context-threshold-slider preset-range' });
    input.addEventListener('input', () => { row.querySelector('.chat-context-threshold-top span:last-child').textContent = formatter(Number(input.value)); });
    input.addEventListener('change', () => _saveChatGenerationSettings({ [key]: Number(input.value) }));
    row.appendChild(input); popup.appendChild(row);
  };
  addGenerationSlider('Temperature', d.temperature_override ?? 1, 0, 2, 0.1, v => Number(v).toFixed(1), 'temperature_override');

  // auto-compact threshold is global setting's card field.
  const thresholdRow = document.createElement('div');
  thresholdRow.className = 'chat-context-threshold-row chat-context-card';
  popup.appendChild(thresholdRow);
  let _thresholdCard = null;
  import('../settings/cards.js').then(({ renderCard }) => {
    if (!thresholdRow.isConnected) return;
    _thresholdCard = renderCard('chat.compact', thresholdRow, {
      mode: 'embed', bare: true,
      onSaved: (_keys, values) => {
        chatState._contextHeaderData = { ...chatState._contextHeaderData, auto_compact_threshold: values.auto_compact_threshold_percent };
        refreshChatContextHeader('threshold');
      },
    });
  }).catch(() => { thresholdRow.textContent = `Auto compact at ${d.auto_compact_threshold || 85}%`; });
  chatState._contextHeaderCardCleanup = () => { if (_thresholdCard) _thresholdCard.dispose(); };

  if (d.can_compact) {
    const compactBtn = document.createElement('button');
    compactBtn.type = 'button';
    compactBtn.className = 'chat-context-compact-btn';
    compactBtn.innerHTML = svgIcon('compact-ring', { size: 13, attrs: 'style="position:relative;left:-2px"' }) + '<span>Compact</span>';
    compactBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      compactBtn.disabled = true;
      compactBtn.replaceChildren();
      try {
        const wp = spinnerModule.createWhirlpool(13);
        wp.element.style.margin = '0 5px 0 0';
        wp.element.style.transform = 'translateY(-2px)';
        compactBtn.appendChild(wp.element);
      } catch (_) {}
      compactBtn.appendChild(document.createTextNode('Compacting'));
      const ok = await compactCurrentChatContext();
      if (!ok) {
        compactBtn.disabled = false;
        compactBtn.textContent = 'Compact failed';
      }
    });
    popup.appendChild(compactBtn);
  }

  pill.classList.add('open');
  chatState._contextHeaderAnchorEl?.classList?.add('open');
  _positionContextHeaderPopup(popup, chatState._contextHeaderAnchorEl);
  setTimeout(() => {
    if (!popup.isConnected) return;
    const unregEscape = registerEscapeLayer(() => _closeContextHeaderPopup(), () => popup.isConnected);
    const close = (ev) => {
      if (popup.contains(ev.target) || pill.contains(ev.target) || chatState._contextHeaderAnchorEl?.contains?.(ev.target)) return;
      _closeContextHeaderPopup();
    };
    document.addEventListener('pointerdown', close, true);
    chatState._contextHeaderPopupCleanup = () => {
      document.removeEventListener('pointerdown', close, true);
      unregEscape();
    };
  }, 0);
}

	  function _bindContextHeaderPill() {
	    if (chatState._contextHeaderBound) return;
	    chatState._contextHeaderBound = true;
  const pill = document.getElementById('chat-context-pill');
  if (!pill) return;
  pill.addEventListener('click', (e) => {
    e.preventDefault();
    e.stopPropagation();
    _showContextHeaderPopup(pill);
  });
	  }

	  async function _setChatMemoryExtraction(enabled, toggleBtn, stateText) {
	    const sid = await _resolveCurrentSessionId({ adopt: true });
	    if (!sid) {
	      uiModule.showToast('Open a chat first');
	      return false;
	    }
	    const next = !!enabled;
	    if (toggleBtn) toggleBtn.disabled = true;
	    try {
	      await apiJson(`/api/session/${encodeURIComponent(sid)}/memory-extraction`, { body: { enabled: next } });
	      chatState._contextHeaderData = {
	        ...(chatState._contextHeaderData || {}),
	        memory_extraction_enabled: next,
	      };
	      if (toggleBtn) {
	        toggleBtn.classList.toggle('active', next);
	        toggleBtn.setAttribute('aria-checked', next ? 'true' : 'false');
    }
    if (stateText) stateText.textContent = next ? 'On' : 'Off';
    uiModule.showToast(next ? 'Memory extraction on for this chat' : 'Memory extraction off for this chat');
    // Popup already updated; full header refresh would close dropdown.
    return true;
	    } catch (err) {
	      uiModule.showError(`Could not save memory extraction: ${err.message || err}`);
	      return false;
	    } finally {
	      if (toggleBtn) toggleBtn.disabled = false;
	    }
	  }

async function _setChatSkillInjection(enabled, toggleBtn, stateText) {
	    const sid = await _resolveCurrentSessionId({ adopt: true });
	    if (!sid) {
	      uiModule.showToast('Open a chat first');
	      return false;
	    }
	    const next = !!enabled;
	    if (toggleBtn) toggleBtn.disabled = true;
	    try {
	      await apiJson(`/api/session/${encodeURIComponent(sid)}/skill-injection`, { body: { enabled: next } });

	      chatState._contextHeaderData = {
	        ...(chatState._contextHeaderData || {}),
	        skill_injection_enabled: next,
	      };
    if (toggleBtn) {
	        toggleBtn.classList.toggle('active', next);
	        toggleBtn.setAttribute('aria-checked', next ? 'true' : 'false');
    }
    if (stateText) stateText.textContent = next ? 'On' : 'Off';
    uiModule.showToast(next ? 'Skills on for this chat' : 'Skills off for this chat');
    return true;
  } catch (err) {
    uiModule.showError(`Could not save the chat's skills switch: ${err.message || err}`);
    return false;
  } finally {
    if (toggleBtn) toggleBtn.disabled = false;
  }
}

async function _setChatMemoryInjection(enabled, toggleBtn, stateText) {
  const sid = await _resolveCurrentSessionId({ adopt: true });
  if (!sid) {
    uiModule.showToast('Open a chat first');
    return false;
  }
  const next = !!enabled;
  if (toggleBtn) toggleBtn.disabled = true;
  try {
    await apiJson(`/api/session/${encodeURIComponent(sid)}/memory-injection`, { body: { enabled: next } });
    chatState._contextHeaderData = {
      ...(chatState._contextHeaderData || {}),
      memory_injection_enabled: next,
    };
    if (toggleBtn) {
      toggleBtn.classList.toggle('active', next);
      toggleBtn.setAttribute('aria-checked', next ? 'true' : 'false');
    }
    if (stateText) stateText.textContent = next ? 'On' : 'Off';
    uiModule.showToast(next ? 'Memory injection on for this chat' : 'Memory injection off for this chat');
    return true;
  } catch (err) {
    uiModule.showError(`Could not save memory injection: ${err.message || err}`);
    return false;
  } finally {
    if (toggleBtn) toggleBtn.disabled = false;
  }
}

async function _saveChatGenerationSettings(change) {
  const sid = await _resolveCurrentSessionId({ adopt: true });
  if (!sid) return false;
  const next = { temperature_override: chatState._contextHeaderData?.temperature_override ?? null, ...change };
  try {
    chatState._contextHeaderData = { ...chatState._contextHeaderData, ...await apiJson(`/api/session/${encodeURIComponent(sid)}/generation-settings`, { body: next }) };
    const session = _liveSessionModule()?.getSessions?.().find(item => item.id === sid);
    if (session) Object.assign(session, {
      thinking_mode: chatState._contextHeaderData.thinking_mode,
      temperature_override: chatState._contextHeaderData.temperature_override,
    });
    try { window.__outisRefreshThinking?.(); } catch (_) {}
    return true;
  } catch (err) { uiModule.showError(`Could not save chat settings: ${err.message || err}`); return false; }
}

	  export async function compactCurrentChatContext() {
  const sm = _liveSessionModule();
  const sid = await _resolveCurrentSessionId({ adopt: true });
  if (!sid) {
    uiModule.showToast('Open a chat first');
    return false;
  }
  try {
    await apiJson(`/api/session/${encodeURIComponent(sid)}/compact`, { method: 'POST' });
    uiModule.showToast('Context compacted');
    _closeContextHeaderPopup();
    if (sm && sm.selectSession) await sm.selectSession(sid, { showLoading: false });
    refreshChatContextHeader('compact');
    return true;
  } catch (err) {
    uiModule.showError(`Compact failed: ${err.message || err}`);
    return false;
  }
}
try { window.compactCurrentChatContext = compactCurrentChatContext; } catch (_) {}

export async function refreshChatContextHeader(reason = '') {
  _bindContextHeaderPill();
  const pill = document.getElementById('chat-context-pill');
  if (!pill) return;
  const sm = _liveSessionModule();
  const sid = await _resolveCurrentSessionId({ adopt: false });
  const seq = ++chatState._contextHeaderSeq;
  if (!sid) {
    chatState._contextHeaderData = null;
    _syncSendButtonRing(null);
    pill.hidden = true;
    _closeContextHeaderPopup();
    return;
  }
  pill.hidden = false;
  pill.classList.add('loading');
  try {
    const data = await apiJson(`/api/session/${encodeURIComponent(sid)}/context`);
    if (seq !== chatState._contextHeaderSeq) return;
    const latestSm = _liveSessionModule();
    if (!latestSm.getCurrentSessionId || latestSm.getCurrentSessionId() !== sid) return;
    chatState._contextHeaderData = data;
    const pct = Number(data.context_percent || 0);
    _renderContextHeaderRing(pill, pct);
    pill.title = _contextPillTitle(data);
    pill.classList.remove('warn', 'danger');
    const colorClass = _contextColorClass(pct);
    if (colorClass) pill.classList.add(colorClass);
    pill.classList.remove('loading');
    if (pill.classList.contains('open')) {
      const anchor = chatState._contextHeaderAnchorEl;
      _closeContextHeaderPopup();
      _showContextHeaderPopup(anchor);
    }
  } catch (err) {
    if (seq !== chatState._contextHeaderSeq) return;
    chatState._contextHeaderData = null;
    _syncSendButtonRing(null);
    pill.hidden = true;
    pill.classList.remove('loading', 'warn', 'danger');
    _closeContextHeaderPopup();
    console.warn('context header refresh failed:', reason, err);
  }
}
try { window.refreshChatContextHeader = refreshChatContextHeader; } catch (_) {}

export function applyLiveContext(data) {
  const pill = document.getElementById('chat-context-pill');
  if (!pill || !data || !(Number(data.context_length) > 0)) return;
  ++chatState._contextHeaderSeq;  // a refresh already in flight must not overwrite the newer live figure
  const pct = clamp(Number(data.context_percent || 0), 0, 100);
  pill.hidden = false;
  pill.classList.remove('loading', 'warn', 'danger');
  _renderContextHeaderRing(pill, pct);
  const colorClass = _contextColorClass(pct);
  if (colorClass) pill.classList.add(colorClass);
  const est = data.source === 'real' ? '' : ' (estimate)';
  pill.title = `Context now: ${_fmtContextNumber(data.used_tokens)} / ${_fmtContextNumber(data.context_length)} tokens (${pct}%)${est}, round ${data.round}\nUpdates live while the turn runs\nClick for chat settings`;
}
