import { localDay } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { clamp, placeNear } from '../ui/widgets/placement.js';


export const MARKS = { bold: '**', italic: '*', highlight: '==', strike: '~~', code: '`' };

/** Change spec toggling `mark` around each selection range (inside or just outside it). */
export function toggleMark(state, mark) {
  const n = mark.length;
  const changes = [];
  const ranges = [];
  let shift = 0;
  for (const r of state.selection.ranges) {
    const text = state.sliceDoc(r.from, r.to);
    const before = state.sliceDoc(Math.max(0, r.from - n), r.from);
    const after = state.sliceDoc(r.to, r.to + n);
    // `*` must not match half of `**`
    const lone = (at) => n > 1 || at < 0 || state.sliceDoc(at, at + 1) !== '*';
    if (text.length >= 2 * n && text.startsWith(mark) && text.endsWith(mark) && (n > 1 || !text.startsWith('**') || text.startsWith('***'))) {
      changes.push({ from: r.from, to: r.from + n, insert: '' }, { from: r.to - n, to: r.to, insert: '' });
      ranges.push([r.from + shift, r.to - 2 * n + shift]);
      shift -= 2 * n;
    } else if (before === mark && after === mark && lone(r.from - n - 1) && lone(r.to + n)) {
      changes.push({ from: r.from - n, to: r.from, insert: '' }, { from: r.to, to: r.to + n, insert: '' });
      ranges.push([r.from - n + shift, r.to - n + shift]);
      shift -= 2 * n;
    } else {
      changes.push({ from: r.from, insert: mark }, { from: r.to, insert: mark });
      ranges.push([r.from + n + shift, r.to + n + shift]);
      shift += 2 * n;
    }
  }
  return { changes, ranges };
}

/** Apply toggleMark to a view (one Undo step). */
export function runMark(cm, view, mark) {
  const { changes, ranges } = toggleMark(view.state, mark);
  view.dispatch({
    changes,
    selection: cm.EditorSelection.create(ranges.map(([a, b]) => cm.EditorSelection.range(a, b))),
    userEvent: 'input',
  });
  view.focus();
  return true;
}


/** `/` menu entries: {id, label, detail, text?, sel: [from, to] in text, run?}. */
export function slashItems() {
  return [
    { id: 'callout', label: 'Callout', detail: '> [!note]', text: '> [!note] Title\n> ', sel: [10, 15] },
    { id: 'table', label: 'Table', detail: '2 x 1', text: '| Column | Column |\n| --- | --- |\n|  |  |', sel: [2, 8] },
    { id: 'template', label: 'Template', detail: 'from Templates/', run: 'template' },
    { id: 'embed', label: 'Embed', detail: '![[page or file]]', text: '![[]]', sel: [3, 3], run: 'complete' },
    { id: 'date', label: 'Date', detail: "today's date", text: () => localDay(), sel: null },
    { id: 'task', label: 'Task', detail: '- [ ]', text: '- [ ] ', sel: null },
    { id: 'code', label: 'Code block', detail: '```', text: '```\n\n```', sel: [4, 4] },
    { id: 'maths', label: 'Maths block', detail: '$$', text: '$$\n\n$$', sel: [3, 3] },
    { id: 'quote', label: 'Quote', detail: '>', text: '> ', sel: null },
    { id: 'divider', label: 'Divider', detail: '---', text: '---\n', sel: null },
    { id: 'query', label: 'Query table', detail: '```query', text: '```query\nfrom: pages\nfolder: \nfields: [title, tags, updated]\n```', sel: [29, 29] },
  ];
}

/** Text range of a `/word` typed at a line's start (only spaces before it), or null. */
export function slashAt(lineText, col) {
  const m = /^(\s*)\/([\w ]{0,24})$/.exec(lineText.slice(0, col));
  return m ? { from: m[1].length, query: m[2] } : null;
}

/** Insert one slash item over [from, to) (the `/word`); hooks: insertTemplate(), startCompletion(view). */
export function applySlash(view, item, from, to, hooks = {}) {
  if (item.run === 'template') {
    view.dispatch({ changes: { from, to, insert: '' }, selection: { anchor: from }, userEvent: 'input' });
    hooks.insertTemplate?.();
    return;
  }
  const text = typeof item.text === 'function' ? item.text() : item.text;
  const [a, b] = item.sel || [text.length, text.length];
  view.dispatch({ changes: { from, to, insert: text }, selection: { anchor: from + a, head: from + b }, userEvent: 'input' });
  if (item.run === 'complete') hooks.startCompletion?.(view);
}

