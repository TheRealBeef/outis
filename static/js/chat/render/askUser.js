import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { isChatTail, lastChatChild } from '../tail.js';
import { svgifyEmoji } from '../../ui/widgets/markdown.js';
import { showAnsweredForm } from '../../agent/askUserForm.js';
import { fmtTime } from '../../ui/widgets/fmtTime.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { _historyToolNode } from './toolCards.js';
import { renderQuestionCard, updateQuestionCard, fetchQuestions, markAnswered } from '../../questions/card.js';
import questionPopup from '../../questions/popup.js';
import { setPending as setPendingAnswer, cardsChanged as refreshChip } from '../../questions/pending.js';
import { chatState } from '../chatState.js';
import { bindWork } from '../../ui/widgets/statusChip.js';

/** Remove unanswered multiple-choice cards. */
export function removeAskUserCards(root) {
  const scope = root || document.getElementById('chat-history') || document;
  scope.querySelectorAll('.ask-user-card:not(.ask-user-answered):not(.plan-card)').forEach((node) => {
    if (node.dataset.questionId) return;
    _detachAskUserCard(node);
    node.remove();
  });
}

const _OPEN_QUESTION = ':scope > .ask-user-card[data-ask-user-kind="question"]:not(.ask-user-answered):not(.qcard-nonblocking)';

export function keepOpenQuestionLast(box) {
  // the newest open card: two open cards must not swap places forever (observer loop)
  const open = box ? box.querySelectorAll(_OPEN_QUESTION) : [];
  const q = open[open.length - 1];
  if (!q || q === lastChatChild(box)) return;
  const below = [];
  for (let n = q.nextElementSibling; n; n = n.nextElementSibling) {
    if (isChatTail(n)) continue;
    if (n.classList.contains('msg-user')) return;
    below.push(n);
  }
  _detachAskUserCard(q);
  below.forEach(n => box.insertBefore(n, q));
  _attachAskUserCard(q, q.previousElementSibling);
}

export function _installOpenQuestionRule() {
  const box = document.getElementById('chat-history');
  if (!box || box._openQuestionRule) return;
  box._openQuestionRule = new MutationObserver(() => keepOpenQuestionLast(box));
  box._openQuestionRule.observe(box, { childList: true });
}

function _markAskUserAnswered(card, text) {
  if (!card || card.classList.contains('ask-user-answered')) return;
  const answer = String(text || '').trim();
  card.classList.add('ask-user-answered');
  card.dataset.askUserAnswered = answer;
  card.querySelectorAll('button, input, select, textarea').forEach((el) => { el.disabled = true; });
  if (card.dataset.askUserForm === 'questions'
      && showAnsweredForm(card, answer, (v) => svgifyEmoji(uiModule.esc(String(v))))) return;
  card.querySelector('.ask-form-body')?.remove();
  card.querySelector('.ask-user-options')?.remove();
  card.querySelector('.ask-user-other')?.remove();

  const row = document.createElement('div');
  row.className = 'ask-user-answer';
  const label = document.createElement('span');
  label.className = 'ask-user-answer-label';
  label.textContent = 'Answered';
  const value = document.createElement('span');
  value.className = 'ask-user-answer-value';
  value.innerHTML = svgifyEmoji(uiModule.esc(answer || 'Sent'));
  row.appendChild(label);
  row.appendChild(value);
  card.appendChild(row);
}

export function _answerAskUserCards(root, text) {
  const scope = root || document.getElementById('chat-history') || document;
  scope.querySelectorAll('.ask-user-card:not(.ask-user-answered):not(.plan-card)').forEach((node) => {
    if (node.dataset.questionId) return;
    _markAskUserAnswered(node, text);
  });
  if (scope.querySelector('.qcard[data-question-id]:not([data-question-id=""])')) refreshChatQuestions();
}

// Digits 1-3 pick visible choice-card option (same click path). Tool approval cards excluded: consent must be
// deliberate; first option is widest grant. Surfaces that own their keys.
const _ASK_SHORTCUT_SURFACES = '.modal, [role="dialog"], [aria-modal="true"], .wizard-overlay, .wizard-step-card, '
  + '#styled-confirm-overlay, #styled-prompt-overlay';

