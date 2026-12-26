/** Markdown live preview for CodeMirror: blocks, marks, lists, links and callouts drawn in place. Shared by the wiki and document editors. */

import { ensureKatex, parseDocHref } from './markdown.js';
import { contextAround, fenceKind, renderBlock } from './mdBlock.js';
import { icon } from './icons.js';
import { linkRevealAttrs } from './linkReveal.js';
import { safeUrl, WEB } from './safeUrl.js';
import { registerEscapeLayer } from '../window/escMenuStack.js';

const CM_URL = '../../../lib/codemirror/codemirror.js';
let CM = null;

/** The CodeMirror bundle, loaded on first use. */
export async function loadCM() {
  if (!CM) CM = await import(CM_URL);
  return CM;
}

function _isRelUrl(url) { return !/^(?:[a-z][a-z0-9+.-]*:|\/|#)/i.test(url); }
/** Block Markdown into `el`; `draw` = {links, imageUrl} as in livePreview's hooks. */
export function drawBlock(el, src, draw = {}) {
  const { links, imageUrl } = draw;
  const raws = [];
  const text = String(src).replace(/(?<!!)\[\[([^[\]\n]+?)\]\]/g, (whole, raw) => {
    if (!links?.has(raw, false)) return whole;
    raws.push(raw);
    return `VLINKSLOT${raws.length - 1}X`;
  });
  renderBlock(el, text, { links: html => html.replace(/VLINKSLOT(\d+)X/g, (_m, i) => links.html(raws[Number(i)] || '')) });
  el.querySelectorAll('img').forEach((img) => {
    const url = img.getAttribute('src') || '';
    if (url && imageUrl && _isRelUrl(url)) img.src = imageUrl(url);
  });
  polishRendered(el);
}

/** Fit narrow pane (code language label, scrolling tables). */
export function polishRendered(el) {
  el.querySelectorAll('pre > code[data-lang]').forEach((code) => {
    const lang = code.dataset.lang || '';
    if (lang) code.parentElement.dataset.lang = lang;
  });
  el.querySelectorAll('table').forEach((t) => {
    if (t.parentElement?.classList.contains('cm-vtable-scroll')) return;
    const wrap = document.createElement('div');
    wrap.className = 'cm-vtable-scroll';
    t.replaceWith(wrap);
    wrap.appendChild(t);
  });
}

const CALLOUT_RE = /^\s*>\s?\[!([\w-]+)\]([+-]?)[ \t]*(.*)$/;
const _CI = (name) => icon(name, { size: 15 });
const CALLOUT_ICON = {
  note: _CI('pencil-line'),
  info: _CI('info'),
  tip: _CI('lightbulb'),
  success: _CI('check'),
  question: _CI('circle-help'),
  warning: _CI('triangle-alert'),
  danger: _CI('zap'),
  quote: _CI('quote'),
  list: _CI('list'),
};
const CALLOUT_FAMILY = {
  note: 'note', abstract: 'note', summary: 'note', tldr: 'note', todo: 'success', example: 'list',
  info: 'info', tip: 'tip', hint: 'tip', important: 'tip', success: 'success', check: 'success', done: 'success',
  question: 'question', help: 'question', faq: 'question', warning: 'warning', caution: 'warning', attention: 'warning',
  failure: 'danger', fail: 'danger', missing: 'danger', danger: 'danger', error: 'danger', bug: 'danger',
  quote: 'quote', cite: 'quote',
};
const CHEVRON_DOWN = icon('chevron-down', { size: 12, cls: 'cm-vcallout-chev' });

/** Parse callout source. Exported for tests. */
export function parseCallout(src) {
  const lines = String(src || '').split('\n');
  const m = CALLOUT_RE.exec(lines[0] || '');
  if (!m) return null;
  const type = m[1].toLowerCase();
  return {
    type,
    family: CALLOUT_FAMILY[type] || 'note',
    fold: m[2] || '',
    title: m[3].trim() || type.charAt(0).toUpperCase() + type.slice(1),
    body: lines.slice(1).map(l => l.replace(/^\s*>\s?/, '')).join('\n'),
  };
}

function _drawCallout(box, src, draw) {
  const c = parseCallout(src);
  if (!c) { drawBlock(box, src, draw); return; }
  const wrap = document.createElement(c.fold ? 'details' : 'div');
  wrap.className = `cm-vcallout cm-vcallout-${c.family}`;
  wrap.dataset.callout = c.type;
  if (c.fold === '+') wrap.open = true;
  const head = document.createElement(c.fold ? 'summary' : 'div');
  head.className = 'cm-vcallout-title';
  const label = document.createElement('span');
  label.className = 'cm-vcallout-label';
  drawBlock(label, c.title, draw);
  const p = label.querySelector(':scope > p');
  if (p && label.children.length === 1) label.innerHTML = p.innerHTML;
  head.innerHTML = `<span class="cm-vcallout-icon">${CALLOUT_ICON[c.family] || CALLOUT_ICON.note}</span>`;
  head.appendChild(label);
  if (c.fold) head.insertAdjacentHTML('beforeend', CHEVRON_DOWN);
  wrap.appendChild(head);
  if (c.body.trim()) {
    const body = document.createElement('div');
    body.className = 'cm-vcallout-body';
    drawBlock(body, c.body, draw);
    wrap.appendChild(body);
  }
  box.appendChild(wrap);
}

/** Callouts swapped for one-line slots, for mdToHtml renders. */
export function extractCallouts(src) {
  const callouts = [];
  const out = [];
  const lines = String(src || '').split('\n');
  let fence = null;
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const f = /^\s*(`{3,}|~{3,})/.exec(line);
    if (f) { if (!fence) fence = f[1][0]; else if (f[1][0] === fence) fence = null; out.push(line); continue; }
    if (fence || !CALLOUT_RE.test(line)) { out.push(line); continue; }
    let j = i + 1;
    while (j < lines.length && /^\s*>/.test(lines[j])) j++;
    callouts.push(lines.slice(i, j).join('\n'));
    out.push('', `VCALLOUTSLOT${callouts.length - 1}X`, '');
    i = j - 1;
  }
  return { text: out.join('\n'), callouts };
}

/** Put drawn callouts in place of slots. */
export function fillCallouts(root, callouts, draw) {
  if (!callouts.length) return;
  for (const p of root.querySelectorAll('p')) {
    const m = /^VCALLOUTSLOT(\d+)X$/.exec(p.textContent.trim());
    if (!m || callouts[Number(m[1])] == null) continue;
    const box = document.createElement('div');
    box.className = 'cm-vcallout-host';
    _drawCallout(box, callouts[Number(m[1])], draw);
    p.replaceWith(box);
  }
}

/** Markdown with pills and callouts (hover preview). */
export function drawRich(el, src, draw) {
  const { text, callouts } = extractCallouts(src);
  drawBlock(el, text, draw);
  fillCallouts(el, callouts, draw);
}

function _zoomImage(src, alt) {
  if (!src) return;
  const overlay = document.createElement('div');
  overlay.className = 'attach-lightbox vault-lightbox';
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-label', alt || 'Image');
  const img = document.createElement('img');
  img.src = src;
  img.alt = alt || '';
  overlay.appendChild(img);
  let offEsc = null;
  const close = () => { offEsc?.(); offEsc = null; overlay.remove(); };
  overlay.addEventListener('click', close);
  document.body.appendChild(overlay);
  offEsc = registerEscapeLayer(close, () => overlay.isConnected);  // app Escape arbiter
}

const FOLD_ICON = icon('chevron-right', { size: 10 });
const ZOOM_ICON = icon('maximize', { size: 13 });

/** Corner Enlarge button on image box. */
export function addZoom(box) {
  const img = box.querySelector('img');
  if (!img || box.querySelector(':scope > .cm-vzoom')) return;
  box.classList.add('cm-vzoomable');
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'cm-vzoom';
  b.title = 'Enlarge';
  b.setAttribute('aria-label', 'Enlarge image');
  b.innerHTML = ZOOM_ICON;
  b.addEventListener('mousedown', (e) => { e.preventDefault(); e.stopPropagation(); });
  b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); _zoomImage(img.currentSrc || img.src, img.alt); });
  box.appendChild(b);
}

/** [{kind, from, to, inline}] drawable blocks of `state`; ```query is code unless `queries`. */
function _scanBlocks(cm, state, queries) {
  const out = [];
  const doc = state.doc;
  const fences = [];
  cm.syntaxTree(state).iterate({
    enter: (node) => {
      const name = node.name;
      if (name === 'FencedCode') {
        fences.push([node.from, node.to]);
        const first = doc.lineAt(node.from);
        const last = doc.lineAt(node.to);
        const closed = last.number > first.number && /^\s*(```|~~~)/.test(last.text);
        if (closed && first.from === node.from) {
          const lang = (/^\s*(?:```|~~~)\s*([\w+-]*)/.exec(first.text) || [])[1] || '';
          const kind = fenceKind(lang);
          out.push({ kind: kind === 'query' && !queries ? 'code' : kind, from: first.from, to: last.to });
        }
        return false;
      }
      if (name === 'CodeBlock' || name === 'InlineCode' || name === 'HTMLBlock') { fences.push([node.from, node.to]); return false; }
      if (name === 'Blockquote') {
        const first = doc.lineAt(node.from);
        if (first.from === node.from && CALLOUT_RE.test(first.text)) {
          const last = doc.lineAt(Math.max(node.from, node.to - (state.sliceDoc(node.to - 1, node.to) === '\n' ? 1 : 0)));
          out.push({ kind: 'callout', from: first.from, to: last.to });
          return false;
        }
        return undefined;
      }
      if (name === 'Table') {
        const first = doc.lineAt(node.from);
        const last = doc.lineAt(node.to);
        if (first.from === node.from) out.push({ kind: 'table', from: first.from, to: last.to });
        return false;
      }
      if (name === 'Image') {
        if (/^!\[[^\]\n]*\]\([^)\s]+[^)]*\)$/.test(state.sliceDoc(node.from, node.to))) {
          out.push({ kind: 'image', from: node.from, to: node.to, inline: true });
        }
        return false;
      }
      return undefined;
    },
  });
  let fence = 0;  // fences and lines both run top to bottom
  const inCode = (at) => {
    while (fence < fences.length && fences[fence][1] <= at) fence++;
    return fence < fences.length && at >= fences[fence][0];
  };
  let pos = 0;
  let open = -1;
  for (const text of doc.iterLines()) {
    const from = pos;
    const to = from + text.length;
    pos = to + 1;
    if (!text.includes('$$')) continue;
    if (open >= 0) {
      if (/\$\$\s*$/.test(text)) { out.push({ kind: 'math', from: open, to }); open = -1; }
      continue;
    }
    if (!/^\s*\$\$/.test(text) || inCode(from)) continue;
    if (/\$\$\s*$/.test(text.replace(/^\s*\$\$/, ''))) out.push({ kind: 'math', from, to });
    else open = from;
  }
  return out.sort((a, b) => a.from - b.from);
}

