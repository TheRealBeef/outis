import { esc as _esc } from './escape.js';
import Storage from '../boot/storage.js';
import { clamp } from './placement.js';

const MAX_LINES = 4000;
const LINE_WORK = 60000000;
const WORD_WORK = 200000;
const RENDER_WORK = 4000000;
const CONTEXT = 3;
const MIN_SHARED = 0.4;
const MAX_WORD_CHARS = 4000;
const MAX_PAIR_CELLS = 400;
const PAIR_WINDOW = 6;
const PAIR_SKIP_COST = 0.15;
const LONG_TOKEN = 40;
const MAX_SHOWN = 3000;
const MAX_FOLDED = 3000;


const EQ = 0, DEL = 1, ADD = 2;

function _diffMain(a, b, out, budget) {
  let pre = 0;
  while (pre < a.length && pre < b.length && a[pre] === b[pre]) pre++;
  let suf = 0;
  while (suf < a.length - pre && suf < b.length - pre
         && a[a.length - 1 - suf] === b[b.length - 1 - suf]) suf++;
  for (let i = 0; i < pre; i++) out.push(EQ);
  const ma = a.subarray(pre, a.length - suf), mb = b.subarray(pre, b.length - suf);
  if (!ma.length) { for (let i = 0; i < mb.length; i++) out.push(ADD); }
  else if (!mb.length) { for (let i = 0; i < ma.length; i++) out.push(DEL); }
  else _bisect(ma, mb, out, budget);
  for (let i = 0; i < suf; i++) out.push(EQ);
}

function _bisect(a, b, out, budget) {
  const n = a.length, m = b.length;
  const maxD = Math.ceil((n + m) / 2), off = maxD, len = 2 * maxD;
  const v1 = new Int32Array(len).fill(-1), v2 = new Int32Array(len).fill(-1);
  v1[off + 1] = 0; v2[off + 1] = 0;
  const delta = n - m, front = (delta % 2) !== 0;
  let k1s = 0, k1e = 0, k2s = 0, k2e = 0;
  budget.left -= 1 + (len >> 3);
  for (let d = 0; d < maxD; d++) {
    if (budget.left <= 0) break;
    let work = 0;
    for (let k1 = -d + k1s; k1 <= d - k1e; k1 += 2) {
      work++;
      const k1o = off + k1;
      let x1 = (k1 === -d || (k1 !== d && v1[k1o - 1] < v1[k1o + 1])) ? v1[k1o + 1] : v1[k1o - 1] + 1;
      let y1 = x1 - k1;
      while (x1 < n && y1 < m && a[x1] === b[y1]) { x1++; y1++; work++; }
      v1[k1o] = x1;
      if (x1 > n) k1e += 2;
      else if (y1 > m) k1s += 2;
      else if (front) {
        const k2o = off + delta - k1;
        if (k2o >= 0 && k2o < len && v2[k2o] !== -1 && x1 >= n - v2[k2o]) {
          budget.left -= work;
          _split(a, b, x1, y1, out, budget); return;
        }
      }
    }
    for (let k2 = -d + k2s; k2 <= d - k2e; k2 += 2) {
      work++;
      const k2o = off + k2;
      let x2 = (k2 === -d || (k2 !== d && v2[k2o - 1] < v2[k2o + 1])) ? v2[k2o + 1] : v2[k2o - 1] + 1;
      let y2 = x2 - k2;
      while (x2 < n && y2 < m && a[n - x2 - 1] === b[m - y2 - 1]) { x2++; y2++; work++; }
      v2[k2o] = x2;
      if (x2 > n) k2e += 2;
      else if (y2 > m) k2s += 2;
      else if (!front) {
        const k1o = off + delta - k2;
        if (k1o >= 0 && k1o < len && v1[k1o] !== -1) {
          const x1 = v1[k1o], y1 = off + x1 - k1o;
          if (x1 >= n - x2) { budget.left -= work; _split(a, b, x1, y1, out, budget); return; }
        }
      }
    }
    budget.left -= work;
  }
  for (let i = 0; i < n; i++) out.push(DEL);
  for (let i = 0; i < m; i++) out.push(ADD);
}

