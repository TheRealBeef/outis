import { apiJson } from '../ui/boot/http.js';
import { createGraphView, neighbourhood, localGraph, localLinks } from '../ui/widgets/graphView.js';

const API = '/api/vault';
let _data = null;
let _dataAt = 0;

export async function loadGraph(force = false) {
  if (!force && _data && Date.now() - _dataAt < 10000) return _data;
  _data = await apiJson(API + '/graph', { fallback: 'Graph failed' });
  _dataAt = Date.now();
  return _data;
}

export { neighbourhood };

/** Local graph with the browser's In / Out / Between toggles. */
export function localView(data, focusId, depth = 1) {
  return localGraph(data, focusId, { depth, ...localLinks() });
}

const WIKI_KIND_GROUPS = { unresolved: '~unresolved', entity: '~entity' };

/** Wiki node group: top folder; unresolved / entity pages apart. */
export function wikiGroup(n) {
  return WIKI_KIND_GROUPS[n.kind] || (n.folder || '').split('/')[0] || '~root';
}

function _groupLabel(g) {
  return { '~unresolved': 'No page yet', '~entity': 'Entities', '~root': 'Wiki root' }[g] || g;
}

function _groupColor(g) {
  return { '~unresolved': '--color-muted', '~entity': '--accent-warm' }[g] || null;
}

/** Draw `data` into `host` (shared graphView). opts: focusId, onOpen, key, compact, selectedId. */
export function renderGraph(host, data, opts = {}) {
  const view = createGraphView(host, data, {
    key: opts.key || (opts.compact ? 'wiki-local' : 'wiki'),
    prefsKey: opts.prefsKey || 'wiki',
    compact: !!opts.compact,
    viewsKey: opts.compact ? '' : 'wiki',
    pinFocus: !!opts.focusId, glide: !!opts.glide,
    focusId: opts.focusId, selectedId: opts.selectedId, onOpen: opts.onOpen,
    ariaLabel: `Link graph, ${data.nodes.length} pages`,
    groupOf: wikiGroup, groupLabel: _groupLabel, groupColor: _groupColor,
    edgeStyle: e => (e.ambiguous ? 1 : e.linked ? 2 : 0),
    tip: n => ({
      title: n.title,
      sub: n.kind === 'unresolved' ? 'no page yet' : n.kind === 'entity' ? 'entity' : (n.folder || 'wiki root'),
    }),
  });
  return view;
}

/** Apply filters.  f.hidden folders left out; f.keep always passes. */
export function filterGraph(data, f) {
  const hidden = new Set(f.hidden || []);
  const top = (n) => (n.folder || '').split('/')[0];
  let nodes = data.nodes.filter(n => (f.keep && n.id === f.keep) || (
    (f.unresolved || n.kind !== 'unresolved')
    && (!hidden.size || !hidden.has(top(n)))
    && (f.archived || !n.archived)
    && (!f.folder || n.kind === 'unresolved' || n.folder === f.folder || n.folder.startsWith(f.folder + '/'))
    && (!f.tag || (n.tags || []).some(t => t === f.tag || t.startsWith(f.tag + '/')))));
  let ids = new Set(nodes.map(n => n.id));
  let edges = data.edges.filter(e => ids.has(e.s) && ids.has(e.t));
  if (!f.orphans) {
    const linked = new Set();
    for (const e of edges) { linked.add(e.s); linked.add(e.t); }
    nodes = nodes.filter(n => linked.has(n.id) || n.id === f.keep);
    ids = new Set(nodes.map(n => n.id));
    edges = edges.filter(e => ids.has(e.s) && ids.has(e.t));
  }
  if (f.unresolved && (f.tag || f.folder)) {
    const linked = new Set();
    for (const e of edges) { linked.add(e.s); linked.add(e.t); }
    nodes = nodes.filter(n => n.kind !== 'unresolved' || linked.has(n.id));
  }
  return { nodes, edges };
}

const vaultGraph = { loadGraph, neighbourhood, localView, renderGraph, filterGraph };
if (typeof window !== 'undefined') window.vaultGraph = vaultGraph;
export default vaultGraph;