function _askShortcutOverlayOpen() {
  const shown = (el) => el && !el.classList.contains('hidden') && el.style.display !== 'none'
    && el.getClientRects().length > 0;
  return [...document.querySelectorAll('[aria-modal="true"], .wizard-overlay, #styled-confirm-overlay, #styled-prompt-overlay')]
    .some(shown);
}

export function _handleAskUserShortcut(event) {
  if (
    event.defaultPrevented
    || event.repeat
    || event.isComposing
    || event.ctrlKey
    || event.altKey
    || event.metaKey
    || event.shiftKey
  ) return;
  if (!/^[1-9]$/.test(event.key)) return;

  const target = event.target;
  if (target?.closest?.('input, textarea, select, [contenteditable="true"]')) return;
  const active = document.activeElement;
  const inSurface = (el) => !!el?.closest?.(_ASK_SHORTCUT_SURFACES);
  if (inSurface(target) || inSurface(active)) return;
  const nothingFocused = !active || active === document.body || active === document.documentElement;
  const inChat = !!active?.closest?.('#chat-container');
  const inStack = !!active?.closest?.('.qstack');
  if (!inChat && !inStack && !(nothingFocused && !_askShortcutOverlayOpen())) return;

  const focusedCard = active?.closest?.('.ask-user-card') || null;
  if (inStack && !focusedCard) return;
  const mainCard = document.querySelector('#chat-history .ask-user-card:not(.ask-user-answered)');
  const card = focusedCard || mainCard;
  if (!card) return;
  if (card.dataset.askUserKind === 'tool_approval') return;
  if (card.dataset.askUserForm === 'questions') {
    if (typeof card._askFormKey === 'function' && card._askFormKey(Number(event.key))) event.preventDefault();
    return;
  }
  if (Number(event.key) > 3) return;
  const option = card.querySelectorAll('.ask-user-option')[Number(event.key) - 1];
  if (!option || option.disabled) return;

  event.preventDefault();
  option.click();
}

const _APPROVAL_ANSWER = { approve_task: 'Allow this time', approve: 'Allow for this chat', deny: 'Deny' };
const _TIMED_OUT_ANSWER = 'Denied: not answered in time; it did not run';

function _clockText(epochSeconds) {
  return fmtTime(epochSeconds * 1000);
}

function _denyAtLine(card, denyAt) {
  const line = document.createElement('div');
  line.className = 'ask-user-option-desc ask-user-approval-deadline';
  const update = () => {
    if (!line.isConnected && line.dataset.placed) return false;
    if (card.classList.contains('ask-user-answered')) { line.remove(); return false; }
    const left = Math.round(denyAt - Date.now() / 1000);
    if (left <= 0) {
      _markAskUserAnswered(card, _TIMED_OUT_ANSWER);
      line.remove();
      return false;
    }
    const mins = Math.ceil(left / 60);
    line.textContent = `Denied at ${_clockText(denyAt)} if not answered (${mins} min left).`;
    return true;
  };
  if (update()) {
    line.dataset.placed = '1';
    const timer = setInterval(() => { if (!update()) clearInterval(timer); }, 15000);
  }
  return line;
}

function _heldApprovalNode(ev, root) {
  const digest = String((ev && ev.approval_digest) || '');
  const scope = root || document.getElementById('chat-history');
  if (!digest || !scope) return null;
  const nodes = scope.querySelectorAll('.agent-thread-node[data-approval-digest]');
  for (let i = nodes.length - 1; i >= 0; i--) {
    if (nodes[i].dataset.approvalDigest === digest && nodes[i]._toolEvent) return nodes[i];
  }
  return null;
}

/** Live tool_start of approved run: held row says running. */
export function markApprovedRunning(ev, root) {
  const held = _heldApprovalNode(ev, root);
  if (!held) return false;
  const st = held.querySelector('.agent-thread-status');
  if (st) st.textContent = 'approved by you \u00b7 running';
  return true;
}

