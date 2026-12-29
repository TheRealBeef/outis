"""SVG visual-tool animations as an animated WebP, rendered once from the visual spec and cached per file
version. One render feeds video renders / inspect_media (video.sources.svg_raster), scene pictures
(gallery.visual_sources) and ``/api/visuals/{id}/export?fmt=webp`` (phones: Coil has no SVG decoder). Never
a request's grid tile: those use the saved file's poster (src/gallery/svg_posters.py)."""
from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict, Optional

from src import constants as C

_LOCKS: Dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


def file_key(path: Path) -> str:
    """Cache key of a file version: its sha256 (same value as the gallery row's ``file_hash``)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cached(key: str, quality: str = "final") -> Path:
    name = f"{key[:32]}.webp" if quality == "final" else f"{key[:32]}-{quality}.webp"
    return Path(C.VISUAL_RASTER_CACHE_DIR) / name


def webp(owner: Optional[str], spec: Dict[str, Any], key: str, quality: str = "final") -> Path:
    """Animated WebP of ``spec`` (``quality`` final, or draft = a quick small render; cached
    under ``key``; newest VISUAL_RASTER_CACHE_KEEP kept). Raises ``ValueError`` / ``VisualError`` when the spec
    does not render."""
    out = cached(key, quality)
    if out.is_file():
        return out
    with _lock(out.name):
        if out.is_file():
            return out
        from src.gallery.visual_sources import prepare
        from src.gallery.visuals import render
        fields = dict(spec.get("fields") or {})
        fields.setdefault("theme", spec.get("theme") or "dark")
        fields.setdefault("style", spec.get("style") or "classic")
        render_fields, _stored, _note = prepare(spec["template"], fields, owner=owner)
        if render_fields.get("_defaults") is not None:
            render_fields["_defaults"].quality = quality
        vis = render(spec["template"], render_fields, fmt="webp")
        cache = out.parent
        cache.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{threading.get_ident()}.part")
        tmp.write_bytes(vis.raster or vis.png)
        os.replace(tmp, out)
        old = sorted(cache.glob("*.webp"), key=lambda p: p.stat().st_mtime, reverse=True)[C.VISUAL_RASTER_CACHE_KEEP:]
        for p in old:
            try:
                p.unlink()
            except OSError:
                pass
    return out


def _owner_of(path: Path) -> tuple:
    """(found, owner) of the app vault holding ``path``."""
    from src.vault import store as vs
    real = os.path.abspath(os.fspath(path))
    for owner, root in vs.known_owner_roots():
        base = os.path.abspath(os.fspath(root))
        if real.startswith(base + os.sep):
            return True, owner
    return False, None


def for_file(path: Path, quality: str = "final") -> Optional[Path]:
    """Animated WebP of the SVG visual at ``path`` (spec beside it), or None (no spec, outside the app vaults,
    render failed). A full render: agent / job paths only, never a grid request."""
    path = Path(path)
    spec_path = path.with_name(path.name + C.VISUAL_SPEC_SUFFIX)
    try:
        if path.suffix.lower() != ".svg" or spec_path.is_symlink() or not spec_path.is_file():
            return None
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        if not isinstance(spec, dict) or not spec.get("template"):
            return None
        found, owner = _owner_of(path)
        if not found:
            return None
        return webp(owner, spec, file_key(path), quality)
    except Exception:
        return None
