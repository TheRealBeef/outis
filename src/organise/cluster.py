"""Organise step 1, deterministic clustering. No model."""
from __future__ import annotations

import heapq
import math
import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from src import constants as C

Graph = List[Dict[int, float]]

LINES_LEGEND = ('cluster lines: id n=cards "name" f=folder:share t=top tags '
                'u=untrusted cards | sample titles | x=cluster:links')


@dataclass
class Cluster:
    id: str
    cards: List[str]
    name: str = ""


@dataclass
class ClusterResult:
    clusters: List[Cluster]
    cluster_of: Dict[str, str]
    cross_links: Dict[Tuple[str, str], int] = field(default_factory=dict)
    near_pairs: List[Tuple[str, str, float, str]] = field(default_factory=list)

    def by_id(self) -> Dict[str, Cluster]:
        return {c.id: c for c in self.clusters}


@dataclass
class _Card:
    id: str
    title: str
    tags: List[str]
    folder: str
    links: List[str]
    neighbours: Dict[str, float]
    embedding: Optional[List[float]]
    trusted: bool
    embedding_model: str = ""


def _get(card: Any, key: str, default: Any = None) -> Any:
    if isinstance(card, dict):
        return card.get(key, default)
    return getattr(card, key, default)


def _list(value: Any) -> List[Any]:
    if value is None or isinstance(value, (str, bytes)):
        return [value] if isinstance(value, str) and value else []
    try:
        return list(value)
    except TypeError:
        return []


def _neighbours(value: Any) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for n in _list(value):
        if isinstance(n, dict):
            nid, score = n.get("id"), n.get("score", n.get("similarity"))
        elif isinstance(n, (list, tuple)) and n:
            nid, score = n[0], (n[1] if len(n) > 1 else None)
        else:
            nid, score = n, None
        if nid is None or nid == "":
            continue
        try:
            s = float(score) if score is not None else C.ORGANISE_CLUSTER_MIN_SIMILARITY
        except (TypeError, ValueError):
            continue
        if math.isfinite(s):
            out[str(nid)] = max(out.get(str(nid), -1.0), s)
    return out


def _trusted(level: Any) -> bool:
    from src.vault import trust as vault_trust
    return vault_trust.is_trusted(level)


def _view(cards: Iterable[Any]) -> Dict[str, _Card]:
    out: Dict[str, _Card] = {}
    for card in cards:
        cid = _get(card, "id")
        if cid is None or cid == "" or str(cid) in out:
            continue
        cid = str(cid)
        emb = _get(card, "embedding")
        vec: Optional[List[float]] = None
        if emb is not None:
            try:
                vec = [float(x) for x in emb]
            except (TypeError, ValueError):
                vec = None
        out[cid] = _Card(
            id=cid,
            title=" ".join(str(_get(card, "title", "") or "").split()),
            tags=[str(t).strip().lower() for t in _list(_get(card, "tags")) if str(t).strip()],
            folder=str(_get(card, "folder", "") or "").strip().strip("/"),
            links=[str(x) for x in _list(_get(card, "links_out")) + _list(_get(card, "links_in"))],
            neighbours=_neighbours(_get(card, "neighbours")),
            embedding=vec or None,
            trusted=_trusted(_get(card, "trust")),
            embedding_model=str(_get(card, "embedding_model", "") or ""),
        )
    return out


def _norm_title(title: str) -> str:
    from core.text_keys import title_key
    return title_key(title, punctuation=False)