/** Completion source for the slash menu (not inside code). */
export function slashSource(cm, hooks = {}) {
  return (ctx) => {
    const line = ctx.state.doc.lineAt(ctx.pos);
    const at = slashAt(line.text, ctx.pos - line.from);
    if (!at) return null;
    const tree = cm.syntaxTree?.(ctx.state);
    for (let n = tree?.resolveInner(ctx.pos, -1); n; n = n.parent) {
      if (/^(FencedCode|CodeBlock|InlineCode|CodeText)$/.test(n.name)) return null;
    }
    const slash = line.from + at.from;
    return {
      from: slash + 1,
      options: slashItems().map(item => ({
        label: item.label, detail: item.detail, type: 'keyword',
        apply: (view, _c, _from, to) => applySlash(view, item, slash, to, hooks),
      })),
      validFor: /^[\w ]*$/,
    };
  };
}


const ROW_RE = /^\s*\|.*\|\s*$/;
const DELIM_CELL = /^:?-+:?$/;

export const isTableRow = (text) => ROW_RE.test(String(text || ''));

/** Cells of a table row, trimmed (escaped `\|` kept inside a cell). */
export function splitRow(text) {
  let s = String(text || '').trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  return s.split(/(?<!\\)\|/).map(c => c.trim());
}

export const isDelimRow = (cells) => cells.length > 0 && cells.every(c => DELIM_CELL.test(c));

function _align(cell) {
  const l = cell.startsWith(':');
  const r = cell.endsWith(':');
  return l && r ? 'center' : r ? 'right' : l ? 'left' : '';
}

function _delim(align, w) {
  if (align === 'center') return ':' + '-'.repeat(Math.max(1, w - 2)) + ':';
  if (align === 'right') return '-'.repeat(Math.max(2, w - 1)) + ':';
  if (align === 'left') return ':' + '-'.repeat(Math.max(2, w - 1));
  return '-'.repeat(Math.max(3, w));
}

function _pad(cell, w, align) {
  const room = w - [...cell].length;
  if (room <= 0) return cell;
  if (align === 'right') return ' '.repeat(room) + cell;
  if (align === 'center') return ' '.repeat(Math.floor(room / 2)) + cell + ' '.repeat(Math.ceil(room / 2));
  return cell + ' '.repeat(room);
}

/** Rows (cell arrays) as aligned table lines; the delimiter row keeps each column's alignment. */
export function formatRows(rows) {
  const n = Math.max(1, ...rows.map(r => r.length));
  const full = rows.map(r => [...r, ...Array(n - r.length).fill('')]);
  const di = full.findIndex(isDelimRow);
  const aligns = di >= 0 ? full[di].map(_align) : Array(n).fill('');
  const widths = Array.from({ length: n }, (_v, c) => Math.max(3, ...full.filter((_r, i) => i !== di).map(r => [...r[c]].length)));
  return full.map((r, i) => '| ' + r.map((cell, c) => (i === di ? _delim(aligns[c], widths[c]) : _pad(cell, widths[c], aligns[c]))).join(' | ') + ' |');
}

/** Offset in `line` where cell `col`'s text starts (after `| `). */
export function cellStart(line, col) {
  const pipes = [];
  for (let i = 0; i < line.length; i++) if (line[i] === '|' && line[i - 1] !== '\\') pipes.push(i);
  const p = pipes[Math.min(col, Math.max(0, pipes.length - 2))] ?? 0;
  return p + (line[p + 1] === ' ' ? 2 : 1);
}

/** [start, end) of cell `col`'s text in `line` (empty cell: the spot after `| `). */
export function cellRange(line, col) {
  const start = cellStart(line, col);
  let end = start;
  while (end < line.length && !(line[end] === '|' && line[end - 1] !== '\\')) end += 1;
  const seg = line.slice(start, end);
  const lead = seg.length - seg.trimStart().length;
  const text = seg.trim();
  return text ? [start + lead, start + lead + text.length] : [start, start];
}

