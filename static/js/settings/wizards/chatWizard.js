import contextRefs from '../../chat/contextRefs.js';
import { renderStepStrip } from './stepStrip.js';
import { syncDock } from './previewDock.js';
import { icon } from '../../ui/widgets/icons.js';
import { apiJson } from '../../ui/boot/http.js';

const KICKOFF = 'I want to set up a new automation. Walk me through it.';
const X_SVG = icon('x', { size: 11 });

let _state = null;
let _stateSid = '';
let _checkedSid = null;
let _ending = null;

function _sid() { return window.sessionModule?.getCurrentSessionId?.() || ''; }

function _stripEl() {
  let el = document.getElementById('wizard-chat-strip');
  if (el) return el;
  const history = document.getElementById('chat-history');
  if (!history || !history.parentNode) return null;
  el = document.createElement('div');
  el.id = 'wizard-chat-strip';
  el.className = 'wizard-chat-strip';
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', 'Wizard progress');
  el.hidden = true;
  history.parentNode.insertBefore(el, history);
  return el;
}

function _render() {
  const el = _stripEl();
  if (!el) return;
  const st = isActive() ? _state : null;
  el.hidden = !st;
  document.body.classList.toggle('wizard-chat-on', !!st);
  if (!st) { el.innerHTML = ''; delete el.dataset.wizard; return; }
  el.dataset.wizard = st.wizard;
  const strip = document.createElement('div');
  renderStepStrip(strip, st.steps, st.index, { title: st.title + (st.starter?.title ? ` · ${st.starter.title}` : '') });
  const end = document.createElement('button');
  end.type = 'button';
  end.className = 'wizard-chat-end';
  end.title = 'End the wizard (the chat stays)';
  end.setAttribute('aria-label', 'End the wizard');
  end.innerHTML = X_SVG;
  end.addEventListener('click', () => { stopChatWizard(); });
  el.innerHTML = '';
  el.append(strip, end);
}

/** Show server state `st` for chat `sid`. */
export function applyState(sid, st) {
  _stateSid = st && st.active ? sid : '';
  _state = st && st.active ? st : null;
  _render();
  syncDock(_sid(), isActive());
}

export async function refresh(sid = _sid()) {
  _checkedSid = sid;
  if (!sid) { applyState('', null); return; }
  if (_ending) { await _ending; if (_checkedSid !== sid) return; }
  try {
    const res = await fetch('/api/wizards/state?session_id=' + encodeURIComponent(sid), { credentials: 'same-origin' });
    if (_checkedSid !== sid) return;
    applyState(sid, res.ok ? await res.json() : null);
  } catch (_) {
    applyState(sid, null);
  }
}

/** Open chat in a wizard? `id` narrows. */
export function isActive(id) {
  return !!_state && _stateSid === _sid() && (!id || _state.wizard === id);
}

export function currentState() { return isActive() ? _state : null; }

export async function stopChatWizard() {
  const sid = _stateSid;
  if (!sid) return;
  // Drop in-flight read: predates end, would restore strip.
  _checkedSid = null;
  applyState('', null);
  const ending = apiJson('/api/wizards/state', { body: { session_id: sid, active: false } }).catch(() => { window.uiModule?.showToast?.('Could not end the wizard'); });
  _ending = ending;
  try { await ending; } finally { if (_ending === ending) _ending = null; }
}