function _split(a, b, x, y, out, budget) {
  _diffMain(a.subarray(0, x), b.subarray(0, y), out, budget);
  _diffMain(a.subarray(x), b.subarray(y), out, budget);
}

/** Edit ops (0 eq, 1 del, 2 add) turning `a` into `b`.
 *  `budget`: work units or shared {left}. */
function _ops(a, b, budget = LINE_WORK) {
  const out = [];
  _diffMain(a, b, out, typeof budget === 'number' ? { left: budget } : budget);
  return out;
}

function _intern(lists) {
  const ids = new Map();
  return lists.map(list => {
    const arr = new Int32Array(list.length);
    for (let i = 0; i < list.length; i++) {
      let id = ids.get(list[i]);
      if (id === undefined) { id = ids.size; ids.set(list[i], id); }
      arr[i] = id;
    }
    return arr;
  });
}


/** Lines of `text`: CRLF/CR as LF, final newline ends last line. */
export function splitLines(text) {
  let t = text == null ? '' : String(text);
  t = t.replace(/\r\n?/g, '\n');
  if (!t) return [];
  if (t.endsWith('\n')) t = t.slice(0, -1);
  return t.split('\n');
}

function _endsWithNewline(text) {
  return /[\r\n]$/.test(text == null ? '' : String(text));
}

// [{op: 'eq'|'del'|'add'|'more', text}]; dels before adds per block. Middle past MAX_LINES: ends with {op: 'more',
// count}, `truncated = true` (don't offer apply). `eol`: 'added' / 'removed' when only final newline differs.
export function lineDiff(before, after) {
  const A = splitLines(before), B = splitLines(after);
  const out = diffLineLists(A, B, MAX_LINES);
  const ea = _endsWithNewline(before), eb = _endsWithNewline(after);
  out.eol = (A.length && B.length && ea !== eb) ? (eb ? 'added' : 'removed') : null;
  return out;
}

/** lineDiff rows for two line lists, middle capped at `maxLines` per side.
 *  Rows always rebuild both lists exactly. */
export function diffLineLists(A, B, maxLines = Infinity) {
  let pre = 0;
  while (pre < A.length && pre < B.length && A[pre] === B[pre]) pre++;
  let suf = 0;
  while (suf < A.length - pre && suf < B.length - pre && A[A.length - 1 - suf] === B[B.length - 1 - suf]) suf++;
  const midA = A.slice(pre, A.length - suf), midB = B.slice(pre, B.length - suf);
  const a = midA.slice(0, maxLines), b = midB.slice(0, maxLines);
  const hidden = (midA.length - a.length) + (midB.length - b.length);
  const out = A.slice(0, pre).map(text => ({ op: 'eq', text }));
  const [ia, ib] = _intern([a, b]);
  let i = 0, j = 0, dels = [], adds = [];
  const flush = () => {
    dels.forEach(text => out.push({ op: 'del', text }));
    adds.forEach(text => out.push({ op: 'add', text }));
    dels = []; adds = [];
  };
  for (const op of _ops(ia, ib)) {
    if (op === EQ) { flush(); out.push({ op: 'eq', text: a[i] }); i++; j++; }
    else if (op === DEL) dels.push(a[i++]);
    else adds.push(b[j++]);
  }
  flush();
  if (hidden) {
    out.push({ op: 'more', count: hidden, text: '' });
  } else {
    A.slice(A.length - suf).forEach(text => out.push({ op: 'eq', text }));
  }
  out.truncated = hidden > 0;
  out.eol = null;
  return out;
}

/** True when renderLineDiff(before, after) would be cut short. */
export function diffTruncated(before, after) {
  return _build(lineDiff(before, after), {}).truncated;
}


