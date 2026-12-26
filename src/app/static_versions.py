"""content-hash URLs for the no-build frontend.

Every ``static/js`` / ``static/css`` file gets ``h=<hash of its bytes>``. Pages are served with an import map
(``/static/js/x.js`` and each ``x.js?v=<token>`` spelling found in the sources -> the same URL plus ``h=``) and
their ``src`` / ``href`` attributes rewritten the same way, so a module keeps one identity per spelling as
before. ``h=`` URLs that match the file's current hash are served ``immutable``; anything else revalidates.
The service worker reads ``/static-versions.json`` to precache hashed URLs and keeps unchanged files across
cache bumps. Hashes follow file edits (stat checked per call, bytes re-read only for changed files).
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import threading
from typing import Dict, Optional, Tuple

from src.constants import STATIC_HASH_CHARS, STATIC_HASH_RECHECK_SECONDS, STATIC_VERSIONED_DIRS

_LOCK = threading.Lock()
_FILES: Dict[str, Tuple[int, int, str]] = {}
_STATE: Dict[str, object] = {"key": None, "map": None, "at": 0.0}
_SPEC = re.compile(r"""(['"`])((?:\.{1,2}/|/static/)[^'"`\s]*?\.js\?v=[A-Za-z0-9_.-]+)\1""")
_ATTR = re.compile(r"""\b(src|href)=(["'])(/static/[^"'?#]+\.(?:js|css))(\?v=[A-Za-z0-9_.-]+)?\2""")


def _static_dir() -> str:
    from src.constants import STATIC_DIR
    return STATIC_DIR


def _walk() -> Dict[str, Tuple[str, int, int]]:
    """url path -> (file path, mtime_ns, size) of hashed files."""
    root = _static_dir()
    out: Dict[str, Tuple[str, int, int]] = {}
    for sub in STATIC_VERSIONED_DIRS:
        base = os.path.join(root, sub)
        for dirpath, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for name in files:
                if not name.endswith((".js", ".css")) or name.startswith("."):
                    continue
                path = os.path.join(dirpath, name)
                try:
                    st = os.stat(path)
                except OSError:
                    continue
                rel = os.path.relpath(path, root).replace(os.sep, "/")
                out["/static/" + rel] = (path, st.st_mtime_ns, st.st_size)
    return out


def _hash_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:STATIC_HASH_CHARS]


def hashes() -> Dict[str, str]:
    """``{url path: hash}``; files re-stat'ed at most every STATIC_HASH_RECHECK_SECONDS, bytes re-read
    only for changed files."""
    import time
    now = time.monotonic()
    with _LOCK:
        if _STATE["key"] is not None and now - float(_STATE["at"]) < STATIC_HASH_RECHECK_SECONDS:
            return {u: v[2] for u, v in _FILES.items()}
    found = _walk()
    key = hash(tuple(sorted((u, m, s) for u, (_p, m, s) in found.items())))
    with _LOCK:
        _STATE["at"] = now
        if _STATE["key"] == key:
            return {u: v[2] for u, v in _FILES.items()}
        for url, (path, mtime, size) in found.items():
            old = _FILES.get(url)
            if old is None or old[0] != mtime or old[1] != size:
                try:
                    _FILES[url] = (mtime, size, _hash_file(path))
                except OSError:
                    _FILES.pop(url, None)
        for url in [u for u in _FILES if u not in found]:
            del _FILES[url]
        _STATE.update(key=key, map=None, preloads=None)
        return {u: v[2] for u, v in _FILES.items()}


def versioned(path: str, query: str = "", table: Optional[Dict[str, str]] = None) -> str:
    """``path`` + its query (``?v=..`` kept, so spellings stay apart) + ``h=``; unchanged when unknown."""
    table = hashes() if table is None else table
    h = table.get(path)
    if not h:
        return path + query
    return f"{path}{query}{'&' if query else '?'}h={h}"


