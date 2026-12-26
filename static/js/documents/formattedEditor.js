/** Document editor: Markdown edited as formatted text, on the wiki's live preview. Same members as the source editor in editorPort.js. */

import { foldArrows, livePreview, liveTheme } from '../ui/widgets/livePreview.js';
import { docLinkAt, docLinkHtml, docLinkPill, isDocLink } from './docLinks.js';
import { activeDocId } from './state.js';
import { tableKeys } from '../vault/editorCommands.js';

const NO_MARKS = Object.freeze([]);

/** Smallest change turning `a` into `b`, or null. */
function _change(a, b) {
  if (a === b) return null;
  const most = Math.min(a.length, b.length);
  let head = 0;
  while (head < most && a.charCodeAt(head) === b.charCodeAt(head)) head++;
  let tail = 0;
  while (tail < most - head && a.charCodeAt(a.length - 1 - tail) === b.charCodeAt(b.length - 1 - tail)) tail++;
  return { from: head, to: a.length - tail, insert: b.slice(head, b.length - tail) };
}

const _lf = text => String(text ?? '').replace(/\r\n?/g, '\n');

export class FormattedEditor {
  /**
   * hooks: { onInput(), onSelect(), onFocus(), onPick() (mouse / shift selection ended), onKey(event) -> handled,
   *   onImages(files), isImage(file), openDoc(id, page), openTitle(link), openHash(event, href), title(), onReady() }
   */
  constructor(cm, host, hooks) {
    this.cm = cm;
    this.host = host;
    this.hooks = hooks;
    this.kind = 'formatted';
    this.docId = null;
    this.disabled = false;
    this._quiet = false;
    this._readOnly = false;
    this._placeholder = '';
    this._edit = new cm.Compartment();
    this._hint = new cm.Compartment();
    this._keys = Object.fromEntries((cm.historyKeymap || []).map(k => [k.key || k.mac, k.run]));
    this._marks();
    this.view = new cm.EditorView({ state: this._state(''), parent: host.querySelector('.vault-ed-cm') });
    this._wireDom();
  }

  /** Find hits and chat selections: [{from, to, cls, open}], moved along with edits. */
  _marks() {
    const { StateEffect, StateField, Decoration, EditorView } = this.cm;
    this._setMarks = StateEffect.define();
    this._markField = StateField.define({
      create: () => ({ marks: NO_MARKS, open: NO_MARKS, deco: Decoration.none }),
      update: (val, tr) => {
        let { marks } = val;
        for (const e of tr.effects) if (e.is(this._setMarks)) marks = e.value;
        if (tr.docChanged && marks.length) {
          marks = marks.map(m => ({ ...m, from: tr.changes.mapPos(m.from, 1), to: tr.changes.mapPos(m.to, -1) })).filter(m => m.to > m.from);
        }
        if (marks === val.marks) return val;
        const deco = marks.map(m => Decoration.mark({ tagName: m.tag, class: m.cls }).range(m.from, m.to));
        return { marks, open: marks.filter(m => m.open), deco: Decoration.set(deco, true) };
      },
      provide: f => EditorView.decorations.from(f, v => v.deco),
    });
  }

  _state(text) {
    const { cm, hooks } = this;
    const editable = () => [cm.EditorState.readOnly.of(this._readOnly), cm.EditorView.editable.of(!this._readOnly)];
    return cm.EditorState.create({
      doc: text,
      extensions: [
        cm.EditorView.domEventHandlers({
          keydown: e => hooks.onKey(e),
          paste: e => this._takeImages(e, e.clipboardData),
          drop: e => this._takeImages(e, e.dataTransfer),
          mousedown: e => this._openLinkAt(e),
          focus: () => { hooks.onFocus(); return false; },
        }),
        cm.history(),
        cm.drawSelection(),
        cm.dropCursor(),
        cm.highlightActiveLine(),
        cm.EditorView.lineWrapping,
        cm.markdown({ base: cm.markdownLanguage, extensions: [cm.GFM], addKeymap: false }),
        cm.keymap.of([...tableKeys(), ...cm.markdownKeymap, ...cm.historyKeymap, ...cm.defaultKeymap, cm.indentWithTab]),
        liveTheme(cm),
        foldArrows(cm),
        this._markField,
        livePreview(cm, {
          readOnly: false,
          title: hooks.title,
          keepOpen: state => state.field(this._markField).open,
          openLink: ({ target, heading }) => hooks.openTitle({ title: target, heading }),
          openDoc: hooks.openDoc,
          openHash: hooks.openHash,
          links: { has: (raw, embed) => !embed && isDocLink(raw), pill: raw => docLinkPill(raw), html: raw => docLinkHtml(raw) },
        }),
        this._edit.of(editable()),
        this._hint.of(cm.placeholder(this._placeholder)),
        cm.EditorView.contentAttributes.of({ spellcheck: 'true', autocorrect: 'on', autocapitalize: 'sentences', 'aria-label': 'Document text' }),
        cm.EditorView.updateListener.of((u) => {
          if (this._quiet) return;
          if (u.docChanged) hooks.onInput();
          if (u.selectionSet) hooks.onSelect();
        }),
      ],
    });
  }

  _wireDom() {
    const dom = this.view.contentDOM;
    let before = null;
    dom.addEventListener('mousedown', () => { before = this.view.state.selection; }, true);
    dom.addEventListener('mouseup', () => setTimeout(() => {
      if (this.view.state.selection !== before) this.hooks.onPick();
    }, 50));
    dom.addEventListener('keyup', (e) => { if (e.shiftKey) this.hooks.onPick(); });
  }