function _blockField(cm, hooks) {
  const { Decoration, WidgetType, StateField, StateEffect, EditorView } = cm;
  const focusFx = StateEffect.define();

  class BlockWidget extends WidgetType {
    constructor(kind, src, inline) { super(); this.kind = kind; this.src = src; this.inline = inline; }
    eq(other) { return other.kind === this.kind && other.src === this.src; }
    toDOM(view) {
      const box = document.createElement(this.inline ? 'span' : 'div');
      box.className = `cm-vblock cm-vblock-${this.kind}${this.inline ? ' cm-vblock-inline' : ''}`;
      box.dataset.blockKind = this.kind;
      if (this.kind === 'image') {
        const m = /^!\[([^\]]*)\]\(([^)\s]+)/.exec(this.src) || [];
        const img = document.createElement('img');
        const url = m[2] || '';
        img.src = hooks.imageUrl && _isRelUrl(url) ? hooks.imageUrl(url) : url;
        img.alt = m[1] || '';
        img.loading = 'lazy';
        box.appendChild(img);
        addZoom(box);
      } else if (this.kind === 'callout') {
        _drawCallout(box, this.src, hooks);
      } else if (this.kind === 'query') {
        hooks.drawQuery(box, this.src);
      } else {
        drawBlock(box, this.src, hooks);
      }
      const src = this.src;
      const kind = this.kind;
      const locate = () => {
        let from;
        try { from = view.posAtDOM(box); } catch (_) { return null; }
        const doc = view.state.doc.toString();
        if (doc.slice(from, from + src.length) === src) return from;
        const at = doc.indexOf(src);
        return at >= 0 ? at : null;
      };
      const showSource = () => {
        const from = locate();
        if (from == null) return;
        const anchor = kind === 'image' ? from + 2 : Math.min(view.state.doc.lineAt(from).to, from + src.length);
        view.dispatch({ selection: { anchor }, scrollIntoView: true });
        view.focus();
      };
      box._blkSource = hooks.readOnly ? null : () => { if (!hooks.reading?.()) showSource(); };
      box._blkInfo = () => {
        if (hooks.readOnly) return null;
        const from = locate();
        if (from == null) return null;
        return {
          kind, source: src, title: hooks.title?.() || '',
          context: contextAround(view.state.doc.toString(), from, from + src.length),
          imageUrl: kind === 'image' ? (box.querySelector('img')?.getAttribute('src') || '') : '',
          apply: (next) => _cmReplace(view, src, next, locate),
        };
      };
      box.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return;
        const pill = e.target.closest('.cm-vpill');
        if (pill) {
          e.preventDefault();
          hooks.openLink({ target: pill.dataset.target, heading: pill.dataset.heading || '', anchor: pill, side: e.ctrlKey || e.metaKey });
          return;
        }
        if (e.target.closest('button, a, summary, input')) return;
        if (hooks.reading?.()) {
          const img = kind === 'image' && e.target.closest('img');
          if (img) { e.preventDefault(); _zoomImage(img.currentSrc || img.src, img.alt); }
          return;
        }
        if (hooks.readOnly) return;
        e.preventDefault();
        showSource();
      });
      return box;
    }
    get estimatedHeight() { return this.inline ? -1 : 120; }
    ignoreEvent() { return true; }
  }

  // drawn = every block the selection is outside of; `key` names the ones left as source
  const build = (state, focused, blocks, prev) => {
    const editing = !hooks.readOnly && focused && hooks.cursorShown?.() !== false;
    const ranges = [...(editing ? state.selection.ranges : []), ...(hooks.keepOpen?.(state) || [])];
    const open = ranges.length ? blocks.filter(b => ranges.some(r => r.from <= b.to && r.to >= b.from)) : [];
    const key = open.map(b => b.from).join();
    if (prev && prev.key === key) return { deco: prev.deco, key };
    const out = [];
    for (const b of blocks) {
      if (open.includes(b)) continue;
      const src = state.sliceDoc(b.from, b.to);
      out.push(Decoration.replace({ widget: new BlockWidget(b.kind, src, !!b.inline), block: !b.inline }).range(b.from, b.to));
    }
    try { return { deco: Decoration.set(out, true), key }; } catch (_) { return { deco: Decoration.none, key }; }
  };

  const make = (state, focused, prev) => {
    const tree = cm.syntaxTree(state);
    const same = prev && prev.tree === tree && prev.doc === state.doc;
    const blocks = same ? prev.blocks : _scanBlocks(cm, state, !!hooks.drawQuery);
    return { focused, tree, doc: state.doc, blocks, kept: hooks.keepOpen?.(state), ...build(state, focused, blocks, same ? prev : null) };
  };

  const field = StateField.define({
    create: state => make(state, false),
    update(val, tr) {
      let { focused } = val;
      for (const e of tr.effects) if (e.is(focusFx)) focused = e.value;
      if (focused !== val.focused || tr.docChanged || tr.selection || val.tree !== cm.syntaxTree(tr.state)
          || val.kept !== hooks.keepOpen?.(tr.state)) {
        return make(tr.state, focused, val);
      }
      return val;
    },
    provide: f => EditorView.decorations.from(f, v => v.deco),
  });
  return { field, extensions: [field, EditorView.focusChangeEffect.of((_state, focusing) => focusFx.of(focusing))] };
}

