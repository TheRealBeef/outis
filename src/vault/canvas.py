"""JSON Canvas files in the wiki (jsoncanvas.org 1.0, Obsidian's ``.canvas``).

A canvas is one JSON file: ``nodes`` (text / file / link / group, drawn in list order) and ``edges``. Unknown
keys on the file, a node or an edge are kept as they are (other apps' extras survive a save). Writes go through
``vault_store._atomic_write`` so every save is a history version (``history.record_write`` canvas branch, id
``canvas_id(path)``) and agent / MCP jobs undo like pages.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C
from src.vault import store as vs
from src.vault.store import VaultConflict, VaultError

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_HEX_COLOUR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_ID_PREFIX = "canvas-"


# ── paths, ids, hashes ────────────────────────────────────────────────────

def is_canvas(rel: Any) -> bool:
    return str(rel or "").lower().endswith(C.VAULT_CANVAS_EXT)


def canvas_id(rel: str) -> str:
    """History id of the canvas at ``rel`` (path-based: a canvas has no frontmatter)."""
    return _ID_PREFIX + hashlib.sha1(str(rel).encode("utf-8")).hexdigest()[:20]


def is_canvas_id(value: Any) -> bool:
    return str(value or "").startswith(_ID_PREFIX)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _path(owner, rel: str, *, must_exist: bool = True) -> Tuple[Path, str]:
    if not is_canvas(rel):
        raise VaultError("Not a canvas file (.canvas)")
    root = vs.owner_root(owner, create=not must_exist)
    if must_exist:
        path = vs.find_existing(root, rel)
        if not path.is_file() or path.is_symlink():
            raise VaultError("Canvas not found")
    else:
        path = vs.confine(root, rel)
    return path, vs.rel_path(root, path)


def new_id() -> str:
    return uuid.uuid4().hex[:16]


# ── validation ────────────────────────────────────────────────────────────

def _int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise VaultError(f"{name} must be a number")
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        raise VaultError(f"{name} must be a number")


def _colour(value: Any) -> Optional[str]:
    if value in (None, ""):
        return None
    text = str(value).strip()
    if text in C.VAULT_CANVAS_PRESET_COLOURS or _HEX_COLOUR.match(text):
        return text
    raise VaultError(f"colour {text!r}: use 1-6 (red, orange, yellow, green, cyan, purple) or #rrggbb")


def _url_ok(url: str) -> bool:
    return bool(re.match(r"^https?://[^\s]+$", url, re.I))


def _file_ref(value: Any) -> str:
    text = str(value or "").strip().lstrip("/")
    if not text or any(p in ("..", ".") for p in text.split("/")) or "\\" in text or "\x00" in text:
        raise VaultError(f"file node path {value!r} is not a wiki path")
    return text


def clean_node(raw: Any) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise VaultError("a node must be an object")
    node = dict(raw)
    nid = str(node.get("id") or "").strip()
    if not _ID_RE.match(nid):
        raise VaultError(f"node id {nid!r}: letters, digits, - and _ only")
    node["id"] = nid
    kind = str(node.get("type") or "").strip()
    if kind not in C.VAULT_CANVAS_NODE_TYPES:
        raise VaultError(f"node {nid}: type must be one of {', '.join(C.VAULT_CANVAS_NODE_TYPES)}")
    node["type"] = kind
    w0, h0 = C.VAULT_CANVAS_DEFAULT_SIZE[kind]
    node["x"] = _int(node.get("x", 0), "x")
    node["y"] = _int(node.get("y", 0), "y")
    node["width"] = max(1, _int(node.get("width", w0), "width"))
    node["height"] = max(1, _int(node.get("height", h0), "height"))
    colour = _colour(node.get("color"))
    if colour is None:
        node.pop("color", None)
    else:
        node["color"] = colour
    if kind == "text":
        text = node.get("text")
        text = "" if text is None else str(text)
        if len(text) > C.VAULT_CANVAS_TEXT_MAX_CHARS:
            raise VaultError(f"node {nid}: text longer than {C.VAULT_CANVAS_TEXT_MAX_CHARS} characters")
        node["text"] = text
    elif kind == "file":
        node["file"] = _file_ref(node.get("file"))
        sub = str(node.get("subpath") or "").strip()
        if sub:
            node["subpath"] = sub if sub.startswith("#") else "#" + sub
        else:
            node.pop("subpath", None)
    elif kind == "link":
        url = str(node.get("url") or "").strip()
        if not _url_ok(url):
            raise VaultError(f"node {nid}: link url must start with http:// or https://")
        node["url"] = url
    else:
        label = node.get("label")
        if label in (None, ""):
            node.pop("label", None)
        else:
            node["label"] = str(label)
        bg = str(node.get("background") or "").strip()
        if bg:
            node["background"] = _file_ref(bg)
        else:
            node.pop("background", None)
        style = str(node.get("backgroundStyle") or "").strip()
        if style:
            if style not in C.VAULT_CANVAS_BG_STYLES:
                raise VaultError(f"node {nid}: backgroundStyle must be cover, ratio or repeat")
            node["backgroundStyle"] = style
        else:
            node.pop("backgroundStyle", None)
    return node


def clean_edge(raw: Any, node_ids: Iterable[str]) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise VaultError("an edge must be an object")
    edge = dict(raw)
    eid = str(edge.get("id") or "").strip()
    if not _ID_RE.match(eid):
        raise VaultError(f"edge id {eid!r}: letters, digits, - and _ only")
    edge["id"] = eid
    ids = set(node_ids)
    for key in ("fromNode", "toNode"):
        ref = str(edge.get(key) or "").strip()
        if ref not in ids:
            raise VaultError(f"edge {eid}: {key} {ref!r} is not a node of this canvas")
        edge[key] = ref
    for key in ("fromSide", "toSide"):
        side = str(edge.get(key) or "").strip()
        if side:
            if side not in C.VAULT_CANVAS_SIDES:
                raise VaultError(f"edge {eid}: {key} must be top, right, bottom or left")
            edge[key] = side
        else:
            edge.pop(key, None)
    for key in ("fromEnd", "toEnd"):
        end = str(edge.get(key) or "").strip()
        if end:
            if end not in C.VAULT_CANVAS_ENDS:
                raise VaultError(f"edge {eid}: {key} must be none or arrow")
            edge[key] = end
        else:
            edge.pop(key, None)
    colour = _colour(edge.get("color"))
    if colour is None:
        edge.pop("color", None)
    else:
        edge["color"] = colour
    label = edge.get("label")
    if label in (None, ""):
        edge.pop("label", None)
    else:
        edge["label"] = str(label)
    return edge


def validate(data: Any) -> Dict[str, Any]:
    """Checked copy of a canvas document; VaultError naming the first problem."""
    if not isinstance(data, dict):
        raise VaultError("A canvas is a JSON object with nodes and edges")
    out = dict(data)
    nodes = out.get("nodes") or []
    edges = out.get("edges") or []
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise VaultError("nodes and edges must be lists")
    if len(nodes) > C.VAULT_CANVAS_MAX_NODES or len(edges) > C.VAULT_CANVAS_MAX_EDGES:
        raise VaultError(f"A canvas holds at most {C.VAULT_CANVAS_MAX_NODES} nodes and "
                         f"{C.VAULT_CANVAS_MAX_EDGES} edges")
    clean_nodes, seen = [], set()
    for raw in nodes:
        node = clean_node(raw)
        if node["id"] in seen:
            raise VaultError(f"node id {node['id']} is used twice")
        seen.add(node["id"])
        clean_nodes.append(node)
    clean_edges, eseen = [], set()
    for raw in edges:
        edge = clean_edge(raw, seen)
        if edge["id"] in eseen or edge["id"] in seen:
            raise VaultError(f"edge id {edge['id']} is used twice")
        eseen.add(edge["id"])
        clean_edges.append(edge)
    out["nodes"], out["edges"] = clean_nodes, clean_edges
    return out


def dumps(data: Dict[str, Any]) -> str:
    """Obsidian's layout: tab-indented JSON."""
    return json.dumps(data, ensure_ascii=False, indent="\t")