const NOSPACE = '\\p{Script=Han}\\p{Script=Hiragana}\\p{Script=Katakana}\\p{Script=Thai}'
  + '\\p{Script=Lao}\\p{Script=Khmer}\\p{Script=Myanmar}';
const EXT = '(?:[\\p{M}\\uFE0F\\p{Emoji_Modifier}]|\\u200D\\S)*';
const TOKEN_RE = new RegExp('\\s+'
  + `|(?:(?![${NOSPACE}])[\\p{L}\\p{N}_])(?:(?![${NOSPACE}])[\\p{L}\\p{N}_\\p{M}\\u200C\\u200D])*`
  + `|[${NOSPACE}]\\p{M}*`
  + '|\\p{RI}\\p{RI}'
  + `|\\S${EXT}`, 'gu');
const GRAPHEME_RE = new RegExp(`\\p{RI}\\p{RI}|[\\s\\S]${EXT}`, 'gu');

/** Tokens of `line`: words, whitespace, no-space chars, punctuation. */
export function tokenize(line) {
  return String(line || '').match(TOKEN_RE) || [];
}

let _segmenter;
/** Grapheme clusters of `s`. */
export function graphemes(s) {
  if (_segmenter === undefined) {
    try {
      _segmenter = typeof Intl !== 'undefined' && Intl.Segmenter
        ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;
    } catch (_) { _segmenter = null; }
  }
  const t = String(s || '');
  if (_segmenter) return Array.from(_segmenter.segment(t), x => x.segment);
  return t.match(GRAPHEME_RE) || [];
}

function _visible(s) { return s.replace(/\s+/g, '').length; }

function _segments(pieces) {
  const segs = [];
  for (let i = 0; i < pieces.length; i++) {
    let changed = pieces[i].changed;
    if (!changed && /^\s+$/.test(pieces[i].text) && i > 0 && i < pieces.length - 1
        && pieces[i - 1].changed && pieces[i + 1].changed) changed = true;
    const last = segs[segs.length - 1];
    if (last && last.changed === changed) last.text += pieces[i].text;
    else segs.push({ text: pieces[i].text, changed });
  }
  const out = [];
  const push = (text, changed) => {
    if (!text) return;
    const last = out[out.length - 1];
    if (last && last.changed === changed) last.text += text; else out.push({ text, changed });
  };
  for (const s of segs) {
    const m = s.changed && /\S/.test(s.text) ? /^(\s*)([\s\S]*?)(\s*)$/.exec(s.text) : null;
    if (!m) { push(s.text, s.changed); continue; }
    push(m[1], false); push(m[2], true); push(m[3], false);
  }
  return out;
}

function _charDiff(x, y, pa, pb, budget) {
  const gx = graphemes(x), gy = graphemes(y);
  const [ix, iy] = _intern([gx, gy]);
  const ops = _ops(ix, iy, budget);
  const qa = [], qb = [];
  let i = 0, j = 0, same = 0;
  for (const op of ops) {
    if (op === EQ) {
      qa.push({ text: gx[i], changed: false }); qb.push({ text: gy[j], changed: false });
      same += _visible(gx[i]); i++; j++;
    } else if (op === DEL) qa.push({ text: gx[i++], changed: true });
    else qb.push({ text: gy[j++], changed: true });
  }
  const total = _visible(x) + _visible(y);
  if (!total || (2 * same) / total < 0.5) return -1;
  pa.push(...qa); pb.push(...qb);
  return same;
}