def _embedding_pairs(ids: List[str], view: Dict[str, _Card], k: int, floor: float,
                     dup: float) -> Tuple[Dict[Tuple[int, int], float], List[Tuple[int, int, float]]]:
    """Top-k cosine neighbours per card; pairs >= dup are duplicate candidates."""
    import numpy as np

    dims = Counter(len(view[i].embedding) for i in ids if view[i].embedding)
    if not dims:
        return {}, []
    dim = min(d for d, n in dims.items() if n == max(dims.values()))
    rows = [n for n, i in enumerate(ids) if view[i].embedding and len(view[i].embedding) == dim]
    mat = np.asarray([view[ids[n]].embedding for n in rows], dtype=np.float64)
    norms = np.linalg.norm(mat, axis=1)
    keep = np.isfinite(norms) & (norms > 0)
    rows = [r for r, ok in zip(rows, keep) if ok]
    mat = (mat[keep] / norms[keep][:, None]).astype(np.float32)
    if len(rows) < 2:
        return {}, []
    from src.models.embeddings import calibrate
    model = Counter(view[ids[r]].embedding_model for r in rows).most_common(1)[0][0]
    edges: Dict[Tuple[int, int], float] = {}
    dups: List[Tuple[int, int, float]] = []
    kk = min(k, len(rows) - 1)
    block = 512
    for start in range(0, len(rows), block):
        sims = calibrate(mat[start:start + block] @ mat.T, model)
        for off in range(sims.shape[0]):
            a = start + off
            row = sims[off]
            row[a] = -2.0
            top = np.argpartition(-row, kk - 1)[:kk] if kk > 0 else []
            for b in sorted(int(x) for x in top):
                s = float(row[b])
                if s >= floor:
                    key = (min(rows[a], rows[b]), max(rows[a], rows[b]))
                    edges[key] = max(edges.get(key, 0.0), s)
                    if s >= dup:
                        dups.append((key[0], key[1], round(s, 4)))
    return edges, sorted(set(dups))