def parse(text: str) -> Dict[str, Any]:
    if not text.strip():
        return {"nodes": [], "edges": []}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise VaultError(f"The canvas file is not valid JSON (line {exc.lineno}): {exc.msg}")
    return validate(data)


# ── read / write ──────────────────────────────────────────────────────────

def _read_bytes(path: Path) -> bytes:
    if path.stat().st_size > C.VAULT_CANVAS_MAX_BYTES:
        raise VaultError("The canvas file is too large")
    return path.read_bytes()


def _trust(owner, rel: str) -> Dict[str, Any]:
    """Trust of the newest recorded version (pages' rule; no record = made outside the app)."""
    from src.vault import history as vault_history
    from src.vault import trust as vault_trust
    try:
        with vault_history._db() as conn:
            row = conn.execute("SELECT trust FROM vault_versions WHERE owner_dir=? AND page_id=? "
                               "ORDER BY id DESC LIMIT 1", (vs.owner_dir_name(owner), canvas_id(rel))).fetchone()
    except Exception:
        row = None
    level = (row["trust"] if row is not None else None) or vault_trust.UNKNOWN
    return {"trust": level, "trusted": vault_trust.is_trusted(level)}


def read(owner, rel: str) -> Dict[str, Any]:
    path, rel = _path(owner, rel)
    data = _read_bytes(path)
    doc = parse(data.decode("utf-8", errors="replace"))
    return {"path": rel, "id": canvas_id(rel), "title": path.stem, "hash": _hash(data), "canvas": doc,
            **_trust(owner, rel)}


