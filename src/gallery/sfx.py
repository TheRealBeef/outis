"""sound-effects library for edit_video and cutout scenes.

Two sources, one name space: the bundled CC0 set (``SFX_BUNDLED_DIR``, made by scripts/dev/sfx_bundle.py)
and the owner's own uploads (vault ``Templates/Sounds/<name>.<ext>``, so they move with wiki backups). A
clip ``src`` of ``sfx:<name>`` resolves to the owner's sound of that name first, then the bundled one.
Delete moves the file to the wiki's ``.trash/``, listed in the app Trash.
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from src import constants as C

PREFIX = "sfx:"
_NAME = re.compile(r"[^a-z0-9_]+")


class SfxError(ValueError):
    pass


def clean_name(raw: Any) -> str:
    s = _NAME.sub("_", str(raw or "").strip().lower()).strip("_")[:C.SFX_NAME_MAX]
    return s


@lru_cache(maxsize=1)
def bundled() -> Dict[str, Dict[str, Any]]:
    try:
        with open(os.path.join(C.SFX_BUNDLED_DIR, "SOUNDS.json"), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    out = {}
    for row in data.get("sounds") or []:
        path = os.path.join(C.SFX_BUNDLED_DIR, row["name"] + ".wav")
        if os.path.isfile(path):
            out[row["name"]] = {**row, "source": "bundled", "path": path}
    return out


def _user_dir(owner: Optional[str], *, create: bool = False) -> Optional[Path]:
    from src.vault import store as vs
    try:
        root = vs.owner_root(owner or None, create=create)
    except Exception:  # noqa: BLE001
        return None
    d = root / C.VAULT_SOUNDS_FOLDER
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def _user_rows(owner: Optional[str]) -> Dict[str, Dict[str, Any]]:
    d = _user_dir(owner)
    if d is None:
        return {}
    out = {}
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return {}
    for fn in names:
        p = d / fn
        stem, ext = os.path.splitext(fn)
        if ext.lower() in C.SFX_EXTENSIONS and p.is_file() and not p.is_symlink():
            out[stem] = {"name": stem, "label": stem.replace("_", " ").capitalize(), "tags": ["mine"],
                         "source": "mine", "path": str(p), "bytes": p.stat().st_size}
    return out


def list_sounds(owner: Optional[str], *, query: str = "") -> List[Dict[str, Any]]:
    """Owner's sounds first, then the bundled ones not shadowed by them. ``query`` filters name / label / tags."""
    mine = _user_rows(owner)
    rows = list(mine.values()) + [r for k, r in bundled().items() if k not in mine]
    q = str(query or "").strip().lower()
    if q:
        rows = [r for r in rows if q in r["name"] or q in r["label"].lower() or any(q in t for t in r.get("tags", []))]
    return [{k: v for k, v in r.items() if k != "path"} for r in rows]


def resolve(owner: Optional[str], src: str) -> Path:
    name = clean_name(str(src or "")[len(PREFIX):] if str(src or "").startswith(PREFIX) else src)
    row = _user_rows(owner).get(name) or bundled().get(name)
    if not row:
        near = [r["name"] for r in list_sounds(owner) if name and (name in r["name"] or r["name"] in name)][:6]
        raise SfxError(f"sfx:{name} is not a sound in the library" + (f"; close: {', '.join(near)}" if near else "")
                       + " (find_cuts action=sfx lists them)")
    return Path(row["path"])


def is_audio(data: bytes) -> bool:
    """The bytes start like an audio container (the extension alone let a playlist or any other file through to the
    sandbox ffmpeg)."""
    head = bytes(data[:12])
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return True
    if head[:4] in (b"OggS", b"fLaC", b"\x1aE\xdf\xa3") or head[:3] == b"ID3" or head[4:8] == b"ftyp":
        return True
    return len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0