/** Replace one block's text (undoable); returns undo. */
function _cmReplace(view, src, next, locate) {
  const from = locate();
  if (from == null) throw new Error('The page changed since the block was opened.');
  view.dispatch({ changes: { from, to: from + src.length, insert: next }, userEvent: 'input.agent' });
  return () => {
    const doc = view.state.doc.toString();
    const at = doc.slice(from, from + next.length) === next ? from : doc.indexOf(next);
    if (at < 0) throw new Error('The text changed again; use the page history to go back.');
    view.dispatch({ changes: { from: at, to: at + next.length, insert: src }, userEvent: 'input.agent' });
  };
}

// List hanging indent and guides.
const LIST_LOOKBACK = 60;  // lines above the screen read for the outer items
const LIST_RE = /^([ \t]*)([-*+]|\d{1,9}[.)])([ \t]+)(\[[ xX]\][ \t]+)?/;
const _cols = ws => [...ws].reduce((n, c) => n + (c === '\t' ? 4 : 1), 0);

function _listLines(state, ranges, { isDrawn, inCode, isActive, out, Decoration }) {
  const doc = state.doc;
  for (const { from, to } of ranges) {
    const first = doc.lineAt(from).number;
    const last = doc.lineAt(to).number;
    let n = Math.max(1, first - LIST_LOOKBACK);
    let stack = [];
    for (; n <= last; n++) {
      const l = doc.line(n);
      const visible = n >= first;
      if (isDrawn(l.from) || inCode(l.from)) { stack = []; continue; }
      const m = LIST_RE.exec(l.text);
      const ind = m ? _cols(m[1]) : _cols(/^[ \t]*/.exec(l.text)[0]);
      if (!m) {
        if (!l.text.trim()) continue;
        if (ind === 0) { stack = []; continue; }
        const guides = stack.filter(c => c < ind);
        if (visible && guides.length) out.push(_listLine(Decoration, l.from, guides, ind));
        continue;
      }
      while (stack.length && stack[stack.length - 1] >= ind) stack.pop();
      if (visible) {
        const bullet = /^[-*+]$/.test(m[2]);
        const active = isActive(l.from);
        let mark;
        if (m[4] && !active) mark = 2.5;
        else if (bullet && !active) mark = 2;
        else mark = m[2].length + _cols(m[3]) + (m[4] ? m[4].length : 0);
        out.push(_listLine(Decoration, l.from, stack.slice(), ind, ind + mark));
      }
      stack.push(ind);
    }
  }
}