export function wordDiff(a, b, budget = null) {
  const sa = String(a || ''), sb = String(b || '');
  const ta = tokenize(sa), tb = tokenize(sb);
  const [ia, ib] = _intern([ta, tb]);
  const local = { left: budget ? clamp(budget.left, 0, WORD_WORK) : WORD_WORK };
  const start = local.left;
  const ops = _ops(ia, ib, local);
  const pa = [], pb = [];
  let i = 0, j = 0, same = 0;
  for (let o = 0; o < ops.length;) {
    if (ops[o] === EQ) {
      pa.push({ text: ta[i], changed: false }); pb.push({ text: tb[j], changed: false });
      same += _visible(ta[i]); i++; j++; o++;
      continue;
    }
    const di = [], aj = [];
    while (o < ops.length && ops[o] !== EQ) { if (ops[o] === DEL) di.push(i++); else aj.push(j++); o++; }
    for (let k = 0; k < Math.max(di.length, aj.length); k++) {
      const x = k < di.length ? ta[di[k]] : null, y = k < aj.length ? tb[aj[k]] : null;
      let kept = -1;
      if (di.length === aj.length && Math.max(x.length, y.length) > LONG_TOKEN && /\S/.test(x) && /\S/.test(y)) {
        kept = _charDiff(x, y, pa, pb, local);
      }
      if (kept >= 0) { same += kept; continue; }
      if (x != null) pa.push({ text: x, changed: true });
      if (y != null) pb.push({ text: y, changed: true });
    }
  }
  if (budget) budget.left -= (start - local.left) + ta.length + tb.length;
  const total = _visible(sa) + _visible(sb);
  const shared = total ? (2 * same) / total : (sa === sb ? 1 : 0);
  return { a: _segments(pa), b: _segments(pb), shared };
}

function _wordPair(a, b, budget) {
  if (a.length > MAX_WORD_CHARS || b.length > MAX_WORD_CHARS) return null;
  if (budget && budget.left <= 0) return null;
  const w = wordDiff(a, b, budget);
  return w.shared >= MIN_SHARED ? w : null;
}

export function pairLines(dels, adds, budget = null) {
  const k = dels.length, m = adds.length, out = [];
  const memo = new Map();
  const sim = (x, y) => {
    const key = x * m + y;
    let v = memo.get(key);
    if (v === undefined) { v = _wordPair(dels[x], adds[y], budget); memo.set(key, v); }
    return v;
  };
  let i = 0, j = 0;
  if (k && m && k * m <= MAX_PAIR_CELLS) {
    const f = Array.from({ length: k + 1 }, () => new Float64Array(m + 1));
    for (let x = k - 1; x >= 0; x--) {
      for (let y = m - 1; y >= 0; y--) {
        let best = Math.max(f[x + 1][y], f[x][y + 1]);
        const w = sim(x, y);
        if (w) best = Math.max(best, w.shared + f[x + 1][y + 1]);
        f[x][y] = best;
      }
    }
    while (i < k && j < m) {
      const w = sim(i, j);
      if (w && f[i][j] === w.shared + f[i + 1][j + 1]) { out.push({ del: i, add: j, words: w }); i++; j++; }
      else if (f[i][j] === f[i + 1][j]) out.push({ del: i++, add: null, words: null });
      else out.push({ del: null, add: j++, words: null });
    }
  } else {
    while (i < k && j < m) {
      let best = null, bi = 0, bj = 0, score = -Infinity;
      for (let s = 0; s <= PAIR_WINDOW; s++) {
        for (let dx = 0; dx <= s; dx++) {
          const x = i + dx, y = j + s - dx;
          if (x >= k || y >= m) continue;
          const w = sim(x, y);
          if (w && w.shared - PAIR_SKIP_COST * s > score) { score = w.shared - PAIR_SKIP_COST * s; best = w; bi = x; bj = y; }
        }
      }
      if (!best) { out.push({ del: i++, add: null, words: null }); out.push({ del: null, add: j++, words: null }); continue; }
      while (i < bi) out.push({ del: i++, add: null, words: null });
      while (j < bj) out.push({ del: null, add: j++, words: null });
      out.push({ del: i++, add: j++, words: best });
    }
  }
  while (i < k) out.push({ del: i++, add: null, words: null });
  while (j < m) out.push({ del: null, add: j++, words: null });
  return out;
}

