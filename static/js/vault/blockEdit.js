import { ensureMermaid, FENCE_SOURCE } from '../ui/widgets/markdown.js';
import { contextAround, fenceKind, renderBlock } from '../ui/widgets/mdBlock.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { wikiDialog } from './wikiGallery.js';
import { errorHtml, friendlyError } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson, throwIfNotOk } from '../ui/boot/http.js';

export const AGENT_EDIT_ICON = icon('square-pen', { size: 14 });
const SOURCE_ICON = icon('code', { size: 14 });
const SEND_ICON = icon('arrow-up', { size: 14 });

export const KIND_LABEL = {
  mermaid: 'diagram', svg: 'SVG image', code: 'code block', table: 'table', math: 'formula',
  image: 'image', visual: 'generated image', text: 'selection',
  query: 'query table',
};

function _ui() { return window.uiModule || {}; }
function _error(msg) { try { (_ui().showError || _ui().showToast)?.(msg); } catch (_) { /* no toast */ } }

const _json = (url, { method, body } = {}) => apiJson(url, { method, body: body || undefined });

// ── finding blocks in Markdown ──────────────────────────────────

const FENCE_RE = new RegExp(FENCE_SOURCE, 'g');
const IMAGE_RE = /!\[[^\]\n]*\]\([^)\s]+(?:\s+"[^"\n]*")?\)/g;
const TABLE_ROW_RE = /^[^\n]*\|[^\n]*\|[^\n]*$/;
const DISPLAY_MATH_RE = /\$\$([\s\S]*?)\$\$|\\\[([\s\S]*?)\\\]/g;

/** Drawable blocks of `md` in order: [{ kind, group, from, to, src, lang }]; group = fence | table | math | image. */
export function findBlocks(md) {
  const text = String(md ?? '');
  const out = [];
  const fences = [];
  FENCE_RE.lastIndex = 0;
  let m;
  while ((m = FENCE_RE.exec(text))) {
    fences.push([m.index, m.index + m[0].length]);
    const lang = (m[2] !== undefined ? m[1] : m[3]) || '';
    out.push({ kind: fenceKind(lang), group: 'fence', from: m.index, to: m.index + m[0].length, src: m[0], lang,
      code: m[2] !== undefined ? m[2] : m[4] });
  }
  const inFence = (a, b) => fences.some(([x, y]) => a < y && b > x);
  DISPLAY_MATH_RE.lastIndex = 0;
  while ((m = DISPLAY_MATH_RE.exec(text))) {
    const a = m.index;
    const b = a + m[0].length;
    if (!inFence(a, b)) out.push({ kind: 'math', group: 'math', from: a, to: b, src: m[0], lang: '' });
  }
  const maths = out.filter(b => b.group === 'math').map(b => [b.from, b.to]);
  const inMath = (a, b) => maths.some(([x, y]) => a < y && b > x);
  let pos = 0;
  let run = null;
  const lines = text.split('\n');
  const flush = () => {
    if (run && run.rows >= 2 && !inFence(run.from, run.to) && !inMath(run.from, run.to)) {
      out.push({ kind: 'table', group: 'table', from: run.from, to: run.to, src: text.slice(run.from, run.to), lang: '' });
    }
    run = null;
  };
  for (const line of lines) {
    const end = pos + line.length;
    if (TABLE_ROW_RE.test(line) && !inFence(pos, end)) {
      if (run) { run.to = end; run.rows += 1; } else run = { from: pos, to: end, rows: 1 };
    } else flush();
    pos = end + 1;
  }
  flush();
  const tables = out.filter(b => b.group === 'table').map(b => [b.from, b.to]);
  IMAGE_RE.lastIndex = 0;
  while ((m = IMAGE_RE.exec(text))) {
    const a = m.index;
    const b = a + m[0].length;
    if (!inFence(a, b) && !inMath(a, b) && !tables.some(([x, y]) => a < y && b > x)) {
      out.push({ kind: 'image', group: 'image', from: a, to: b, src: m[0], lang: '' });
    }
  }
  return out.sort((x, y) => x.from - y.from);
}

// ── document preview: click a block for its source ──────────────

const GROUP_SELECTOR = {
  fence: '[data-md-fence]',
  table: 'table',
  math: '.katex-display, .ody-math-pending[data-display="true"]',
  image: 'img',
};
const ANY_BLOCK = Object.values(GROUP_SELECTOR).join(', ');