function _listLine(Decoration, pos, guides, ind, hang = ind) {
  const style = [`--vli-hang:${hang}ch`];
  if (guides.length) {
    style.push(`background-image:${guides.map(() => 'linear-gradient(var(--vguide),var(--vguide))').join(',')}`);
    style.push(`background-position:${guides.map(c => `calc(var(--vli-pad) + ${c + 0.95}ch) 0`).join(',')}`);
  }
  return Decoration.line({ class: 'cm-vli' + (guides.length ? ' cm-vli-nested' : ''), attributes: { style: style.join(';') } })
    .range(pos);
}

const WIKI_RE = /(!?)\[\[([^[\]\n]+?)\]\]/g;
const TAG_RE = /(^|\s)#([A-Za-z][\w/-]*)/g;

/**
 * Live preview: Markdown drawn in place, source at the cursor. Extensions for an EditorView.
 * hooks: { readOnly, reading(), title(), cursorShown(),
 *   keepOpen(state) (ranges shown as source besides the cursor's; same array while unchanged),
 *   openLink({target, heading, anchor, side}), openDoc(id, page), openHash(event, href),
 *   imageUrl(relative) -> url, tags (draw #tags), unconfirmed (RegExp of `{?claim?}`), drawQuery(box, src),
 *   links: { has(raw, embed), pill(raw, {embed, missing}) -> element, html(raw), fillEmbed(box, raw), headingMissing(raw, text) } }
 */