/** Cell index of offset `off` in a row line. */
export function cellIndex(line, off) {
  let n = -1;
  for (let i = 0; i < Math.min(off, line.length); i++) if (line[i] === '|' && line[i - 1] !== '\\') n += 1;
  return clamp(n, 0, splitRow(line).length - 1);
}

/**
 * One table edit on rows (cell arrays) with the cursor at (row, col); returns {rows, row, col} or null.
 * ops: next, prev, down, addRow, addCol, delRow, delCol, alignLeft, alignCenter, alignRight, format.
 */
export function tableOp(rows, row, col, op) {
  rows = rows.map(r => [...r]);
  const n = Math.max(1, ...rows.map(r => r.length));
  rows = rows.map(r => [...r, ...Array(n - r.length).fill('')]);
  const di = rows.findIndex(isDelimRow);
  const blank = () => Array(n).fill('');
  const skip = (r, dir) => (r === di ? r + dir : r);
  switch (op) {
    case 'format': break;
    case 'next':
      if (col < n - 1) col += 1;
      else {
        row = skip(row + 1, 1);
        col = 0;
        if (row >= rows.length) rows.push(blank());
      }
      break;
    case 'prev':
      if (col > 0) col -= 1;
      else if (skip(row - 1, -1) >= 0) { row = skip(row - 1, -1); col = n - 1; }
      break;
    case 'down':
      row = skip(row + 1, 1);
      if (row >= rows.length) rows.push(blank());
      break;
    case 'addRow': {
      const at = row <= di ? di + 1 : row + 1;
      rows.splice(at, 0, blank());
      row = at;
      break;
    }
    case 'addCol':
      rows = rows.map((r, i) => { r.splice(col + 1, 0, i === di ? '---' : ''); return r; });
      col += 1;
      break;
    case 'delRow':
      if (row === di || row === 0 || rows.length - (di >= 0 ? 2 : 1) < 1) return null;
      rows.splice(row, 1);
      row = Math.min(row, rows.length - 1);
      break;
    case 'delCol':
      if (n < 2) return null;
      rows = rows.map((r) => { r.splice(col, 1); return r; });
      col = Math.min(col, n - 2);
      break;
    case 'alignLeft': case 'alignCenter': case 'alignRight': {
      if (di < 0) return null;
      const a = op.slice(5).toLowerCase();
      rows[di][col] = a === 'left' ? ':---' : a === 'right' ? '---:' : ':---:';
      break;
    }
    default: return null;
  }
  return { rows, row, col };
}

/** Table lines around the cursor: {from, to (doc offsets), lines, row, col}, or null outside a table. */
export function tableContext(state) {
  const sel = state.selection.main;
  const line = state.doc.lineAt(sel.head);
  if (!isTableRow(line.text)) return null;
  let first = line.number;
  let last = line.number;
  while (first > 1 && isTableRow(state.doc.line(first - 1).text)) first -= 1;
  while (last < state.doc.lines && isTableRow(state.doc.line(last + 1).text)) last += 1;
  const lines = [];
  for (let i = first; i <= last; i++) lines.push(state.doc.line(i).text);
  if (lines.length < 2 || !isDelimRow(splitRow(lines[1]))) return null;
  return { from: state.doc.line(first).from, to: state.doc.line(last).to, lines,
    row: line.number - first, col: cellIndex(line.text, sel.head - line.from) };
}

/** Run a table op in `view`; false when the cursor is not in a table (key falls through). */
export function runTable(view, op) {
  const ctx = tableContext(view.state);
  if (!ctx) return false;
  const cells = splitRow(ctx.lines[ctx.row]);
  if (op === 'down' && ctx.row === ctx.lines.length - 1 && ctx.row > 1 && cells.every(c => !c)) {
    const line = view.state.doc.lineAt(view.state.selection.main.head);
    view.dispatch({ changes: { from: line.from, to: line.to, insert: '' }, selection: { anchor: line.from }, userEvent: 'input' });
    return true;
  }
  const got = tableOp(ctx.lines.map(splitRow), ctx.row, ctx.col, op);
  if (!got) return true;
  const out = formatRows(got.rows);
  const before = out.slice(0, got.row).reduce((n, l) => n + l.length + 1, 0);
  const [a, b] = cellRange(out[got.row], got.col);
  const move = op === 'next' || op === 'prev' || op === 'down';
  const sel = { anchor: ctx.from + before + a, head: ctx.from + before + (move ? b : a) };
  view.dispatch({ changes: { from: ctx.from, to: ctx.to, insert: out.join('\n') }, selection: sel, userEvent: 'input', scrollIntoView: true });
  return true;
}

