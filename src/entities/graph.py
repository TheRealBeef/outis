"""Entities map data. Typed relations, page mentions, memory / note links; no content parsing."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from src.constants import ENTITY_MAP_EDGE_STYLES
from src.entities import shared, store as es
from src.entities.vault_entities import relation_current
from src.vault.extras import node_created
from core.jsonutil import loads_or


def _page_rows(v_owner, entity_ids: Set[str], extra: Set[str]) -> Tuple[Dict[str, Any], List[Tuple[str, str]]]:
    """Owner vault pages linked to / from entity pages, plus ``extra`` ids: ({id: row}, [(src, dst)])."""
    from core.database import VaultLink, VaultPage
    from src.vault import store as vs
    sess = vs._default_session()
    try:
        links = vs._owner_filter(sess.query(VaultLink), VaultLink.owner, v_owner).filter(
            VaultLink.target_id.isnot(None),
            (VaultLink.target_id.in_(entity_ids)) | (VaultLink.src_id.in_(entity_ids))).all()
        pairs = [(ln.src_id, ln.target_id) for ln in links if ln.src_id != ln.target_id]
        want = ({x for pair in pairs for x in pair} | extra) - entity_ids
        pages = {p.id: p for p in vs._owner_filter(sess.query(VaultPage), VaultPage.owner, v_owner).filter(
            VaultPage.id.in_(want)).all()} if want else {}
    finally:
        sess.close()
    return pages, pairs


def graph(owner: Any, *, pages: bool = True) -> dict:
    """Owner's entities map: nodes = entities (+ linked wiki pages), edges = relations, mentions, links."""
    from core.database import EntityRelIndex
    from src.constants import VAULT_GRAPH_MAX_NODES
    raw_owner = owner
    owner = es.norm_owner(owner)
    entities = es.list_entities(owner)
    nodes: Dict[str, dict] = {}
    for e in entities:
        own = (es.norm_owner(e.get("owner")) or None) == (owner or None)
        nodes[e["id"]] = {"id": e["id"], "title": e["name"] or e["id"], "kind": e["kind"], "type": "entity",
                          "path": e.get("page_path") if own else "", "status": e.get("status") or "confirmed",
                          "folder": "", "created": e.get("created_at"), "degree": 0}
    ids = set(nodes)
    edges: List[dict] = []
    joined: Set[Tuple[str, str]] = set()
    with es._session() as db:
        rels = es._visible(db.query(EntityRelIndex.from_id, EntityRelIndex.to_id, EntityRelIndex.type,
                                    EntityRelIndex.note, EntityRelIndex.since, EntityRelIndex.until),
                           EntityRelIndex, owner).filter(
            EntityRelIndex.to_id.isnot(None), EntityRelIndex.from_id.in_(ids)).all()
        seen = set()
        for r in rels:
            if r.to_id not in ids or r.from_id == r.to_id or (r.from_id, r.to_id, r.type) in seen:
                continue
            seen.add((r.from_id, r.to_id, r.type))
            joined.update({(r.from_id, r.to_id), (r.to_id, r.from_id)})
            edges.append({"s": r.from_id, "t": r.to_id, "rel": r.type, **({"note": r.note} if r.note else {}),
                          **({"since": r.since} if r.since else {}), **({"until": r.until} if r.until else {}),
                          **({"ended": True} if not relation_current(r.until) else {})})
    for p in shared.pairs(owner, ids):
        edges.append({"s": p["a"], "t": p["b"], "derived": True, "detail": p["detail"], "label": p["label"],
                      "value": p["value"], "details": [d["label"] for d in p["details"]]})
    if pages and ids:
        v_owner = (str(raw_owner or "").strip() or None)
        hook_pairs = es.graph_pairs(owner)
        rows, pairs = _page_rows(v_owner, ids, {b for _a, b in hook_pairs})
        for pid, p in rows.items():
            fm = loads_or(p.frontmatter, {})
            nodes[pid] = {"id": pid, "title": Path(p.path).stem, "kind": "page", "type": str(fm.get("type") or "note"),
                          "path": p.path, "folder": p.path.rsplit("/", 1)[0] if "/" in p.path else "",
                          "status": "", "created": node_created(fm, p.mtime_ns or 0), "degree": 0}
        for (a, b), extra in [((a, b), {"mention": True}) for a, b in pairs] + \
                             [((a, b), {"linked": True}) for a, b in hook_pairs]:
            if a not in nodes or b not in nodes or (a, b) in joined:
                continue
            joined.update({(a, b), (b, a)})
            edges.append({"s": a, "t": b, **extra})
    for e in edges:
        nodes[e["s"]]["degree"] += 1
        nodes[e["t"]]["degree"] += 1
        e["style"] = edge_style(e)
    total = len(nodes)
    keep = list(nodes.values())
    truncated = total > VAULT_GRAPH_MAX_NODES
    if truncated:
        keep.sort(key=lambda n: (-n["degree"], n["kind"] == "page", n["title"].lower()))
        keep = keep[:VAULT_GRAPH_MAX_NODES]
    kept = {n["id"] for n in keep}
    return {"nodes": keep, "edges": [e for e in edges if e["s"] in kept and e["t"] in kept],
            "total": total, "truncated": truncated, "edge_styles": EDGE_STYLES}