export function livePreview(cm, hooks) {
  const { Decoration, ViewPlugin, WidgetType, syntaxTree } = cm;
  const { links } = hooks;
  const blocks = _blockField(cm, hooks);
  const blockField = blocks.field;

  class PillWidget extends WidgetType {
    constructor(raw, embed, missing = false, trail = '') { super(); this.raw = raw; this.embed = embed; this.missing = missing; this.trail = trail; }
    eq(other) { return other.raw === this.raw && other.embed === this.embed && other.missing === this.missing && other.trail === this.trail; }
    toDOM() {
      const el = this.pill();
      if (!this.trail) return el;
      const box = document.createElement('span');
      box.className = 'cm-vpill-wrap';
      box.append(el, document.createTextNode(this.trail));
      return box;
    }
    pill() { return links.pill(this.raw, { embed: this.embed, missing: this.missing }); }
    ignoreEvent() { return false; }
  }

  class EmbedWidget extends WidgetType {
    constructor(raw) { super(); this.raw = raw; }
    eq(other) { return other.raw === this.raw; }
    toDOM(view) {
      const box = document.createElement('span');
      box.className = 'cm-vembed';
      box.dataset.raw = this.raw;
      box.textContent = '…';
      links.fillEmbed(box, this.raw).then(() => {
        try { view.requestMeasure(); } catch (_) { /* view gone */ }
      });
      box._blkInfo = () => (hooks.readOnly ? null : {
        kind: 'image', visualOnly: true, source: `![[${this.raw}]]`, title: hooks.title?.() || '',
        imageUrl: box.querySelector('img')?.getAttribute('src') || '',
        apply: () => { throw new Error('Not a generated image'); },
      });
      box.addEventListener('mousedown', (e) => {
        if (e.target.closest('.wiki-file-card a, .wiki-file-card button, .wiki-file-scroll, .wiki-file-card audio')) { e.stopPropagation(); return; }
        const pill = e.target.closest('.cm-vpill');
        if (pill && e.button === 0) {
          e.preventDefault();
          e.stopPropagation();
          hooks.openLink({ target: pill.dataset.target, heading: pill.dataset.heading || '', anchor: pill, side: e.ctrlKey || e.metaKey });
          return;
        }
        const img = hooks.reading?.() && e.target.closest('img');
        if (img) { e.preventDefault(); e.stopPropagation(); _zoomImage(img.currentSrc || img.src, img.alt); }
      });
      return box;
    }
    get estimatedHeight() { return 60; }
    ignoreEvent(e) { return e.type !== 'mousedown' || !!e.target.closest?.('.cm-vpill'); }
  }

  class UnconfirmedWidget extends WidgetType {
    eq() { return true; }
    toDOM() {
      const tag = document.createElement('span');
      tag.className = 'cm-vunconfirmed-tag';
      tag.textContent = 'unconfirmed';
      tag.title = 'Inferred, not confirmed by you or a source. A Review asks about it.';
      return tag;
    }
    ignoreEvent() { return false; }
  }

  class CheckWidget extends WidgetType {
    constructor(checked, pos) { super(); this.checked = checked; this.pos = pos; }
    eq(other) { return other.checked === this.checked && other.pos === this.pos; }
    toDOM() {
      const slot = document.createElement('span');
      slot.className = 'cm-vcheckslot';
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.className = 'cm-vcheck';
      box.checked = this.checked;
      box.dataset.pos = String(this.pos);
      box.setAttribute('aria-label', this.checked ? 'Done' : 'Not done');
      slot.appendChild(box);
      return slot;
    }
    ignoreEvent() { return false; }
  }

  class InlineMathWidget extends WidgetType {
    constructor(src) { super(); this.src = src; }
    eq(other) { return other.src === this.src; }
    toDOM(view) {
      const el = document.createElement('span');
      el.className = 'cm-vmath-inline';
      el.textContent = this.src;
      const draw = (k) => {
        try { el.innerHTML = k.renderToString(this.src, { displayMode: false, throwOnError: false }); } catch (_) { return; }
        try { view.requestMeasure(); } catch (_) { /* view gone */ }
      };
      if (window.katex) draw(window.katex);
      else ensureKatex().then(draw).catch(() => { /* source stays */ });
      return el;
    }
    ignoreEvent() { return false; }
  }

  class BulletWidget extends WidgetType {
    eq() { return true; }
    toDOM() {
      const dot = document.createElement('span');
      dot.className = 'cm-vbullet';
      dot.setAttribute('aria-hidden', 'true');
      return dot;
    }
  }

  const hide = Decoration.replace({});
  const mark = cls => Decoration.mark({ class: cls });
  const line = cls => Decoration.line({ class: cls });

  function build(view) {
    const out = [];
    const { state } = view;
    const drawn = [];
    const seen = view.visibleRanges;
    const field = state.field(blockField, false);
    if (field && seen.length) {
      const first = state.doc.line(Math.max(1, state.doc.lineAt(seen[0].from).number - LIST_LOOKBACK)).from;
      field.deco.between(first, seen[seen.length - 1].to, (a, b) => { drawn.push([a, b]); });
    }
    const isDrawn = pos => drawn.some(([a, b]) => pos >= a && pos <= b);
    const editing = view.hasFocus && hooks.cursorShown?.() !== false;
    const active = [...(editing ? state.selection.ranges : []), ...(hooks.keepOpen?.(state) || [])]
      .map(r => [state.doc.lineAt(r.from).from, state.doc.lineAt(r.to).to]);
    const isActive = pos => active.some(([a, b]) => pos >= a && pos <= b);
    const codeRanges = [];
    for (const { from, to } of view.visibleRanges) {
      syntaxTree(state).iterate({
        from, to,
        enter: (node) => {
          const name = node.name;
          const hm = /^ATXHeading(\d)$/.exec(name);
          if (hm) {
            out.push(line(`cm-vh cm-vh${hm[1]}`).range(state.doc.lineAt(node.from).from));
            return;
          }
          if (name === 'HeaderMark') {
            if (!isActive(node.from)) {
              const after = state.sliceDoc(node.to, node.to + 1) === ' ' ? node.to + 1 : node.to;
              if (state.doc.lineAt(node.from).from === node.from) out.push(hide.range(node.from, after));
            }
            return;
          }
          if (name === 'FencedCode' || name === 'CodeBlock') {
            codeRanges.push([node.from, node.to]);
            if (isDrawn(node.from)) return false;
            for (let p = node.from; p <= node.to;) {
              const l = state.doc.lineAt(p);
              out.push(line('cm-vcodeblock').range(l.from));
              p = l.to + 1;
            }
            return false;
          }
          if (name === 'InlineCode') {
            codeRanges.push([node.from, node.to]);
            out.push(mark('cm-vcode').range(node.from, node.to));
            if (!isActive(node.from)) {
              const c = node.node.cursor();
              if (c.firstChild()) {
                do { if (c.name === 'CodeMark') out.push(hide.range(c.from, c.to)); } while (c.nextSibling());
              }
            }
            return false;
          }
          if (name === 'Emphasis') out.push(mark('cm-vem').range(node.from, node.to));
          else if (name === 'StrongEmphasis') out.push(mark('cm-vstrong').range(node.from, node.to));
          else if (name === 'Strikethrough') out.push(mark('cm-vstrike').range(node.from, node.to));
          else if ((name === 'EmphasisMark' || name === 'StrikethroughMark') && !isActive(node.from)) {
            out.push(hide.range(node.from, node.to));
          } else if (name === 'Blockquote') {
            for (let p = node.from; p <= node.to;) {
              const l = state.doc.lineAt(p);
              out.push(line('cm-vquote').range(l.from));
              p = l.to + 1;
            }
          } else if (name === 'QuoteMark' && !isActive(node.from)) {
            const after = state.sliceDoc(node.to, node.to + 1) === ' ' ? node.to + 1 : node.to;
            out.push(hide.range(node.from, after));
          } else if (name === 'ListMark' && !isActive(node.from)) {
            const item = node.node.parent;
            if (item && item.parent?.name === 'BulletList' && !item.getChild('Task')) {
              const end = state.sliceDoc(node.to, node.to + 1) === ' ' ? node.to + 1 : node.to;
              out.push(Decoration.replace({ widget: new BulletWidget() }).range(node.from, end));
            }
          } else if (name === 'HorizontalRule') {
            out.push(line('cm-vhr').range(state.doc.lineAt(node.from).from));
          } else if (name === 'Link') {
            const c = node.node.cursor();
            const parts = [];
            if (c.firstChild()) { do { parts.push({ name: c.name, from: c.from, to: c.to }); } while (c.nextSibling()); }
            const marks = parts.filter(p => p.name === 'LinkMark');
            const url = parts.find(p => p.name === 'URL');
            if (marks.length >= 2 && url) {
              const textFrom = marks[0].to;
              const textTo = marks[1].from;
              if (textTo > textFrom) {
                const href = state.sliceDoc(url.from, url.to);
                const doc = parseDocHref(href);
                out.push(Decoration.mark({ class: doc ? 'cm-vlink cm-vlink-doc' : 'cm-vlink', attributes: doc
                  ? { 'data-href': href, title: `Open the document${doc.page ? ' at page ' + doc.page : ''}` }
                  : linkRevealAttrs(href) }).range(textFrom, textTo));
              }
              if (!isActive(node.from)) {
                out.push(hide.range(node.from, textFrom));
                out.push(hide.range(textTo, node.to));
              }
            }
            return false;
          } else if (name === 'Task') {
            const c = node.node.cursor();
            let marker = null;
            if (c.firstChild()) { do { if (c.name === 'TaskMarker') marker = { from: c.from, to: c.to }; } while (c.nextSibling()); }
            if (marker) {
              const checked = /x/i.test(state.sliceDoc(marker.from, marker.to));
              const lineEnd = state.doc.lineAt(marker.from).to;
              if (checked && lineEnd > marker.to) out.push(mark('cm-vdone').range(marker.to, Math.min(node.to, lineEnd)));
              if (!isActive(node.from)) {
                const l = state.doc.lineAt(node.from);
                const lead = /^(\s*)[-*+]\s/.exec(l.text);
                const start = lead ? l.from + lead[1].length : marker.from;
                const end = state.sliceDoc(marker.to, marker.to + 1) === ' ' ? marker.to + 1 : marker.to;
                out.push(Decoration.replace({ widget: new CheckWidget(checked, marker.from + 1) }).range(start, end));
              }
            }
          }
          return undefined;
        },
      });
    }
    const inCode = pos => codeRanges.some(([a, b]) => pos >= a && pos < b);
    _listLines(state, view.visibleRanges, { isDrawn, inCode, isActive, out, Decoration });
    let docText = null;
    const headingMissing = raw => !!links.headingMissing?.(raw, () => (docText ??= state.doc.toString()));
    for (const { from, to } of view.visibleRanges) {
      let p = from;
      while (p <= to) {
        const l = state.doc.lineAt(p);
        if (isDrawn(l.from) && isDrawn(l.to)) {
          if (l.to >= to) break;
          p = l.to + 1;
          continue;
        }
        const lineActive = isActive(l.from);
        WIKI_RE.lastIndex = 0;
        let m;
        while ((m = WIKI_RE.exec(l.text))) {
          const a = l.from + m.index;
          const b = a + m[0].length;
          if (inCode(a) || !links?.has(m[2], !!m[1])) continue;
          if (lineActive) out.push(mark('cm-vwikiraw').range(a, b));
          else if (m[1]) out.push(Decoration.replace({ widget: new EmbedWidget(m[2]) }).range(a, b));
          else {
            const trail = (/^[,.;:)!?]+/.exec(l.text.slice(m.index + m[0].length)) || [''])[0];
            out.push(Decoration.replace({ widget: new PillWidget(m[2], false, headingMissing(m[2]), trail) }).range(a, b + trail.length));
          }
        }
        if (hooks.tags) {
          TAG_RE.lastIndex = 0;
          while ((m = TAG_RE.exec(l.text))) {
            const a = l.from + m.index + m[1].length;
            if (inCode(a) || /\[\[[^\]]*$/.test(l.text.slice(0, a - l.from))) continue;
            out.push(mark('cm-vtag').range(a, a + 1 + m[2].length));
          }
        }
        if (hooks.unconfirmed) {
          hooks.unconfirmed.lastIndex = 0;
          while ((m = hooks.unconfirmed.exec(l.text))) {
            const a = l.from + m.index;
            const b = a + m[0].length;
            if (inCode(a)) continue;
            if (lineActive) { out.push(mark('cm-vunconfirmed cm-vunconfirmed-raw').range(a, b)); continue; }
            out.push(hide.range(a, a + 2));
            out.push(Decoration.mark({ class: 'cm-vunconfirmed', attributes: { title: 'Unconfirmed: inferred, not confirmed yet' } }).range(a + 2, b - 2));
            out.push(hide.range(b - 2, b));
            out.push(Decoration.widget({ widget: new UnconfirmedWidget(), side: 1 }).range(b));
          }
        }
        {
          const def = /^\[\^([^\]\s]+)\]:\s?/.exec(l.text);
          if (def && !inCode(l.from)) {
            out.push(line('cm-vfndef').range(l.from));
            out.push(mark('cm-vfnlabel').range(l.from, l.from + def[0].length));
          }
          const fre = /\[\^([^\]\s]+)\]/g;
          while ((m = fre.exec(l.text))) {
            if (def && m.index === 0) continue;
            const a = l.from + m.index;
            if (inCode(a)) continue;
            out.push(Decoration.mark({ class: 'cm-vfnref', attributes: { 'data-fn': m[1] } }).range(a, a + m[0].length));
          }
        }
        if (!lineActive && l.text.includes('$')) {
          const mre = /(?<![\\$\d])\$(?!\$)(?=\S)([^$\n]+?)(?<=\S)(?<!\\)\$(?!\$|\d)/g;
          while ((m = mre.exec(l.text))) {
            const a = l.from + m.index;
            if (inCode(a) || isDrawn(a)) continue;
            out.push(Decoration.replace({ widget: new InlineMathWidget(m[1]) }).range(a, a + m[0].length));
          }
        }
        {
          const cre = /\s?<!--[\s\S]*?-->/g;
          while ((m = cre.exec(l.text))) {
            const a = l.from + m.index;
            if (inCode(a)) continue;
            out.push((lineActive ? mark('cm-vcomment') : hide).range(a, a + m[0].length));
          }
        }
        if (l.to >= to) break;
        p = l.to + 1;
      }
    }
    try {
      return Decoration.set(out, true);
    } catch (_) {
      return Decoration.set(out.filter(d => !d.value.spec?.widget), true);
    }
  }

  return [...blocks.extensions, ViewPlugin.fromClass(class {
    constructor(view) { this.decorations = build(view); }
    update(u) {
      if (u.docChanged || u.viewportChanged || u.selectionSet || u.focusChanged || u.transactions.some(t => t.reconfigured)
          || syntaxTree(u.startState) !== syntaxTree(u.state) || hooks.keepOpen?.(u.startState) !== hooks.keepOpen?.(u.state)) {
        this.decorations = build(u.view);
      }
    }
  }, {
    decorations: v => v.decorations,
    eventHandlers: {
      mousedown(e, view) {
        const box = e.target.closest?.('.cm-vcheck');
        if (box) {
          e.preventDefault();
          const pos = Number(box.dataset.pos);
          const cur = view.state.sliceDoc(pos, pos + 1);
          view.dispatch({ changes: { from: pos, to: pos + 1, insert: /x/i.test(cur) ? ' ' : 'x' } });
          return true;
        }
        const pill = e.target.closest?.('.cm-vpill');
        if (pill && e.button === 0) {
          e.preventDefault();
          hooks.openLink({ target: pill.dataset.target, heading: pill.dataset.heading, anchor: pill, side: e.ctrlKey || e.metaKey });
          return true;
        }
        const fn = e.target.closest?.('.cm-vfnref');
        if (fn && (!view.hasFocus || e.ctrlKey || e.metaKey || !fn.closest('.cm-line')?.classList.contains('cm-activeLine'))) {
          const at = new RegExp(`^\\[\\^${fn.dataset.fn.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\]:`, 'm').exec(view.state.doc.toString());
          if (at) {
            e.preventDefault();
            view.dispatch({ effects: cm.EditorView.scrollIntoView(at.index, { y: 'center' }) });
            return true;
          }
        }
        const link = e.target.closest?.('.cm-vlink');
        if (link && (e.ctrlKey || e.metaKey || !view.hasFocus || !link.closest('.cm-line')?.classList.contains('cm-activeLine'))) {
          const href = link.dataset.href || '';
          const doc = parseDocHref(href);
          if (doc) {
            e.preventDefault();
            hooks.openDoc(doc.id, doc.page);
            return true;
          }
          const web = safeUrl(href, { allow: WEB });
          if (web) {
            e.preventDefault();
            window.open(web, '_blank', 'noopener');
            return true;
          }
          if (/^#[a-z]+-/.test(href)) {
            e.preventDefault();
            hooks.openHash?.(e, href);
            return true;
          }
          if (href && !/^[a-z]+:/i.test(href)) {
            e.preventDefault();
            hooks.openLink({ target: decodeURIComponent(href).replace(/\.md$/i, ''), heading: '' });
            return true;
          }
        }
        return false;
      },
    },
  })];
}