/** Tab / Shift-Tab / Enter inside a table (a cursor or a selection within one row). */
export function tableKeys() {
  const oneRow = (st) => { const s = st.selection.main; return st.doc.lineAt(s.from).number === st.doc.lineAt(s.to).number; };
  const when = (op) => (view) => (oneRow(view.state) && !view.state.readOnly ? runTable(view, op) : false);
  return [
    { key: 'Tab', run: when('next') },
    { key: 'Shift-Tab', run: when('prev') },
    { key: 'Enter', run: when('down') },
  ];
}

export const TABLE_COMMANDS = [
  ['addRow', 'Table: add row below'], ['addCol', 'Table: add column right'],
  ['delRow', 'Table: delete row'], ['delCol', 'Table: delete column'],
  ['alignLeft', 'Table: align column left'], ['alignCenter', 'Table: align column centre'],
  ['alignRight', 'Table: align column right'], ['format', 'Table: tidy column widths'],
];


/**
 * Commands for the open page: [{id, title, detail, run}]. `api`: {view, cm, readOnly, reading(), source(),
 * setReading(on), setSource(on), insertTemplate(), copyBlockLink(), extract(), outline(), star(),
 * exportAs(fmt), foldCallouts(open)}.
 */
export function pageCommandList(api) {
  const { view, cm } = api;
  const edit = !api.readOnly;
  const out = [];
  const add = (id, title, run, detail = '') => out.push({ id, title, detail, run });
  if (edit) {
    add('bold', 'Bold', () => runMark(cm, view, MARKS.bold), 'Ctrl+B');
    add('italic', 'Italic', () => runMark(cm, view, MARKS.italic), 'Ctrl+I');
    add('highlight', 'Highlight', () => runMark(cm, view, MARKS.highlight));
    add('strike', 'Strikethrough', () => runMark(cm, view, MARKS.strike));
    add('code', 'Inline code', () => runMark(cm, view, MARKS.code));
  }
  add('reading', api.reading() ? 'Edit the page' : 'Reading view', () => api.setReading(!api.reading()), 'Ctrl+E');
  if (edit) add('source', api.source() ? 'Live preview' : 'Source mode', () => api.setSource(!api.source()));
  if (api.foldHeadings) {
    add('fold-headings', 'Fold all headings', () => api.foldHeadings(false), 'Ctrl+Alt+[');
    add('unfold-headings', 'Unfold all headings', () => api.foldHeadings(true), 'Ctrl+Alt+]');
  }
  add('fold', 'Fold all callouts', () => api.foldCallouts(false));
  add('unfold', 'Unfold all callouts', () => api.foldCallouts(true));
  add('outline', 'Outline', () => api.outline());
  if (api.mindMap) add('mindmap', 'Mind map of the outline', () => api.mindMap());
  if (api.openSide) add('open-side', 'Open this page to the side', () => api.openSide());
  if (edit && api.draw) add('draw', 'Insert a drawing', () => api.draw());
  if (edit) {
    add('template', 'Insert template', () => api.insertTemplate());
    for (const item of slashItems().filter(i => i.id !== 'template')) {
      add('insert-' + item.id, 'Insert ' + item.label.toLowerCase(), () => {
        const sel = view.state.selection.main;
        const line = view.state.doc.lineAt(sel.head);
        const at = line.text.trim() ? line.to : line.from;
        const pre = line.text.trim() ? '\n' : '';
        applySlash(view, { ...item, sel: item.sel && [item.sel[0] + pre.length, item.sel[1] + pre.length],
          text: pre + (typeof item.text === 'function' ? item.text() : item.text) }, at, line.text.trim() ? at : line.to, { startCompletion: cm.startCompletion });
        view.focus();
      });
    }
    add('extract', 'Extract selection or heading to a new page', () => api.extract());
    if (tableContext(view.state)) for (const [op, title] of TABLE_COMMANDS) add('table-' + op, title, () => { runTable(view, op); view.focus(); });
  }
  add('block-link', 'Copy block link', () => api.copyBlockLink());
  add('star', 'Star or unstar the page', () => api.star());
  add('export-docx', 'Export as Word (.docx)', () => api.exportAs('docx'));
  add('export-pdf', 'Export as PDF', () => api.exportAs('pdf'));
  return out;
}


