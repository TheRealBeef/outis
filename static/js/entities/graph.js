import { createGraphView, localGraph, localLinks, localLinksHtml, setLocalLinks } from '../ui/widgets/graphView.js';
import { renderLoading, renderError, renderEmpty } from '../ui/widgets/panelStates.js';
import { icon } from '../ui/widgets/icons.js';
import { kindSpec, relationTypesOnce } from './api.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';

const MAX_DEPTH = 3;
const MATCHES = 8;
const kindGroupLabel = k => (k === 'page' ? 'Wiki pages' : kindSpec(k)?.label || k);
const KIND_COLOR = {
  person: '--hl-function', org: '--accent-warm', page: '--hl-builtin', group: '--hl-keyword', place: '--green',
  service: '--hl-string', identity: '--color-accent', vehicle: '--red', device: '--hl-number', domain: '--hl-params', pet: '--color-blind-orange',
};
const ICON = {
  minus: icon('minus', { size: 11 }),
  plus: icon('plus', { size: 11 }),
  close: icon('x', { size: 10 }),
};

let _relLabels = {};
const _relText = (t) => _relLabels[t]?.out || String(t || 'related_to').replace(/_/g, ' ');
export function datesText(since, until) {
  return since && until ? `${since}–${until}` : since ? `since ${since}` : until ? `until ${until}` : '';
}
const _when = (e) => { const d = datesText(e.since, e.until); return d ? ` · ${d}${e.ended ? ' (ended)' : ''}` : ''; };

export async function loadEntityGraph() {
  relationTypesOnce().then((r) => { _relLabels = r.labels; }, () => {});
  return apiJson('/api/entities/graph', { fallback: 'Map failed' });
}

/**
 * Mount the map in `box`. opts: onOpenEntity(id), onOpenPage(node), focus, depth.
 * Returns {focus(id, depth), refresh(), destroy(), view(), currentView()}.
 */
