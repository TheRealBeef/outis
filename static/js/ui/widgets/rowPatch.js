/**
 * Draw `rows` (HTML strings, one element each) into `list`. Returns true when only a changed range was
 * replaced; false when the list was rebuilt (first draw, foreign content, empty rows).
 */
export function patchRows(list, rows) {
  const old = list._patchRows;
  if (!old || !rows.length || list.children.length !== old.length) {
    list.innerHTML = rows.join('');
    list._patchRows = rows.length && list.children.length === rows.length ? rows : null;
    return false;
  }
  let a = 0;
  while (a < old.length && a < rows.length && old[a] === rows[a]) a++;
  if (a === old.length && a === rows.length) return true;
  let b = 0;
  while (b < old.length - a && b < rows.length - a && old[old.length - 1 - b] === rows[rows.length - 1 - b]) b++;
  const kids = [...list.children];
  for (let i = a; i < old.length - b; i++) kids[i].remove();
  const html = rows.slice(a, rows.length - b).join('');
  if (html) {
    const before = kids[old.length - b] || null;
    if (before) before.insertAdjacentHTML('beforebegin', html);
    else list.insertAdjacentHTML('beforeend', html);
  }
  list._patchRows = list.children.length === rows.length ? rows : null;
  return true;
}

/** `list` now holds something else (empty state, search hits): next draw rebuilds. */
export function forgetRows(list) {
  if (list) list._patchRows = null;
}



function _keys(nodes, key) {
  const seen = new Map();
  return nodes.map((n) => {
    const k = n.nodeType === 1 ? key(n) : null;
    if (k == null || k === '') return null;
    const c = seen.get(k) || 0;
    seen.set(k, c + 1);
    return c ? `${k}#${c}` : k;
  });
}

function _reconcile(parent, next, key, settle) {
  const olds = [...parent.childNodes];
  const oKeys = _keys(olds, key);
  const byKey = new Map();
  const loose = [];
  olds.forEach((o, i) => { if (oKeys[i]) byKey.set(oKeys[i], o); else loose.push(o); });
  const nKeys = _keys(next, key);
  const put = next.map((n, i) => {
    let o = null;
    if (nKeys[i]) { o = byKey.get(nKeys[i]) || null; byKey.delete(nKeys[i]); }
    else {
      const j = loose.findIndex(x => x.nodeType === n.nodeType && x.nodeName === n.nodeName);
      if (j >= 0) o = loose.splice(j, 1)[0];
    }
    if (o && o.nodeType === n.nodeType && o.nodeName === n.nodeName) return settle(o, n);
    return settle(null, n);
  });
  const keep = new Set(put);
  let cur = parent.firstChild;
  for (const node of put) {
    while (cur && !keep.has(cur)) cur = cur.nextSibling;
    if (node === cur) cur = cur.nextSibling;
    else parent.insertBefore(node, cur);
  }
  for (const o of olds) if (!keep.has(o) && o.parentNode === parent) o.remove();
}

function _keepFocus(root, fn) {
  const a = typeof document !== 'undefined' ? document.activeElement : null;
  const had = !!a && a !== document.body && root.contains(a);
  fn();
  if (had && a.isConnected && document.activeElement !== a) { try { a.focus({ preventScroll: true }); } catch (_) { /* gone */ } }
}

/**
 * Patch `parent`'s children to the nodes `next` (built fresh, listeners on them). An old node stands in for
 * a new one when its key matches, its `_patchSig` equals the new one's and the HTML it was drawn with equals
 * the new node's (`onKeep(old, new)` then); `container(el)` nodes are kept and patched inside. Returns parent.
 */
export function patchKeyed(parent, next, { key = () => null, container = () => false, onKeep = null } = {}) {
  const mark = (n) => {
    if (n.nodeType !== 1) return;
    if (container(n)) { n.childNodes.forEach(mark); return; }
    n._patchHtml = n.outerHTML;
  };
  const settle = (o, n) => {
    if (o && n.nodeType !== 1) { if (o.textContent !== n.textContent) o.textContent = n.textContent; return o; }
    if (o && container(n)) {
      if (o.className !== n.className) o.className = n.className;
      _reconcile(o, [...n.childNodes], key, settle);
      return o;
    }
    if (o && (o._patchSig ?? null) === (n._patchSig ?? null) && o._patchHtml != null && o._patchHtml === n.outerHTML) {
      onKeep?.(o, n);
      return o;
    }
    mark(n);
    return n;
  };
  _keepFocus(parent, () => _reconcile(parent, [...next], key, settle));
  return parent;
}

function _syncAttrs(o, n) {
  for (const { name } of [...o.attributes]) if (!n.hasAttribute(name)) o.removeAttribute(name);
  for (const { name, value } of [...n.attributes]) if (o.getAttribute(name) !== value) o.setAttribute(name, value);
}

/**
 * Morph `el`'s children to `html` (no listeners on the nodes: delegated handlers). Equal nodes are kept,
 * changed ones get their attributes and children patched; keyed by `key(el)`.
 */
export function morphHtml(el, html, { key = () => null } = {}) {
  const tpl = document.createElement('template');
  tpl.innerHTML = html;
  const settle = (o, n) => {
    if (!o) return n;
    if (n.nodeType !== 1) { if (o.textContent !== n.textContent) o.textContent = n.textContent; return o; }
    if (o.outerHTML === n.outerHTML) return o;
    _syncAttrs(o, n);
    _reconcile(o, [...n.childNodes], key, settle);
    return o;
  };
  _keepFocus(el, () => _reconcile(el, [...tpl.content.childNodes], key, settle));
  return el;
}
export default { patchRows, forgetRows, patchKeyed, morphHtml };