function _groupOf(el) {
  if (el.matches(GROUP_SELECTOR.fence)) return 'fence';
  if (el.matches(GROUP_SELECTOR.table)) return 'table';
  if (el.matches(GROUP_SELECTOR.math)) return 'math';
  if (el.matches(GROUP_SELECTOR.image)) return 'image';
  return '';
}

/** Outermost drawn block at `node` in `root`, or null. */
function _blockEl(root, node) {
  let el = node instanceof Element ? node : node?.parentElement;
  let best = null;
  while (el && el !== root) {
    if (el.matches?.(ANY_BLOCK)) best = el;
    el = el.parentElement;
  }
  return best;
}

/** Source block for drawn element, matched by family order; null on count mismatch. */
export function blockForElement(root, el, md) {
  const group = _groupOf(el);
  if (!group) return null;
  const drawn = [...root.querySelectorAll(GROUP_SELECTOR[group])].filter(x => _blockEl(root, x) === x);
  const blocks = findBlocks(md).filter(b => b.group === group);
  if (drawn.length !== blocks.length) return null;
  const i = drawn.indexOf(el);
  return i >= 0 ? blocks[i] : null;
}

/**
 * Make preview blocks editable in place.
 * host = { getSource() -> md, setSource(md), title?() -> string, readOnly?() -> bool }
 */
export function attachPreviewBlocks(root, host) {
  if (!root) return;
  root.dataset.blkHost = '1';
  root._blkHost = host;
  if (root._blkWired) return;
  root._blkWired = true;
  root.addEventListener('click', (e) => {
    const h = root._blkHost;
    if (!h || h.readOnly?.() || e.button !== 0) return;
    if (e.target.closest('a, button, input, textarea, .blk-src-edit')) return;
    const el = _blockEl(root, e.target);
    if (!el) return;
    const md = h.getSource();
    const block = blockForElement(root, el, md);
    if (!block) return;
    e.preventDefault();
    e.stopPropagation();
    _editInPlace(root, el, block, md, h);
  }, true);
}

function _editInPlace(root, el, block, md, host) {
  const box = document.createElement('div');
  box.className = 'blk-src-edit';
  box.dataset.blockKind = block.kind;
  box.innerHTML = `<textarea class="blk-src-input" spellcheck="false" aria-label="${_esc(`Source of this ${KIND_LABEL[block.kind] || 'block'}`)}"></textarea>
    <span class="blk-src-hint">Ctrl+Enter or click away to apply · Esc to cancel</span>`;
  const ta = box.querySelector('textarea');
  ta.value = block.src;
  const fit = () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight + 2, 560) + 'px'; };
  el.replaceWith(box);
  fit();
  ta.focus();
  ta.setSelectionRange(0, 0);
  let done = false;
  const finish = (apply) => {
    if (done) return;
    done = true;
    const next = ta.value;
    if (apply && next !== block.src) {
      const cur = host.getSource();
      const at = cur.slice(block.from, block.to) === block.src ? block.from : cur.indexOf(block.src);
      if (at < 0) { _error('The document changed; open the block again.'); box.replaceWith(el); return; }
      host.setSource(cur.slice(0, at) + next + cur.slice(at + block.src.length));
    } else {
      box.replaceWith(el);
    }
  };
  ta.addEventListener('input', fit);
  ta.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
    else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); finish(true); }
  });
  ta.addEventListener('blur', () => setTimeout(() => finish(true), 0));
}

/** blockInfo for drawn element of preview host. */
function _previewInfo(root, el) {
  const host = root._blkHost;
  if (!host || host.readOnly?.()) return null;
  const md = host.getSource();
  const block = blockForElement(root, el, md);
  if (!block) return null;
  return {
    kind: block.kind,
    source: block.src,
    title: host.title?.() || '',
    context: contextAround(md, block.from, block.to),
    imageUrl: block.kind === 'image' ? (el.getAttribute('src') || '') : '',
    apply: (next) => _spliceApply(host, block, next),
  };
}