export function mountEntityMap(box, opts = {}) {
  const f = { pages: true, orphans: true, shared: true, current: false, focus: opts.focus || '', depth: Math.min(MAX_DEPTH, Math.max(1, opts.depth || 1)) };
  let data = null;
  let view = null;
  let live = true;
  box.innerHTML = `
    <div class="lib-graph entities-map-graph">
      <div class="lib-graph-bar">
        <div class="lib-graph-find">
          <input type="search" class="memory-search-input lib-graph-search entities-map-search" placeholder="Find on map…" aria-label="Find on map" autocomplete="off" role="combobox" aria-expanded="false">
          <div class="lib-graph-matches" role="listbox" hidden></div>
        </div>
        <span class="lib-graph-focus doclib-chip active" hidden><span class="lib-graph-focus-name"></span>
          <button type="button" class="lib-graph-unfocus" title="Show the whole map" aria-label="Clear focus">${ICON.close}</button></span>
        <span class="lib-graph-depth disabled" title="Links away from the focused entity">
          <button type="button" class="memory-toolbar-btn" data-depth="-1" aria-label="Less depth">${ICON.minus}</button>
          <span class="lib-graph-depth-label">Depth <span class="lib-graph-depth-n">1</span></span>
          <button type="button" class="memory-toolbar-btn" data-depth="1" aria-label="More depth">${ICON.plus}</button>
        </span>
        <span class="lib-graph-local" hidden></span>
        <span class="memory-count lib-graph-count"></span>
      </div>
      <div class="lib-graph-chips lib-graph-toggles">
        <button type="button" class="doclib-chip lib-graph-chip" data-toggle="pages" title="Wiki pages that mention or link an entity">Wiki pages</button>
        <button type="button" class="doclib-chip lib-graph-chip" data-toggle="orphans" title="Entities with no relations">Orphans</button>
        <button type="button" class="doclib-chip lib-graph-chip" data-toggle="shared" title="Dashed links: entities that share a phone, email, address or domain (worked out, not saved)">Shared details</button>
        <button type="button" class="doclib-chip lib-graph-chip" data-toggle="current" title="Hide relations that have ended (on: current only, off: all time)">Current only</button>
      </div>
      <div class="lib-graph-host vault-graph-host entities-map-host"></div>
    </div>`;
  const host = box.querySelector('.entities-map-host');
  const input = box.querySelector('.entities-map-search');
  const list = box.querySelector('.lib-graph-matches');

  function currentView() {
    if (!data) return { nodes: [], edges: [] };
    let nodes = data.nodes.filter(n => f.pages || n.kind !== 'page' || n.id === f.focus);
    let ids = new Set(nodes.map(n => n.id));
    let edges = data.edges.filter(e => ids.has(e.s) && ids.has(e.t)
      && (f.shared || !e.derived) && (!f.current || !e.ended));
    if (!f.orphans && !f.focus) {
      const linked = new Set();
      for (const e of edges) { linked.add(e.s); linked.add(e.t); }
      nodes = nodes.filter(n => linked.has(n.id));
      ids = new Set(nodes.map(n => n.id));
      edges = edges.filter(e => ids.has(e.s) && ids.has(e.t));
    }
    const sub = { nodes, edges };
    return f.focus && ids.has(f.focus) ? localGraph(sub, f.focus, { depth: f.depth, ...localLinks() }) : sub;
  }

  function sync() {
    box.querySelectorAll('[data-toggle]').forEach((b) => {
      const on = !!f[b.dataset.toggle];
      b.classList.toggle('active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    const node = f.focus && data?.nodes.find(n => n.id === f.focus);
    const chip = box.querySelector('.lib-graph-focus');
    chip.hidden = !node;
    if (node) chip.querySelector('.lib-graph-focus-name').textContent = node.title;
    const local = box.querySelector('.lib-graph-local');
    local.hidden = !node;
    if (node) local.innerHTML = localLinksHtml();
    const depth = box.querySelector('.lib-graph-depth');
    depth.classList.toggle('disabled', !node);
    depth.querySelector('.lib-graph-depth-n').textContent = String(f.depth);
    depth.querySelector('[data-depth="-1"]').disabled = !node || f.depth <= 1;
    depth.querySelector('[data-depth="1"]').disabled = !node || f.depth >= MAX_DEPTH;
  }

  function draw() {
    if (!live || !data) return;
    if (f.focus && !data.nodes.some(n => n.id === f.focus)) f.focus = '';
    sync();
    view?.destroy();
    view = null;
    const sub = currentView();
    const entities = data.nodes.filter(n => n.kind !== 'page').length;
    box.querySelector('.lib-graph-count').textContent =
      `${sub.nodes.length} of ${data.total} node${data.total === 1 ? '' : 's'} · ${entities} entit${entities === 1 ? 'y' : 'ies'}${data.truncated ? ' (most linked)' : ''}`;
    if (!sub.nodes.length) {
      renderEmpty(host, { icon: entities ? 'search' : 'people', className: 'lib-graph-empty',
        text: entities ? 'Nothing on the map with these filters.' : 'No entities yet, so nothing to map.' });
      return;
    }
    view = createGraphView(host, sub, {
      key: f.focus ? 'entities-local' : 'entities',
      prefsKey: 'entities',
      viewsKey: 'entities',
      focusId: f.focus || undefined, pinFocus: !!f.focus,
      ariaLabel: `Entities map, ${sub.nodes.length} nodes`,
      groupOf: n => (n.kind === 'page' ? 'page' : n.kind),
      groupLabel: g => kindGroupLabel(g),
      groupColor: g => KIND_COLOR[g] || null,
      edgeStyle: e => e.style ?? (e.derived ? 3 : e.rel ? (e.ended ? 4 : 0) : e.linked ? 2 : 1),
      edgeStyles: data.edge_styles,
      edgeTip: (e, a, b) => (e.derived ? `${a.title} and ${b.title}: ${(e.details || [e.label]).join(', ')}${e.value ? ` (${e.value})` : ''}`
        : e.rel ? `${a.title} — ${_relText(e.rel)} → ${b.title}${_when(e)}${e.note ? ` (${e.note})` : ''}`
          : e.linked ? `${a.title} linked to ${b.title}` : `${a.title} mentions ${b.title}`),
      tip: n => ({ title: n.title, sub: n.kind === 'page' ? (n.folder || 'wiki page') : (kindSpec(n.kind)?.one || n.kind).toLowerCase() + (n.status === 'new' ? ', new' : '') }),
      onOpen: (n) => (n.kind === 'page' ? opts.onOpenPage?.(n) : opts.onOpenEntity?.(n.id)),
    });
    host._graph = view;
  }

  function matches(q) {
    const s = q.toLowerCase();
    if (!data || !s) return [];
    const score = (n) => { const t = n.title.toLowerCase(); return t === s ? 0 : t.startsWith(s) ? 1 : t.includes(s) ? 2 : 9; };
    return data.nodes.map(n => [score(n) + (n.kind === 'page' ? 0.5 : 0), n]).filter(([sc]) => sc < 9)
      .sort((a, b) => a[0] - b[0] || b[1].degree - a[1].degree).slice(0, MATCHES).map(([, n]) => n);
  }

  function renderMatches() {
    const found = matches(input.value.trim());
    list.innerHTML = found.map((n, i) => `<button type="button" class="lib-graph-match${i === 0 ? ' active' : ''}" data-id="${_esc(n.id)}" role="option">
        <span class="lib-graph-match-title">${_esc(n.title)}</span><span class="lib-graph-match-path">${_esc(kindGroupLabel(n.kind))}</span></button>`).join('');
    list.hidden = !found.length;
    input.setAttribute('aria-expanded', list.hidden ? 'false' : 'true');
  }

  function closeMatches() { list.hidden = true; input.setAttribute('aria-expanded', 'false'); }

  box.addEventListener('click', (e) => {
    const t = e.target.closest('button');
    if (!t || !box.contains(t) || t.closest('.graph-view-ctl, .graph-view-panel, .graph-view-legend, .graph-view-time, .lib-empty')) return;
    if (t.dataset.gvLocal) setLocalLinks({ [t.dataset.gvLocal]: t.getAttribute('aria-pressed') !== 'true' });
    else if (t.dataset.toggle) f[t.dataset.toggle] = !f[t.dataset.toggle];
    else if (t.dataset.depth) f.depth = clamp(f.depth + Number(t.dataset.depth), 1, MAX_DEPTH);
    else if (t.classList.contains('lib-graph-unfocus')) f.focus = '';
    else if (t.classList.contains('lib-graph-match')) {
      input.value = '';
      closeMatches();
      f.focus = t.dataset.id;
    } else return;
    draw();
  });
  input.addEventListener('input', () => {
    renderMatches();
    view?.search(input.value);
  });
  input.addEventListener('keydown', (e) => {
    const items = [...list.querySelectorAll('.lib-graph-match')];
    const cur = items.findIndex(b => b.classList.contains('active'));
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!items.length) return;
      e.preventDefault();
      const next = (cur + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items.forEach((b, i) => b.classList.toggle('active', i === next));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      items[cur >= 0 ? cur : 0]?.click();
    } else if (e.key === 'Escape' && !list.hidden) {
      e.stopPropagation();
      closeMatches();
    }
  });
  input.addEventListener('blur', () => setTimeout(closeMatches, 150));

  async function refresh() {
    if (!view) renderLoading(host, 'Loading map…');
    try { data = await loadEntityGraph(); } catch (err) {
      if (live) renderError(host, { text: "Couldn't load the map.", error: err, className: 'lib-graph-empty', onRetry: refresh });
      return;
    }
    draw();
  }
  refresh();

  return {
    focus(id, depth) { f.focus = id || ''; if (depth) f.depth = Math.min(MAX_DEPTH, Math.max(1, depth)); draw(); },
    select(id) { view?.select(id); },
    refresh,
    currentView,
    view: () => view,
    destroy() { live = false; view?.destroy(); view = null; box.innerHTML = ''; },
  };
}

export default { mountEntityMap, loadEntityGraph };
