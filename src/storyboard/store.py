"""Where storyboards live, versions, history and what the agent last saw.

Scope = the video timeline's (src/video/store.py ``scope_for``): a chat's folder, or the project folder when the
chat belongs to a project (its chats share the boards). Boards are ``<scope>/storyboards/<id>.json``; version =
hash of the file bytes; every save keeps the version it replaced under ``.history/<id>/`` (restore puts one
back). A save names the version it started from; another one on disk = conflict. ``.agent/<id>.json`` = the
board as the agent last read or wrote it ("Send to agent" posts the changes since)."""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.storyboard.doc import StoryboardError, stack, upgrade, validate
from src.video.store import Scope, ScopeError, file_hash, scope_for  # noqa: F401

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_LOCK = threading.RLock()
_SEEN: Dict[Tuple[str, str], str] = {}
_SEEN_MAX = 2000
_AGENT = ".agent"


class Conflict(ValueError):
    """Board changed since the caller read it."""

    def __init__(self, current: str, *, where: str = ""):
        self.current = current
        super().__init__(
            f"This storyboard changed since you read it{where} (now version {current}). Read it again "
            "(manage_storyboard action=read), make your change on that, and pass its version (version="
            f"\"{current}\" if nothing else changed).")


def _share(paths: List[str]) -> None:
    try:
        from src.workspace.files import default_root_path, share_agent_written
        share_agent_written(paths, ws=default_root_path())
    except Exception:
        pass


def boards_dir(scope: Scope, create: bool = False) -> Path:
    d = Path(scope.folder) / C.STORYBOARD_SCOPE_FOLDER
    if create:
        d.mkdir(parents=True, exist_ok=True)
        _share([str(d)])
    return d


def clean_id(bid: Any) -> str:
    v = str(bid or C.STORYBOARD_DEFAULT_ID).strip().lower().split("#", 1)[0]
    v = re.sub(r"[^a-z0-9_-]+", "-", v).strip("-")[:C.STORYBOARD_ID_MAX] or C.STORYBOARD_DEFAULT_ID
    if not _ID_RE.match(v):
        raise ScopeError("A storyboard id is letters, digits, - and _.")
    return v


def path_of(scope: Scope, bid: str) -> Path:
    return boards_dir(scope) / f"{clean_id(bid)}.json"


def _remember(who: str, path: Path, h: str) -> None:
    with _LOCK:
        _SEEN[(who, str(path))] = h
        while len(_SEEN) > _SEEN_MAX:
            _SEEN.pop(next(iter(_SEEN)))


def seen(who: str, path: Path) -> Optional[str]:
    with _LOCK:
        return _SEEN.get((who, str(path)))


def _stamp(path: Path) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime))


def read(scope: Scope, bid: str, *, who: str = "") -> Optional[Dict[str, Any]]:
    """{id, doc, hash, error, updated_at}; None when there is no such board. ``error``: the file does not
    validate (hand edit); doc is then {} or the raw object."""
    path = path_of(scope, bid)
    try:
        if path.is_symlink() or not path.is_file():
            return None
        data = path.read_bytes()
    except OSError:
        return None
    h = file_hash(data)
    if who:
        _remember(who, path, h)
    from src.storyboard.rig_pose import RIG_OWNER
    RIG_OWNER.set(scope.owner)
    out: Dict[str, Any] = {"id": clean_id(bid), "hash": h, "error": None, "notes": [], "updated_at": _stamp(path)}
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        out.update(doc={}, error=f"{path.name} is not valid JSON: {exc}")
        return out
    if isinstance(raw, dict) and _old(raw):
        new = _upgrade_file(scope, path, data, raw)
        if new is not None:
            data, raw = new
            h = file_hash(data)
            out["hash"] = h
            if who:
                _remember(who, path, h)
    try:
        out["doc"], out["notes"] = validate(raw)
    except StoryboardError as exc:
        out.update(doc=raw if isinstance(raw, dict) else {}, error="; ".join(exc.errors[:6]))
    return out


def _old(raw: Dict[str, Any]) -> bool:
    from src.gallery.visuals import units as U
    return U.version(raw) < C.VISUAL_UNITS_VERSION


