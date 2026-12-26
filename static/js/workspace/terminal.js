/** Workspace terminal (Open terminal here). A command line docked under the file list: each line runs once in the
 * agent sandbox via POST /api/shell/exec (bash, admin only, 30 s cap), in the folder shown; `cd` carries over
 * (the server returns the folder the line ended in). No TTY: no prompts, no full-screen apps. */

import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';

const HISTORY_MAX = 200;
const LOG_MAX = 400;

/** Terminal in `host` starting at sandbox folder `cwd`; `onClose()` after Close. Returns {setCwd, focus, destroy}. */
export function createTerminal(host, { cwd, onClose } = {}) {
  const T = { cwd: cwd || '', busy: false, hist: [], hi: -1, draft: '' };
  host.innerHTML = `
    <div class="ws-term-head">
      ${icon('terminal', { size: 13 })}<span class="ws-term-title">Terminal</span>
      <code class="ws-term-cwd" title="Folder in the sandbox"></code>
      <button type="button" class="todo-icon-btn ws-go" data-term="clear" title="Clear (Ctrl+L)" aria-label="Clear the terminal">${icon('eraser', { size: 13 })}</button>
      <button type="button" class="todo-icon-btn ws-go" data-term="close" title="Close the terminal" aria-label="Close the terminal">${icon('x', { size: 13 })}</button>
    </div>
    <div class="ws-term-log" role="log" aria-live="polite" aria-label="Terminal output" tabindex="0"></div>
    <form class="ws-term-line">
      <span class="ws-term-prompt" aria-hidden="true"></span>
      <input type="text" class="ws-term-input" aria-label="Command (runs in the agent sandbox)" spellcheck="false" autocomplete="off" autocapitalize="off">
    </form>`;
  host.hidden = false;
  const $ = (s) => host.querySelector(s);
  const log = $('.ws-term-log');
  const input = $('.ws-term-input');

  function paint() {
    $('.ws-term-cwd').textContent = T.cwd;
    $('.ws-term-prompt').textContent = `${T.cwd.split('/').pop() || '/'} $`;
    input.disabled = T.busy;
    host.setAttribute('aria-busy', T.busy ? 'true' : 'false');
  }

  function add(html) {
    log.insertAdjacentHTML('beforeend', html);
    while (log.children.length > LOG_MAX) log.firstElementChild.remove();
    log.scrollTop = log.scrollHeight;
  }

  async function run(line) {
    if (T.busy) return;
    T.hist = [...T.hist.filter(h => h !== line), line].slice(-HISTORY_MAX);
    T.hi = -1; T.draft = '';
    add(`<div class="ws-term-cmd"><span class="ws-term-ps">${esc(T.cwd.split('/').pop() || '/')} $</span> ${esc(line)}</div>`);
    if (line.trim() === 'clear') { log.innerHTML = ''; return; }
    T.busy = true; paint();
    try {
      const res = await fetch('/api/shell/exec', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ code: line, language: 'bash', cwd: T.cwd, track_cwd: true }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        add(`<pre class="ws-term-out ws-term-err">${esc((typeof data.detail === 'string' && data.detail) || `Request failed: HTTP ${res.status}`)}</pre>`);
      } else {
        if (data.stdout) add(`<pre class="ws-term-out">${esc(data.stdout)}</pre>`);
        if (data.stderr) add(`<pre class="ws-term-out ws-term-err">${esc(data.stderr)}</pre>`);
        if (data.exit_code) add(`<div class="ws-term-exit">exit ${esc(String(data.exit_code))}</div>`);
        if (data.cwd) T.cwd = data.cwd;
      }
    } catch (e) {
      add(`<pre class="ws-term-out ws-term-err">${esc(e.message || 'Run failed')}</pre>`);
    } finally {
      T.busy = false; paint();
      if (host.isConnected && !host.hidden) input.focus();
    }
  }

  $('.ws-term-line').addEventListener('submit', (e) => {
    e.preventDefault();
    const line = input.value;
    if (!line.trim()) return;
    input.value = '';
    run(line);
  });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      if (!T.hist.length) return;
      e.preventDefault();
      if (T.hi === -1) T.draft = input.value;
      if (e.key === 'ArrowUp') T.hi = T.hi === -1 ? T.hist.length - 1 : Math.max(0, T.hi - 1);
      else T.hi = T.hi === -1 ? -1 : T.hi + 1;
      if (T.hi >= T.hist.length) T.hi = -1;
      input.value = T.hi === -1 ? T.draft : T.hist[T.hi];
    } else if (e.key === 'l' && e.ctrlKey) {
      e.preventDefault(); log.innerHTML = '';
    }
    e.stopPropagation();
  });
  host.addEventListener('click', (e) => {
    const act = e.target.closest('[data-term]')?.dataset.term;
    if (act === 'clear') { log.innerHTML = ''; input.focus(); }
    else if (act === 'close') { destroy(); try { onClose?.(); } catch (_) { /* host */ } }
  });

  function destroy() { host.innerHTML = ''; host.hidden = true; }
  function setCwd(next) { if (next) { T.cwd = next; paint(); } }
  function focus() { input.focus(); }
  paint();
  return { setCwd, focus, destroy, run, get cwd() { return T.cwd; } };
}