EDGE_STYLES = [{**s, "dash": list(s["dash"])} for s in ENTITY_MAP_EDGE_STYLES]
_STYLE = {s["name"]: s["id"] for s in ENTITY_MAP_EDGE_STYLES}


def edge_style(e: dict) -> int:
    if e.get("derived"):
        return _STYLE["shared"]
    if e.get("rel"):
        return _STYLE["ended"] if e.get("ended") else _STYLE["relation"]
    return _STYLE["linked"] if e.get("linked") else _STYLE["mention"]


_GRAPH_APP_IDS = ("task", "document", "chat", "event")


def vault_graph_edges(owner, rows: Dict[str, Any]) -> Dict[str, Any]:
    """Graph edges beyond [[links]]: entity relations (EntityRelIndex) between entity pages and entity links
    (link_entities link) to memories (node per memory item, tied to its Memory/ page), notes (their page)
    and other items (leaf node). {"edges": [(a, b, how a->b, how b->a)], "nodes": {...}}."""
    from core.database import EntityLink, EntityRelIndex, MemoryIndex
    from src.entities import vault_entities
    from src.vault import store as vs
    from src.vault import trust as vault_trust
    edges: List[tuple] = []
    nodes: Dict[str, Dict[str, Any]] = {}
    e_owner = vault_entities.entity_owner(owner)
    sess = vs._default_session()
    try:
        ent_ids = [k for k, p in rows.items() if vault_entities.is_entity_page(loads_or(p.frontmatter, {}) or {})]
        if not ent_ids:
            return {"edges": edges, "nodes": nodes}
        for r in es._visible(sess.query(EntityRelIndex), EntityRelIndex, e_owner) \
                .filter(EntityRelIndex.from_id.in_(ent_ids)).all():
            if r.to_id and r.to_id in rows and r.to_id != r.from_id:
                kind = str(r.type or "related_to").replace("_", " ")
                edges.append((r.from_id, r.to_id, f"entity: {kind}", f"entity: {kind} (from)"))
        links = es._visible(sess.query(EntityLink), EntityLink, e_owner) \
            .filter(EntityLink.entity_id.in_(ent_ids)).all()
        mem_ids = [l.target_id for l in links if l.target_type == "memory"]
        mems = {}
        if mem_ids:
            q = sess.query(MemoryIndex).filter(MemoryIndex.id.in_(mem_ids))
            q = q.filter(MemoryIndex.owner.is_(None)) if not owner else q.filter(MemoryIndex.owner == owner)
            mems = {m.id: m for m in q.all() if not m.archived}
    finally:
        sess.close()
    for l in links:
        t, tid = str(l.target_type or ""), str(l.target_id or "")
        if t == "memory":
            m = mems.get(tid)
            if m is None:
                continue
            key = f"memory:{tid}"
            nodes[key] = {"label": f"{tid} \"{' '.join(str(m.text or '').split())[:160]}\""
                                   + (f" (on {m.path})" if m.path else ""), "page": m.page_id}
            edges.append((l.entity_id, key, "entity links memory", "memory linked from entity"))
            if m.page_id and m.page_id in rows:
                edges.append((key, m.page_id, "memory on page", "page holds memory"))
        elif t == "note" and tid in rows:
            edges.append((l.entity_id, tid, "entity links page", "page linked from entity"))
        elif t:
            key = f"{t}:{tid}"
            nodes[key] = {"label": tid,
                          "level": vault_trust.APP if t in _GRAPH_APP_IDS else vault_trust.UNKNOWN}
            edges.append((l.entity_id, key, f"entity links {t}", "linked from entity"))
    return {"edges": edges, "nodes": nodes}