def save_upload(owner: Optional[str], filename: str, data: bytes, name: str = "") -> Dict[str, Any]:
    ext = os.path.splitext(str(filename or ""))[1].lower()
    if ext not in C.SFX_EXTENSIONS:
        raise SfxError(f"sound files: {', '.join(C.SFX_EXTENSIONS)}")
    if not data:
        raise SfxError("the file is empty")
    if len(data) > C.SFX_UPLOAD_MAX_BYTES:
        raise SfxError(f"over {C.SFX_UPLOAD_MAX_BYTES // (1024 * 1024)} MB")
    if not is_audio(data):
        raise SfxError("not a sound file (WAV, MP3, OGG / Opus, FLAC, M4A, AAC or WebM content expected)")
    key = clean_name(name or os.path.splitext(os.path.basename(filename))[0])
    if not key:
        raise SfxError("give the sound a name (letters, digits, _)")
    d = _user_dir(owner, create=True)
    if d is None:
        raise SfxError("no wiki store to keep your sounds in")
    for old in d.glob(key + ".*"):
        if old.is_file():
            old.unlink()
    dest = d / (key + ext)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, dest)
    return {"name": key, "source": "mine", "bytes": len(data)}


def delete(owner: Optional[str], name: str) -> Dict[str, Any]:
    """The file goes to the wiki's ``.trash/`` and is listed in the app Trash."""
    from src.vault import store as vs
    from src.vault import trash as vault_trash
    key = clean_name(name)
    row = _user_rows(owner).get(key)
    if not row:
        if key in bundled():
            raise SfxError(f"{key} is a bundled sound; only your own sounds can be deleted")
        raise SfxError(f"no sound of yours named {key}")
    src = Path(row["path"])
    root = vs.owner_root(owner or None)
    with vs._LOCK:
        trash = root / C.VAULT_TRASH_FOLDER
        trash.mkdir(parents=True, exist_ok=True)
        dest = vs._unique(trash / src.name)
        os.replace(src, dest)
        token = vault_trash.record_file(owner or None, dest.name, vs.rel_path(root, src))
    return {"name": key, "trashed": True, "token": token}


def deleted(owner: Optional[str]) -> List[Dict[str, Any]]:
    """Owner's sounds in the wiki ``.trash/``, newest first: [{name, token, deleted_at}]."""
    from src.vault import trash as vault_trash
    folder = C.VAULT_SOUNDS_FOLDER.rstrip("/")
    out = []
    for tok, rec in vault_trash._read_files(owner or None).items():
        rel = Path(str(rec.get("path") or ""))
        if (rel.parent.as_posix() == folder and rel.suffix.lower() in C.SFX_EXTENSIONS
                and vault_trash._valid_record(owner or None, tok, rec, want_dir=False) is not None):
            out.append({"name": rel.stem, "token": tok, "deleted_at": float(rec.get("deleted_at") or 0)})
    out.sort(key=lambda r: -r["deleted_at"])
    return out


def restore(owner: Optional[str], name: str, token: str = "") -> Dict[str, Any]:
    """That Trash entry (``token``), else the newest deleted sound of that name, back from the app Trash."""
    from src.vault import trash as vault_trash
    key = clean_name(name)
    if key in _user_rows(owner):
        raise SfxError(f"a sound named {key} exists again; rename one first")
    rows = [r for r in deleted(owner) if r["name"] == key]
    hits = [r["token"] for r in rows if token and r["token"] == token] or [r["token"] for r in rows]
    for tok in hits:
        try:
            vault_trash.restore_file(owner or None, tok)
            return {"name": key, "restored": True}
        except KeyError:
            continue
    raise SfxError(f"no deleted sound named {key} in the Trash")


def describe(owner: Optional[str] = None) -> str:
    rows = list_sounds(owner)
    return ("Sound effects (clip src \"sfx:<name>\" on an audio track, or scene \"sounds\": [{t, sfx}]): "
            + ", ".join(r["name"] + ("*" if r["source"] == "mine" else "") for r in rows)
            + ". * = the user's own. Bundled set: CC0 1.0.")