const B = (name) => icon(name, { size: 14 });
const BUBBLE = [
  ['bold', 'Bold', B('bold')], ['italic', 'Italic', B('italic')], ['highlight', 'Highlight', B('highlighter')],
  ['wikilink', 'Link to a page: [[selection]]', B('link')], ['url', 'Link to a web address: [selection](url)', B('globe')],
  ['agent', 'Ask the agent about the selection (nothing changes until you Replace)', B('sparkles')],
];

/** Floating bar over a non-empty selection; `api`: {cm, isEditable(), askAgent(from, to), askUrl()}. */
export function mountSelectionBubble(view, host, api) {
  const bar = document.createElement('div');
  bar.className = 'vault-sel-bubble';
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', 'Selection');
  bar.hidden = true;
  bar.innerHTML = BUBBLE.map(([id, title, svg]) => `<button type="button" class="doc-action-icon-btn" data-sel="${id}" title="${title}" aria-label="${title}">${svg}</button>`).join('');
  host.appendChild(bar);
  let pointer = false;
  let frame = 0;
  const hide = () => { bar.hidden = true; };
  const place = () => {
    frame = 0;
    const sel = view.state.selection.main;
    if (pointer || sel.empty || !view.hasFocus || !api.isEditable() || !view.dom.isConnected) { hide(); return; }
    const a = view.coordsAtPos(sel.from);
    const b = view.coordsAtPos(sel.to);
    if (!a || !b) { hide(); return; }
    bar.hidden = false;
    placeNear({ left: Math.min(a.left, b.left), right: Math.max(a.right, b.right), top: Math.min(a.top, b.top), bottom: Math.max(a.bottom, b.bottom) },
      bar, { side: 'above', align: 'center', gap: 6 });
  };
  const soon = () => { if (!frame) frame = requestAnimationFrame(place); };
  view.contentDOM.addEventListener('pointerdown', () => { pointer = true; hide(); });
  window.addEventListener('pointerup', () => { if (pointer) { pointer = false; soon(); } }, true);
  view.contentDOM.addEventListener('blur', () => setTimeout(() => { if (!bar.contains(document.activeElement)) hide(); }, 0));
  view.scrollDOM.addEventListener('scroll', () => { if (!bar.hidden) soon(); }, { passive: true });
  bar.addEventListener('pointerdown', (e) => e.preventDefault());
  bar.addEventListener('click', async (e) => {
    const btn = e.target.closest('button[data-sel]');
    if (!btn) return;
    const { cm } = api;
    const sel = view.state.selection.main;
    const text = view.state.sliceDoc(sel.from, sel.to);
    const id = btn.dataset.sel;
    if (id in MARKS) runMark(cm, view, MARKS[id]);
    else if (id === 'wikilink') {
      const label = text.replace(/[[\]|\n]/g, ' ').trim();
      view.dispatch({ changes: { from: sel.from, to: sel.to, insert: `[[${label}]]` }, selection: { anchor: sel.from + label.length + 4 }, userEvent: 'input' });
      view.focus();
    } else if (id === 'url') {
      const url = String(await api.askUrl() || '').trim();
      if (!/^https?:\/\/\S+$/i.test(url)) { view.focus(); return; }
      const md = linkOver(text, url);
      view.dispatch({ changes: { from: sel.from, to: sel.to, insert: md }, selection: { anchor: sel.from + md.length }, userEvent: 'input' });
      view.focus();
    } else if (id === 'agent') {
      hide();
      api.askAgent(sel.from, sel.to);
    }
  });
  return { update: soon, hide, el: bar };
}

/** `[text](url)` for a URL pasted / given over selected text (brackets in the text escaped). */
export function linkOver(text, url) {
  return `[${String(text).replace(/([[\]])/g, '\\$1')}](${String(url).trim()})`;
}