function _spliceApply(host, block, next) {
  const cur = host.getSource();
  const at = cur.slice(block.from, block.to) === block.src ? block.from : cur.indexOf(block.src);
  if (at < 0) throw new Error('The document changed since the block was opened.');
  host.setSource(cur.slice(0, at) + next + cur.slice(at + block.src.length));
  return () => {
    const now = host.getSource();
    const back = now.slice(at, at + next.length) === next ? at : now.indexOf(next);
    if (back < 0) { _error('The text changed again; use the history to go back.'); return; }
    host.setSource(now.slice(0, back) + block.src + now.slice(back + next.length));
  };
}

// ── generated visuals (visual tools / Gallery Create) ───────────

const _visualCache = new Map();

/** Visual at wiki file URL or path ({id, spec, vault_path}), or null. */
export async function visualAt(urlOrPath) {
  let path = String(urlOrPath || '');
  try {
    const u = new URL(path, location.origin);
    if (u.pathname === '/api/vault/file') path = u.searchParams.get('path') || '';
    else if (/^https?:/i.test(path) || path.startsWith('/')) return null;
  } catch (_) { /* a plain path */ }
  path = path.replace(/^\/+/, '');
  if (!path || !/\.(png|svg|jpe?g|webp)$/i.test(path)) return null;
  if (!_visualCache.has(path)) {
    _visualCache.set(path, _json('/api/block-edit/visual?' + new URLSearchParams({ path })).catch(() => null));
  }
  return _visualCache.get(path);
}

async function _visualById(id) {
  return _json('/api/visuals/' + encodeURIComponent(id)).catch(() => null);
}

/** Point drawn copies of visual at new file version. */
function _refreshVisual(vaultPath, url) {
  if (!vaultPath || !url) return;
  document.querySelectorAll('img').forEach((img) => {
    try {
      const u = new URL(img.getAttribute('src') || '', location.origin);
      if (u.pathname === '/api/vault/file' && u.searchParams.get('path') === vaultPath) img.src = url;
    } catch (_) { /* not a vault file */ }
  });
  _visualCache.delete(vaultPath);
}

async function _saveVisual(visual, spec) {
  const out = await _json('/api/visuals', { body: {
    template: spec.template, fields: spec.fields || {}, theme: spec.theme, style: spec.style, replace_id: visual.id,
  } });
  _refreshVisual(out.vault_path || visual.vault_path, out.image_url);
  try { window.dispatchEvent(new CustomEvent('gallery-refresh')); } catch (_) { /* no gallery */ }
  return out;
}

/** blockInfo for generated visual. */
export async function visualInfo(id, { title = '' } = {}) {
  const v = await _visualById(id);
  if (!v || !v.spec) return null;
  return _visualBlock(v, title);
}

/** mdInfo: Markdown image block showing it. */
function _visualBlock(v, title, mdInfo = null) {
  return {
    kind: 'visual',
    visual: v,
    title,
    apply: async (spec) => {
      const before = v.spec;
      const out = await _saveVisual(v, spec);
      v.spec = spec;
      let mdUndo = null;
      const link = mdInfo ? /\]\(([^)\s]+)/.exec(mdInfo.source || '') : null;
      if (link && link[1].includes('/api/vault/file') && out.image_url && typeof mdInfo.apply === 'function') {
        try { mdUndo = await mdInfo.apply(mdInfo.source.replace(link[1], out.image_url)); } catch (_) { mdUndo = null; }
      }
      return async () => {
        await _saveVisual(v, before);
        v.spec = before;
        if (typeof mdUndo === 'function') mdUndo();
      };
    },
  };
}

// ── Edit with agent ─────────────────────────────────────────────