  _takeImages(event, data) {
    const files = Array.from(data?.files || []).filter(this.hooks.isImage);
    if (!files.length) return false;
    if (event.type === 'drop') {
      const at = this.view.posAtCoords({ x: event.clientX, y: event.clientY });
      if (at != null) this.setSelectionRange(at, at);
    }
    event.preventDefault();
    event.stopPropagation();
    this.hooks.onImages(files);
    return true;
  }

  /** Ctrl+click on a document link shown as source. */
  _openLinkAt(event) {
    if (!(event.ctrlKey || event.metaKey) || event.shiftKey || event.altKey || event.button !== 0) return false;
    const at = this.view.posAtCoords({ x: event.clientX, y: event.clientY });
    if (at == null) return false;
    const line = this.view.state.doc.lineAt(at);
    const link = docLinkAt(line.text, at - line.from);
    if (!link) return false;
    event.preventDefault();
    this.hooks.openTitle(link);
    return true;
  }

  destroy() { this.view.destroy(); }

  _quietly(fn) {
    this._quiet = true;
    try { fn(); } finally { this._quiet = false; }
  }

  /** New history, cursor and scroll for another document. */
  _open(text) {
    this.docId = activeDocId;
    this._quietly(() => this.view.setState(this._state(text)));
    this.host.scrollTop = 0;
  }

  get value() {
    const { doc } = this.view.state;
    if (this._textOf !== doc) { this._textOf = doc; this._text = doc.toString(); }
    return this._text;
  }

  /** Text from outside (load, agent, version preview): cursor and the user's own undo steps stay. */
  set value(text) {
    if (this.docId !== activeDocId) { this._open(text); return; }
    const change = _change(this.value, _lf(text));
    if (!change) return;
    this._quietly(() => this.view.dispatch({ changes: change, annotations: this.cm.Transaction.addToHistory.of(false) }));
  }

  /** Text edited in the source editor or a review: one undo step. */
  adopt(text) {
    if (this.docId !== activeDocId) { this._open(text); return; }
    const change = _change(this.value, _lf(text));
    if (change) this._quietly(() => this.view.dispatch({ changes: change, userEvent: 'input.adopt' }));
  }

  replaceText(text) {
    const change = _change(this.value, _lf(text));
    if (change) this.view.dispatch({ changes: change, userEvent: 'input.replace' });
  }

  replaceRange(from, to, text) {
    const insert = this.view.state.toText(text);
    this.view.dispatch({ changes: { from, to, insert }, selection: { anchor: from + insert.length }, userEvent: 'input', scrollIntoView: true });
    this.view.focus();
  }

  get selectionStart() { return this.view.state.selection.main.from; }
  set selectionStart(at) { this.setSelectionRange(at, Math.max(at, this.selectionEnd)); }
  get selectionEnd() { return this.view.state.selection.main.to; }
  set selectionEnd(at) { this.setSelectionRange(Math.min(at, this.selectionStart), at); }
  setSelectionRange(from, to) {
    const end = this.view.state.doc.length;
    const fit = at => Math.max(0, Math.min(end, Number(at) || 0));
    this.view.dispatch({ selection: { anchor: fit(from), head: fit(to) } });
  }

  get readOnly() { return this._readOnly; }
  set readOnly(on) {
    this._readOnly = !!on;
    const { EditorState, EditorView } = this.cm;
    this.view.dispatch({ effects: this._edit.reconfigure([EditorState.readOnly.of(this._readOnly), EditorView.editable.of(!this._readOnly)]) });
  }

  set placeholder(text) {
    this._placeholder = text || '';
    this.view.dispatch({ effects: this._hint.reconfigure(this.cm.placeholder(this._placeholder)) });
  }

  get visible() { return this.host.getClientRects().length > 0; }
  hasFocus() { return this.view.hasFocus; }
  focus() { this.view.focus(); }
  blur() { this.view.contentDOM.blur(); }

  undo() { this.view.focus(); this._keys['Mod-z']?.(this.view); }
  redo() { this.view.focus(); this._keys['Mod-y']?.(this.view); }
  _could(key) { return !!this._keys[key]?.({ state: this.view.state, dispatch() {} }); }
  canUndo() { return this._could('Mod-z'); }
  canRedo() { return this._could('Mod-y'); }

  _scrollTo(offset, y) {
    const at = Math.min(offset, this.view.state.doc.length);
    this.view.dispatch({ effects: this.cm.EditorView.scrollIntoView(at, { y }) });
  }
  reveal(offset) { this._scrollTo(offset, 'center'); }
  scrollToTop(offset) { this._scrollTo(offset, 'start'); }
  scrollToEnd() { this.host.scrollTop = this.host.scrollHeight; }
  topOffset() {
    const y = this.host.getBoundingClientRect().top - this.view.documentTop;
    return y <= 0 ? 0 : this.view.lineBlockAtHeight(y).from;
  }

  _mark(kind, marks) {
    const rest = this.view.state.field(this._markField).marks.filter(m => m.kind !== kind);
    if (!marks.length && rest.length === this.view.state.field(this._markField).marks.length) return;
    const next = [...rest, ...marks.map(m => ({ kind, ...m }))].sort((a, b) => a.from - b.from || a.to - b.to);
    this.view.dispatch({ effects: this._setMarks.of(next.length ? next : NO_MARKS) });
  }

  markFind(query, starts, current) {
    this._mark('find', starts.map((from, i) => ({
      from, to: from + query.length, tag: 'mark', cls: `doc-find-mark${i === current ? ' current' : ''}`, open: i === current,
    })));
  }

  markSelections(ranges) {
    this._mark('selection', ranges.map(({ start, end }) => ({ from: start, to: end, tag: 'span', cls: 'doc-selection-mark', open: true })));
  }
}