export function liveTheme(cm) {
  return cm.EditorView.theme({
    '&': { color: 'var(--fg)', backgroundColor: 'transparent', fontSize: '14px' },
    '.cm-scroller': { fontFamily: '\'Fira Code\', monospace', lineHeight: '1.6', overflow: 'visible' },
    '.cm-content': { caretColor: 'var(--red)', padding: '6px 0 4em' },
    '&.cm-focused': { outline: 'none' },
    '.cm-cursor': { borderLeftColor: 'var(--red)' },
    '&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection': {
      backgroundColor: 'color-mix(in srgb, var(--red) 28%, transparent) !important',
    },
    '.cm-activeLine': { backgroundColor: 'color-mix(in srgb, var(--fg) 4%, transparent)' },
    '.cm-tooltip': { backgroundColor: 'var(--panel)', border: '1px solid var(--border)', color: 'var(--fg)' },
    '.cm-tooltip-autocomplete > ul > li[aria-selected]': { backgroundColor: 'color-mix(in srgb, var(--red) 22%, transparent)', color: 'var(--fg)' },
    '.cm-completionDetail': { opacity: '0.6', marginLeft: '8px', fontStyle: 'normal' },
    '.cm-panels': { backgroundColor: 'var(--panel)', color: 'var(--fg)' },
  }, { dark: true });
}

/** Fold arrows in the margin. */
export function foldArrows(cm) {
  return cm.foldGutter({ markerDOM: (open) => {
    const m = document.createElement('span');
    m.className = 'cm-vfold' + (open ? '' : ' cm-vfold-closed');
    m.innerHTML = FOLD_ICON;
    m.title = open ? 'Fold' : 'Unfold';
    return m;
  } });
}