/** Scoped chat for one block; Replace applies via info.apply, offers Undo. */
export function openAgentEdit(info) {
  if (!info) return null;
  const label = KIND_LABEL[info.kind] || 'block';
  const visual = info.kind === 'visual';
  const dlg = wikiDialog({ title: `Edit with agent: ${label}`, className: 'blk-agent-dialog' });
  const original = visual ? info.visual.spec : info.source;
  let proposal = null;
  const history = [];
  dlg.body.innerHTML = `
    <div class="blk-agent-stage">
      <div class="blk-agent-pane" data-which="current"><span class="blk-agent-cap">Current</span><div class="blk-agent-draw"></div></div>
      <div class="blk-agent-pane" data-which="proposal" hidden><span class="blk-agent-cap">Proposed</span><div class="blk-agent-draw"></div></div>
    </div>
    <details class="blk-agent-source"><summary>${SOURCE_ICON}<span>Source</span></summary><pre class="blk-agent-src"></pre></details>
    <ol class="blk-agent-log" aria-live="polite"></ol>
    <form class="blk-agent-ask">
      <textarea class="wiki-dialog-input blk-agent-input" rows="2" placeholder="What should change? (Enter sends, Shift+Enter new line)" aria-label="What should change"></textarea>
      <button type="submit" class="confirm-btn confirm-btn-primary blk-agent-send" title="Send" aria-label="Send">${SEND_ICON}</button>
    </form>`;
  dlg.foot.innerHTML = `
    <span class="wiki-dialog-hint blk-agent-status">Nothing changes until you click Replace.</span>
    <button type="button" class="confirm-btn confirm-btn-secondary blk-agent-discard">Discard</button>
    <button type="button" class="confirm-btn confirm-btn-primary blk-agent-replace" disabled>Replace</button>`;
  const $ = s => dlg.box.querySelector(s);
  const status = $('.blk-agent-status');
  const input = $('.blk-agent-input');
  const send = $('.blk-agent-send');
  const replaceBtn = $('.blk-agent-replace');
  const log = $('.blk-agent-log');
  const srcEl = $('.blk-agent-src');
  const showSource = (v) => { srcEl.textContent = visual ? JSON.stringify(v?.fields || {}, null, 2) : String(v ?? ''); };

  const draw = async (box, value) => {
    if (!visual) { renderBlock(box, value); return; }
    box.innerHTML = '<span class="blk-agent-wait">Drawing…</span>';
    try {
      const res = await fetch('/api/visuals/preview', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ template: value.template, fields: value.fields || {}, theme: value.theme, style: value.style, fmt: 'png' }),
      });
      await throwIfNotOk(res, 'Preview failed');
      const url = URL.createObjectURL(await res.blob());
      box.innerHTML = '';
      const img = document.createElement('img');
      img.className = 'blk-agent-img';
      img.alt = `Preview of the ${label}`;
      img.src = url;
      img.addEventListener('load', () => URL.revokeObjectURL(url), { once: true });
      box.appendChild(img);
    } catch (err) {
      box.innerHTML = errorHtml({ text: friendlyError(err, "Couldn't draw the preview."), compact: true });
    }
  };
  draw($('[data-which="current"] .blk-agent-draw'), original);
  showSource(original);

  const say = (role, text) => {
    const li = document.createElement('li');
    li.className = `blk-agent-msg blk-agent-${role}`;
    li.textContent = text;
    log.appendChild(li);
    li.scrollIntoView({ block: 'nearest' });
  };

  const ask = async () => {
    const text = input.value.trim();
    if (!text || send.disabled) return;
    input.value = '';
    say('user', text);
    send.disabled = true;
    status.textContent = 'The agent is working…';
    try {
      let reply = '';
      if (visual) {
        const cur = proposal || original;
        const out = await _json('/api/visuals/fill', { body: { template: cur.template, description: text, fields: cur.fields || {} } });
        if (!out.ok) throw new Error(out.error || 'The model gave no fields.');
        proposal = { ...cur, fields: out.fields };
        reply = 'Updated the fields.';
      } else {
        const out = await _json('/api/block-edit', { body: {
          kind: info.kind, source: info.source, current: proposal ?? info.source, instruction: text,
          context: info.context || '', title: info.title || '', history,
        } });
        if (!out.ok) throw new Error(out.error || 'No proposal.');
        reply = out.reply || (out.replacement ? 'Here is a new version.' : '');
        history.push({ role: 'user', content: text }, { role: 'assistant', content: reply + (out.replacement ? `\n<block>\n${out.replacement}\n</block>` : '') });
        if (out.replacement) proposal = out.replacement;
      }
      if (reply) say('agent', reply);
      if (proposal != null) {
        const pane = $('[data-which="proposal"]');
        pane.hidden = false;
        dlg.box.classList.add('blk-agent-has-proposal');
        await draw(pane.querySelector('.blk-agent-draw'), proposal);
        showSource(proposal);
        replaceBtn.disabled = false;
        status.textContent = 'Check the preview, then Replace or ask for more changes.';
      } else {
        status.textContent = 'No proposal yet.';
      }
    } catch (err) {
      say('error', friendlyError(err, 'The agent could not answer.'));
      status.textContent = 'Nothing changed.';
    } finally {
      send.disabled = false;
      input.focus();
    }
  };
  $('.blk-agent-ask').addEventListener('submit', (e) => { e.preventDefault(); ask(); });
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); }
  });
  $('.blk-agent-discard').addEventListener('click', () => dlg.close(null));
  replaceBtn.addEventListener('click', async () => {
    if (proposal == null) return;
    replaceBtn.disabled = true;
    status.textContent = 'Replacing…';
    let undo = null;
    try {
      undo = await info.apply(proposal);
    } catch (err) {
      status.textContent = friendlyError(err, 'Could not replace it.');
      replaceBtn.disabled = false;
      return;
    }
    dlg.close('replaced');
    _ui().undoToastFor?.(`Replaced the ${label}`, typeof undo === 'function' ? async () => {
      try { await undo(); _ui().showToast?.(`Put the ${label} back`); } catch (err) { _error(friendlyError(err, 'Undo failed')); }
    } : null);
  });
  requestAnimationFrame(() => input.focus());
  return dlg;
}

