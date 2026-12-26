const FIELDS = new Set(['path', 'folder', 'tag', 'kind', 'title']);

/** Terms of `q`: [{field, value, neg}]; unknown `x:` prefixes stay title words. */
export function parseQuery(q) {
  const out = [];
  const re = /(-?)(?:(\w+):)?(?:"([^"]*)"|(\S+))/g;
  let m;
  const text = String(q || '');
  while ((m = re.exec(text))) {
    let field = (m[2] || '').toLowerCase();
    let value = (m[3] ?? m[4] ?? '').toLowerCase();
    if (field && !FIELDS.has(field)) { value = `${field}:${value}`; field = ''; }
    if (!value) continue;
    out.push({ field: field || 'title', value, neg: m[1] === '-' });
  }
  return out;
}

function _hit(term, n) {
  const v = term.value;
  if (term.field === 'title') return String(n.title || '').toLowerCase().includes(v);
  if (term.field === 'path' || term.field === 'folder') {
    return String(n.path || '').toLowerCase().includes(v) || String(n.folder || '').toLowerCase().includes(v);
  }
  if (term.field === 'tag') {
    const want = v.replace(/^#/, '');
    return (n.tags || []).some(t => { const s = String(t).toLowerCase(); return s === want || s.startsWith(want + '/'); });
  }
  if (term.field === 'kind') {
    return [n.kind, n.type, n.group].some(x => String(x || '').toLowerCase() === v);
  }
  return false;
}

/** Does node `n` pass parsed `terms`? Empty query passes everything. */
export function matchQuery(terms, n) {
  for (const t of terms) if (_hit(t, n) === t.neg) return false;
  return true;
}

/** Index of the first group ({query}) node `n` matches, else -1. */
export function groupIndex(groups, n, parsed = null) {
  for (let i = 0; i < groups.length; i++) {
    const terms = parsed ? parsed[i] : parseQuery(groups[i].query);
    if (terms.length && matchQuery(terms, n)) return i;
  }
  return -1;
}

/**
 * Local graph around `focusId`: depth hops following outgoing (s -> t) and / or incoming
 * (t -> s) links; `siblings` false drops links between nodes at the same hop.
 */
export function localGraph(data, focusId, { depth = 1, incoming = true, outgoing = true, siblings = true } = {}) {
  const out = new Map(), inn = new Map();
  const add = (m, a, b) => { if (!m.has(a)) m.set(a, []); m.get(a).push(b); };
  for (const e of data.edges) { add(out, e.s, e.t); add(inn, e.t, e.s); }
  const level = new Map([[focusId, 0]]);
  let frontier = [focusId];
  for (let d = 1; d <= depth; d++) {
    const next = [];
    for (const id of frontier) {
      const near = [...(outgoing ? out.get(id) || [] : []), ...(incoming ? inn.get(id) || [] : [])];
      for (const n of near) if (!level.has(n)) { level.set(n, d); next.push(n); }
    }
    frontier = next;
  }
  const edges = data.edges.filter((e) => {
    if (!level.has(e.s) || !level.has(e.t)) return false;
    return siblings || level.get(e.s) !== level.get(e.t);
  });
  return { nodes: data.nodes.filter(n => level.has(n.id)), edges, level };
}

/** Tags as nodes: `#tag` node per tag, linked to its pages. */
export function withTagNodes(data) {
  const tags = new Map();
  for (const n of data.nodes) for (const t of n.tags || []) {
    if (!tags.has(t)) tags.set(t, []);
    tags.get(t).push(n.id);
  }
  if (!tags.size) return data;
  const nodes = [...data.nodes];
  const edges = [...data.edges];
  for (const [t, ids] of tags) {
    const id = 'tag:' + t;
    nodes.push({ id, title: '#' + t, kind: 'tag', type: 'tag', path: '', folder: '', tags: [t], degree: ids.length });
    for (const s of ids) edges.push({ s, t: id, tag: true });
  }
  return { ...data, nodes, edges };
}
