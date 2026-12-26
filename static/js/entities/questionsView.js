import { questionCard, questionGroup } from './questions.js';
import { apiJson } from '../ui/boot/http.js';
import { renderEmpty, renderError, renderLoading } from '../ui/widgets/panelStates.js';
import { laterLine } from '../notify/decisionRow.js';
import { subscribe, debounce } from '../ui/live.js';

const FRESH_MS = 3000;
const TYPING_RETRY_MS = 1500;
const EMPTY = 'No questions. When Outis is not sure about a memory, it asks here.';

const _views = new Set();
const _countFns = new Set();
let _rows = null;
let _at = 0;
let _loading = null;

/** One question of a Questions list: the card, dimmed with its back time while put off. */
export function listedQuestion(x, source, opts = {}) {
  const card = questionCard(x, { ...opts, onOpen: (link) => import('../notify/needsYou.js').then(m => m.openItem(link, source)) });
  if (x.later_until && x.later_until * 1000 > Date.now()) {
    card.classList.add('entity-q-later');
    card.appendChild(laterLine(x.later_until));
  }
  return card;
}

async function _load(force = false) {
  if (!force && _rows && Date.now() - _at < FRESH_MS) return _rows;
  if (!_loading) {
    _loading = apiJson('/api/items/questions', { fallback: 'Could not load the questions' }).then((d) => {
      _rows = d.questions || [];
      _at = Date.now();
      for (const fn of _countFns) { try { fn(_rows); } catch (_) { /* that window is gone */ } }
      return _rows;
    }).finally(() => { _loading = null; });
  }
  return _loading;
}

const _of = (rows, type) => (rows || []).filter(q => q.item?.type === type);

/** Waiting questions about `type` ("memory" | "wiki"); null = not loaded yet. */
export function questionCount(type) { return _rows ? _of(_rows, type).length : null; }

/** The waiting questions about `type`, newest first. */
export async function itemQuestions(type) { return _of(await _load(), type); }

/** fn(rows) after every load; loads now. Returns the remover. */
export function onQuestionCount(fn) {
  _countFns.add(fn);
  _load().catch(() => { /* the count stays away */ });
  return () => _countFns.delete(fn);
}

function _typing(host) {
  const a = document.activeElement;
  return !!(a && host.contains(a) && a.matches('textarea, input') && a.value);
}

function _draw(view) {
  const { host, type } = view;
  if (_typing(host)) { clearTimeout(view.timer); view.timer = setTimeout(() => { if (_views.has(view)) _draw(view); }, TYPING_RETRY_MS); return; }
  const q = String(view.query?.() || '').toLowerCase();
  const rows = _of(_rows, type).filter(x => !q || `${x.name} ${x.question} ${x.quote}`.toLowerCase().includes(q));
  const box = document.createElement('div');
  box.className = 'entities-questions';
  box.setAttribute('role', 'list');
  if (!rows.length) {
    host.replaceChildren(box);
    renderEmpty(box, { icon: q ? 'search' : 'circle-help', text: q ? 'Nothing matches.' : EMPTY });
    return;
  }
  const groups = new Map();
  for (const x of rows) {
    const key = x.group?.id ? `g:${x.group.id}` : x.id;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(x);
  }
  const done = { onDone: () => refresh() };
  for (const qs of groups.values()) {
    const card = (x, opts) => listedQuestion(x, 'item_questions', { ...done, ...opts });
    if (qs.length === 1) { box.appendChild(card(qs[0])); continue; }
    const title = qs[0].group.title || qs[0].name;
    const group = questionGroup({ id: qs[0].group.id, title: `${title}: ${qs.length} things to check` });
    group.append(...qs.map(x => card(x, { compact: true })));
    box.appendChild(group);
  }
  host.replaceChildren(box);
}

/** Refetch; shown views redraw. */
export async function refresh() {
  try { await _load(true); } catch (_) { return; }
  for (const v of [..._views]) { if (v.host.isConnected) _draw(v); else _views.delete(v); }
}

/** Show the questions about `type` in `host`; `query()` = the window's search text. */
export async function mountItemQuestions(host, { type, query = null } = {}) {
  for (const v of [..._views]) if (v.host === host) _views.delete(v);
  const view = { host, type, query };
  _views.add(view);
  if (_rows) _draw(view); else renderLoading(host);
  try { await _load(); } catch (error) {
    if (_views.has(view) && !_rows) renderError(host, { text: "Couldn't load the questions.", error, onRetry: () => mountItemQuestions(host, { type, query }) });
    return;
  }
  if (_views.has(view)) _draw(view);
}

export function unmountItemQuestions(host) {
  for (const v of [..._views]) if (v.host === host) { clearTimeout(v.timer); _views.delete(v); }
}

const _soon = debounce(() => { if (_views.size || _countFns.size) refresh(); }, 400);
subscribe('item_questions', _soon);

export default { mountItemQuestions, unmountItemQuestions, onQuestionCount, questionCount, itemQuestions, listedQuestion, refresh };