/** Live answer to held call's card updates its row ("denied by you"). */
export function markApprovalAnswered(approvalId, decision, root) {
  const scope = root || document.getElementById('chat-history');
  if (!approvalId || !decision || !scope) return false;
  const nodes = scope.querySelectorAll('.agent-thread-node[data-approval-digest]');
  for (let i = nodes.length - 1; i >= 0; i--) {
    const base = nodes[i]._toolEvent;
    const ask = base && base.ask_user;
    if (!ask || String(ask.approval_id || '') !== String(approvalId)) continue;
    _historyToolNode({ ...base, ask_user: { ...ask, resolved: String(decision) } }, nodes[i]);
    return true;
  }
  return false;
}

export function mergeApprovedRun(ev, root) {
  const held = _heldApprovalNode(ev, root);
  if (!held) return false;
  const base = held._toolEvent;
  const ask = base.ask_user || {};
  const merged = {
    ...base,
    output: ev.output,
    exit_code: ev.exit_code,
    approved: true,
    approval_required: false,
    ask_user: { ...ask, resolved: ask.resolved || 'approve_task' },
  };
  for (const key of ['describe', 'diff', 'screenshot', 'doc_id', 'doc_title']) {
    if (ev[key] != null) merged[key] = ev[key];
  }
  _historyToolNode(merged, held);
  return true;
}

// ── question cards (src/questions/) ─────────────────────────────

/** The card a tool event's ask_user payload names (status from the server follows: refreshChatQuestions). */
function _cardOfPayload(aq) {
  const qs = Array.isArray(aq.questions) && aq.questions.length ? aq.questions
    : [{ id: 'q1', question: aq.question, kind: aq.multi ? 'multi' : 'single', options: aq.options || [] }];
  return { id: aq.question_id || '', status: 'open', blocking: aq.blocking !== false, scope: aq.scope || 'chat',
    asker_label: aq.asker_label || '', title: aq.question, questions: qs, layout: aq.layout || 'stack' };
}

const _currentChat = () => { try { return window.sessionModule?.getCurrentSessionId?.() || ''; } catch (_) { return ''; } };
const _turnRunning = () => !!(chatState.isStreaming || chatState._sendInFlight);

function _inChatSend(text, card) {
  const sid = _currentChat();
  if (!card.id || (card.session_id && card.session_id !== sid)) return false;
  if (_turnRunning()) return false;
  const input = uiModule.el('message');
  const sendButton = document.querySelector('.send-btn');
  if (!input || !sendButton) return false;
  setPendingAnswer(sid, card.id);
  input.value = text;
  sendButton.click();
  return true;
}

const _chatCardOpts = {
  surface: 'chat',
  inChatSend: (text, card) => {
    const ok = _inChatSend(text, card);
    if (ok) questionPopup.settled(card.id);
    return ok;
  },
  onSettled: () => refreshChip(),
};

/** The chat's own card of `id` took an answer sent from the popup. */
function _markInline(id, text) {
  const el = document.querySelector(`#chat-history .qcard[data-question-id="${CSS.escape(id)}"]`);
  if (el && el.dataset.status === 'open') markAnswered(el, text);
  refreshChip();
}

const _popupOpts = { surface: 'chat', inChatSend: _inChatSend, onSettled: () => refreshChip(), markInline: _markInline };

function _renderQuestion(aq, chatBox, renderOptions) {
  const card = _cardOfPayload(aq);
  const known = card.id ? chatBox.querySelector(`.qcard[data-question-id="${CSS.escape(card.id)}"]`) : null;
  if (known) return known;
  const el = renderQuestionCard(card, card.id ? _chatCardOpts : {
    surface: 'chat',
    legacySend: (text, node) => {
      _markAskUserAnswered(node, text);
      const input = uiModule.el('message');
      if (input) input.value = text;
      document.querySelector('.send-btn')?.click();
    },
  });
  _placeAskUserCard(el, chatBox, renderOptions);
  if (card.id) { refreshChatQuestions(); refreshChip(); }
  return el;
}