def _spellings(table: Dict[str, str]) -> set:
    """``(path, ?v=..)`` spellings imported anywhere in the sources (relative ones resolved)."""
    root = _static_dir()
    out: set = set()
    texts = [(u, os.path.join(root, u[len("/static/"):])) for u in table if u.endswith(".js")]
    texts.append(("/", os.path.join(root, "index.html")))
    for url, path in texts:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        specs = [m.group(2) for m in _SPEC.finditer(text)]
        specs += [m.group(3) + m.group(4) for m in _ATTR.finditer(text) if m.group(4)]
        for spec in specs:
            target, _q, query = spec.partition("?")
            if target.startswith(("http:", "https:", "//")):
                continue
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(url), target)) \
                if not target.startswith("/") else posixpath.normpath(target)
            if resolved in table:
                out.add((resolved, "?" + query))
    return out


def import_map() -> str:
    """The page's import map (JSON text, safe inside <script>)."""
    table = hashes()
    with _LOCK:
        cached = _STATE.get("map")
    if isinstance(cached, str):
        return cached
    imports = {u: versioned(u, "", table) for u in table if u.endswith(".js")}
    for path, query in sorted(_spellings(table)):
        if path.endswith(".js"):
            imports[path + query] = versioned(path, query, table)
    text = json.dumps({"imports": imports}, separators=(",", ":")).replace("</", "<\\/")
    with _LOCK:
        _STATE["map"] = text
    return text


_STATIC_IMPORT = re.compile(r"""^\s*(?:import|export)\s+(?:[\w*${}\s,]*?\s+from\s+)?(['"])([^'"\n]+)\1""", re.M)
_MODULE_TAG = re.compile(r"""<script\b[^>]*\btype=["']module["'][^>]*\bsrc=["'](/static/[^"'?#]+\.js)(\?v=[A-Za-z0-9_.-]+)?["']""")


def module_graph(html: str, table: Optional[Dict[str, str]] = None) -> list:
    """Hashed URLs of every module the page's module scripts load statically, entry order first. Local
    patch: the page preloads them (modulepreload) so the browser fetches the graph in parallel, not import
    by import."""
    table = hashes() if table is None else table
    root = _static_dir()
    seen: Dict[str, None] = {}
    queue = [(m.group(1), m.group(2) or "") for m in _MODULE_TAG.finditer(html)]
    while queue:
        path, query = queue.pop(0)
        key = path + query
        if key in seen or path not in table:
            continue
        seen[key] = None
        try:
            with open(os.path.join(root, path[len("/static/"):]), encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        for m in _STATIC_IMPORT.finditer(text):
            spec = m.group(2)
            if spec.startswith(("http:", "https:", "//")) or not spec.startswith((".", "/")):
                continue
            target, _q, q = spec.partition("?")
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(path), target)) \
                if not target.startswith("/") else posixpath.normpath(target)
            if q and not q.startswith("v="):
                continue
            queue.append((resolved, ("?" + q) if q else ""))
    return [versioned(k.split("?", 1)[0], ("?" + k.split("?", 1)[1]) if "?" in k else "", table) for k in seen]


def _preload_links(html: str) -> str:
    with _LOCK:
        cached = _STATE.get("preloads")
    if isinstance(cached, str):
        return cached
    links = "\n".join(f'  <link rel="modulepreload" href="{u}">' for u in module_graph(html))
    with _LOCK:
        _STATE["preloads"] = links
    return links


def rewrite_html(html: str) -> str:
    """``src`` / ``href`` of hashed files -> their hashed URLs; ``{{IMPORT_MAP}}`` filled."""
    table = hashes()

    def sub(m: "re.Match") -> str:
        attr, quote, path, query = m.group(1), m.group(2), m.group(3), m.group(4) or ""
        return f"{attr}={quote}{versioned(path, query, table)}{quote}"
    if "<!--{{MODULE_PRELOADS}}-->" in html:
        html = html.replace("<!--{{MODULE_PRELOADS}}-->", _preload_links(html))
    html = _ATTR.sub(sub, html)
    if "{{IMPORT_MAP}}" in html:
        html = html.replace("{{IMPORT_MAP}}", import_map())
    return html


def is_current(url_path: str, h: str) -> bool:
    """``h`` is ``url_path``'s current hash (safe to cache forever)."""
    return bool(h) and hashes().get(url_path) == h


def manifest() -> Dict[str, str]:
    """``/static-versions.json``: ``{url path: hash}`` for the service worker."""
    return hashes()