def _upgrade_file(scope: Scope, path: Path, data: bytes, raw: Dict[str, Any]) -> Optional[Tuple[bytes, Dict[str, Any]]]:
    """A board stored before the shared placement convention in the new form (doc.upgrade: same picture), written
    over the file once (the old bytes kept in its history). None when it does not convert or validate (left
    as it is; reads report the error)."""
    try:
        doc, _n = validate(upgrade(raw))
    except (StoryboardError, ValueError, TypeError, KeyError):
        return None
    new = json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")
    with _LOCK:
        try:
            if path.read_bytes() != data:
                return None
            _keep_history(scope, path.stem, data)
            tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
            tmp.write_bytes(new)
            os.replace(tmp, path)
        except OSError:
            return new, doc
    return new, doc


def _history_dir(scope: Scope, bid: str) -> Path:
    return boards_dir(scope) / C.STORYBOARD_HISTORY_FOLDER / clean_id(bid)


def _keep_history(scope: Scope, bid: str, data: bytes) -> None:
    d = _history_dir(scope, bid)
    d.mkdir(parents=True, exist_ok=True)
    name = f"{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{int(time.time() * 1000) % 1000:03d}-{file_hash(data)}.json"
    (d / name).write_bytes(data)
    old = sorted(p for p in d.glob("*.json") if not p.is_symlink())
    for p in old[:-C.STORYBOARD_HISTORY_KEEP]:
        try:
            p.unlink()
        except OSError:
            pass


def save(scope: Scope, bid: str, raw: Any, *, base: Optional[str] = None, who: str = "",
         create: bool = True) -> Dict[str, Any]:
    """Validate and write (the replaced version goes into history); returns read(). ``base`` = version the
    caller started from ("" = new); None = the version ``who`` last read (agent calls). Raises
    StoryboardError / Conflict / ScopeError."""
    doc, notes = validate(raw)
    path = path_of(scope, bid)
    with _LOCK:
        cur_bytes = None
        try:
            if path.is_file() and not path.is_symlink():
                cur_bytes = path.read_bytes()
        except OSError:
            cur_bytes = None
        cur = file_hash(cur_bytes) if cur_bytes is not None else None
        expect = base if base is not None else (seen(who, path) if who else None)
        if cur is not None:
            if expect is None and base is None:
                raise Conflict(cur, where=" (it exists and this chat has not read it yet)")
            if expect != cur:
                raise Conflict(cur)
        elif base:
            raise Conflict("none (deleted)")
        elif not create:
            raise ScopeError("No such storyboard.", 404)
        boards_dir(scope, create=True)
        data = json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")
        if cur_bytes is not None and file_hash(data) == cur:
            out = read(scope, bid, who=who) or {}
            out["notes"] = notes
            return out
        if cur_bytes is not None:
            _keep_history(scope, bid, cur_bytes)
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        _share([str(path)])
    out = read(scope, bid, who=who) or {}
    out["notes"] = notes
    _ping(scope, bid)
    return out


