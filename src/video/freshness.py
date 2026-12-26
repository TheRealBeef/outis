"""Render key of an edit list = its file hash + a stat fingerprint of every source a render reads, so a source
changed in place (a Gallery visual replaced under the same id, a workspace file re-saved, a saved rig /
motion / look edited) makes the preview stale and the next render draw it again (was: the edit list's hash
alone; an unchanged list kept its first preview for good).

Cheap on purpose (status polls call it): one Gallery row lookup per id, ``os.stat`` per file, no hashing of
media. Covered: clip ``src`` (``gallery:``, ``sfx:``, workspace paths), ``gallery:`` ids and file paths named
anywhere in a clip (inline visuals, refs) or in a Gallery SVG's visual spec, and the owner's saved visual library
(rigs, motions, looks, faces, effects...) when an animation clip draws through the scene engine. Not covered:
data read through other stores (documents, entities) and TTS voices (the edit list names them).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Set

from src import constants as C

logger = logging.getLogger(__name__)

_FILE_LIKE = re.compile(r"\.[A-Za-z0-9]{1,5}$")


def _stat(path: Any) -> str:
    try:
        st = os.stat(path)
    except (OSError, ValueError, TypeError):
        return "-"
    return f"{st.st_size}:{st.st_mtime_ns}"


class _Walk:
    def __init__(self, scope) -> None:
        self.scope = scope
        self.owner = getattr(scope, "owner", None)
        self.parts: List[str] = []
        self.seen: Set[str] = set()
        self.library = False

    def add(self, key: str, value: str) -> None:
        self.parts.append(f"{key}={value}")

    def full(self) -> bool:
        return len(self.seen) >= C.VIDEO_RENDER_KEY_MAX_REFS

    def gallery(self, ref: str, depth: int = 0) -> None:
        if ref in self.seen or self.full():
            return
        self.seen.add(ref)
        from src.video.sources import _gallery_row
        row = _gallery_row(self.owner, ref[len("gallery:"):].strip())
        if row is None or not row.vault_path:
            self.add(ref, "gone")
            return
        from src.vault import gallery as vg
        from src.vault import store as vs
        try:
            root = vs.owner_root(self.owner or None)
            path = vs.confine(root, row.vault_path)
            side = vs.confine(root, vg._spec_rel(row.vault_path))
        except Exception:  # noqa: BLE001  # a fingerprint never fails
            self.add(ref, "out")
            return
        self.add(ref, f"{row.vault_path}|{row.file_hash or ''}|{_stat(path)}|{_stat(side)}")
        if str(row.vault_path).lower().endswith(".svg"):
            spec = vg.read_spec(row)
            if isinstance(spec, dict):
                self.library = True
                if depth < C.VIDEO_RENDER_KEY_DEPTH:
                    self.walk(spec, depth + 1)

    def file(self, raw: str) -> None:
        if raw in self.seen or self.full():
            return
        self.seen.add(raw)
        if raw.startswith("sfx:"):
            from src.gallery import sfx
            try:
                self.add(raw, _stat(sfx.resolve(self.owner, raw)))
            except Exception:  # noqa: BLE001
                self.add(raw, "-")
            return
        from src.video.sources import _confined
        got = "-"
        try:
            got = _stat(_confined(self.scope, raw))
        except Exception:  # noqa: BLE001
            pass
        if got == "-":
            try:
                from src.vault import store as vs
                got = _stat(vs.confine(vs.owner_root(self.owner or None), raw.lstrip("/")))
            except Exception:  # noqa: BLE001
                pass
        self.add(raw, got)

    def walk(self, node: Any, depth: int = 0) -> None:
        if self.full():
            return
        if isinstance(node, dict):
            for v in node.values():
                self.walk(v, depth)
        elif isinstance(node, list):
            for v in node:
                self.walk(v, depth)
        elif isinstance(node, str):
            s = node.strip()
            if not s or len(s) > C.VIDEO_RENDER_KEY_REF_MAX_CHARS or "\n" in s:
                return
            if s.startswith("gallery:"):
                self.gallery(s, depth)
            elif s.startswith("sfx:") or _FILE_LIKE.search(s):
                self.file(s)

    def library_stamp(self) -> None:
        try:
            from src.gallery import visual_library as VL
            for kind in VL.KINDS:
                folder = VL._folder(self.owner, kind)
                try:
                    with os.scandir(folder) as it:
                        rows = sorted(f"{e.name}:{_stat(e.path)}" for e in it if e.name.endswith(".md"))
                except OSError:
                    rows = []
                self.add(f"lib:{kind}", hashlib.sha256("|".join(rows).encode()).hexdigest()[:12])
            self.add("lib:default", _stat(VL._state_path(self.owner)))
        except Exception:  # noqa: BLE001
            logger.debug("video: library fingerprint failed", exc_info=True)


def render_key(scope, cur: Optional[Dict[str, Any]]) -> Optional[str]:
    """Render key of a ``store.read`` result (None without one). Same edit list + same sources = same key."""
    if not cur:
        return None
    base = str(cur.get("hash") or "")
    spec = cur.get("spec")
    if cur.get("error") or not isinstance(spec, dict):
        return base
    w = _Walk(scope)
    try:
        for tr in spec.get("tracks") or []:
            for c in tr.get("clips") or []:
                if tr.get("kind") == "animation" and c.get("visual"):
                    w.library = True
                w.walk(c)
        if w.library:
            w.library_stamp()
    except Exception:  # noqa: BLE001
        logger.debug("video: source fingerprint failed", exc_info=True)
        return base
    if not w.parts:
        return base
    tail = hashlib.sha256(json.dumps(w.parts).encode("utf-8")).hexdigest()[:8]
    return f"{base}-{tail}"
