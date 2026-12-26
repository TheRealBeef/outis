import chatRenderer from '../chat/renderer.js?v=20261027b9';
import markdownModule from '../ui/widgets/markdown.js';
import { el } from '../ui/widgets/dom.js';

const _CARD_KEYS = ['tool', 'command', 'exit_code', 'held', 'blocked', 'describe', 'desc', 'diff', 'call_id', 'review'];

/** Log events -> steps: {kind: 'task'|'say'|'tool'|'meta'|'err'|'cleanup', ...}; tool_start + tool_output merge. */
export function testSteps(log) {
  const steps = [];
  let openTool = null;
  for (const ev of (log || [])) {
    const t = ev && ev.type;
    if (t === 'skill_test_start') {
      steps.push({ kind: 'task', text: String(ev.task || ''), model: String(ev.model || '') });
    } else if (t === 'say') {
      const text = String(ev.text || '');
      if (!text.trim()) continue;
      const last = steps[steps.length - 1];
      if (last && last.kind === 'say') last.text += text; else steps.push({ kind: 'say', text });
    } else if (t === 'tool_start') {
      openTool = { kind: 'tool', ev: { tool: ev.tool || '', command: ev.command || '', exit_code: null }, running: true };
      steps.push(openTool);
    } else if (t === 'tool_output') {
      const merged = openTool && openTool.running ? openTool : { kind: 'tool', ev: { tool: ev.tool || '' } };
      if (merged !== openTool) steps.push(merged);
      const out = { ...merged.ev, output: String(ev.output || '') };
      for (const k of _CARD_KEYS) if (ev[k] != null && ev[k] !== '') out[k] = ev[k];
      if (out.exit_code == null) out.exit_code = 0;
      if (ev.ask_user && typeof ev.ask_user === 'object') out.held = true;
      merged.ev = out;
      merged.running = false;
      openTool = null;
    } else if (t === 'approval_granted' || t === 'approval_denied') {
      if (ev.text) steps.push({ kind: 'meta', text: String(ev.text) });
    } else if (t === 'cleanup_start') {
      steps.push({ kind: 'meta', text: ev.arm === 'baseline' ? 'Cleaning up the no-skill baseline run…' : 'Cleaning up…' });
    } else if (t === 'cleanup_done') {
      steps.push({ kind: 'cleanup', arm: String(ev.arm || ''), undone: Number(ev.undone) || 0,
                   left: Array.isArray(ev.left) ? ev.left : [] });
    } else if (t === 'evaluating') {
      steps.push({ kind: 'meta', text: 'Evaluating run…' });
    } else if (t === 'error') {
      steps.push({ kind: 'err', text: 'Error: ' + (ev.error || 'run failed') });
    }
  }
  return steps;
}

function _uniqueThinkingIds(root, prefix) {
  root.querySelectorAll('.thinking-header[data-thinking-id]').forEach((hdr, i) => {
    const old = hdr.dataset.thinkingId;
    const id = `${prefix}-${i}`;
    const content = root.querySelector(`[id="${CSS.escape(old)}"]`);
    const toggle = root.querySelector(`[id="${CSS.escape(old)}-toggle"]`);
    hdr.dataset.thinkingId = id;
    if (content) content.id = id;
    if (toggle) toggle.id = `${id}-toggle`;
  });
}

/** Leftover list: "label — message" per change not undone. */
export function leftoverList(left) {
  const ul = el('ul', 'skill-eval-issues skill-test-leftovers');
  for (const e of (left || [])) {
    const msg = String((e && e.message) || '');
    ul.appendChild(el('li', '', String((e && e.label) || 'Change') + (msg ? ' — ' + msg : '')));
  }
  return ul;
}

function cleanupNode(step) {
  const box = el('div', 'skill-test-cleanup');
  const who = step.arm === 'baseline' ? 'Baseline: ' : '';
  const n = step.left.length;
  const text = (step.undone || n) ? `${who}Cleaned up: ${step.undone} undone, ${n} left` : `${who}Nothing to clean up`;
  box.appendChild(el('div', n ? 'skill-test-err' : 'skill-test-meta', text));
  if (n) box.appendChild(leftoverList(step.left));
  return box;
}

function _toolNode(step) {
  const node = el('div', 'agent-thread-node');
  try { chatRenderer.historyToolNode(step.ev, node); } catch (_) { node.textContent = step.ev.tool || 'tool'; }
  node.classList.toggle('running', !!step.running);
  return node;
}

/** Draws ``log`` into ``logEl``; keeps open cards and thinking, follows the bottom only when there. */
export function renderTestSteps(logEl, log, prefix = 'skill-test') {
  const atBottom = logEl.scrollHeight - logEl.scrollTop - logEl.clientHeight < 24;
  const wasOpen = [...logEl.querySelectorAll('.agent-thread-node')].map(n => n.classList.contains('open'));
  const thinkOpen = [...logEl.querySelectorAll('.thinking-content')].map(n => n.classList.contains('expanded'));
  logEl.classList.add('skill-test-chat');
  logEl.innerHTML = '';
  let thread = null;
  let i = 0;
  for (const step of testSteps(log)) {
    if (step.kind === 'tool') {
      if (!thread) {
        thread = el('div', 'agent-thread');
        if (logEl.lastElementChild) thread.classList.add('has-top');
        logEl.appendChild(thread);
      }
      thread.appendChild(_toolNode(step));
      continue;
    }
    if (thread) { thread.classList.add('has-bottom'); thread = null; }
    if (step.kind === 'task') {
      const bubble = el('div', 'skill-test-task-bubble');
      bubble.appendChild(el('div', 'skill-test-task-label', 'Test task'));
      bubble.appendChild(el('div', 'skill-test-task-text', step.text));
      logEl.appendChild(bubble);
      if (step.model) logEl.appendChild(el('div', 'skill-test-meta', step.model));
    } else if (step.kind === 'say') {
      const box = el('div', 'skill-test-say msg-content');
      box.innerHTML = markdownModule.processWithThinking(markdownModule.squashOutsideCode(step.text));
      _uniqueThinkingIds(box, `${prefix}-${i++}`);
      logEl.appendChild(box);
    } else if (step.kind === 'cleanup') {
      logEl.appendChild(cleanupNode(step));
    } else {
      logEl.appendChild(el('div', step.kind === 'err' ? 'skill-test-err' : 'skill-test-meta', step.text));
    }
  }
  logEl.querySelectorAll('.agent-thread-node').forEach((n, k) => { if (wasOpen[k]) n.classList.add('open'); });
  logEl.querySelectorAll('.thinking-content').forEach((n, k) => {
    if (!thinkOpen[k]) return;
    n.classList.add('expanded');
    const t = document.getElementById(`${n.id}-toggle`);
    if (t) t.classList.add('expanded');
  });
  return atBottom;
}
