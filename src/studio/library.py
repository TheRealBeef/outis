"""Studio > Animation library: one list of every reusable animation item, organised.

Items come from their own stores (nothing is copied here): the vault library kinds of ``visual_library`` (rigs,
motion clips, expressions, faces, looks, templates and any kind added to its table later, plus the built-in rigs /
motions), storyboards and video edit lists of the owner's chats and projects, and sound effects (own + bundled).

A ref names one item: ``<kind>:<name>`` (saved), ``<kind>:builtin/<name>`` (built-in / bundled),
``storyboard:<chat|project>/<id>/<board>``, ``video:<chat|project>/<id>/<video>``.

Organisation (folders, tags, collections) is one hidden JSON file per owner at the vault root
(``STUDIO_LIBRARY_STATE_FILE``): ``{"items": {ref key: {folder, tags, collections}}, "folders": [...],
"collections": [...]}``; ref keys are case and spacing free for vault kinds. Deleting an item keeps its
organisation (a restore gets it back); a duplicate copies it.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src import constants as C

logger = logging.getLogger(__name__)
_LOCK = threading.RLock()
_BUILTIN = "builtin/"
_SCOPED = ("storyboard", "video")


class StudioError(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


# ── kinds ─────────────────────────────────────────────────────────────────

def _vl():
    from src.gallery import visual_library as VL
    return VL


def vault_kinds() -> List[str]:
    return list(_vl()._kind_table())


def kinds() -> List[Dict[str, str]]:
    """[{kind, label}] in Studio order: the known ones first, then any vault kind added later."""
    table = _vl()._kind_table()
    order = [k for k in C.STUDIO_LIBRARY_KINDS if k in table or k in _SCOPED or k == "sfx"]
    order += [k for k in table if k not in order]
    out = []
    for k in order:
        label = C.STUDIO_LIBRARY_KIND_LABELS.get(k) or (table.get(k, {}).get("what") or k).capitalize() + "s"
        out.append({"kind": k, "label": label})
    return out


def _known_kind(kind: str) -> bool:
    return kind in _SCOPED or kind == "sfx" or kind in _vl()._kind_table()


# ── refs ──────────────────────────────────────────────────────────────────

def parse_ref(ref: Any) -> Dict[str, Any]:
    """{kind, name, builtin, scope_kind, scope_id} or StudioError naming the shapes."""
    raw = str(ref or "").strip()
    kind, sep, rest = raw.partition(":")
    kind = kind.strip().lower()
    if not sep or not rest.strip() or not _known_kind(kind):
        raise StudioError(f"ref {raw!r}: <kind>:<name> with kind one of {', '.join(k['kind'] for k in kinds())} "
                          "(find_visual action=list shows every ref).")
    rest = rest.strip()
    if kind in _SCOPED:
        parts = rest.split("/")
        if len(parts) != 3 or parts[0] not in ("chat", "project") or not all(parts):
            raise StudioError(f"ref {raw!r}: {kind}:chat/<chat id>/<id> or {kind}:project/<project id>/<id>.")
        return {"kind": kind, "name": parts[2], "builtin": False, "scope_kind": parts[0], "scope_id": parts[1]}
    builtin = rest.startswith(_BUILTIN)
    return {"kind": kind, "name": rest[len(_BUILTIN):] if builtin else rest, "builtin": builtin}


def make_ref(kind: str, name: str, *, builtin: bool = False, scope=None) -> str:
    if kind in _SCOPED:
        return f"{kind}:{scope.kind}/{scope.id}/{name}"
    return f"{kind}:{_BUILTIN if builtin else ''}{name}"


def _key(ref: str) -> str:
    """Organisation key: vault / built-in names case and spacing free."""
    p = parse_ref(ref)
    if p["kind"] in _SCOPED:
        return ref.strip()
    from src.gallery.visuals.saved_looks import key_of
    return f"{p['kind']}:{_BUILTIN if p['builtin'] else ''}{key_of(p['name'])}"


# ── organisation store ────────────────────────────────────────────────────

def _state_path(owner: Optional[str], create: bool = False):
    from src.vault import store as vs
    return vs.owner_root(owner or None, create=create) / C.STUDIO_LIBRARY_STATE_FILE


def _load(owner: Optional[str]) -> Dict[str, Any]:
    try:
        data = json.loads(_state_path(owner).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    items = data.get("items") if isinstance(data.get("items"), dict) else {}
    return {"items": {str(k): v for k, v in items.items() if isinstance(v, dict)},
            "folders": [f for f in data.get("folders") or [] if isinstance(f, str)],
            "collections": [c for c in data.get("collections") or [] if isinstance(c, str)]}


def _store(owner: Optional[str], data: Dict[str, Any]) -> None:
    from src.vault import store as vs
    path = _state_path(owner, create=True)
    vs._atomic_write(path, json.dumps(data, ensure_ascii=False, indent=1))


_FOLDER_BAD = re.compile(r"[^\w .,'()&+-]+", re.UNICODE)


def clean_folder(raw: Any) -> str:
    """'A / b/ c' -> 'A/b/c' (at most STUDIO_FOLDER_DEPTH levels, each a plain name)."""
    parts = [re.sub(r"\s+", " ", _FOLDER_BAD.sub(" ", p)).strip(" .")[:C.STUDIO_NAME_MAX]
             for p in str(raw or "").replace("\\", "/").split("/")]
    parts = [p for p in parts if p]
    if len(parts) > C.STUDIO_FOLDER_DEPTH:
        raise StudioError(f"folder {raw!r}: at most {C.STUDIO_FOLDER_DEPTH} levels (a/b/c).")
    return "/".join(parts)


def clean_label(raw: Any) -> str:
    return re.sub(r"\s+", " ", _FOLDER_BAD.sub(" ", str(raw or ""))).strip(" .")[:C.STUDIO_NAME_MAX]


def _list(raw: Any, what: str) -> List[str]:
    if raw in (None, ""):
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise StudioError(f"{what}: a name or a list of names.")
    out: List[str] = []
    for x in raw:
        v = clean_label(x)
        if v and v.casefold() not in {o.casefold() for o in out}:
            out.append(v)
    return out


def _org_of(state: Dict[str, Any], ref: str) -> Dict[str, Any]:
    row = state["items"].get(_key(ref)) or {}
    return {"folder": str(row.get("folder") or ""), "tags": list(row.get("tags") or []),
            "collections": list(row.get("collections") or [])}


def _merge(names: List[str], add: List[str], drop: List[str]) -> List[str]:
    gone = {d.casefold() for d in drop}
    out = [n for n in names if n.casefold() not in gone]
    for a in add:
        if a.casefold() not in {o.casefold() for o in out}:
            out.append(a)
    return out


def organise(owner: Optional[str], refs: Iterable[str], *, folder: Any = None, tags: Any = None,
             add_tags: Any = None, remove_tags: Any = None, collection: Any = None,
             remove_collection: Any = None) -> List[Dict[str, Any]]:
    """Move / tag / collect items. ``folder`` "" = top level; ``tags`` replaces, add / remove edit; ``collection``
    adds to collections, ``remove_collection`` takes out. Items must exist. Returns their new rows."""
    refs = [str(r).strip() for r in (refs or []) if str(r or "").strip()]
    if not refs:
        raise StudioError("ref: the item to organise (find_visual action=list shows the refs).")
    if len(refs) > C.STUDIO_ORGANISE_MAX:
        raise StudioError(f"at most {C.STUDIO_ORGANISE_MAX} items per call.")
    if all(v in (None, "", []) for v in (tags, add_tags, remove_tags, collection, remove_collection)) \
            and folder is None:
        raise StudioError("nothing to change: give folder, tags / add_tags / remove_tags, collection or "
                          "remove_collection.")
    new_folder = None if folder is None else clean_folder(folder)
    t_set = None if tags is None else _list(tags, "tags")
    t_add, t_drop = _list(add_tags, "add_tags"), _list(remove_tags, "remove_tags")
    c_add, c_drop = _list(collection, "collection"), _list(remove_collection, "remove_collection")
    for r in refs:
        if find(owner, r) is None:
            raise StudioError(f"{r}: no such item (find_visual action=list shows the refs).", 404)
    with _LOCK:
        state = _load(owner)
        for r in refs:
            row = _org_of(state, r)
            if new_folder is not None:
                row["folder"] = new_folder
            if t_set is not None:
                row["tags"] = t_set
            row["tags"] = _merge(row["tags"], t_add, t_drop)[:C.STUDIO_TAGS_MAX]
            row["collections"] = _merge(row["collections"], c_add, c_drop)[:C.STUDIO_TAGS_MAX]
            if row["folder"] or row["tags"] or row["collections"]:
                state["items"][_key(r)] = row
            else:
                state["items"].pop(_key(r), None)
        if new_folder:
            state["folders"] = _merge(state["folders"], [new_folder], [])
        state["collections"] = _merge(state["collections"], c_add, [])
        _store(owner, state)
    return [find(owner, r) for r in refs]


def add_folder(owner: Optional[str], name: Any) -> List[str]:
    f = clean_folder(name)
    if not f:
        raise StudioError("give the folder a name.")
    with _LOCK:
        state = _load(owner)
        state["folders"] = _merge(state["folders"], [f], [])
        _store(owner, state)
        return state["folders"]


def add_collection(owner: Optional[str], name: Any) -> List[str]:
    c = clean_label(name)
    if not c:
        raise StudioError("give the collection a name.")
    with _LOCK:
        state = _load(owner)
        state["collections"] = _merge(state["collections"], [c], [])
        _store(owner, state)
        return state["collections"]


def _copy_org(owner: Optional[str], src: str, dst: str) -> None:
    with _LOCK:
        state = _load(owner)
        row = _org_of(state, src)
        if row["folder"] or row["tags"] or row["collections"]:
            state["items"][_key(dst)] = row
            _store(owner, state)


# ── scopes (storyboards, video edit lists) ────────────────────────────────

def _owned_sessions(owner: Optional[str], ids: List[str]) -> Dict[str, str]:
    """{session id: chat name} of ``ids`` that belong to ``owner`` and are not in the Trash."""
    if not ids:
        return {}
    from core.database import SessionLocal, Session as ChatSession
    with SessionLocal() as db:
        q = db.query(ChatSession.id, ChatSession.name).filter(ChatSession.id.in_(ids))
        q = q.filter(ChatSession.owner == owner) if owner else q.filter(ChatSession.owner.is_(None))
        q = q.filter(ChatSession.trashed_at.is_(None))
        return {sid: name or "Chat" for sid, name in q.all()}


def _has_items(folder: str) -> bool:
    return any(os.path.isdir(os.path.join(folder, sub)) for sub in (C.STORYBOARD_SCOPE_FOLDER, C.VIDEO_SCOPE_FOLDER))


def scopes(owner: Optional[str]) -> List[Tuple[Any, str]]:
    """[(Scope, title)] of the owner's chats and projects that hold storyboards or edit lists."""
    from src.video.store import Scope
    out: List[Tuple[Any, str]] = []
    try:
        from src.workspace import files
        root = files.default_root()
        if root is not None:
            found = {}
            for rel, sid in files._scan_chat_folders(root, C.CHATS_WORKSPACE_FOLDER):
                folder = os.path.join(root.path, rel)
                if _has_items(folder):
                    found[sid] = folder
            for sid, name in _owned_sessions(owner, list(found)).items():
                out.append((Scope("chat", sid, owner, os.path.realpath(found[sid]), sid), name))
    except Exception:  # noqa: BLE001
        logger.debug("studio library: chat scan failed", exc_info=True)
    try:
        from src.projects import store as projects
        for p in projects.list_projects(owner):
            folder = projects.files_dir(str(p["id"]))
            if folder.is_dir() and _has_items(str(folder)):
                out.append((Scope("project", str(p["id"]), owner, os.path.realpath(str(folder)), ""),
                            p.get("name") or "Project"))
    except Exception:  # noqa: BLE001
        logger.debug("studio library: project scan failed", exc_info=True)
    return out