def _graph(ids: List[str], view: Dict[str, _Card]) -> Tuple[Graph, List[Tuple[int, int, float, str]]]:
    index = {cid: n for n, cid in enumerate(ids)}
    weights: Dict[Tuple[int, int], float] = defaultdict(float)
    sim, dups = _embedding_pairs(ids, view, C.ORGANISE_CLUSTER_NEIGHBOURS,
                                 C.ORGANISE_CLUSTER_MIN_SIMILARITY, C.ORGANISE_DUP_SIMILARITY)
    near: Dict[Tuple[int, int], Tuple[float, str]] = {(a, b): (s, "embedding") for a, b, s in dups}
    for cid in ids:
        a = index[cid]
        for nid, s in view[cid].neighbours.items():
            b = index.get(nid)
            if b is None or b == a:
                continue
            key = (min(a, b), max(a, b))
            if s >= C.ORGANISE_CLUSTER_MIN_SIMILARITY:
                sim[key] = max(sim.get(key, 0.0), s)
            if s >= C.ORGANISE_DUP_SIMILARITY and s > near.get(key, (-1.0, ""))[0]:
                near[key] = (round(s, 4), "embedding")
    for key, s in sim.items():
        weights[key] += s
    links = set()
    for cid in ids:
        a = index[cid]
        for lid in view[cid].links:
            b = index.get(lid)
            if b is not None and b != a:
                links.add((min(a, b), max(a, b)))
    for key in links:
        weights[key] += C.ORGANISE_CLUSTER_LINK_WEIGHT
    folders: Dict[str, List[int]] = defaultdict(list)
    for cid in ids:
        if view[cid].folder:
            folders[view[cid].folder].append(index[cid])
    folder_of = {n: f for f, members in folders.items() for n in members}
    for key in list(weights):
        if folder_of.get(key[0]) is not None and folder_of.get(key[0]) == folder_of.get(key[1]):
            weights[key] *= 1.0 + C.ORGANISE_CLUSTER_FOLDER_BOOST
    hops = max(1, C.ORGANISE_CLUSTER_NEIGHBOURS // 2)
    for members in folders.values():
        m = len(members)
        if m < 2:
            continue
        for i, a in enumerate(members):
            for h in range(1, min(hops, m - 1) + 1):
                b = members[(i + h) % m]
                weights[(min(a, b), max(a, b))] += C.ORGANISE_CLUSTER_FOLDER_WEIGHT
    by_title: Dict[str, List[int]] = defaultdict(list)
    for cid in ids:
        t = _norm_title(view[cid].title)
        if t:
            by_title[t].append(index[cid])
    for members in by_title.values():
        if len(members) > C.ORGANISE_DUP_TITLE_GROUP_MAX:
            continue
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                key = (min(a, b), max(a, b))
                prev = near.get(key)
                near[key] = (max(prev[0], 1.0) if prev else 1.0, "title" if not prev else "title+embedding")
    graph: Graph = [dict() for _ in ids]
    for (a, b), w in sorted(weights.items()):
        if w > 0:
            graph[a][b] = graph[a].get(b, 0.0) + w
            graph[b][a] = graph[b].get(a, 0.0) + w
    pairs = [(a, b, s, why) for (a, b), (s, why) in sorted(near.items())]
    return graph, pairs


def _degrees(graph: Graph) -> List[float]:
    return [sum(nb.values()) + nb.get(i, 0.0) for i, nb in enumerate(graph)]


def _one_level(graph: Graph, rng: random.Random, resolution: float) -> Tuple[List[int], bool]:
    n = len(graph)
    comm = list(range(n))
    k = _degrees(graph)
    m2 = sum(k)
    if m2 <= 0:
        return comm, False
    tot = list(k)
    order = list(range(n))
    rng.shuffle(order)
    improved = False
    for _ in range(100):
        moved = 0
        for i in order:
            ci = comm[i]
            links: Dict[int, float] = {}
            for j, w in graph[i].items():
                if j != i:
                    links[comm[j]] = links.get(comm[j], 0.0) + w
            tot[ci] -= k[i]
            best, best_gain = ci, links.get(ci, 0.0) - resolution * tot[ci] * k[i] / m2
            for c, w in links.items():
                gain = w - resolution * tot[c] * k[i] / m2
                if gain > best_gain + 1e-12:
                    best, best_gain = c, gain
            tot[best] += k[i]
            if best != ci:
                comm[i] = best
                moved += 1
        if not moved:
            break
        improved = True
    return comm, improved


def _louvain(graph: Graph, seed: int, resolution: float) -> List[List[int]]:
    """Communities of node indices, each sorted; list sorted by first node."""
    rng = random.Random(seed)
    members: List[List[int]] = [[i] for i in range(len(graph))]
    g = graph
    while True:
        comm, improved = _one_level(g, rng, resolution)
        if not improved:
            break
        labels = {c: n for n, c in enumerate(sorted(set(comm)))}
        nxt: List[List[int]] = [[] for _ in labels]
        for node, c in enumerate(comm):
            nxt[labels[c]].extend(members[node])
        agg: Graph = [dict() for _ in labels]
        for a, nb in enumerate(g):
            for b, w in nb.items():
                if b < a:
                    continue
                ca, cb = labels[comm[a]], labels[comm[b]]
                agg[ca][cb] = agg[ca].get(cb, 0.0) + w
                if ca != cb:
                    agg[cb][ca] = agg[cb].get(ca, 0.0) + w
        if len(agg) == len(g):
            break
        members, g = nxt, agg
    return sorted((sorted(m) for m in members), key=lambda m: m[0])


def _components(nodes: Sequence[int], graph: Graph) -> List[List[int]]:
    inside, seen, out = set(nodes), set(), []
    for start in sorted(nodes):
        if start in seen:
            continue
        stack, part = [start], []
        seen.add(start)
        while stack:
            a = stack.pop()
            part.append(a)
            for b in graph[a]:
                if b in inside and b not in seen:
                    seen.add(b)
                    stack.append(b)
        out.append(sorted(part))
    return out


def _subgraph(nodes: Sequence[int], graph: Graph) -> Tuple[Graph, List[int]]:
    local = {a: n for n, a in enumerate(nodes)}
    sub: Graph = [dict() for _ in nodes]
    for a in nodes:
        for b, w in graph[a].items():
            if b in local:
                sub[local[a]][local[b]] = w
    return sub, list(nodes)


def _walk_chunks(nodes: List[int], graph: Graph, size: int) -> List[List[int]]:
    """Cut unsplittable group: strongest-edge walk sliced into even chunks."""
    inside = set(nodes)
    strength = {a: sum(w for b, w in graph[a].items() if b in inside and b != a) for a in nodes}
    order: List[int] = []
    seen: set = set()
    for start in sorted(nodes, key=lambda a: (-strength[a], a)):
        if start in seen:
            continue
        frontier = [(0.0, start)]
        while frontier:
            _, a = heapq.heappop(frontier)
            if a in seen:
                continue
            seen.add(a)
            order.append(a)
            for b, w in graph[a].items():
                if b in inside and b not in seen:
                    heapq.heappush(frontier, (-w, b))
    parts = math.ceil(len(order) / size)
    step = math.ceil(len(order) / parts)
    return [sorted(order[i:i + step]) for i in range(0, len(order), step)]


def _split(nodes: List[int], graph: Graph, seed: int, resolution: float, size: int,
           depth: int = 0) -> List[List[int]]:
    if len(nodes) <= size:
        return [nodes]
    if depth < 4:
        sub, back = _subgraph(nodes, graph)
        parts = [[back[x] for x in p] for p in _louvain(sub, seed + depth + 1, resolution * 2)]
        parts = [c for p in parts for c in _components(p, graph)]
        if len(parts) > 1:
            return [q for p in parts for q in _split(sorted(p), graph, seed, resolution * 2, size, depth + 1)]
    return _walk_chunks(nodes, graph, size)


def _absorb_small(groups: List[List[int]], graph: Graph, size: int, small: int) -> Tuple[List[List[int]], List[int]]:
    """Small communities join most-linked neighbour (if fits). Returns (groups, strays)."""
    owner = {a: n for n, g in enumerate(groups) for a in g}
    alive = {n: list(g) for n, g in enumerate(groups)}
    stray: List[int] = []
    for n in sorted(alive, key=lambda n: (len(alive[n]), alive[n][0])):
        g = alive.get(n)
        if g is None or len(g) >= small:
            continue
        link: Dict[int, float] = defaultdict(float)
        for a in g:
            for b, w in graph[a].items():
                if owner[b] != n:
                    link[owner[b]] += w
        target = None
        for t, w in sorted(link.items(), key=lambda t: (-t[1], t[0])):
            if len(alive[t]) + len(g) <= size:
                target = t
                break
        if target is None:
            if not link:
                stray.extend(g)
                del alive[n]
            continue
        alive[target].extend(g)
        for a in g:
            owner[a] = target
        del alive[n]
    return [sorted(g) for g in alive.values()], sorted(stray)


def _folder_shares(cards: List[_Card]) -> List[Tuple[str, float]]:
    counts = Counter(c.folder or "/" for c in cards)
    return [(f, n / len(cards)) for f, n in sorted(counts.items(), key=lambda t: (-t[1], t[0]))]


def _top_tags(cards: List[_Card], limit: int) -> List[str]:
    counts = Counter(t for c in cards for t in dict.fromkeys(c.tags))
    return [t for t, _ in sorted(counts.items(), key=lambda t: (-t[1], t[0]))[:limit]]


def _name(cards: List[_Card]) -> str:
    shares = _folder_shares(cards)
    if shares and shares[0][0] != "/" and shares[0][1] >= 0.5:
        return shares[0][0]
    tags = _top_tags(cards, 2)
    if tags:
        return ", ".join(tags)
    titles = sorted((not c.trusted, c.title) for c in cards if c.title)
    return titles[0][1][:C.ORGANISE_LINE_TITLE_CHARS] if titles else "misc"


def cluster_cards(cards: Iterable[Any], *, max_size: int = C.ORGANISE_CLUSTER_MAX,
                  min_size: int = C.ORGANISE_CLUSTER_MIN, seed: int = C.ORGANISE_CLUSTER_SEED,
                  resolution: float = C.ORGANISE_CLUSTER_RESOLUTION) -> ClusterResult:
    """Cards -> clusters of <= ``max_size``. Deterministic per seed."""
    max_size = max(1, int(max_size))
    view = _view(cards)
    ids = sorted(view)
    if not ids:
        return ClusterResult(clusters=[], cluster_of={})
    graph, near = _graph(ids, view)
    groups: List[List[int]] = []
    for comm in _louvain(graph, seed, resolution):
        for part in _components(comm, graph):
            groups.extend(_split(part, graph, seed, resolution, max_size))
    groups, stray = _absorb_small(groups, graph, max_size, min(min_size, max_size))
    if stray:
        stray.sort(key=lambda a: (view[ids[a]].folder, view[ids[a]].title.lower(), ids[a]))
        n_parts = math.ceil(len(stray) / max_size)
        step = math.ceil(len(stray) / n_parts)
        groups.extend(sorted(stray[i:i + step]) for i in range(0, len(stray), step))
    groups.sort(key=lambda g: (-len(g), ids[g[0]]))
    clusters: List[Cluster] = []
    cluster_of: Dict[str, str] = {}
    for n, g in enumerate(groups, 1):
        members = [ids[a] for a in g]
        cid = f"c{n}"
        clusters.append(Cluster(id=cid, cards=sorted(members), name=_name([view[m] for m in members])))
        for m in members:
            cluster_of[m] = cid
    cross: Dict[Tuple[str, str], int] = defaultdict(int)
    seen_links = set()
    for cid in ids:
        for lid in view[cid].links:
            if lid not in view or lid == cid:
                continue
            pair = (min(cid, lid), max(cid, lid))
            if pair in seen_links:
                continue
            seen_links.add(pair)
            ca, cb = cluster_of[pair[0]], cluster_of[pair[1]]
            if ca != cb:
                cross[(min(ca, cb, key=_cnum), max(ca, cb, key=_cnum))] += 1
    near_pairs = [(ids[a], ids[b], s, why) for a, b, s, why in near]
    return ClusterResult(clusters=clusters, cluster_of=cluster_of, cross_links=dict(cross),
                         near_pairs=near_pairs)


def _cnum(cid: str) -> int:
    try:
        return int(cid[1:])
    except ValueError:
        return 0


def _clip(text: str, limit: int) -> str:
    from core.text_clip import clip
    return clip(str(text or "").replace("|", "/").replace('"', "'"), limit, ellipsis="~", flat=True)


def cluster_lines(result: ClusterResult, cards: Iterable[Any]) -> List[str]:
    """One dense line per cluster (``LINES_LEGEND``). Caller guards block."""
    view = _view(cards)
    links: Dict[str, Counter] = defaultdict(Counter)
    for (ca, cb), n in result.cross_links.items():
        links[ca][cb] += n
        links[cb][ca] += n
    lines = []
    for cl in result.clusters:
        members = [view[m] for m in cl.cards if m in view]
        if not members:
            continue
        parts = [f'{cl.id} n={len(cl.cards)} "{_clip(cl.name, C.ORGANISE_LINE_TITLE_CHARS)}"']
        folders = _folder_shares(members)[:C.ORGANISE_LINE_FOLDERS]
        parts.append("f=" + ",".join(f"{_clip(f, C.ORGANISE_LINE_TITLE_CHARS)}:{round(s * 100)}%"
                                     for f, s in folders))
        tags = _top_tags(members, C.ORGANISE_LINE_TAGS)
        if tags:
            parts.append("t=" + ",".join(_clip(t, 24) for t in tags))
        untrusted = sum(1 for m in members if not m.trusted)
        if untrusted:
            parts.append(f"u={untrusted}")
        sample = sorted((m for m in members if m.title), key=lambda m: (not m.trusted, m.title.lower(), m.id))
        titles = "; ".join(_clip(m.title, C.ORGANISE_LINE_TITLE_CHARS) for m in sample[:C.ORGANISE_LINE_TITLES])
        line = " ".join(parts) + " | " + titles
        x = sorted(links[cl.id].items(), key=lambda t: (-t[1], _cnum(t[0])))[:C.ORGANISE_LINE_LINKS]
        if x:
            line += " | x=" + ",".join(f"{c}:{n}" for c, n in x)
        lines.append(line)
    return lines


def duplicate_candidates(result: ClusterResult, *, limit: int = C.ORGANISE_DUP_MAX) -> List[Dict[str, Any]]:
    """Cross-cluster near-duplicate pairs, strongest first."""
    out = []
    for a, b, score, why in result.near_pairs:
        ca, cb = result.cluster_of.get(a), result.cluster_of.get(b)
        if ca and cb and ca != cb:
            out.append({"a": a, "b": b, "clusters": [ca, cb], "score": score, "why": why})
    out.sort(key=lambda d: (-d["score"], d["a"], d["b"]))
    return out[:max(0, int(limit))]