/** Menu items for block. */
export function blockMenuItems(info, { onSource } = {}) {
  if (!info) return [];
  const items = [];
  if (typeof onSource === 'function') items.push({ label: 'Edit source', icon: SOURCE_ICON, action: onSource });
  items.push({ label: 'Edit with agent', icon: AGENT_EDIT_ICON, action: () => openAgentEdit(info) });
  return items;
}

// ── opt-in PNG export of diagrams ───────────────────────────────

/** Markdown + Mermaid / SVG fences as PNG zip; explicit export only. */
export async function exportDiagramsZip(md, title) {
  const text = String(md ?? '');
  const fences = findBlocks(text).filter(b => b.kind === 'mermaid' || b.kind === 'svg');
  const rendered = {};
  if (fences.some(b => b.kind === 'mermaid')) {
    const mermaid = await ensureMermaid();
    let n = 0;
    for (const [i, b] of fences.entries()) {
      if (b.kind !== 'mermaid') continue;
      const code = b.code;
      try {
        const out = await mermaid.render(`blk-png-${Date.now()}-${n++}`, code);
        rendered[i] = out.svg;
      } catch (err) {
        throw new Error(`Diagram ${i + 1} has an error: ${String(err?.message || err).slice(0, 160)}`);
      }
    }
  }
  const res = await fetch('/api/diagrams/markdown-zip', {
    method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ markdown: text, title, rendered }),
  });
  await throwIfNotOk(res, 'Export failed');
  return res.blob();
}

// ── right-click wiring ──────────────────────────────────────────

/** Image of generated visual edits its spec; other images edit Markdown line. */
async function _imageAware(info) {
  if (!info || info.kind !== 'image' || !info.imageUrl) return info;
  const v = await visualAt(info.imageUrl);
  return v && v.spec ? _visualBlock(v, info.title, info) : info;
}

registerContextMenu(`[data-blk-host] ${ANY_BLOCK.split(', ').join(', [data-blk-host] ')}`, async (el) => {
  const root = el.closest('[data-blk-host]');
  const blockEl = root ? _blockEl(root, el) : null;
  if (!blockEl) return [];
  const info = await _imageAware(_previewInfo(root, blockEl));
  if (!info) return [];
  return blockMenuItems(info, info.kind === 'visual' ? {} : {
    onSource: () => blockEl.isConnected && blockEl.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })),
  });
}, { overText: true });

registerContextMenu('.cm-vblock, .cm-vembed[data-kind="image"]', async (el) => {
  const info = typeof el._blkInfo === 'function' ? el._blkInfo() : null;
  const resolved = await _imageAware(info);
  if (!resolved || (info.visualOnly && resolved.kind !== 'visual')) return [];
  return blockMenuItems(resolved, resolved.kind === 'visual' || typeof el._blkSource !== 'function' ? {} : { onSource: el._blkSource });
}, { overText: true });


const blockEdit = {
  findBlocks, attachPreviewBlocks, blockForElement, openAgentEdit, visualInfo, visualAt,
  blockMenuItems, exportDiagramsZip,
};
if (typeof window !== 'undefined') window.blockEdit = blockEdit;
export default blockEdit;
