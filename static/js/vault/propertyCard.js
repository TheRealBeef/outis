import { relTime as sharedRelTime } from '../ui/widgets/relTime.js';
import { icon } from '../ui/widgets/icons.js';
import { localDay } from '../ui/widgets/fmtTime.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { el } from '../ui/widgets/dom.js';
import Storage from '../ui/boot/storage.js';

export const LEGACY_ENTITY_FM_KEY = 'odysseus';
const _legacyEntityMark = (fm) => fm[LEGACY_ENTITY_FM_KEY] === 'entity';
export const INTERNAL_FM_KEYS = ['id', LEGACY_ENTITY_FM_KEY, 'entity', 'reviewed_hash', 'source_hash'];
const INTERNAL = new Set(INTERNAL_FM_KEYS);
const ENTITY_FIELDS = [
  ['kind', 'Kind'], ['org', 'Org'], ['title', 'Title'], ['emails', 'Email'], ['phones', 'Phone'],
  ['birthday', 'Birthday'], ['address', 'Address'],
];
// Page review fields (server src/vault/stale.py); due = reviewed + review_every, never stored.
export const REVIEW_EVERY = ['week', 'month', 'year', 'never'];
const REVIEW_KEYS = ['reviewed', 'review_every', 'review', 'review_note', 'todo', 'expects'];
const KNOWN = new Set([
  'type', 'summary', 'tags', 'aliases', 'entities', 'related', 'status', 'source', 'source_url',
  'created', 'updated', 'session', 'trust', 'moc', ...ENTITY_FIELDS.map(f => f[0]),
  ...REVIEW_KEYS,
]);

const FOLD_KEY = 'outis.vault.pcardFolded';

export function isEntityFm(fm) {
  return String(fm?.type || '').toLowerCase() === 'entity' || _legacyEntityMark(fm || {});
}

// Special pages by path (server src/vault/library.py): user page and Rules page in Profile/, a project's page
// (folder note with `project:`). Their summary is the user's; Tidy never rewrites it.
export function specialPage(path, fm = null) {
  const p = String(path || '');
  if (/^Profile\/Rules\.md$/i.test(p)) return 'rules';
  if (/^Profile\/[^/]+\.md$/i.test(p)) return 'user page';
  return projectPage(p, fm) ? 'project' : '';
}

export function projectPage(path, fm) {
  const m = /(?:^|\/)([^/]+)\/([^/]+)\.md$/i.exec(String(path || ''));
  return !!(m && m[1] === m[2] && /^pj-[0-9a-f]{12}$/.test(String(fm?.project || '')));
}

export function skillPage(path) {
  return /^Skills\/[^/]+\.md$/i.test(String(path || '')) ? 'skill' : '';
}

/** Frontmatter key hidden from the user on this page (``path``: the page's, for special pages). */
export function hiddenFmKey(key, fm, path = '') {
  return INTERNAL.has(key) || (key === 'summary' && !isEntityFm(fm) && !specialPage(path, fm));
}

/** Source-view YAML without hidden keys (block values included). */
export function visibleFmText(text, fm, path = '') {
  const out = [];
  let skip = false;
  for (const line of String(text || '').split('\n')) {
    const m = /^([A-Za-z_][\w.-]*)\s*:/.exec(line);
    if (m) skip = hiddenFmKey(m[1], fm, path);
    else if (line && !/^[\s-]/.test(line)) skip = false;
    if (!skip) out.push(line);
  }
  return out.join('\n');
}

export const PROP_TYPES = [
  ['text', 'Text'], ['number', 'Number'], ['checkbox', 'Checkbox'], ['date', 'Date'],
  ['datetime', 'Date & time'], ['url', 'URL'], ['list', 'List'], ['tags', 'Tags'],
];
const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const DATETIME_RE = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$/;
const DATE_KEYS = new Set(['created', 'updated', 'follow_up']);