def history(scope: Scope, bid: str) -> List[Dict[str, Any]]:
    """Earlier versions, newest first: {version, at, panels, blocks}."""
    d = _history_dir(scope, bid)
    out = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.json"), reverse=True):
        if p.is_symlink():
            continue
        try:
            data = p.read_bytes()
            raw = json.loads(data.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        panels = raw.get("panels") if isinstance(raw, dict) else None
        out.append({"version": file_hash(data), "at": _stamp(p), "title": (raw or {}).get("title") or "",
                    "panels": len(panels or []), "blocks": sum(len(x.get("blocks") or []) for x in panels or []
                                                                if isinstance(x, dict))})
    return out


def restore(scope: Scope, bid: str, version: str, *, base: Optional[str] = None, who: str = "") -> Dict[str, Any]:
    """Put an earlier version back (the current one goes into history like any save)."""
    d = _history_dir(scope, bid)
    want = str(version or "").strip()
    if d.is_dir() and want:
        for p in sorted(d.glob(f"*-{want}.json"), reverse=True):
            if p.is_symlink():
                continue
            raw = json.loads(p.read_bytes().decode("utf-8"))
            return save(scope, bid, upgrade(raw), base=base, who=who)
    raise ScopeError(f"No earlier version {want or '(none given)'} of this storyboard (action=history lists them).", 404)


def list_boards(scope: Scope) -> List[Dict[str, Any]]:
    d = boards_dir(scope)
    out: List[Dict[str, Any]] = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.json")):
        if p.name.startswith(".") or p.is_symlink() or not _ID_RE.match(p.stem):
            continue
        r = read(scope, p.stem)
        if r is None:
            continue
        doc = r.get("doc") or {}
        out.append({"id": p.stem, "title": doc.get("title") or p.stem, "hash": r["hash"],
                    "updated_at": r["updated_at"], "panels": len(doc.get("panels") or []),
                    "error": bool(r.get("error")), "based_on": doc.get("based_on"),
                    "visual": (doc.get("visual") or {}).get("image_id")})
    return out


def free_id(scope: Scope, want: Any) -> str:
    """``want`` as an id, ``-2``, ``-3`` ... when taken."""
    base = clean_id(want)
    bid, n = base, 2
    while path_of(scope, bid).exists():
        bid, n = clean_id(f"{base[:C.STORYBOARD_ID_MAX - 4]}-{n}"), n + 1
    return bid


def save_as(scope: Scope, bid: str, name: str, *, target: Optional[Scope] = None, who: str = "") -> Dict[str, Any]:
    """Copy the whole board (motion, references, notes included) into a new board named ``name`` in the same
    scope or ``target``; the copy records ``based_on``. History starts fresh."""
    src = read(scope, bid)
    if src is None or src.get("error"):
        raise ScopeError(f"No storyboard {clean_id(bid)!r} to copy.", 404)
    dest = target or scope
    title = " ".join(str(name or "").split())[:C.STORYBOARD_LABEL_MAX] or f"{src['doc'].get('title') or bid} copy"
    new_id = free_id(dest, title)
    doc = json.loads(json.dumps(src["doc"]))
    doc["title"] = title
    doc["based_on"] = {"board": src["id"], "title": src["doc"].get("title") or src["id"], "version": src["hash"],
                       **({"scope": f"{scope.kind}:{scope.id}"} if dest.key != scope.key else {})}
    doc.pop("visual", None)
    return save(dest, new_id, doc, base="", who=who)


def rename(scope: Scope, bid: str, name: str, *, base: Optional[str] = None, who: str = "") -> Dict[str, Any]:
    """New title and id (from the name); history and the agent's snapshot move along."""
    cur = read(scope, bid)
    if cur is None or cur.get("error"):
        raise ScopeError(f"No storyboard {clean_id(bid)!r}.", 404)
    if base is not None and base != cur["hash"]:
        raise Conflict(cur["hash"])
    title = " ".join(str(name or "").split())[:C.STORYBOARD_LABEL_MAX]
    if not title:
        raise ScopeError("rename: give the new name.")
    old = clean_id(bid)
    new_id = clean_id(title)
    new_id = old if new_id == old else free_id(scope, title)
    doc = dict(cur["doc"], title=title)
    with _LOCK:
        if new_id != old:
            for a, b in ((path_of(scope, old), path_of(scope, new_id)), (_history_dir(scope, old), _history_dir(scope, new_id)),
                         (_agent_path(scope, old), _agent_path(scope, new_id))):
                if a.exists():
                    b.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(a, b)
        r = save(scope, new_id, doc, base=file_hash(path_of(scope, new_id).read_bytes()), who=who)
    _ping(scope, old)
    return r


def _ws_root(scope: Scope):
    """(workspace Root, path of the scope folder inside it) for the app Trash."""
    from src.workspace import files
    if scope.kind == "project":
        root = files.resolve_root(scope.owner, root=f"{files.PROJECT_ROOT_PREFIX}{scope.id}")
    else:
        root = files.default_root()
        if root is None:
            raise ScopeError("No workspace is set up.", 409)
    base = os.path.realpath(root.path)
    rel = os.path.relpath(os.path.realpath(scope.folder), base)
    if rel.startswith(".."):
        raise ScopeError("This storyboard is outside the workspace.", 409)
    return root, ("" if rel == "." else rel.replace(os.sep, "/"))


def delete(scope: Scope, bid: str, *, base: Optional[str] = None) -> Dict[str, Any]:
    """Move the board file to the app Trash (workspace files; restorable from the Trash window or the board
    menu). Its history stays in the folder."""
    from src.workspace import files
    path = path_of(scope, bid)
    with _LOCK:
        if not path.is_file():
            raise ScopeError(f"No storyboard {clean_id(bid)!r}.", 404)
        if base is not None and base != file_hash(path.read_bytes()):
            raise Conflict(file_hash(path.read_bytes()))
        root, prefix = _ws_root(scope)
        rel = "/".join(x for x in (prefix, C.STORYBOARD_SCOPE_FOLDER, path.name) if x)
        out = files.trash_paths(scope.owner, root, [rel])
    _ping(scope, bid)
    tok = (out.get("trashed") or [{}])[0].get("id") or ""
    return {"token": tok, "id": clean_id(bid), "undo": out.get("undo")}


def deleted(scope: Scope) -> List[Dict[str, Any]]:
    """This scope's boards in the app Trash."""
    from src.workspace import files
    out = []
    try:
        root, prefix = _ws_root(scope)
        rows = files.trash_list(files.data_owner(scope.owner, root))
    except Exception:  # noqa: BLE001
        return out
    want = "/".join(x for x in (prefix, C.STORYBOARD_SCOPE_FOLDER) if x) + "/"
    for row in rows:
        try:
            _slot, meta = files._slot(files.data_owner(scope.owner, root), row["id"])
        except Exception:  # noqa: BLE001
            continue
        rel = str(meta.get("rel") or "")
        if os.path.realpath(str(meta.get("root") or "")) != os.path.realpath(root.path) or not rel.startswith(want) \
                or "/" in rel[len(want):] or not rel.endswith(".json"):
            continue
        stem = rel[len(want):-5]
        out.append({"token": row["id"], "id": stem, "title": stem, "deleted_at": row.get("deleted_at")})
    return out


def restore_deleted(scope: Scope, token: str, *, who: str = "") -> Dict[str, Any]:
    """Bring a board back from the app Trash (only one of this scope's)."""
    from src.workspace import files
    if token not in {d["token"] for d in deleted(scope)}:
        raise ScopeError("Nothing of this storyboard folder in the Trash under that name.", 404)
    root, _prefix = _ws_root(scope)
    got = files.trash_restore(files.data_owner(scope.owner, root), token)
    bid = Path(str(got.get("path") or "")).stem
    r = read(scope, bid, who=who)
    if r is None:
        raise ScopeError("It came back under another name; reload the storyboards.", 409)
    _ping(scope, bid)
    return r


def count(folder: Any) -> int:
    """Boards in a scope folder (project page tab)."""
    try:
        d = Path(folder) / C.STORYBOARD_SCOPE_FOLDER
        return sum(1 for p in d.glob("*.json") if not p.name.startswith(".") and _ID_RE.match(p.stem)) \
            if d.is_dir() else 0
    except Exception:
        return 0


# ── what the agent last saw ───────────────────────────────────────────────

def _agent_path(scope: Scope, bid: str) -> Path:
    return boards_dir(scope) / _AGENT / f"{clean_id(bid)}.json"


def agent_seen(scope: Scope, bid: str) -> Optional[Dict[str, Any]]:
    p = _agent_path(scope, bid)
    try:
        if p.is_symlink() or not p.is_file():
            return None
        doc, _ = validate(upgrade(json.loads(p.read_bytes().decode("utf-8"))))
        return doc
    except (OSError, ValueError, UnicodeDecodeError, StoryboardError):
        return None


def mark_agent_seen(scope: Scope, bid: str, doc: Dict[str, Any]) -> None:
    p = _agent_path(scope, bid)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def _ping(scope: Scope, bid: str) -> None:
    try:
        from src.app import live_events
        live_events.publish(scope.owner or "", C.STORYBOARD_PING_AREA, [scope.key, scope.id, bid], "board")
    except Exception:
        pass


def _pivot_pct(b: Dict[str, Any]) -> List[float]:
    """A block's turn pivot as [x %, y %] of its box (the thumbnail's transform-origin)."""
    from src.storyboard.render import pivot
    px, py = pivot(b)
    return [round((px - b["x"]) / max(1.0, float(b["w"])) * 100, 1), round((py - b["y"]) / max(1.0, float(b["h"])) * 100, 1)]


def card(scope: Scope, r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Chat card payload (``storyboard_card`` on the tool event): which board, the version shown, panel sketches
    (kind + box per block) for thumbnails. The card fetches the latest itself and says when it is newer."""
    doc = r.get("doc") or {}
    if r.get("error") or not doc.get("panels"):
        return None
    panels = []
    for p in doc["panels"][:C.STORYBOARD_CARD_PANELS]:
        panels.append({"id": p["id"], "title": p.get("title") or "", "duration": p.get("duration"),
                       "blocks": [[b["kind"], round(b["x"]), round(b["y"]), round(b["w"]), round(b["h"]),
                                   b.get("rotate") or 0, (b.get("style") or {}).get("colour") or "", _pivot_pct(b)]
                                  for b in stack(p["blocks"])[:C.STORYBOARD_CARD_BLOCKS]]})
    return {"board": r["id"], "scope": scope.public(), "session_id": scope.session_id or "",
            "version": r["hash"], "title": doc.get("title") or r["id"], "width": doc["width"],
            "height": doc["height"], "panel_count": len(doc["panels"]), "panels": panels,
            "updated_at": r.get("updated_at") or ""}