let _refreshTimer = null;
/** The open chat's question cards take their server state (answered / dismissed / closed elsewhere). */
export function refreshChatQuestions() {
  clearTimeout(_refreshTimer);
  _refreshTimer = setTimeout(async () => {
    const box = document.getElementById('chat-history');
    const sid = _currentChat();
    if (!box || !sid || !box.querySelector('.qcard[data-question-id]:not([data-question-id=""])')) return;
    let cards = [];
    try { cards = await fetchQuestions({ session_id: sid, status: 'all' }); } catch (_) { return; }
    if (_currentChat() !== sid) return;
    for (const c of cards) {
      const el = box.querySelector(`.qcard[data-question-id="${CSS.escape(c.id)}"]`);
      if (el) updateQuestionCard(el, c, _chatCardOpts);
    }
    refreshChip();
    const byId = new Map(cards.map(c => [c.id, c]));
    const inChat = [...box.querySelectorAll('.qcard[data-question-id]')].map(n => byId.get(n.dataset.questionId)).filter(Boolean);
    questionPopup.sync(sid, inChat, _popupOpts);
  }, 150);
}

try {
  document.addEventListener('outis:question-settled', () => refreshChatQuestions());
  import('../../ui/live.js').then(m => m.subscribe('questions', () => refreshChatQuestions())).catch(() => {});
} catch (_) { /* no document */ }