/** Shared work budget `{left}` for one render. */
export function wordBudget(units = RENDER_WORK) {
  return { left: units };
}


/** Rows from unified diff text: headers dropped, "@@" -> {op: 'hunk'},
 *  "\" and "… diff truncated" -> {op: 'note'}. */
export function unifiedRows(text) {
  const rows = [];
  let seenHunk = false;
  const lines = String(text || '').replace(/\r\n?/g, '\n').split('\n');
  if (lines.length && lines[lines.length - 1] === '') lines.pop();
  for (const line of lines) {
    if (!seenHunk && (line.startsWith('--- ') || line.startsWith('+++ ') || line === '---' || line === '+++')) continue;
    if (line.startsWith('@@')) {
      seenHunk = true;
      const m = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(line);
      rows.push({ op: 'hunk', text: line, a: m ? +m[1] : null, b: m ? +m[2] : null });
    } else if (line.startsWith('+')) rows.push({ op: 'add', text: line.slice(1) });
    else if (line.startsWith('-')) rows.push({ op: 'del', text: line.slice(1) });
    else if (line.startsWith(' ')) rows.push({ op: 'eq', text: line.slice(1) });
    else if (line.startsWith('\\') || line.startsWith('…')) rows.push({ op: 'note', text: line.replace(/^\\\s*/, '') });
    else rows.push({ op: 'eq', text: line });
  }
  return rows;
}


const LAYOUT_KEY = 'outis.diff.layout';

function _layoutPref() {
  return Storage.get(LAYOUT_KEY) === 'inline' ? 'inline' : 'auto';
}

function _textHtml(text, segs) {
  if (!segs) return _esc(text);
  return segs.map(s => s.changed ? `<span class="sp-diff-w">${_esc(s.text)}</span>` : _esc(s.text)).join('');
}

// Sign in own nowrap box, never alone on a line.
function _cell(kind, n, text, segs, extra = '') {
  const sign = kind === 'add' ? '+ ' : kind === 'del' ? '- ' : '  ';
  const num = n != null ? ` data-n="${_esc(n)}"` : '';
  return `<span class="sp-diff-c sp-diff-${kind}${extra}"${num}><span class="sp-diff-sign">${sign}</span><span class="sp-diff-t">${_textHtml(text, segs)}</span></span>`;
}

const NONE = '<span class="sp-diff-c sp-diff-none"></span>';

function _eqRow(r, ctx) {
  return `<div class="sp-diff-pair">${_cell('eq', ctx.num ? r.a : null, r.text)}${_cell('eq', ctx.num ? r.b : null, r.text, null, ' sp-diff-dup')}</div>`;
}

function _changeHtml(dels, adds, ctx) {
  const pairs = pairLines(dels.map(r => r.text), adds.map(r => r.text), ctx.budget);
  let html = '';
  const row = (d, a, words) => '<div class="sp-diff-pair">'
    + (d ? _cell('del', ctx.num ? d.a : null, d.text, words && words.a) : NONE)
    + (a ? _cell('add', ctx.num ? a.b : null, a.text, words && words.b) : NONE) + '</div>';
  let ud = [], ua = [];
  const flush = () => {
    for (let r = 0; r < Math.max(ud.length, ua.length); r++) html += row(ud[r] || null, ua[r] || null, null);
    ud = []; ua = [];
  };
  for (const p of pairs) {
    if (p.words) { flush(); html += row(dels[p.del], adds[p.add], p.words); }
    else if (p.del != null) ud.push(dels[p.del]);
    else ua.push(adds[p.add]);
  }
  flush();
  return `<div class="sp-diff-chunk">${html}</div>`;
}