def _write(path: Path, doc: Dict[str, Any]) -> str:
    text = dumps(doc)
    if len(text.encode("utf-8")) > C.VAULT_CANVAS_MAX_BYTES:
        raise VaultError("The canvas would be larger than the size limit")
    vs._atomic_write(path, text)
    return _hash(text.encode("utf-8"))


def create(owner, folder: Optional[str], title: str, doc: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """New canvas ``<folder>/<title>.canvas`` (a taken name gets a number)."""
    title = str(title or "").strip() or "Untitled canvas"
    clean = validate(doc or {"nodes": [], "edges": []})
    root = vs.owner_root(owner, create=True)
    folder = str(folder or "").strip().strip("/")
    with vs._LOCK:
        target_dir = vs.confine(root, vs.fold_folder(root, folder)) if folder else root
        target_dir.mkdir(parents=True, exist_ok=True)
        path = vs._unique(target_dir / f"{vs.safe_filename(title)}{C.VAULT_CANVAS_EXT}")
        vs.confine(root, vs.rel_path(root, path))
        digest = _write(path, clean)
    vs.bump()
    rel = vs.rel_path(root, path)
    return {"path": rel, "id": canvas_id(rel), "title": path.stem, "hash": digest, "canvas": clean,
            "created": True}


def save(owner, rel: str, doc: Any, *, base_hash: str) -> Dict[str, Any]:
    """Replace the canvas when the file still has ``base_hash``; else VaultConflict with the disk copy."""
    clean = validate(doc)
    path, rel = _path(owner, rel)
    with vs._LOCK:
        disk = _read_bytes(path)
        if base_hash and _hash(disk) != base_hash:
            exc = VaultConflict("The canvas changed since you opened it.")
            try:
                exc.note = {"path": rel, "hash": _hash(disk), "canvas": parse(disk.decode("utf-8", "replace"))}
            except VaultError:
                exc.note = {"path": rel, "hash": _hash(disk)}
            raise exc
        if dumps(clean).encode("utf-8") == disk:
            return {"path": rel, "id": canvas_id(rel), "hash": _hash(disk), "canvas": clean, "unchanged": True}
        digest = _write(path, clean)
    return {"path": rel, "id": canvas_id(rel), "hash": digest, "canvas": clean}


def list_canvases(owner) -> List[Dict[str, Any]]:
    return [{"path": item["path"], "title": Path(item["path"]).stem}
            for item in vs.tree(owner) if item["type"] == "file" and is_canvas(item["path"])]


# ── structured edits (agent tool, MCP) ────────────────────────────────────

_NODE_FIELDS = ("type", "x", "y", "width", "height", "color", "text", "file", "subpath", "url", "label",
                "background", "backgroundStyle")
_EDGE_FIELDS = ("fromNode", "toNode", "fromSide", "toSide", "fromEnd", "toEnd", "color", "label")
_EDGE_ALIASES = {"from": "fromNode", "to": "toNode", "from_node": "fromNode", "to_node": "toNode",
                 "from_side": "fromSide", "to_side": "toSide", "from_end": "fromEnd", "to_end": "toEnd",
                 "colour": "color"}


def _free_spot(nodes: List[Dict[str, Any]], width: int, height: int) -> Tuple[int, int]:
    """Right of everything, top-aligned (new cards never cover old ones)."""
    if not nodes:
        return 0, 0
    right = max(n["x"] + n["width"] for n in nodes)
    top = min(n["y"] for n in nodes)
    return right + 40, top


def _edge_fields(op: Dict[str, Any]) -> Dict[str, Any]:
    out = {}
    for key, value in op.items():
        key = _EDGE_ALIASES.get(key, key)
        if key in _EDGE_FIELDS:
            out[key] = value
    return out


def apply_ops(doc: Dict[str, Any], ops: Any) -> Tuple[Dict[str, Any], List[str]]:
    """``doc`` with ``ops`` applied in order (all or nothing); (new doc, one line per op)."""
    if not isinstance(ops, list) or not ops:
        raise VaultError("ops must be a non-empty list")
    doc = validate(doc)
    nodes = [dict(n) for n in doc["nodes"]]
    edges = [dict(e) for e in doc["edges"]]
    done: List[str] = []
    for i, op in enumerate(ops, 1):
        if not isinstance(op, dict):
            raise VaultError(f"op {i} must be an object")
        kind = str(op.get("op") or "").strip().lower()
        by_id = {n["id"]: n for n in nodes}
        if kind == "add_node":
            ntype = str(op.get("type") or "text").strip()
            if ntype not in C.VAULT_CANVAS_NODE_TYPES:
                raise VaultError(f"op {i}: type must be one of {', '.join(C.VAULT_CANVAS_NODE_TYPES)}")
            w0, h0 = C.VAULT_CANVAS_DEFAULT_SIZE[ntype]
            node = {k: op[k] for k in _NODE_FIELDS if k in op}
            if "colour" in op and "color" not in node:
                node["color"] = op["colour"]
            node["type"] = ntype
            node.setdefault("width", w0)
            node.setdefault("height", h0)
            if "x" not in node or "y" not in node:
                fx, fy = _free_spot(nodes, int(node["width"]), int(node["height"]))
                node.setdefault("x", fx)
                node.setdefault("y", fy)
            nid = str(op.get("id") or "").strip() or new_id()
            if nid in by_id:
                raise VaultError(f"op {i}: node id {nid} already exists")
            node["id"] = nid
            node = clean_node(node)
            nodes.append(node)
            done.append(f"added {ntype} node {nid}")
        elif kind == "update_node":
            nid = str(op.get("id") or "").strip()
            if nid not in by_id:
                raise VaultError(f"op {i}: no node {nid!r}")
            node = by_id[nid]
            for key in _NODE_FIELDS:
                if key in op:
                    node[key] = op[key]
            if "colour" in op:
                node["color"] = op["colour"]
            node.update(clean_node(node))
            done.append(f"updated node {nid}")
        elif kind == "remove_node":
            nid = str(op.get("id") or "").strip()
            if nid not in by_id:
                raise VaultError(f"op {i}: no node {nid!r}")
            nodes = [n for n in nodes if n["id"] != nid]
            gone = [e["id"] for e in edges if nid in (e["fromNode"], e["toNode"])]
            edges = [e for e in edges if e["id"] not in gone]
            done.append(f"removed node {nid}" + (f" and {len(gone)} edge(s)" if gone else ""))
        elif kind == "add_edge":
            edge = _edge_fields(op)
            eid = str(op.get("id") or "").strip() or new_id()
            if eid in {e["id"] for e in edges} or eid in by_id:
                raise VaultError(f"op {i}: id {eid} already exists")
            edge["id"] = eid
            edges.append(clean_edge(edge, by_id))
            done.append(f"added edge {eid} {edge.get('fromNode')} -> {edge.get('toNode')}")
        elif kind == "update_edge":
            eid = str(op.get("id") or "").strip()
            match = [e for e in edges if e["id"] == eid]
            if not match:
                raise VaultError(f"op {i}: no edge {eid!r}")
            match[0].update(_edge_fields(op))
            match[0].update(clean_edge(match[0], by_id))
            done.append(f"updated edge {eid}")
        elif kind == "remove_edge":
            eid = str(op.get("id") or "").strip()
            if eid not in {e["id"] for e in edges}:
                raise VaultError(f"op {i}: no edge {eid!r}")
            edges = [e for e in edges if e["id"] != eid]
            done.append(f"removed edge {eid}")
        else:
            raise VaultError(f"op {i}: op must be add_node, update_node, remove_node, add_edge, update_edge "
                             "or remove_edge")
    out = dict(doc)
    out["nodes"], out["edges"] = nodes, edges
    return validate(out), done


def edit(owner, args: Dict[str, Any]) -> Dict[str, Any]:
    """Agent / MCP edit: ``path`` of a canvas (made when missing, or ``folder`` + ``title``) + ``ops``."""
    rel = str(args.get("path") or "").strip()
    ops = args.get("ops")
    if isinstance(ops, str):
        try:
            ops = json.loads(ops)
        except json.JSONDecodeError:
            raise VaultError("ops must be a JSON list of operations")
    if rel and not is_canvas(rel):
        rel += C.VAULT_CANVAS_EXT
    exists = False
    if rel:
        try:
            _path(owner, rel)
            exists = True
        except VaultError:
            exists = False
    if not exists:
        folder = str(args.get("folder") or "").strip()
        title = str(args.get("title") or "").strip()
        if rel:
            folder, _, name = rel.rpartition("/")
            title = title or name[: -len(C.VAULT_CANVAS_EXT)]
        doc, done = apply_ops({"nodes": [], "edges": []}, ops) if ops else ({"nodes": [], "edges": []}, [])
        out = create(owner, folder, title or "Untitled canvas", doc)
        out["changes"] = ["created " + out["path"]] + done
        return out
    cur = read(owner, rel)
    base = str(args.get("hash") or "").strip() or cur["hash"]
    doc, done = apply_ops(cur["canvas"], ops)
    out = save(owner, cur["path"], doc, base_hash=base)
    out["changes"] = done
    return out


# ── text for the agent ────────────────────────────────────────────────────

def _node_line(node: Dict[str, Any]) -> str:
    head = f"- {node['id']} {node['type']} @{node['x']},{node['y']} {node['width']}x{node['height']}"
    if node.get("color"):
        head += f" colour {node['color']}"
    if node["type"] == "text":
        return head + ": " + json.dumps(node.get("text") or "", ensure_ascii=False)
    if node["type"] == "file":
        return head + f": [[{node['file']}{node.get('subpath', '')}]]"
    if node["type"] == "link":
        return head + f": {node['url']}"
    inside = node.get("_inside") or []
    return head + f": group {json.dumps(node.get('label') or '', ensure_ascii=False)}" + (
        f" (holds {', '.join(inside)})" if inside else "")


def _groups(nodes: List[Dict[str, Any]]) -> None:
    for g in nodes:
        if g["type"] != "group":
            continue
        g["_inside"] = [n["id"] for n in nodes if n is not g and n["x"] >= g["x"] and n["y"] >= g["y"]
                        and n["x"] + n["width"] <= g["x"] + g["width"] and n["y"] + n["height"] <= g["y"] + g["height"]]


def describe(info: Dict[str, Any]) -> str:
    doc = info["canvas"]
    nodes = [dict(n) for n in doc["nodes"]]
    _groups(nodes)
    lines = [f"Canvas {info['path']} (hash {info['hash'][:12]}, {len(nodes)} nodes, {len(doc['edges'])} edges; "
             "nodes in drawing order, x/y = top-left)"]
    lines += [_node_line(n) for n in nodes] or ["(no nodes)"]
    if doc["edges"]:
        lines.append("Edges:")
        for e in doc["edges"]:
            arrow = ("<" if e.get("fromEnd") == "arrow" else "-") + "-" + (">" if e.get("toEnd", "arrow") == "arrow" else "-")
            label = f" {json.dumps(e['label'], ensure_ascii=False)}" if e.get("label") else ""
            lines.append(f"- {e['id']} {e['fromNode']} {arrow} {e['toNode']}{label}")
    return "\n".join(lines)


# ── search ────────────────────────────────────────────────────────────────

def _texts(doc: Dict[str, Any]) -> Iterable[str]:
    for n in doc.get("nodes") or []:
        for key in ("text", "label", "file", "url"):
            if n.get(key):
                yield str(n[key])
    for e in doc.get("edges") or []:
        if e.get("label"):
            yield str(e["label"])


def search_hits(owner, q: str, limit: int) -> List[Dict[str, Any]]:
    """Canvases whose name or card text holds ``q`` (case-insensitive); tree-search hit rows."""
    low = str(q or "").strip().lower()
    if not low or limit <= 0:
        return []
    root = vs.owner_root(owner)
    out: List[Dict[str, Any]] = []
    for item in list_canvases(owner)[: C.VAULT_CANVAS_SEARCH_MAX_FILES]:
        title = item["title"]
        snippet = ""
        if low not in title.lower():
            try:
                path = vs.confine(root, item["path"])
                doc = json.loads(_read_bytes(path).decode("utf-8", errors="replace"))
            except (OSError, ValueError, VaultError):
                continue
            hit = next((t for t in _texts(doc if isinstance(doc, dict) else {}) if low in t.lower()), None)
            if hit is None:
                continue
            i = hit.lower().index(low)
            snippet = hit[max(0, i - 60):i + 100].replace("\n", " ").strip()
        out.append({"id": item["path"], "path": item["path"], "title": title, "kind": "canvas", "tags": [],
                    "snippet": snippet, "alias": "", "stale": False})
        if len(out) >= limit:
            break
    return out