def scope_of(owner: Optional[str], scope_kind: str, scope_id: str):
    """The owner's chat / project scope, or StudioError 404."""
    from src.video.store import Scope
    if scope_kind == "project":
        from src.projects import store as projects
        if not projects.valid_id(scope_id) or not projects.exists(owner, scope_id):
            raise StudioError("Unknown project.", 404)
        folder = projects.files_dir(scope_id)
        return Scope("project", scope_id, owner, os.path.realpath(str(folder)), "")
    if not _owned_sessions(owner, [scope_id]):
        raise StudioError("Unknown chat.", 404)
    from src.workspace.files import chat_home
    home = chat_home(owner, scope_id, create=False)
    if not home:
        raise StudioError("That chat has no workspace folder.", 404)
    return Scope("chat", scope_id, owner, os.path.realpath(home), scope_id)


def _video_trash(scope, vid: str) -> Dict[str, Any]:
    from src.storyboard.store import _ws_root
    from src.video import store as VS
    from src.workspace import files
    path = VS.path_of(scope, vid)
    if not path.is_file():
        raise StudioError(f"No video edit list {vid!r}.", 404)
    root, prefix = _ws_root(scope)
    rel = "/".join(x for x in (prefix, C.VIDEO_SCOPE_FOLDER, path.name) if x)
    out = files.trash_paths(scope.owner, root, [rel])
    return {"token": (out.get("trashed") or [{}])[0].get("id") or ""}