function _segmentsOf(rows, start) {
  const segs = [];
  let a = start ? start.a ?? null : 1, b = start ? start.b ?? null : 1;
  const next = n => (n == null ? null : n + 1);
  for (const r of rows) {
    const last = segs[segs.length - 1];
    const text = String(r.text ?? '');
    if (r.op === 'eq') {
      const row = { text, a, b };
      a = next(a); b = next(b);
      if (last && last.kind === 'eq') last.rows.push(row); else segs.push({ kind: 'eq', rows: [row] });
    } else if (r.op === 'del' || r.op === 'add') {
      const chg = last && last.kind === 'chg' ? last : (segs.push({ kind: 'chg', dels: [], adds: [] }), segs[segs.length - 1]);
      if (r.op === 'del') { chg.dels.push({ text, a }); a = next(a); }
      else { chg.adds.push({ text, b }); b = next(b); }
    } else if (r.op === 'hunk') {
      a = r.a ?? null;
      b = r.b ?? null;
      segs.push({ kind: 'hunk', text });
    } else if (r.op === 'more') segs.push({ kind: 'more', count: r.count || 0 });
    else if (r.op === 'note') segs.push({ kind: 'note', text: r.text });
  }
  return segs;
}

/**
 * HTML for diff rows (lineDiff shape plus hunk / note rows).
 * opts: label, context (Infinity = all), header (default true), className,
 * empty, eol, truncated, start ({a, b}, default 1/1; null unknown), numbers (false = none).
 */
export function diffRowsHtml(rows, opts = {}) {
  return _build(rows, opts).html;
}

function _build(rows, opts) {
  const { label = '', context = CONTEXT, header = true, className = '',
          empty = '(no differences)' } = opts;
  const truncatedIn = !!(opts.truncated ?? rows.truncated);
  const eol = opts.eol ?? rows.eol ?? null;
  const segs = _segmentsOf(rows, opts.start);
  const ctx = { num: opts.numbers !== false, budget: wordBudget() };
  const changed = segs.some(s => s.kind === 'chg');
  let nDel = 0, nAdd = 0;
  segs.forEach(s => { if (s.kind === 'chg') { nDel += s.dels.length; nAdd += s.adds.length; } });
  let shown = 0, folded = 0, cut = false;
  const body = [];
  const rowsHtml = list => list.map(r => _eqRow(r, ctx)).join('');
  const tooLarge = () => { cut = true; body.push(`<div class="sp-diff-more">Diff too large: showing the first ${shown} lines.</div>`); };
  segs.forEach((s, idx) => {
    if (cut) return;
    if (s.kind === 'chg') {
      const room = Math.max(1, MAX_SHOWN - shown);
      const clip = Math.max(s.dels.length, s.adds.length) > room;
      const dels = clip ? s.dels.slice(0, room) : s.dels, adds = clip ? s.adds.slice(0, room) : s.adds;
      shown += Math.max(dels.length, adds.length);
      body.push(_changeHtml(dels, adds, ctx));
      if (clip) { tooLarge(); return; }
    } else if (s.kind === 'hunk') body.push(`<div class="sp-diff-hunk">${_esc(s.text)}</div>`);
    else if (s.kind === 'note') body.push(`<div class="sp-diff-note">${_esc(s.text)}</div>`);
    else if (s.kind === 'more') {
      body.push(`<div class="sp-diff-more">… ${s.count} more line${s.count === 1 ? '' : 's'} not compared</div>`);
    } else {
      const prevChg = idx > 0 && segs[idx - 1].kind === 'chg';
      const nextChg = idx < segs.length - 1 && segs[idx + 1].kind === 'chg';
      const list = s.rows;
      const head = prevChg ? Math.min(context, list.length) : 0;
      const tail = nextChg ? Math.min(context, list.length - head) : 0;
      const hide = list.length - head - tail;
      if (!changed || hide <= 1 || context === Infinity) {
        if (changed) { shown += list.length; body.push(`<div class="sp-diff-chunk">${rowsHtml(list)}</div>`); }
        if (shown > MAX_SHOWN && idx < segs.length - 1) tooLarge();
        return;
      }
      if (head) body.push(`<div class="sp-diff-chunk">${rowsHtml(list.slice(0, head))}</div>`);
      const mid = list.slice(head, list.length - tail);
      const what = `${hide} unchanged line${hide === 1 ? '' : 's'}`;
      if (folded + hide <= MAX_FOLDED) {
        folded += hide;
        body.push(`<div class="sp-diff-fold"><button type="button" class="sp-diff-expand" aria-expanded="false">⋯ ${what}</button>`
          + `<div class="sp-diff-chunk" hidden>${rowsHtml(mid)}</div></div>`);
      } else body.push(`<div class="sp-diff-fold"><span class="sp-diff-expand">⋯ ${what}</span></div>`);
      shown += head + tail;
      if (tail) body.push(`<div class="sp-diff-chunk">${rowsHtml(list.slice(list.length - tail))}</div>`);
    }
    if (shown > MAX_SHOWN && idx < segs.length - 1) tooLarge();
  });
  const truncated = truncatedIn || cut;
  const attrs = `class="sp-diff${className ? ' ' + _esc(className) : ''}" role="group" data-layout="${_layoutPref()}"`
    + (label ? ` aria-label="${_esc(label)}"` : '') + (truncated ? ' data-truncated="1"' : '');
  if (!changed && !eol) {
    return { html: `<div ${attrs}><div class="sp-diff-empty">${_esc(empty)}</div></div>`, truncated };
  }
  if (eol) body.push(`<div class="sp-diff-note">Newline at the end ${eol === 'added' ? 'added' : 'removed'}.</div>`);
  const head = header && changed
    ? `<div class="sp-diff-head"><span class="sp-diff-stat"><span class="sp-diff-stat-del">−${nDel}</span> <span class="sp-diff-stat-add">+${nAdd}</span></span>`
      + `<button type="button" class="sp-diff-layout" aria-pressed="${_layoutPref() === 'inline'}" title="Show the diff inline instead of side by side">Inline</button></div>`
    : '';
  return { html: `<div ${attrs}>${head}<div class="sp-diff-body">${body.join('')}</div></div>`, truncated };
}