/** Input type for a frontmatter value (date / datetime only when the text looks ISO). */
export function propType(key, value) {
  if (typeof value === 'boolean') return 'checkbox';
  if (key === 'tags') return 'tags';
  if (Array.isArray(value) || key === 'aliases') return 'list';
  if (value && typeof value === 'object') return 'object';
  if (typeof value === 'number') return 'number';
  const s = value == null ? '' : String(value).trim();
  if (DATE_RE.test(s) || (!s && DATE_KEYS.has(key))) return 'date';
  if (DATETIME_RE.test(s)) return 'datetime';
  if (/^https?:\/\/\S+$/i.test(s)) return 'url';
  return 'text';
}

/** `<input type=datetime-local>` value of an ISO date-time, and the zone / fraction it keeps on save. */
export function datetimeParts(value) {
  const m = DATETIME_RE.exec(String(value || '').trim());
  if (!m) return { value: '', keep: '' };
  return { value: `${m[1]}T${m[2]}`, keep: (m[3] || '') + (m[4] || '') };
}

/** Stored value for an input's text under a type; `original` keeps a datetime's zone. */
export function propFromInput(type, raw, original) {
  if (type === 'checkbox') return !!raw;
  if (type === 'list' || type === 'tags') {
    const items = Array.isArray(raw) ? raw : String(raw || '').split(',');
    return items.map(s => String(s).trim()).map(s => (type === 'tags' ? s.replace(/^#/, '') : s)).filter(Boolean);
  }
  const s = String(raw ?? '');
  if (type === 'number') return s.trim() !== '' && !Number.isNaN(Number(s)) ? Number(s) : s;
  if (type === 'datetime') {
    return s ? s + datetimeParts(original).keep : '';
  }
  return s;
}

/** First plain paragraph of a page body, clipped (hover previews). */
export function bodyExcerpt(body, limit = 220) {
  const plain = String(body || '').replace(/^(```|~~~)[\s\S]*?^\1[^\n]*$/gm, '').replace(/<!--[\s\S]*?-->/g, '');
  for (const raw of plain.split(/\n\s*\n/)) {
    const para = raw.trim();
    if (!para || /^(#{1,6}\s|\||>\s*\[!)/.test(para) && !para.includes('\n')) continue;
    const text = para.replace(/!\[\[[^\]\n]*\]\]/g, '')
      .replace(/\[\[(?:[^\]|\n]+\|)?([^\]\n]+)\]\]/g, '$1')
      .replace(/^#{1,6}\s+/gm, '').replace(/^\s*[-*+]\s+(?:\[[ xX]\]\s+)?/gm, '')
      .replace(/[*_`]+/g, '').replace(/\s+/g, ' ').trim();
    if (!text) continue;
    if (text.length <= limit) return text;
    const cut = text.lastIndexOf(' ', limit);
    return text.slice(0, cut > limit / 2 ? cut : limit) + '…';
  }
  return '';
}

const ICON = {
  link: icon('link', { size: 11 }),
  warn: icon('triangle-alert', { size: 11 }),
};

function _plainKind(fm) {
  if (fm.moc === true || String(fm.moc).toLowerCase() === 'true') return 'map of contents';
  if (_isReference(fm)) return 'reference' + (fm.ref_kind ? ' · ' + String(fm.ref_kind) : '');
  return 'page';
}

const REFERENCE_FIELDS = [['product', 'Product'], ['model', 'Model'], ['version', 'Version'], ['date', 'Date'], ['pages', 'Pages']];
function _isReference(fm) { return String(fm?.kind || '').toLowerCase() === 'reference' && !!fm?.document; }

function _list(v) {
  if (v == null || v === '') return [];
  if (Array.isArray(v)) return v.map(x => (x && typeof x === 'object') ? JSON.stringify(x) : String(x)).filter(Boolean);
  return String(v).split(',').map(s => s.trim()).filter(Boolean);
}

function _text(v) {
  if (Array.isArray(v)) return v.join(', ');
  if (v && typeof v === 'object') return JSON.stringify(v);
  return v == null ? '' : String(v);
}

/** "[[Page|alias]]" / "Page" -> {target, label}. */
function _wiki(raw) {
  const s = String(raw || '').trim().replace(/^\[\[/, '').replace(/\]\]$/, '');
  const [left0, alias] = s.split('|');
  const left = left0.replace(/\\$/, '');
  return { target: left.trim(), label: (alias || left.split('#')[0] || left).trim() };
}

/** Relative time for ISO date; '' if unparsable. */
export function relTime(v, now = Date.now()) {
  if (!v) return '';
  if (Number.isNaN(Date.parse(String(v)))) return String(v);
  return sharedRelTime(String(v), now, { absolute: d => (/^\d{4}-\d{2}-\d{2}$/.test(String(v)) ? String(v) : localDay(d)) });
}

function _chip(cls, label, title, onClick) {
  const b = el(onClick ? 'button' : 'span', 'vault-pcard-chip ' + cls, label);
  if (onClick) {
    b.type = 'button';
    b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); onClick(b); });
  }
  if (title) b.title = title;
  return b;
}