/** Render ask_user payload as durable choice card (live SSE and reload). */
export function renderAskUserCard(payload, options) {
  const aq = payload || {};
  const approvalRecord = !!aq.resolved && aq.kind === 'tool_approval' && !!aq.approval_id;
  if (aq.resolved && !approvalRecord) return null;
  const opts = Array.isArray(aq.options) ? aq.options : [];
  const renderOptions = options || {};
  const chatBox = renderOptions.root || document.getElementById('chat-history');
  const onSubmit = typeof renderOptions.onSubmit === 'function'
    ? renderOptions.onSubmit
    : null;
  const isForm = Array.isArray(aq.questions) && aq.questions.length > 0 && aq.kind !== 'tool_approval';
  const minOptions = aq.kind === 'tool_approval' && aq.review_stop ? 1 : 2;
  if (!chatBox || !aq.question || (!isForm && opts.length < minOptions && !aq.question_id)) return null;
  if (aq.kind !== 'tool_approval') {
    if (!aq.question_id) removeAskUserCards(chatBox);
    return _renderQuestion(aq, chatBox, renderOptions);
  }

  if (!approvalRecord) removeAskUserCards(chatBox);

  const card = document.createElement('div');
  card.className = 'ask-user-card';
  card.setAttribute('role', 'group');
  card.tabIndex = -1;
  const multi = !!aq.multi;
  const isToolApproval = aq.kind === 'tool_approval' && !!aq.approval_id;
  card.dataset.askUserKind = isToolApproval ? 'tool_approval' : 'question';
  const emojiText = (value) => svgifyEmoji(uiModule.esc(String(value)));

  const question = document.createElement('div');
  question.className = 'ask-user-question';
  question.id = `ask-user-q-${Date.now()}-${Math.floor(Math.random() * 1e4)}`;
  question.innerHTML = isToolApproval ? 'Approval needed' : emojiText(aq.question);
  card.appendChild(question);
  card.setAttribute('aria-labelledby', question.id);

  if (isToolApproval && aq.action) {
    const summaryText = String(aq.summary || '').trim();
    if (summaryText) {
      const summary = document.createElement('div');
      summary.className = 'ask-user-approval-summary';
      summary.textContent = summaryText;
      card.appendChild(summary);
    }
    const words = Array.isArray(aq.effect_words) ? aq.effect_words.filter(Boolean) : [];
    if (words.length) {
      const effectsLine = document.createElement('div');
      effectsLine.className = 'ask-user-option-desc ask-user-approval-effects';
      effectsLine.textContent = `This can ${words.join(', ')}.`;
      card.appendChild(effectsLine);
    }
    const denyAt = Number(aq.deny_at) || 0;
    if (denyAt && !approvalRecord) card.appendChild(_denyAtLine(card, denyAt));
    // code-checked rule: the rule this call breaks, its check, Edit rule (src/vault/rule_checks.py)
    if (aq.user_rule && typeof aq.user_rule === 'object') {
      const ruleBox = document.createElement('div');
      ruleBox.className = 'ask-user-option-desc ask-user-approval-rule';
      const ruleText = document.createElement('div');
      ruleText.textContent = `Your rule: “${aq.user_rule.text || ''}”`;
      ruleBox.appendChild(ruleText);
      if (aq.user_rule.words) {
        const ruleWords = document.createElement('div');
        ruleWords.textContent = String(aq.user_rule.words);
        ruleBox.appendChild(ruleWords);
      }
      if (aq.user_rule.path) {
        const edit = document.createElement('button');
        edit.type = 'button';
        edit.className = 'memory-toolbar-btn ask-user-approval-rule-edit';
        edit.style.marginTop = '4px';
        edit.textContent = 'Edit rule';
        edit.addEventListener('click', (e) => {
          e.preventDefault();
          window.libraryModule?.openPage?.(aq.user_rule.path);
        });
        ruleBox.appendChild(edit);
      }
      card.appendChild(ruleBox);
    }
    if (aq.review_stop && typeof aq.review_stop === 'object') {
      const stopBox = document.createElement('div');
      stopBox.className = 'ask-user-option-desc ask-user-approval-review-stop';
      const head = document.createElement('div');
      head.textContent = aq.review_stop.allow
        ? 'Auto-review stopped the agent after these denied calls. Allow this call once, or Deny to stop.'
        : 'Auto-review stopped the agent after these denied calls. One was refused outright, so this can only be denied.';
      stopBox.appendChild(head);
      const list = document.createElement('ol');
      list.className = 'agent-review-denials';
      (Array.isArray(aq.review_stop.calls) ? aq.review_stop.calls : []).forEach((c) => {
        const li = document.createElement('li');
        li.textContent = `${c.tool || ''}: ${c.call || ''} (${c.action === 'fix' ? 'sent back' : 'blocked'}: ${c.reason || ''})`;
        list.appendChild(li);
      });
      stopBox.appendChild(list);
      card.appendChild(stopBox);
    }
    if (Array.isArray(aq.vault) && aq.vault.length) {
      const vaultBox = document.createElement('div');
      vaultBox.className = 'ask-user-option-desc ask-user-approval-vault';
      vaultBox.style.whiteSpace = 'pre-wrap';
      const named = Array.isArray(aq.vault_hosts) ? aq.vault_hosts.filter(Boolean) : [];
      vaultBox.textContent = [
        ...aq.vault.map(v => `Keys entry ${v.entry} as ${v.header ? `header ${v.env}` : `$${v.env}`} in ${aq.action.tool || 'tool'}; allowed hosts: `
          + ((Array.isArray(v.hosts) && v.hosts.length) ? v.hosts.join(', ') : 'any')),
        named.length ? `${aq.vault.some(v => v.header) ? 'The request goes to' : 'The command names'}: ${named.join(', ')}`
          : 'The command names no host; read it below.',
      ].join('\n');
      card.appendChild(vaultBox);
    }
    if (aq.run_scope && aq.run_scope !== 'sandbox') {
      const scopeLine = document.createElement('div');
      scopeLine.className = 'ask-user-option-desc ask-user-approval-scope';
      scopeLine.dataset.runScope = String(aq.run_scope);
      scopeLine.style.color = 'var(--red)';
      scopeLine.textContent = `Outside the sandbox: runs ${aq.run_scope_words || aq.run_scope}. ${aq.run_scope_note || 'Asked for every call.'}`;
      card.appendChild(scopeLine);
    }
    const scriptLang = (aq.action.tool === 'python' || aq.action.tool === 'bash') && aq.action.content
      ? aq.action.tool : '';
    if (scriptLang) {
      const pre = document.createElement('pre');
      pre.className = 'ask-user-script';
      pre.style.cssText = 'margin:6px 0;max-height:24em;overflow:auto;padding:8px;'
        + 'background:var(--bg);border:1px solid var(--border);border-radius:6px;';
      const code = document.createElement('code');
      code.className = `language-${scriptLang}`;
      code.textContent = String(aq.action.content).replace(/^# outis: secrets [^\n]*\n/, '');
      pre.appendChild(code);
      card.appendChild(pre);
      if (window.hljs) {
        try { window.hljs.highlightElement(code); } catch (_) { /* plain text stays */ }
      }
    }
    const details = document.createElement('details');
    details.className = 'ask-user-approval-details';
    const detailsSummary = document.createElement('summary');
    detailsSummary.textContent = 'Details';
    details.appendChild(detailsSummary);
    const action = document.createElement('div');
    action.className = 'ask-user-option-desc';
    const effects = Array.isArray(aq.action.effects) ? aq.action.effects.join(', ') : '';
    action.textContent = [
      aq.description ? `Why: ${aq.description}` : '',
      `Tool: ${aq.action.tool || 'tool'}`,
      scriptLang ? '' : (aq.action.content || ''),
      effects ? `Effects: ${effects}` : '',
      aq.action.workspace ? `Workspace: ${aq.action.workspace}` : '',
      aq.action.document_id ? `Document: ${aq.action.document_id}` : '',
      aq.action.document_version != null ? `Document version: ${aq.action.document_version}` : '',
      aq.action.digest ? `Approval fingerprint: ${aq.action.digest}` : '',
    ].filter(Boolean).join('\n');
    action.style.whiteSpace = 'pre-wrap';
    details.appendChild(action);
    card.appendChild(details);
  }

  if (approvalRecord) {
    const picked = opts.find(o => o && String(o.value || '').toLowerCase() === String(aq.resolved).toLowerCase());
    _markAskUserAnswered(card, aq.timed_out ? _TIMED_OUT_ANSWER
      : ((picked && picked.label) || _APPROVAL_ANSWER[aq.resolved] || String(aq.resolved)));
    return _placeAskUserCard(card, chatBox, { ...renderOptions, focus: false, scroll: false });
  }

  const send = (text) => {
    if (!text) return;
    if (onSubmit) {
      const accepted = onSubmit({
        kind: 'answer',
        text,
        label: text,
        payload: aq,
        card,
      });
      if (accepted !== false) _markAskUserAnswered(card, text);
      return;
    }
    _markAskUserAnswered(card, text);
    const input = uiModule.el('message');
    if (input) input.value = text;
    const sendButton = document.querySelector('.send-btn');
    if (sendButton) sendButton.click();
  };

  const list = document.createElement('div');
  list.className = 'ask-user-options';
  card.appendChild(list);
  let denyReason = null;

  opts.forEach((opt) => {
    const label = (opt && opt.label) ? String(opt.label) : String(opt || '');
    if (!label) return;
    const description = (opt && opt.description) ? String(opt.description) : '';
    const row = document.createElement(multi ? 'label' : 'button');
    row.className = 'ask-user-option';
    if (isToolApproval) row.dataset.decision = String((opt && opt.value) || '').toLowerCase();
    if (multi) {
      const checkbox = document.createElement('input');
      checkbox.type = 'checkbox';
      checkbox.value = label;
      row.appendChild(checkbox);
    }
    const labelText = document.createElement('span');
    labelText.className = 'ask-user-option-label';
    labelText.innerHTML = emojiText(label);
    row.appendChild(labelText);
    if (description) {
      const descriptionText = document.createElement('span');
      descriptionText.className = 'ask-user-option-desc';
      descriptionText.innerHTML = emojiText(description);
      row.appendChild(descriptionText);
    }
    if (!multi) {
      row.type = 'button';
      row.addEventListener('click', () => {
        if (isToolApproval) {
          const detail = {
            approval_id: aq.approval_id,
            decision: String((opt && opt.value) || '').toLowerCase(),
            reason: '',
            label,
            document_id: aq.action && aq.action.document_id
              ? String(aq.action.document_id)
              : '',
          };
          if (detail.decision === 'deny' && denyReason) detail.reason = denyReason.value.trim();
          if (onSubmit) {
            const accepted = onSubmit({
              kind: 'tool_approval',
              ...detail,
              payload: aq,
              card,
            });
            if (accepted !== false) _markAskUserAnswered(card, label);
          } else {
            _markAskUserAnswered(card, label);
            document.dispatchEvent(new CustomEvent('outis:tool-approval', { detail }));
          }
        } else {
          send(label);
        }
      });
    }
    list.appendChild(row);
    if (isToolApproval && !multi && _workSlot(card)) {
      bindWork(row, { sessionId: window.sessionModule?.getCurrentSessionId?.() || '',
        slot: _workSlot(card), match: (r) => !(r.state === 'waiting_you' && r.reason === 'approval') });
    }
  });

  const other = document.createElement('div');
  other.className = 'ask-user-other';
  const otherInput = document.createElement('input');
  otherInput.type = 'text';
  otherInput.className = 'styled-prompt-input ask-user-other-input';
  otherInput.placeholder = multi ? 'Other (added to selection)…' : 'Other… (type your own answer)';
  otherInput.setAttribute('aria-label', multi ? 'Add a custom option' : 'Type a custom answer');
  const otherSend = document.createElement('button');
  otherSend.type = 'button';
  otherSend.className = 'confirm-btn confirm-btn-primary ask-user-other-send';
  otherSend.setAttribute('aria-label', 'Send answer');
  otherSend.title = multi ? 'Send selection' : 'Send answer';
  otherSend.innerHTML = svgIcon('arrow-up');
  const submit = () => {
    const freeText = otherInput.value.trim();
    if (multi) {
      const picked = Array.from(card.querySelectorAll('.ask-user-option input:checked')).map((input) => input.value);
      if (freeText) picked.push(freeText);
      if (picked.length) send(picked.join(', '));
    } else if (freeText) {
      send(freeText);
    }
  };
  otherSend.addEventListener('click', submit);
  otherInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      submit();
    }
  });
  other.appendChild(otherInput);
  other.appendChild(otherSend);
  if (!isToolApproval) card.appendChild(other);
  if (isToolApproval) {
    const reasonRow = document.createElement('div');
    reasonRow.className = 'ask-user-other';
    denyReason = document.createElement('input');
    denyReason.type = 'text';
    denyReason.className = 'styled-prompt-input ask-user-other-input ask-user-deny-reason';
    denyReason.placeholder = 'Reason, sent with Deny (optional)';
    denyReason.setAttribute('aria-label', 'Reason sent with Deny (optional)');
    denyReason.maxLength = 500;
    reasonRow.appendChild(denyReason);
    card.appendChild(reasonRow);
  }

  return _placeAskUserCard(card, chatBox, renderOptions);
}