/** Start wizard `id` in open chat if empty, else new chat; send kickoff `text`. */
export async function startChatWizard(id, { text = '', starter = null, answers = null } = {}) {
  const sm = window.sessionModule;
  if (!sm || !window.chatModule?.sendKeepingDraft) { window.uiModule?.showToast?.('Chat is still loading; try again.'); return false; }
  const box = document.getElementById('chat-history');
  const hasMessages = !!box?.querySelector('.msg');
  if (hasMessages || (!_sid() && !sm.hasPendingChat?.())) {
    const url = sm.getCurrentEndpointUrl?.();
    const model = sm.getCurrentModel?.();
    if (!url || !model) { window.uiModule?.showToast?.('Pick a model first.'); return false; }
    sm.createDirectChat(url, model, null, { source: 'manual' });
  }
  if (sm.hasPendingChat?.()) await sm.materializePendingSession();
  const sid = _sid();
  if (!sid) { window.uiModule?.showToast?.('Could not start a chat for the wizard.'); return false; }
  let st;
  try {
    st = await apiJson('/api/wizards/state', { body: { session_id: sid, wizard_id: id, active: true, starter, answers } });
  } catch (_) {
    window.uiModule?.showToast?.('Could not start the wizard.');
    return false;
  }
  _checkedSid = sid;
  applyState(sid, st);
  window.chatModule.sendKeepingDraft(String(text || '').trim() || KICKOFF);
  return true;
}

contextRefs.registerStripChips?.(() => [], (sid) => { refresh(sid); });
window.addEventListener('outis:chat-busy-change', (e) => {
  if (e.detail && e.detail.active === false && _sid()) setTimeout(() => refresh(_sid()), 300);
});
document.addEventListener('click', (e) => {
  if (_state && e.target.closest?.('.draft-card-btn')) setTimeout(() => refresh(_sid()), 1500);
  const opener = e.target.closest?.('[data-wizard-open]');
  if (opener) {
    e.preventDefault();
    const ids = String(opener.dataset.wizardOpen || '').split(',').map(s => s.trim()).filter(Boolean);
    let answers;
    try { answers = opener.dataset.wizardAnswers ? JSON.parse(opener.dataset.wizardAnswers) : undefined; } catch (_) {}
    const opts = { ...(answers ? { answers } : {}), ...(opener.dataset.wizardStart ? { startAt: opener.dataset.wizardStart } : {}),
      ...(opener.dataset.wizardTitle ? { title: opener.dataset.wizardTitle } : {}) };
    import('./wizardRunner.js').then(m => (ids.length > 1
      ? m.openWizardPicker(ids, { title: opener.dataset.wizardTitle || 'Set up' })
      : m.openWizard(ids[0], opts)))
      .catch(err => console.warn('wizard failed to open', err));
  }
});

const _hidden = new Set();
let _visibilityLoaded = null;

export function wizardHidden(id) { return _hidden.has(id); }

export function refreshWizardVisibility() {
  _visibilityLoaded = apiJson('/api/wizards')
    .catch(() => ({ wizards: [] }))
    .then((data) => {
      _hidden.clear();
      (data.wizards || []).forEach(w => { if (w.hidden) _hidden.add(w.id); });
      let style = document.getElementById('wizard-hidden-style');
      if (!style) {
        style = document.createElement('style');
        style.id = 'wizard-hidden-style';
        document.head.appendChild(style);
      }
      const esc = (v) => String(v).replace(/["\\]/g, '');
      style.textContent = [..._hidden].map(id =>
        `[data-wizard-open="${esc(id)}"], [data-wizard-launch="${esc(id)}"] { display: none !important; }`).join('\n');
      return _hidden;
    })
    .catch(() => _hidden);
  return _visibilityLoaded;
}

/** Hidden set after first listing. */
export function whenVisibilityLoaded() { return _visibilityLoaded || refreshWizardVisibility(); }

window.addEventListener('outis:wizards-changed', () => { refreshWizardVisibility(); });
if (window.sessionModule || document.readyState !== 'loading') refreshWizardVisibility();
else document.addEventListener('DOMContentLoaded', () => refreshWizardVisibility(), { once: true });

const chatWizard = { startChatWizard, stopChatWizard, isActive, refresh, applyState, currentState,
  wizardHidden, refreshWizardVisibility, whenVisibilityLoaded };
window.chatWizard = chatWizard;
export default chatWizard;
