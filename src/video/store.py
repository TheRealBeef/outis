"""Where edit_video edit lists live, version checks, and the media bin.

Scope = a chat's folder, or the project folder when the chat belongs to a project (every chat of the project
shares its videos). Edit lists are plain JSON files ``<scope>/videos/<video id>.json`` (the agent may also edit
them with its file tools); version = hash of the file bytes. A save names the version it started from; a
different one on disk = conflict (another chat, the timeline window or a file edit got there first)."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C
from src.video.spec import VideoError, validate

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_LOCK = threading.RLock()
_SEEN: Dict[Tuple[str, str], str] = {}
_SEEN_MAX = 2000


class ScopeError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Conflict(ValueError):
    """Edit list changed since the caller read it."""

    def __init__(self, current: str, *, where: str = ""):
        self.current = current
        super().__init__(
            f"This edit list changed since you read it{where} (now version {current}). Read it again "
            "(edit_video action=get, or reload the timeline), make your change on that, and save with its version.")


@dataclass
class Scope:
    kind: str
    id: str
    owner: Optional[str]
    folder: str
    session_id: str = ""

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.id}"

    def videos_dir(self, create: bool = False) -> Path:
        d = Path(self.folder) / C.VIDEO_SCOPE_FOLDER
        if create:
            d.mkdir(parents=True, exist_ok=True)
            _share([str(d)])
        return d

    def public(self) -> Dict[str, Any]:
        return {"kind": self.kind, "id": self.id}


def _share(paths: List[str]) -> None:
    try:
        from src.workspace.files import default_root_path, share_agent_written
        share_agent_written(paths, ws=default_root_path())
    except Exception:
        pass


def _project_of(owner: Optional[str], session_id: str) -> Optional[str]:
    try:
        from src.projects import store as projects
        p = projects.project_of_session(session_id, owner)
        return str(p["id"]) if p and p.get("id") else None
    except Exception:
        return None


def scope_for(owner: Optional[str], *, session_id: Optional[str] = None, project_id: Optional[str] = None) -> Scope:
    """Project scope (given, or the chat's project), else the chat's own folder."""
    from src.projects import store as projects
    sid = str(session_id or "").strip()
    pid = str(project_id or "").strip() or (_project_of(owner, sid) if sid else None)
    if pid:
        if not projects.exists(owner, pid):
            raise ScopeError("Unknown project.", 404)
        try:
            folder = projects.files_dir(pid, create=True)
        except Exception as exc:
            raise ScopeError(f"The project folder is not usable: {exc}", 409)
        return Scope("project", pid, owner, os.path.realpath(str(folder)), sid)
    if not sid:
        raise ScopeError("Give a chat or a project.", 400)
    from src.workspace.files import chat_home
    home = chat_home(owner, sid, create=True)
    if not home:
        raise ScopeError("This chat has no workspace folder (no workspace is set up).", 409)
    return Scope("chat", sid, owner, os.path.realpath(home), sid)


def clean_id(vid: Any) -> str:
    v = str(vid or C.VIDEO_DEFAULT_ID).strip().lower()
    v = re.sub(r"[^a-z0-9_-]+", "-", v).strip("-")[:C.VIDEO_ID_MAX] or C.VIDEO_DEFAULT_ID
    if not _ID_RE.match(v):
        raise ScopeError("A video id is letters, digits, - and _.")
    return v


def path_of(scope: Scope, vid: str) -> Path:
    return scope.videos_dir() / f"{clean_id(vid)}.json"


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _remember(who: str, path: Path, h: str) -> None:
    with _LOCK:
        _SEEN[(who, str(path))] = h
        while len(_SEEN) > _SEEN_MAX:
            _SEEN.pop(next(iter(_SEEN)))


def seen(who: str, path: Path) -> Optional[str]:
    with _LOCK:
        return _SEEN.get((who, str(path)))


def read(scope: Scope, vid: str, *, who: str = "") -> Optional[Dict[str, Any]]:
    """{id, spec, hash, notes, error} of one video, None when it has no edit list. ``error``: the file does not
    validate (hand edit); spec is then the raw JSON object (or {})."""
    path = path_of(scope, vid)
    try:
        if path.is_symlink() or not path.is_file():
            return None
        data = path.read_bytes()
    except OSError:
        return None
    h = file_hash(data)
    if who:
        _remember(who, path, h)
    out: Dict[str, Any] = {"id": clean_id(vid), "hash": h, "notes": [], "error": None,
                           "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(path.stat().st_mtime))}
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        out.update(spec={}, error=f"{path.name} is not valid JSON: {exc}")
        return out
    if isinstance(raw, dict) and _units(raw) < C.VISUAL_UNITS_VERSION:
        done = _upgrade_file(path, data, raw)
        if done is not None:
            raw, h = done
            out["hash"] = h
            if who:
                _remember(who, path, h)
    try:
        out["spec"], out["notes"] = validate(raw)
    except VideoError as exc:
        out.update(spec=raw if isinstance(raw, dict) else {}, error=exc.text())
    return out


def _units(raw: Dict[str, Any]) -> int:
    from src.gallery.visuals.units import version
    return version(raw)


def _upgrade_file(path: Path, data: bytes, raw: Dict[str, Any]) -> Optional[Tuple[Dict[str, Any], str]]:
    """An edit list stored before units 2 rewritten in the placement convention (placement.upgrade: same picture)
    and saved, once. None when it does not validate after (left as it is) or changed meanwhile."""
    from src.video.placement import upgrade
    try:
        spec, _notes = validate(upgrade(raw))
    except Exception:  # noqa: BLE001
        return None
    body = json.dumps(spec, ensure_ascii=False, indent=1).encode("utf-8")
    with _LOCK:
        try:
            if path.read_bytes() != data:
                return None
            tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
            tmp.write_bytes(body)
            os.replace(tmp, path)
        except OSError:
            return None
    _share([str(path)])
    return spec, file_hash(body)


def save(scope: Scope, vid: str, raw: Any, *, base: Optional[str] = None, who: str = "",
         create: bool = True) -> Dict[str, Any]:
    """Validate and write; returns read() of the result. ``base`` = version the caller started from ("" = new);
    None = the version ``who`` last read here (agent calls). Raises VideoError / Conflict."""
    spec, notes = validate(raw)
    path = path_of(scope, vid)
    with _LOCK:
        cur = None
        try:
            if path.is_file() and not path.is_symlink():
                cur = file_hash(path.read_bytes())
        except OSError:
            cur = None
        expect = base if base is not None else (seen(who, path) if who else None)
        if cur is not None:
            if expect is None and base is None:
                raise Conflict(cur, where=" (it exists and this chat has not read it yet)")
            if expect != cur:
                raise Conflict(cur)
        elif base:
            raise Conflict("none (deleted)")
        elif not create:
            raise ScopeError("No such video.", 404)
        scope.videos_dir(create=True)
        data = json.dumps(spec, ensure_ascii=False, indent=1).encode("utf-8")
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        _share([str(path)])
    out = read(scope, vid, who=who) or {}
    out["notes"] = notes
    _ping(scope, vid)
    return out


def delete(scope: Scope, vid: str, *, base: Optional[str] = None) -> bool:
    path = path_of(scope, vid)
    with _LOCK:
        if not path.is_file():
            return False
        cur = file_hash(path.read_bytes())
        if base is not None and base != cur:
            raise Conflict(cur)
        path.unlink()
    from src.video import jobs
    jobs.forget_video(scope, clean_id(vid))
    _ping(scope, vid)
    return True


def list_videos(scope: Scope) -> List[Dict[str, Any]]:
    d = scope.videos_dir()
    out = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("*.json")):
        if p.name.startswith(".") or p.is_symlink():
            continue
        vid = p.stem
        if not _ID_RE.match(vid):
            continue
        r = read(scope, vid)
        if r is None:
            continue
        spec = r.get("spec") or {}
        out.append({"id": vid, "title": spec.get("title") or vid, "hash": r["hash"], "updated_at": r["updated_at"],
                    "clips": sum(len(t.get("clips") or []) for t in spec.get("tracks") or []),
                    "error": bool(r.get("error"))})
    return out


def preview_path(scope: Scope, vid: str) -> Optional[Path]:
    for fmt in C.VIDEO_FORMATS:
        p = scope.videos_dir() / C.VIDEO_PREVIEW_NAME.format(vid=clean_id(vid), fmt=fmt)
        if p.is_file() and not p.is_symlink():
            return p
    return None


def card(scope: Scope, r: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Chat card payload (``video_card`` on the tool event): which timeline, the version shown, a sketch of its
    tracks ([kind, [[start, dur], ...]]) for the thumbnail. The card fetches the latest itself (live pings)."""
    if not r or r.get("error") or not isinstance(r.get("spec"), dict):
        return None
    from src.video.spec import place
    spec = r["spec"]
    try:
        placed = place(spec, {})
    except Exception:  # noqa: BLE001
        placed = {"tracks": [], "duration": 0}
    tracks = [[t.get("kind") or "", [[round(c["start"], 2), round(c["dur"], 2)] for c in (t.get("clips") or [])
                                     [:C.VIDEO_CARD_CLIPS]]] for t in (placed.get("tracks") or [])[:C.VIDEO_CARD_TRACKS]]
    w, h, _fps = C.VIDEO_PRESETS.get(spec.get("preset") or "", C.VIDEO_PRESETS[C.VIDEO_DEFAULT_PRESET])
    from src.video.freshness import render_key
    from src.video.jobs import preview_meta
    meta = preview_meta(scope, r["id"])
    if meta.get("spec_hash") == render_key(scope, r) and meta.get("duration"):
        placed["duration"] = meta["duration"]
    return {"video": r["id"], "scope": scope.public(), "session_id": scope.session_id or "", "version": r["hash"],
            "title": spec.get("title") or r["id"], "width": w, "height": h,
            "clip_count": sum(len(t.get("clips") or []) for t in spec.get("tracks") or []),
            "duration": round(float(placed.get("duration") or 0), 2), "tracks": tracks,
            "updated_at": r.get("updated_at") or ""}


def _ping(scope: Scope, vid: str) -> None:
    try:
        from src.app import live_events
        live_events.publish(scope.owner or "", C.VIDEO_PING_AREA, [scope.key, scope.id, vid], "edit_list")
    except Exception:
        pass


# ── back from the Gallery ─────────────────────────────────────────────────

def from_gallery(owner: Optional[str], image_id: str, *, scope: Optional["Scope"] = None, vid: Optional[str] = None,
                 who: str = "") -> Tuple["Scope", Dict[str, Any]]:
    """Put an edit_video render's kept edit list back on a timeline -> (scope, read()). Default scope = where it was
    made (its chat / project), default id = its video id; when that timeline now holds something else, a new id
    (``<id>-2``...) so nothing is overwritten. Raises ScopeError / VideoError."""
    from src.video import sources
    gid = str(image_id or "").strip().removeprefix("gallery:")
    row = sources._gallery_row(owner, gid) if gid else None
    side = sources.read_video_spec(row) if row is not None else None
    if not side or not isinstance(side.get("edit_list"), dict):
        raise ScopeError("That Gallery item is not a video render with its edit list.", 404)
    if scope is None:
        where = side.get("scope") or {}
        try:
            scope = (scope_for(owner, project_id=where["id"]) if where.get("kind") == "project"
                     else scope_for(owner, session_id=where.get("id")))
        except (ScopeError, KeyError, TypeError):
            raise ScopeError("The chat or project this video was made in is gone; open it from a chat instead.", 409)
    from src.video.placement import upgrade
    spec, _notes = validate(upgrade(side["edit_list"]))
    base = clean_id(vid or side.get("video_id") or C.VIDEO_DEFAULT_ID)
    want = json.dumps(spec, sort_keys=True)
    pick, n = base, 2
    while True:
        cur = read(scope, pick)
        if cur is None:
            return scope, save(scope, pick, spec, base="", who=who)
        if json.dumps(cur.get("spec") or {}, sort_keys=True) == want:
            if who:
                _remember(who, path_of(scope, pick), cur["hash"])
            return scope, cur
        pick, n = clean_id(f"{base}-{n}"), n + 1


# ── media bin ─────────────────────────────────────────────────────────────

_FILE_KINDS = {**{e: "video" for e in C.VAULT_FILE_TYPES.get("video", {})},
               **{e: "image" for e in C.VAULT_FILE_TYPES.get("image", {})},
               **{e: "audio" for e in C.VAULT_FILE_TYPES.get("audio", {})}}


def _scope_sessions(scope: Scope) -> List[str]:
    if scope.kind == "chat":
        return [scope.id]
    try:
        from src.projects import store as projects
        return [c["id"] for c in projects.chats(scope.owner, scope.id) if c.get("id")]
    except Exception:
        return [scope.session_id] if scope.session_id else []


def media_bin(scope: Scope, *, limit: int = C.VIDEO_MEDIA_BIN_MAX) -> List[Dict[str, Any]]:
    """Animations, visuals, videos and images made in the scope's chats (Gallery rows) plus media files in the
    scope folder. Each entry's ``src`` goes straight into a clip."""
    from core.database import GalleryImage, SessionLocal
    from src.vault.gallery import is_video_name, stable_url
    out: List[Dict[str, Any]] = []
    sids = _scope_sessions(scope)
    titles: Dict[str, str] = {}
    if sids:
        try:
            from core.database import Session
            with SessionLocal() as db:
                for s in db.query(Session.id, Session.name).filter(Session.id.in_(sids)).all():
                    titles[s[0]] = s[1] or ""
        except Exception:
            pass
        with SessionLocal() as db:
            q = db.query(GalleryImage).filter(GalleryImage.session_id.in_(sids), GalleryImage.is_active == True)  # noqa: E712
            q = q.filter(GalleryImage.owner == scope.owner) if scope.owner else q.filter(GalleryImage.owner.is_(None))
            for row in q.order_by(GalleryImage.created_at.desc()).limit(limit).all():
                name = row.vault_path or row.filename or ""
                kind = "video" if is_video_name(name) else ("animation" if row.animated else "image")
                out.append({"id": f"gallery:{row.id}", "src": f"gallery:{row.id}", "kind": kind,
                            "name": (row.prompt or os.path.basename(name))[:80], "from": "gallery",
                            "chat": titles.get(row.session_id or "", ""), "session_id": row.session_id,
                            "url": stable_url(row.id), "origin": row.origin or "",
                            "created_at": row.created_at.isoformat() + "Z" if row.created_at else None})
    base = Path(scope.folder)
    skip = {C.VIDEO_SCOPE_FOLDER}
    from src.workspace.files import agent_path
    for dirpath, dirnames, filenames in os.walk(base):
        rel_dir = os.path.relpath(dirpath, base)
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and not (rel_dir == "." and d in skip))
        for fn in sorted(filenames):
            ext = os.path.splitext(fn)[1].lower()
            if fn.startswith(".") or ext not in _FILE_KINDS:
                continue
            full = os.path.join(dirpath, fn)
            if os.path.islink(full):
                continue
            ap = agent_path(full)
            out.append({"id": ap, "src": ap, "kind": _FILE_KINDS[ext], "name": fn, "from": "file",
                        "path": os.path.relpath(full, base).replace(os.sep, "/"), "chat": "", "url": None,
                        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(os.path.getmtime(full)))})
            if len(out) >= limit * 2:
                break
    return out[: limit * 2]