/** Slot for the working chip of an approval card (outlives the answered redraw). */
function _workSlot(card) {
  let slot = card.querySelector(':scope > .ask-user-work');
  if (!slot) {
    slot = document.createElement('div');
    slot.className = 'ask-user-work';
    card.appendChild(slot);
  }
  return slot;
}

function _attachAskUserCard(card, previous) {
  const previousIsThread = previous?.classList?.contains('agent-thread');
  const previousIsAssistant = previous?.classList?.contains('msg-ai');
  card.classList.toggle('ask-user-card-attached', !!(previousIsThread || previousIsAssistant));
  if (previousIsThread) {
    const hadBottom = previous.classList.contains('has-bottom');
    previous.classList.add('has-bottom', 'has-ask-user-bottom');
    if (!hadBottom) previous.dataset.askUserAttachedBottom = 'true';
  }
}

function _detachAskUserCard(card) {
  let previous = card.previousElementSibling;
  while (previous && previous.style && previous.style.display === 'none') previous = previous.previousElementSibling;
  if (previous?.classList?.contains('agent-thread')) {
    previous.classList.remove('has-ask-user-bottom');
    if (previous.dataset.askUserAttachedBottom === 'true') {
      previous.classList.remove('has-bottom');
      delete previous.dataset.askUserAttachedBottom;
    }
  }
  card.classList.remove('ask-user-card-attached');
}

function _placeAskUserCard(card, chatBox, renderOptions) {
  let previous = lastChatChild(chatBox);
  while (previous && previous.style && (previous.style.display === 'none' || isChatTail(previous))) previous = previous.previousElementSibling;
  _attachAskUserCard(card, previous);
  chatBox.appendChild(card);
  if (renderOptions.scroll !== false) {
    card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }
  if (renderOptions.focus !== false) {
    try { card.focus(); } catch (_) {}
  }
  return card;
}