def _video_deleted(scope) -> List[Dict[str, Any]]:
    from src.storyboard.store import _ws_root
    from src.workspace import files
    out: List[Dict[str, Any]] = []
    try:
        root, prefix = _ws_root(scope)
        who = files.data_owner(scope.owner, root)
        rows = files.trash_list(who)
    except Exception:  # noqa: BLE001
        return out
    want = "/".join(x for x in (prefix, C.VIDEO_SCOPE_FOLDER) if x) + "/"
    for row in rows:
        try:
            _slot, meta = files._slot(who, row["id"])
        except Exception:  # noqa: BLE001
            continue
        rel = str(meta.get("rel") or "")
        if os.path.realpath(str(meta.get("root") or "")) != os.path.realpath(root.path) or not rel.startswith(want) \
                or "/" in rel[len(want):] or not rel.endswith(".json"):
            continue
        out.append({"token": row["id"], "id": rel[len(want):-5], "deleted_at": row.get("deleted_at")})
    return out


# ── listing ───────────────────────────────────────────────────────────────

def _row(kind: str, name: str, label: str, *, builtin: bool = False, scope=None, where: str = "",
         description: str = "", updated: Any = None, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = {"ref": make_ref(kind, name, builtin=builtin, scope=scope), "kind": kind, "name": name,
           "label": label or name, "builtin": builtin, "description": str(description or "")[:240],
           "updated": updated, "where": where}
    if scope is not None:
        out["scope"] = scope.public()
    if extra:
        out.update(extra)
    return out


def preview_url(ref: str) -> str:
    """The item's preview picture (``previews.preview``; the web adds style / bones / anim)."""
    from urllib.parse import quote
    return f"/api/studio/library/preview?ref={quote(ref, safe='')}"


def _vault_rows(owner: Optional[str], kind: str, builtins: bool, thumbs: bool) -> List[Dict[str, Any]]:
    VL = _vl()
    rows: List[Dict[str, Any]] = []
    for it in VL.list_items(owner, kind):
        extra = {"page_id": it.get("page_id") or "", "path": it.get("path") or ""}
        if kind == "template":
            extra["template"] = it.get("template") or ""
        if kind == "motion":
            extra["clip_kind"] = it.get("kind") or "cycle"
        rows.append(_row(kind, it["name"], it["name"], description=it.get("description") or "", extra=extra))
    if builtins and kind == "rig":
        rows += _pack_rows({r["name"].casefold() for r in rows}, owner)
    if builtins and kind == "motion":
        from src.gallery.visuals import motions as MO
        have = {r["name"].casefold() for r in rows}
        for n in MO.names():
            if n.casefold() in have:
                continue
            clip = MO.builtin(n)
            rows.append(_row("motion", n, n.replace("_", " ").capitalize(), builtin=True,
                             description=f"{clip.get('kind')}, {clip.get('length', 0):g} s. "
                                         + str(clip.get("description") or ""),
                             extra={"clip_kind": clip.get("kind") or "cycle"}))
    return rows


def _pack_rows(have: Iterable[str], owner: Optional[str] = None) -> List[Dict[str, Any]]:
    """Asset pack items as built-in rigs ``style/item`` (preview = the pack poster), default folder
    ``Packs/<Style>/<Group>`` (the folder filter lists a style or one of its groups)."""
    from src.gallery.visuals import assets as AS, emoji_catalogue as EC
    try:
        group_names = dict(EC.groups())
    except (OSError, ValueError):
        group_names = {}
    have = set(have)
    from src.gallery import asset_packs as AP
    off = AP.state(owner)
    out = []
    for a in AS.rows():
        if not AS.is_on(a["style"], a["id"], off):
            continue
        name = f"{a['style']}/{a['id']}"
        if name.casefold() in have:
            continue
        style = C.ASSET_STYLE_LABELS.get(a["style"], a["style"])
        group = group_names.get(a["group"]) or a["group"].replace("_", " ").capitalize()
        out.append(_row("rig", name, a["name"], builtin=True,
                        description=f"{style} · {group}" + (f" · {a['subgroup']}" if a["subgroup"] else "")
                        + (f". {a['description']}" if a["description"] else ""),
                        extra={"pack": {"style": a["style"], "group": a["group"], "subgroup": a["subgroup"],
                                        "kind": a["kind"], "template": a["template"]},
                               "style": a["style"], "pack_folder": f"Packs/{style}/{group}"}))
    return out


def _scoped_rows(owner: Optional[str], kind: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for scope, title in scopes(owner):
        where = f"{'Project' if scope.kind == 'project' else 'Chat'}: {title}"
        try:
            if kind == "storyboard":
                from src.storyboard import store as SB
                for b in SB.list_boards(scope):
                    rows.append(_row("storyboard", b["id"], b.get("title") or b["id"], scope=scope, where=where,
                                     description=f"{b.get('panels', 0)} panels", updated=b.get("updated_at"),
                                     extra={"visual": b.get("visual")}))
            else:
                from src.video import store as VS
                from urllib.parse import urlencode
                for v in VS.list_videos(scope):
                    clip = ""
                    if VS.preview_path(scope, v["id"]) is not None:
                        clip = "/api/video/preview?" + urlencode({scope.kind: scope.id, "video": v["id"]})
                    rows.append(_row("video", v["id"], v.get("title") or v["id"], scope=scope, where=where,
                                     description=f"{v.get('clips', 0)} clips", updated=v.get("updated_at"),
                                     extra={"clip": clip}))
        except Exception:  # noqa: BLE001
            logger.debug("studio library: %s in %s failed", kind, scope.key, exc_info=True)
    return rows


def _sfx_rows(owner: Optional[str], builtins: bool) -> List[Dict[str, Any]]:
    from src.gallery import sfx
    out = []
    for s in sfx.list_sounds(owner):
        mine = s.get("source") == "mine"
        if not mine and not builtins:
            continue
        out.append(_row("sfx", s["name"], s.get("label") or s["name"], builtin=not mine,
                        description=", ".join(t for t in s.get("tags") or [] if t != "mine"),
                        extra={"url": f"/api/sfx/{s['name']}/file"}))
    return out


def _rows_of(owner: Optional[str], kind: str, builtins: bool, thumbs: bool) -> List[Dict[str, Any]]:
    if kind in _SCOPED:
        rows = _scoped_rows(owner, kind)
    elif kind == "sfx":
        rows = _sfx_rows(owner, builtins)
    else:
        rows = _vault_rows(owner, kind, builtins, thumbs)
    if thumbs:
        for r in rows:
            if r["kind"] != "video":
                r["preview"] = preview_url(r["ref"])
    return rows


def _matches(row: Dict[str, Any], q: str) -> bool:
    hay = " ".join([row["name"], row["label"], row.get("description") or "", row.get("where") or "",
                    row.get("folder") or "", " ".join(row.get("tags") or []),
                    " ".join(row.get("collections") or [])]).casefold()
    return all(w in hay for w in q.casefold().split())


def items(owner: Optional[str], *, query: str = "", kind: str = "", folder: Any = None, tag: str = "",
          collection: str = "", builtins: bool = True, thumbs: bool = True) -> Dict[str, Any]:
    """{items, kinds, folders, tags, collections, counts}. ``folder`` "" = top level only, None = every folder;
    a folder also lists its sub folders' items."""
    kind = str(kind or "").strip().lower()
    want = [k["kind"] for k in kinds()]
    if kind:
        if kind not in want:
            raise StudioError(f"kind: one of {', '.join(want)}.")
        want = [kind]
    state = _load(owner)
    rows: List[Dict[str, Any]] = []
    for k in want:
        try:
            rows += _rows_of(owner, k, builtins, thumbs)
        except Exception:  # noqa: BLE001
            logger.warning("studio library: listing %s failed", k, exc_info=True)
    for r in rows:
        r.update(_org_of(state, r["ref"]))
        if not r["folder"] and r.get("pack_folder"):
            r["folder"] = r["pack_folder"]
    all_tags = sorted({t for r in rows for t in r["tags"]}, key=str.casefold)
    folders = set(state["folders"]) | {r["folder"] for r in rows if r["folder"]}
    folders |= {"/".join(f.split("/")[:i]) for f in folders for i in range(1, f.count("/") + 1)}
    folders = sorted(folders, key=str.casefold)
    cols = list(dict.fromkeys(state["collections"] + [c for r in rows for c in r["collections"]]))
    counts: Dict[str, int] = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    if folder is not None:
        f = clean_folder(folder)
        rows = [r for r in rows if (r["folder"] == f or r["folder"].startswith(f + "/") if f else not r["folder"])]
    if tag:
        rows = [r for r in rows if tag.casefold() in {t.casefold() for t in r["tags"]}]
    if collection:
        rows = [r for r in rows if collection.casefold() in {c.casefold() for c in r["collections"]}]
    if query:
        rows = [r for r in rows if _matches(r, query)]
    return {"items": rows, "kinds": kinds(), "folders": folders, "tags": all_tags, "collections": cols,
            "counts": counts}


def find(owner: Optional[str], ref: str) -> Optional[Dict[str, Any]]:
    """The live item a ref names (its row), or None."""
    p = parse_ref(ref)
    kind = p["kind"]
    if kind in _SCOPED:
        try:
            scope = scope_of(owner, p["scope_kind"], p["scope_id"])
        except StudioError:
            return None
        if kind == "storyboard":
            from src.storyboard import store as SB
            hit = next((b for b in SB.list_boards(scope) if b["id"] == p["name"]), None)
            return _row(kind, hit["id"], hit.get("title") or hit["id"], scope=scope) if hit else None
        from src.video import store as VS
        hit = next((v for v in VS.list_videos(scope) if v["id"] == p["name"]), None)
        return _row(kind, hit["id"], hit.get("title") or hit["id"], scope=scope) if hit else None
    from src.gallery.visuals.saved_looks import key_of
    want = key_of(p["name"])
    for r in _rows_of(owner, kind, True, False):
        if r["builtin"] == p["builtin"] and key_of(r["name"]) == want:
            r.update(_org_of(_load(owner), r["ref"]))
            return r
    return None


# ── actions ───────────────────────────────────────────────────────────────

def _free_name(taken: Iterable[str], base: str) -> str:
    from src.gallery.visuals.saved_looks import clean_name, key_of
    have = {key_of(t) for t in taken}
    stem = clean_name(base)[:C.VISUAL_SAVED_NAME_MAX - 8].strip() or "Copy"
    name, n = f"{stem} copy", 2
    while key_of(name) in have:
        name, n = f"{stem} copy {n}", n + 1
    return name


def get_data(owner: Optional[str], ref: str) -> Dict[str, Any]:
    """Editable JSON of a vault item (saved or built-in), for the Studio item editor."""
    p = parse_ref(ref)
    kind = p["kind"]
    if kind in _SCOPED or kind == "sfx":
        raise StudioError(f"{kind} items open in their own window.")
    if p["builtin"]:
        from src.gallery.visuals import motions as MO
        key = str(p["name"]).strip().lower()
        if kind == "rig":
            from src.gallery.visuals import assets as AS
            data = AS.load(key)
            if data is None:
                raise StudioError(f"{ref}: no such built-in.", 404)
        elif kind == "motion" and key in MO._builtin_raw():
            data = {"name": key, **MO._builtin_raw()[key]}
        else:
            raise StudioError(f"{ref}: no such built-in.", 404)
        data = json.loads(json.dumps(data))
        return {"ref": ref, "kind": kind, "builtin": True, "data": data}
    hit = _vl().get(owner, kind, p["name"])
    if hit is None:
        raise StudioError(_vl().unknown(kind, p["name"], owner), 404)
    data = {k: v for k, v in hit.items() if k not in ("page_id", "path", "default")}
    return {"ref": ref, "kind": kind, "builtin": False, "data": data}


def save_data(owner: Optional[str], kind: str, data: Any, *, rename_from: str = "", author: str = "user",
              session_id: Optional[str] = None) -> Dict[str, Any]:
    """Save a vault item from the Studio item editor (same rules as its own save)."""
    kind = str(kind or "").strip().lower()
    if kind not in vault_kinds():
        raise StudioError(f"kind: one of {', '.join(vault_kinds())}.")
    if not isinstance(data, dict):
        raise StudioError("data: the item as a JSON object.")
    saved = _vl().save(owner, kind, data, author=author, session_id=session_id, rename_from=rename_from or None)
    ref = make_ref(kind, saved["name"])
    from src.studio import previews as SP
    SP.forget(owner, ref)
    if rename_from:
        SP.forget(owner, make_ref(kind, rename_from))
        _copy_org(owner, make_ref(kind, rename_from), ref)
    return find(owner, ref) or {"ref": ref}


def duplicate(owner: Optional[str], ref: str, *, name: str = "", author: str = "user",
              session_id: Optional[str] = None) -> Dict[str, Any]:
    """A copy next to the original (built-ins become saved items). Returns the new row."""
    p = parse_ref(ref)
    kind = p["kind"]
    if find(owner, ref) is None:
        raise StudioError(f"{ref}: no such item.", 404)
    if kind == "sfx":
        raise StudioError("sound effects cannot be duplicated; upload the file again under another name.")
    if kind == "storyboard":
        from src.storyboard import store as SB
        scope = scope_of(owner, p["scope_kind"], p["scope_id"])
        cur = next(b for b in SB.list_boards(scope) if b["id"] == p["name"])
        out = SB.save_as(scope, p["name"], clean_label(name) or f"{cur.get('title') or p['name']} copy", who="ui")
        new = make_ref(kind, out["id"], scope=scope)
    elif kind == "video":
        from src.video import store as VS
        scope = scope_of(owner, p["scope_kind"], p["scope_id"])
        cur = VS.read(scope, p["name"])
        if cur is None or cur.get("error"):
            raise StudioError("That edit list does not read; open it in the timeline to fix it first.", 409)
        taken = {v["id"] for v in VS.list_videos(scope)}
        base, n = VS.clean_id(f"{p['name']}-copy"), 2
        vid = base
        while vid in taken:
            vid, n = f"{base}-{n}", n + 1
        spec = dict(cur["spec"])
        spec["title"] = clean_label(name) or f"{spec.get('title') or p['name']} copy"
        VS.save(scope, vid, spec, base="", who="ui")
        new = make_ref(kind, vid, scope=scope)
    else:
        VL = _vl()
        taken = [r["name"] for r in VL.list_items(owner, kind)]
        if p["builtin"]:
            if kind == "rig":
                data = {"base": p["name"]}
            else:
                data = get_data(owner, ref)["data"]
        else:
            data = get_data(owner, ref)["data"]
        from src.gallery.visuals.saved_looks import clean_name
        stem = p["name"].split("/")[-1] if p["builtin"] else p["name"]
        data = {**data, "name": clean_name(name) or _free_name(taken, stem)}
        saved = VL.save(owner, kind, data, author=author, session_id=session_id)
        new = make_ref(kind, saved["name"])
    _copy_org(owner, ref, new)
    return find(owner, new) or {"ref": new}


def delete(owner: Optional[str], ref: str) -> Dict[str, Any]:
    """Move to the Trash. Returns {ref, token | page_id} for restore."""
    p = parse_ref(ref)
    kind = p["kind"]
    if p["builtin"]:
        raise StudioError("built-in items cannot be deleted (duplicate one to change it).")
    if find(owner, ref) is None:
        raise StudioError(f"{ref}: no such item.", 404)
    from src.studio import previews as SP
    SP.forget(owner, ref)
    if kind == "storyboard":
        from src.storyboard import store as SB
        out = SB.delete(scope_of(owner, p["scope_kind"], p["scope_id"]), p["name"])
        return {"ref": ref, "token": out.get("token") or ""}
    if kind == "video":
        return {"ref": ref, **_video_trash(scope_of(owner, p["scope_kind"], p["scope_id"]), p["name"])}
    if kind == "sfx":
        from src.gallery import sfx
        out = sfx.delete(owner, p["name"])
        return {"ref": ref, "token": out.get("token") or ""}
    out = _vl().delete(owner, kind, p["name"])
    return {"ref": ref, "page_id": out.get("page_id") or ""}


def deleted(owner: Optional[str]) -> List[Dict[str, Any]]:
    """Items in the Trash: [{ref, kind, name, label, where, token | page_id, deleted}]."""
    out: List[Dict[str, Any]] = []
    VL = _vl()
    for k in vault_kinds():
        for g in VL.deleted(owner, k):
            out.append({"ref": make_ref(k, g["name"]), "kind": k, "name": g["name"], "label": g["name"],
                        "page_id": g["page_id"], "deleted": g.get("deleted_ts"), "where": ""})
    for scope, title in scopes(owner):
        where = f"{'Project' if scope.kind == 'project' else 'Chat'}: {title}"
        try:
            from src.storyboard import store as SB
            for d in SB.deleted(scope):
                out.append({"ref": make_ref("storyboard", d["id"], scope=scope), "kind": "storyboard",
                            "name": d["id"], "label": d.get("title") or d["id"], "token": d["token"],
                            "deleted": d.get("deleted_at"), "where": where})
            for d in _video_deleted(scope):
                out.append({"ref": make_ref("video", d["id"], scope=scope), "kind": "video", "name": d["id"],
                            "label": d["id"], "token": d["token"], "deleted": d.get("deleted_at"), "where": where})
        except Exception:  # noqa: BLE001
            continue
    from src.gallery import sfx
    for d in sfx.deleted(owner):
        out.append({"ref": make_ref("sfx", d["name"]), "kind": "sfx", "name": d["name"], "label": d["name"],
                    "token": d["token"], "deleted": d["deleted_at"], "where": ""})
    return out


def restore(owner: Optional[str], ref: str, *, token: str = "", page_id: str = "") -> Dict[str, Any]:
    p = parse_ref(ref)
    kind = p["kind"]
    if kind == "storyboard":
        from src.storyboard import store as SB
        r = SB.restore_deleted(scope_of(owner, p["scope_kind"], p["scope_id"]), token, who="ui")
        return {"ref": make_ref(kind, r["id"], scope=scope_of(owner, p["scope_kind"], p["scope_id"]))}
    if kind == "video":
        from src.workspace import files
        from src.storyboard.store import _ws_root
        scope = scope_of(owner, p["scope_kind"], p["scope_id"])
        if token not in {d["token"] for d in _video_deleted(scope)}:
            raise StudioError("Nothing of that edit list in the Trash.", 404)
        root, _prefix = _ws_root(scope)
        got = files.trash_restore(files.data_owner(scope.owner, root), token)
        from pathlib import Path
        return {"ref": make_ref(kind, Path(str(got.get("path") or p["name"])).stem, scope=scope)}
    if kind == "sfx":
        from src.gallery import sfx
        try:
            sfx.restore(owner, p["name"], token=token)
        except sfx.SfxError as e:
            raise StudioError(str(e), 404) from e
        return {"ref": ref}
    back = _vl().restore(owner, kind, p["name"], page_id=page_id or None)
    return {"ref": make_ref(kind, back.get("name") or p["name"])}


# ── agent text ────────────────────────────────────────────────────────────

def describe_rows(listing: Dict[str, Any], *, limit: int = C.STUDIO_AGENT_LIST_MAX) -> str:
    rows = listing["items"]
    if not rows:
        return "Nothing in the Studio library matches."
    lines = []
    for r in rows[:limit]:
        bits = [r["kind"] + (" built-in" if r["builtin"] else "")]
        if r.get("where"):
            bits.append(r["where"])
        if r["folder"]:
            bits.append("folder " + r["folder"])
        if r["tags"]:
            bits.append("tags " + ", ".join(r["tags"]))
        if r["collections"]:
            bits.append("in " + ", ".join(r["collections"]))
        lines.append(f"- {r['ref']} ({'; '.join(bits)})")
    more = f"\n... {len(rows) - limit} more (narrow with query / kind / folder / tag)." \
        if len(rows) > limit else ""
    head = (f"{len(rows)} item(s). Folders: {', '.join(listing['folders']) or 'none'}. Collections: "
            f"{', '.join(listing['collections']) or 'none'}.")
    return head + "\n" + "\n".join(lines) + more