/** HTML diff of two texts (see diffRowsHtml for opts). */
export function diffHtml(before, after, opts = {}) {
  return diffRowsHtml(lineDiff(before, after), opts);
}

function _element(html) {
  const t = document.createElement('template');
  t.innerHTML = html;
  return t.content.firstElementChild;
}

/** Element for diff rows (see diffRowsHtml). */
export function renderDiffRows(rows, opts = {}) {
  return _element(diffRowsHtml(rows, opts));
}

export function renderLineDiff(before, after, opts = {}) {
  return _element(diffHtml(before, after, opts));
}

if (typeof document !== 'undefined' && typeof window !== 'undefined' && !window.__outisDiffUi) {
  window.__outisDiffUi = true;
  document.addEventListener('click', (e) => {
    const t = e.target instanceof Element ? e.target : null;
    const expand = t && t.closest('button.sp-diff-expand');
    if (expand) {
      const fold = expand.closest('.sp-diff-fold');
      const rows = fold && fold.querySelector('.sp-diff-chunk[hidden]');
      if (rows) {
        rows.hidden = false;
        fold.replaceWith(rows);
        const first = rows.querySelector('.sp-diff-c');
        if (first) { first.tabIndex = -1; first.focus({ preventScroll: true }); }
      }
      return;
    }
    const toggle = t && t.closest('button.sp-diff-layout');
    if (toggle) {
      const box = toggle.closest('.sp-diff');
      if (!box) return;
      const next = box.dataset.layout === 'inline' ? 'auto' : 'inline';
      box.dataset.layout = next;
      toggle.setAttribute('aria-pressed', String(next === 'inline'));
      Storage.set(LAYOUT_KEY, next);
    }
  });
}