function _markShared(chip, matches) {
  if (!Array.isArray(matches) || matches.length < 2) return chip;
  chip.classList.add('wikilink-ambiguous');
  chip.setAttribute('aria-haspopup', 'menu');
  chip.title = `${matches.length} pages have this name:\n` + matches.map(m => `${m.path} (${m.kind})`).join('\n');
  const count = el('span', 'wikilink-count');
  count.setAttribute('aria-hidden', 'true');
  count.dataset.count = String(matches.length);
  chip.appendChild(count);
  return chip;
}


/**
 * Card for `fm` frontmatter.
 * opts: {title, path, compact, onTag, onEntity, onLink, linkMatches,
 *        stale, staleOutside, checked, actions, collapsible, excerpt, untrusted, untrustedHint, caseTwins,
 *        absorbed: [{id, text, as_of}], onAbsorbedDelete(atom), onAbsorbedForget(atom)}
 */
export function buildPropertyCard(fm, opts = {}) {
  fm = fm || {};
  const card = el('div', 'vault-pcard' + (opts.compact ? ' vault-pcard-compact' : ''));
  const type = specialPage(opts.path, fm) || skillPage(opts.path)
    || String(fm.type || (_legacyEntityMark(fm) ? 'entity' : _plainKind(fm, opts.path)));
  card.dataset.type = type;

  const head = el('div', 'vault-pcard-head');
  head.appendChild(el('span', 'vault-pcard-type', type));
  if (opts.title) head.appendChild(el('span', 'vault-pcard-title', opts.title));
  else head.appendChild(el('span', 'vault-pcard-spacer'));
  if (fm.status) head.appendChild(el('span', 'vault-pcard-status', String(fm.status)));
  // Trust from page history (opts.untrusted) shows in the folded head too.
  if (opts.untrusted || String(fm.trust || '') === 'untrusted') {
    const w = el('span', 'vault-pcard-warn vault-pcard-untrusted');
    w.innerHTML = ICON.warn;
    w.appendChild(document.createTextNode(opts.untrusted ? 'untrusted' : 'outside content'));
    w.title = opts.untrustedHint || 'Written by the agent after it read outside content (web, email, files)';
    head.appendChild(w);
  }
  if (opts.stale) {
    const w = el('span', 'vault-pcard-warn vault-pcard-stale');
    w.innerHTML = ICON.warn;
    w.appendChild(document.createTextNode('review due since ' + opts.stale));
    w.title = opts.staleOutside
      ? 'Its review came due. It came from outside content: re-check it against its source.'
      : 'Its review came due. Re-check it, then mark it reviewed (a full Tidy re-checks it too).';
    head.appendChild(w);
  }
  const twins = Array.isArray(opts.caseTwins) ? opts.caseTwins : [];
  if (twins.length) {
    const w = el('span', 'vault-pcard-warn vault-pcard-casetwin');
    w.innerHTML = ICON.warn;
    w.appendChild(document.createTextNode('case twin'));
    w.title = `Also in the wiki, differing only by case: ${twins.join(', ')}. Obsidian on macOS / Windows and sync treat them as one file; merge them (write_wiki merge).`;
    head.appendChild(w);
  }
  if (opts.review?.state) {
    const st = opts.review.state === 'needs_more' ? 'needs more' : 'in review';
    const w = el('span', 'vault-pcard-status vault-pcard-reviewstate', st);
    w.title = opts.review.note || (opts.review.state === 'needs_more' ? 'The review found something missing' : 'A review is working on it');
    head.appendChild(w);
  }
  card.appendChild(head);
  if (opts.collapsible) {
    card.classList.add('vault-pcard-line');
    const toggle = el('button', 'vault-pcard-fold');
    toggle.type = 'button';
    toggle.appendChild(el('span', 'vault-pcard-fold-label', 'Page details'));
    const set = (folded) => {
      card.classList.toggle('vault-pcard-folded', folded);
      toggle.setAttribute('aria-expanded', String(!folded));
      toggle.title = folded ? 'Show page details' : 'Hide page details';
      toggle.setAttribute('aria-label', toggle.title);
    };
    let folded = Storage.getBool(FOLD_KEY, true);
    set(folded);
    toggle.addEventListener('click', (e) => {
      e.preventDefault();
      const next = !card.classList.contains('vault-pcard-folded');
      set(next);
      Storage.setBool(FOLD_KEY, next);
    });
    const tags = _list(fm.tags).map(t => t.replace(/^#/, ''));
    if (tags.length) {
      const t = el('span', 'vault-pcard-headtags', tags.slice(0, 2).map(x => '#' + x).join(' ') + (tags.length > 2 ? ` +${tags.length - 2}` : ''));
      t.title = tags.map(x => '#' + x).join(' ');
      head.appendChild(t);
    }
    head.prepend(toggle);
  }

  const blurb = hiddenFmKey('summary', fm, opts.path) ? String(opts.excerpt || '') : _text(fm.summary);
  if (blurb) card.appendChild(el('div', 'vault-pcard-summary', blurb));
  const aliases = _list(fm.aliases);
  if (aliases.length) card.appendChild(el('div', 'vault-pcard-aliases', 'Also: ' + aliases.join(', ')));

  const fields = ENTITY_FIELDS.filter(([k]) => _list(fm[k]).length);
  if (fields.length && (type === 'entity' || _legacyEntityMark(fm) || fields.some(([k]) => ['emails', 'phones', 'org'].includes(k)))) {
    const dl = el('dl', 'vault-pcard-fields');
    for (const [k, label] of fields) {
      dl.appendChild(el('dt', '', label));
      const dd = el('dd');
      _list(fm[k]).forEach((v, i) => {
        if (i) dd.appendChild(document.createTextNode(', '));
        if (k === 'emails') { const a = el('a', '', v); a.href = 'mailto:' + v; dd.appendChild(a); }
        else if (k === 'phones') { const a = el('a', '', v); a.href = 'tel:' + v.replace(/[^\d+]/g, ''); dd.appendChild(a); }
        else dd.appendChild(document.createTextNode(v));
      });
      dl.appendChild(dd);
    }
    card.appendChild(dl);
  }

  if (_isReference(fm)) {
    const ref = REFERENCE_FIELDS.filter(([k]) => _text(fm[k]));
    if (ref.length) {
      const dl = el('dl', 'vault-pcard-fields');
      for (const [k, label] of ref) { dl.appendChild(el('dt', '', label)); dl.appendChild(el('dd', '', _text(fm[k]))); }
      card.appendChild(dl);
    }
  }

  const tags = _list(fm.tags).map(t => t.replace(/^#/, ''));
  const ents = _list(fm.entities);
  if (tags.length || ents.length) {
    const row = el('div', 'vault-pcard-chips');
    for (const t of tags) row.appendChild(_chip('vault-pcard-tag', '#' + t, `Show pages tagged ${t}`, opts.onTag ? () => opts.onTag(t) : null));
    for (const e of ents) {
      const w = _wiki(e);
      row.appendChild(_markShared(_chip('vault-pcard-entity', w.label, `Open ${w.label}`, opts.onEntity ? (b) => opts.onEntity(w.target, b) : null),
        opts.linkMatches?.(w.target.split('#')[0])));
    }
    card.appendChild(row);
  }

  const related = _list(fm.related);
  if (related.length) {
    const row = el('div', 'vault-pcard-related');
    row.appendChild(el('span', 'vault-pcard-label', 'Related'));
    for (const r of related) {
      const w = _wiki(r);
      row.appendChild(_markShared(_chip('vault-pcard-pill', w.label, w.target, opts.onLink ? (b) => opts.onLink(w.target, b) : null),
        opts.linkMatches?.(w.target.split('#')[0])));
    }
    card.appendChild(row);
  }

  const meta = el('div', 'vault-pcard-meta');
  const add = (label, value, title) => {
    if (!value) return;
    const s = el('span', 'vault-pcard-metaitem', `${label} ${value}`);
    if (title) s.title = title;
    meta.appendChild(s);
  };
  add('Created', relTime(fm.created), fm.created ? String(fm.created) : '');
  if (fm.updated && String(fm.updated) !== String(fm.created || '')) add('Updated', relTime(fm.updated), String(fm.updated));
  if (opts.checked) add('Reviewed by you', String(opts.checked), 'You confirmed this text is still right; any later change to it drops the mark');
  const url = safeUrl(fm.source_url, { allow: WEB });
  if (fm.source || url) {
    const s = el('span', 'vault-pcard-metaitem vault-pcard-source');
    s.appendChild(document.createTextNode('Source ' + (fm.source ? String(fm.source) : '')));
    if (url) {
      const a = el('a', 'vault-pcard-srclink');
      a.href = url;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      a.title = url;
      a.innerHTML = ICON.link;
      a.appendChild(document.createTextNode(url.replace(/^https?:\/\//i, '').replace(/\/$/, '').slice(0, 48)));
      s.appendChild(a);
    }
    meta.appendChild(s);
  }
  if (meta.childNodes.length) card.appendChild(meta);
  if (opts.review?.tracked && !opts.compact) card.appendChild(_reviewBlock(fm, opts));
  if (!opts.compact && (opts.onReviewProp || fm.follow_up)) card.appendChild(_followUpRow(fm, opts.onReviewProp));
  const expects = _list(fm.expects);
  if (expects.length) {
    const row = el('div', 'vault-pcard-related vault-pcard-expects');
    row.appendChild(el('span', 'vault-pcard-label', 'Expects'));
    row.appendChild(el('span', 'vault-pcard-expects-text', expects.join(' · ')));
    row.title = 'What this area must contain (set by a wiki review; nightly filing and later reviews read it)';
    card.appendChild(row);
  }

  const refKeys = _isReference(fm) ? new Set(['ref_kind', 'document', ...REFERENCE_FIELDS.map(f => f[0])]) : new Set();
  const more = Object.keys(fm).filter(k => !KNOWN.has(k) && !INTERNAL.has(k) && !refKeys.has(k) && fm[k] !== '' && fm[k] != null);
  if (more.length && !opts.compact) {
    const det = el('details', 'vault-pcard-more');
    det.appendChild(el('summary', '', `More (${more.length})`));
    const dl = el('dl', 'vault-pcard-fields');
    for (const k of more) {
      dl.appendChild(el('dt', '', k));
      dl.appendChild(el('dd', '', _text(fm[k])));
    }
    det.appendChild(dl);
    card.appendChild(det);
  }

  const absorbed = Array.isArray(opts.absorbed) ? opts.absorbed : [];
  if (absorbed.length && !opts.compact) {
    const det = el('details', 'vault-pcard-more vault-pcard-absorbed');
    det.appendChild(el('summary', '', `Folded memories (${absorbed.length})`));
    for (const a of absorbed) {
      const row = el('div', 'vault-pcard-absorbed-row');
      row.dataset.id = a.id;
      row.appendChild(el('span', 'vault-pcard-absorbed-text', `${a.text}${a.as_of ? ` (as of ${a.as_of})` : ''}`));
      const bar = el('span', 'vault-pcard-actions');
      for (const [label, fn, title] of [
        ['Delete', opts.onAbsorbedDelete, 'Remove its line from this page (Undo)'],
        ['Forget', opts.onAbsorbedForget, 'Its line leaves the page and the page history; no Undo'],
      ]) {
        if (!fn) continue;
        const b = el('button', 'vault-pcard-action', label);
        b.type = 'button';
        b.title = title;
        b.addEventListener('click', (e) => { e.preventDefault(); e.stopPropagation(); fn(a, b); });
        bar.appendChild(b);
      }
      row.appendChild(bar);
      det.appendChild(row);
    }
    card.appendChild(det);
  }

function _followUpRow(fm, set) {
  const raw = String(fm.follow_up || '').trim();
  const day = /^\d{4}-\d{2}-\d{2}/.test(raw) ? raw.slice(0, 10) : '';
  const time = /T(\d{2}:\d{2})/.exec(raw)?.[1] || '';
  const line = el('div', 'vault-pcard-meta vault-pcard-followup');
  if (!set) {
    line.appendChild(el('span', 'vault-pcard-metaitem', `Follow up ${raw}`));
    return line;
  }
  const lab = el('label', 'vault-pcard-metaitem vault-pcard-every');
  lab.appendChild(document.createTextNode('Follow up '));
  const input = document.createElement('input');
  input.type = 'date';
  input.className = 'vault-pcard-followup-date';
  input.value = day;
  input.title = 'Automations with a "note follow-up" trigger run from this date';
  input.setAttribute('aria-label', 'Follow-up date');
  input.addEventListener('change', () => set('follow_up', input.value ? input.value + (time ? `T${time}` : '') : null));
  lab.appendChild(input);
  line.appendChild(lab);
  if (time) line.appendChild(el('span', 'vault-pcard-metaitem', time));
  if (day) {
    const clear = el('button', 'vault-pcard-action vault-pcard-followup-clear', 'Clear');
    clear.type = 'button';
    clear.setAttribute('aria-label', 'Clear the follow-up date');
    clear.addEventListener('click', (e) => { e.preventDefault(); set('follow_up', null); });
    line.appendChild(clear);
  }
  return line;
}

function _reviewBlock(fm, opts) {
  const r = opts.review || {};
  const box = el('div', 'vault-pcard-review');
  const line = el('div', 'vault-pcard-meta vault-pcard-reviewline');
  line.appendChild(el('span', 'vault-pcard-metaitem', r.reviewed ? `Reviewed ${r.reviewed}` : 'Not reviewed'));
  const set = opts.onReviewProp;
  if (set) {
    const lab = el('label', 'vault-pcard-metaitem vault-pcard-every');
    lab.appendChild(document.createTextNode('every '));
    const sel = document.createElement('select');
    sel.className = 'vault-pcard-every-select';
    sel.setAttribute('aria-label', 'Review rhythm');
    const cur = REVIEW_EVERY.includes(String(fm.review_every || '')) ? String(fm.review_every) : '';
    for (const v of ['', ...REVIEW_EVERY]) {
      const o = document.createElement('option');
      o.value = v;
      o.textContent = v || (r.reviewed ? 'default' : '-');
      if (v === cur) o.selected = true;
      sel.appendChild(o);
    }
    sel.addEventListener('change', () => set('review_every', sel.value || null));
    lab.appendChild(sel);
    line.appendChild(lab);
  } else if (r.every) line.appendChild(el('span', 'vault-pcard-metaitem', `every ${r.every}`));
  if (r.reviewed) line.appendChild(el('span', 'vault-pcard-metaitem vault-pcard-due' + (r.overdue ? ' vault-pcard-overdue' : ''),
    r.due ? `due ${r.due}` : 'never due'));
  if (r.state === 'needs_more' && r.note) line.appendChild(el('span', 'vault-pcard-metaitem', `needs: ${r.note}`));
  box.appendChild(line);
  const items = Array.isArray(fm.todo) ? fm.todo.map(x => String(x).trim()).filter(Boolean)
    : (String(fm.todo || '').trim() ? [String(fm.todo).trim()] : []);
  if (!items.length && !set) return box;
  const list = el('ul', 'vault-pcard-todo');
  list.setAttribute('aria-label', 'Page tasks');
  const save = (next) => set && set('todo', next.length ? next : null);
  items.forEach((text, i) => {
    const li = el('li', 'vault-pcard-todo-item');
    if (set) {
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.className = 'vault-pcard-todo-done';
      cb.title = 'Done: removes it (the page history keeps it)';
      cb.setAttribute('aria-label', `Done: ${text}`);
      cb.addEventListener('change', () => save(items.filter((_, k) => k !== i)));
      li.appendChild(cb);
    }
    li.appendChild(el('span', 'vault-pcard-todo-text', text));
    if (set) {
      const x = el('button', 'vault-pcard-action vault-pcard-todo-remove', 'Remove');
      x.type = 'button';
      x.setAttribute('aria-label', `Remove: ${text}`);
      x.addEventListener('click', (e) => { e.preventDefault(); save(items.filter((_, k) => k !== i)); });
      li.appendChild(x);
    }
    list.appendChild(li);
  });
  if (set) {
    const li = el('li', 'vault-pcard-todo-add');
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'vault-pcard-todo-input';
    input.placeholder = 'Add a task for this page';
    input.maxLength = 160;
    input.setAttribute('aria-label', 'Add a task for this page');
    const add = () => { const v = input.value.trim(); if (v) save([...items, v]); };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
    const b = el('button', 'vault-pcard-action vault-pcard-todo-addbtn', 'Add');
    b.type = 'button';
    b.addEventListener('click', (e) => { e.preventDefault(); add(); });
    li.append(input, b);
    list.appendChild(li);
  }
  box.appendChild(list);
  return box;
}

  const pid = type === 'project' ? String(fm.project || '') : '';
  const actions = [...(opts.actions || [])];
  if (/^pj-[0-9a-f]{12}$/.test(pid)) {
    actions.unshift({ label: 'Open project', cls: 'vault-pcard-project', title: 'Open this project (overview, plan, chats)',
      onClick: () => {
        const h = `#open=projects&id=${pid}&tab=overview`;
        if (window.location.hash === h) window.dispatchEvent(new HashChangeEvent('hashchange'));
        else window.location.hash = h;
      } });
  }
  if (/^pj-[0-9a-f]{12}$/.test(pid)) card.appendChild(_planLine(pid));
  if (actions.length) {
    const bar = el('div', 'vault-pcard-actions');
    for (const a of actions) {
      const b = el('button', 'vault-pcard-action ' + (a.cls || ''), a.label);
      b.type = 'button';
      if (a.pressed != null) b.setAttribute('aria-pressed', String(!!a.pressed));
      if (a.title) b.title = a.title;
      b.addEventListener('click', (e) => { e.preventDefault(); a.onClick?.(b); });
      bar.appendChild(b);
    }
    card.appendChild(bar);
  }
  return card;
}

function _planLine(pid) {
  const line = el('div', 'vault-pcard-plan');
  line.hidden = true;
  fetch(`/api/projects/${pid}/lead`, { credentials: 'same-origin' }).then(r => (r.ok ? r.json() : null)).then((v) => {
    if (!v) return;
    const lead = v.plan && (v.plan.steps || []).length ? v.plan : null;
    const cp = (v.plans || [])[0];
    const sum = lead && v.run
      ? { title: lead.title, done: lead.steps.filter(x => x.done).length, total: lead.steps.length, where: '' }
      : (cp ? { title: cp.plan.title || 'Plan', done: cp.plan.done, total: cp.plan.total, where: cp.chat } : null);
    if (!sum) return;
    line.replaceChildren(el('span', '', `Plan${sum.where ? ` (${sum.where})` : ''}: ${sum.title || 'Plan'} · ${sum.done}/${sum.total} done`));
    const go = el('button', 'vault-pcard-action vault-pcard-plan-open', 'Open Plan tab');
    go.type = 'button';
    go.addEventListener('click', (e) => {
      e.preventDefault();
      const h = `#open=projects&id=${pid}&tab=plan`;
      if (window.location.hash === h) window.dispatchEvent(new HashChangeEvent('hashchange'));
      else window.location.hash = h;
    });
    line.appendChild(go);
    line.hidden = false;
  }).catch(() => {});
  return line;
}

export default { buildPropertyCard, relTime, hiddenFmKey, visibleFmText, bodyExcerpt, specialPage };
