"""What takes space in a workspace folder (file browser > Space).

One breadth-first walk with ``os.scandir``: sizes are file lengths, links are never followed, a hard-linked file
counts once. Names the listing hides (dot names, hard links, denied files) are summed as ``unlisted``, never named;
except hidden folders a tool can make again (``.venv``), which the delete route accepts too (``removable``).
A walk past ``WORKSPACE_SPACE_SECONDS`` stops and is flagged ``partial``: every size is then "at least".
"""
import heapq
import json
import os
import shutil
import stat
import threading
import time
from collections import OrderedDict, deque
from typing import Any, Dict, Iterator, List, Optional, Tuple

from src import constants as C
from src.workspace import files as wf

_MONTH_SECONDS = 365.25 / 12 * 86400
_CHECK_EVERY = 512  # entries between two looks at the clock


class _Dir:
    __slots__ = ("name", "parent", "hidden", "dirs", "files", "more", "more_size", "unlisted", "unlisted_size",
                 "size", "count", "unreadable", "partial", "git", "sealed")

    def __init__(self, name: str, parent: Optional["_Dir"], hidden: bool = False):
        self.name, self.parent, self.hidden = name, parent, hidden
        self.dirs: List["_Dir"] = []
        self.files: List[Tuple[int, str]] = []  # biggest first, WORKSPACE_SPACE_ROWS at most
        self.more = self.more_size = self.unlisted = self.unlisted_size = self.size = self.count = 0
        self.unreadable = self.partial = self.git = False
        self.sealed = False  # something below could not be read


class _Walk:
    """One measured folder."""

    def __init__(self, root: wf.Root, rel: str, hidden: bool):
        self.root, self.rel, self.hidden = root, rel, hidden
        self.top = _Dir(rel.rsplit("/", 1)[-1], None)
        self.at = time.time()
        self.links = self.denied = self.unreadable = 0
        # by age in months, so "unchanged for N months" needs no second walk
        self.ages: List[List[Tuple[int, str, float]]] = [[] for _ in range(C.WORKSPACE_SPACE_MONTHS_MAX + 1)]

    def run(self) -> "_Walk":
        from src.tools.execution import readable_roots_memo
        deadline = time.monotonic() + C.WORKSPACE_SPACE_SECONDS
        snap = wf._snapshot()
        base = os.path.join(self.root.path, self.rel) if self.rel else self.root.path
        st = os.lstat(base)
        order: List[_Dir] = []
        seen = {(st.st_dev, st.st_ino)}
        queue = deque([(self.top, base, (st.st_dev, st.st_ino))])
        with readable_roots_memo():
            while queue:
                node, path, ident = queue.popleft()
                order.append(node)
                if time.monotonic() > deadline:
                    node.partial = True
                    continue
                self._scan(node, path, ident, queue, seen, snap, deadline)
        for node in reversed(order):  # children come after their folder
            up = node.parent
            if up is not None:
                up.size += node.size
                up.count += node.count
                up.partial = up.partial or node.partial
                up.git = up.git or node.git
                up.sealed = up.sealed or node.sealed or node.unreadable
        self.at = time.time()
        return self

    def _scan(self, node: _Dir, path: str, ident, queue, seen, snap, deadline: float) -> None:
        files: List[Tuple[int, str]] = []
        n = 0
        fd = -1
        try:
            fd = os.open(path, wf._DIR_FLAGS)
            st = os.fstat(fd)
            if (st.st_dev, st.st_ino) != ident:  # replaced since it was listed
                raise OSError("replaced")
            with os.scandir(fd) as it:
                for e in it:
                    n += 1
                    if n % _CHECK_EVERY == 0 and time.monotonic() > deadline:
                        node.partial = True
                        break
                    self._entry(node, path, e, files, queue, seen, snap)
        except OSError:
            node.unreadable = True
            self.unreadable += 1
        finally:
            if fd >= 0:
                os.close(fd)
        node.files = heapq.nlargest(C.WORKSPACE_SPACE_ROWS, files)
        node.more = len(files) - len(node.files)
        node.more_size = sum(f[0] for f in files) - sum(f[0] for f in node.files)

    def _entry(self, node: _Dir, path: str, e: os.DirEntry, files, queue, seen, snap) -> None:
        if e.name == ".git":
            node.git = True
        if e.is_symlink():
            self.links += 1
            return
        try:
            st = e.stat(follow_symlinks=False)
        except OSError:  # gone since
            return
        dot = wf._hidden(e.name)
        full = os.path.join(path, e.name)
        ident = (st.st_dev, st.st_ino)
        if stat.S_ISDIR(st.st_mode):
            if ident in seen:  # mounted twice
                return
            seen.add(ident)
            if wf._denied(self.root, full, snap):
                self.denied += 1
                return
            child = _Dir(e.name, node, node.hidden or dot)
            node.dirs.append(child)
            queue.append((child, full, ident))
            return
        if not stat.S_ISREG(st.st_mode):
            return
        linked = st.st_nlink > 1
        if linked:
            if ident in seen:
                return
            seen.add(ident)
        node.size += st.st_size
        node.count += 1
        if linked or (dot and not self.hidden):
            node.unlisted += 1
            node.unlisted_size += st.st_size
            return
        files.append((st.st_size, e.name))
        if node.hidden or dot:  # shown, but not opened or deleted here
            return
        age = int(min(max(0.0, (self.at - st.st_mtime) / _MONTH_SECONDS), C.WORKSPACE_SPACE_MONTHS_MAX))
        heap = self.ages[age]
        full_heap = len(heap) >= C.WORKSPACE_SPACE_TOP_FILES
        if (full_heap and st.st_size <= heap[0][0]) or wf._denied(self.root, full, snap):
            return
        item = (st.st_size, os.path.relpath(full, self.root.path).replace(os.sep, "/"), st.st_mtime)
        (heapq.heappushpop if full_heap else heapq.heappush)(heap, item)

    def find(self, rel: str) -> Optional[_Dir]:
        """The measured folder ``rel`` at or below this one."""
        if rel == self.rel:
            return self.top
        if self.rel and not rel.startswith(self.rel + "/"):
            return None
        node = self.top
        for part in rel[len(self.rel) + 1 if self.rel else 0:].split("/"):
            node = next((d for d in node.dirs if d.name == part), None)
            if node is None:
                return None
        return node

    def biggest(self, months: int) -> List[Tuple[int, str, float]]:
        return heapq.nlargest(C.WORKSPACE_SPACE_TOP_FILES, (f for heap in self.ages[months:] for f in heap))


# ── cache ─────────────────────────────────────────────────────────────────

_CACHE: "OrderedDict[tuple, _Walk]" = OrderedDict()
_LOCK = threading.Lock()
_WALKING = threading.Lock()  # one walk at a time
_GENERATION = 0  # moves on forget(), so a walk that ran across a change is not kept


def forget(root_path: str) -> None:
    """Drop measurements of folders in, or around, ``root_path`` (its files changed here)."""
    global _GENERATION
    with _LOCK:
        _GENERATION += 1
        for key in [k for k in _CACHE if k[1] == root_path or k[1].startswith(root_path + os.sep)
                    or root_path.startswith(k[1] + os.sep)]:
            del _CACHE[key]


def _cached(who: tuple, rel: str, hidden: bool, *, exact: bool, since: float = 0.0) -> Optional[Tuple[_Walk, _Dir]]:
    now = time.time()
    with _LOCK:
        for key in [k for k, w in _CACHE.items() if now - w.at > C.WORKSPACE_SPACE_CACHE_SECONDS]:
            del _CACHE[key]
        for key, walk in _CACHE.items():
            if key[:3] != who or walk.hidden != hidden or walk.at < since:
                continue
            node = walk.top if walk.rel == rel else (None if exact else walk.find(rel))
            if node is None or (node is not walk.top and node.partial):
                continue
            _CACHE.move_to_end(key)
            return walk, node
    return None


def _measured(owner: Optional[str], root: wf.Root, rel: str, hidden: bool, *, exact: bool,
              fresh: bool) -> Tuple[_Walk, _Dir]:
    who = (owner or "", root.path, root.kind)
    asked = time.time()
    hit = None if fresh else _cached(who, rel, hidden, exact=exact)
    if hit:
        return hit
    with _WALKING:
        hit = _cached(who, rel, hidden, exact=exact, since=asked if fresh else 0.0)
        if hit:
            return hit
        generation = _GENERATION
        walk = _Walk(root, rel, hidden).run()
        with _LOCK:
            if generation == _GENERATION:
                _CACHE[(*who, rel, hidden)] = walk
                _CACHE.move_to_end((*who, rel, hidden))
                while len(_CACHE) > C.WORKSPACE_SPACE_CACHE_ENTRIES:
                    _CACHE.popitem(last=False)
    return walk, walk.top


# ── answer ────────────────────────────────────────────────────────────────

def _disposable(walk: _Walk, d: _Dir, rel: str) -> bool:
    """A hidden folder in a visible one that may go to the Trash; the delete route checks again, to the bottom."""
    if (walk.root.read_only or not d.hidden or (d.parent and d.parent.hidden)
            or d.git or d.unreadable or d.sealed or d.partial):
        return False
    from pathlib import Path
    from src.projects import purge_sort
    hit = d.name != ".git" and purge_sort.rebuildable(Path(walk.root.path) / rel, ())
    return bool(hit) and not hit[1]


def _node(walk: _Walk, node: _Dir, rel: str, total: int, depth: int, snap) -> Dict[str, Any]:
    """``node`` with its biggest children, ``depth`` levels deep; the rest summed as ``smaller`` / ``unlisted``."""
    first = depth == C.WORKSPACE_SPACE_DEPTH
    out: Dict[str, Any] = {"name": node.name, "path": rel, "kind": "folder", "size": node.size, "files": node.count}
    for flag in ("unreadable", "partial"):
        if getattr(node, flag):
            out[flag] = True
    if node.hidden:
        out["hidden"] = True
    if not depth:
        return out
    limit = C.WORKSPACE_SPACE_ROWS if first else C.WORKSPACE_SPACE_RING_ITEMS
    least = 0 if first else total * C.WORKSPACE_SPACE_MIN_SHARE
    free = {d.name for d in node.dirs if d.hidden and d.size >= least
            and _disposable(walk, d, f"{rel}/{d.name}" if rel else d.name)}
    shown = [d for d in node.dirs if walk.hidden or not d.hidden or d.name in free]
    kept_back = [d for d in node.dirs if d.hidden and not walk.hidden and d.name not in free]
    unlisted = node.unlisted + sum(d.count for d in kept_back)
    unlisted_size = node.unlisted_size + sum(d.size for d in kept_back)
    items = [(d.size, d.name, d) for d in shown] + [(size, name, None) for size, name in node.files]
    items.sort(key=lambda i: (-i[0], i[1]))
    children: List[Dict[str, Any]] = []
    more, more_size, more_files = node.more, node.more_size, node.more
    for size, name, sub in items:
        keep = len(children) < limit and size >= least
        if not keep and not (first and sub is not None and sub.unreadable):
            more += 1
            more_size += size
            more_files += sub.count if sub is not None else 1
            continue
        child = f"{rel}/{name}" if rel else name
        if sub is not None:
            row = _node(walk, sub, child, total, depth - 1 if walk.hidden or not sub.hidden else 0, snap)
            if name in free:
                row["removable"] = True
            children.append(row)
        elif wf._denied(walk.root, os.path.join(walk.root.path, child), snap):
            unlisted += 1
            unlisted_size += size
        else:
            row = {"name": name, "path": child, "kind": wf._kind(name), "size": size, "files": 1}
            if node.hidden or wf._hidden(name):
                row["hidden"] = True
            children.append(row)
    out["children"] = children
    if more:
        out["smaller"] = {"count": more, "size": more_size, "files": more_files}
    if unlisted:
        out["unlisted"] = {"files": unlisted, "size": unlisted_size}
    return out


def _mark_rebuildable(root: wf.Root, node: _Dir, tree: Dict[str, Any]) -> None:
    """Rows a tool can make again (same rules as a project's clean-up); never one with a repository inside."""
    from pathlib import Path
    from src.projects import purge_sort
    base = Path(root.path) / tree["path"] if tree["path"] else Path(root.path)
    try:
        names = os.listdir(base)
    except OSError:
        return
    with_git = {d.name for d in node.dirs if d.git}
    for row in tree.get("children") or []:
        if row["kind"] != "folder" or row["name"] in with_git or row.get("unreadable") or row.get("partial"):
            continue
        hit = purge_sort.rebuildable(base / row["name"], names)
        if hit:
            row["rebuild"] = {"why": hit[0], "unsure": hit[1]}


_SLOT_SIZES: Dict[str, int] = {}  # Trash slot -> bytes; a slot never changes


def _lengths(path: str) -> Iterator[int]:
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        yield st.st_size
        return
    for cur, _dirs, names in os.walk(path, followlinks=False):
        for name in names:
            try:
                yield os.lstat(os.path.join(cur, name)).st_size
            except OSError:
                continue


def _mount_id(path: str) -> Optional[str]:
    """Linux mount of a folder: a rename never crosses one, even on the same disk (container bind mounts)."""
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as fh:
                return next((line.split()[1] for line in fh if line.startswith("mnt_id:")), None)
        finally:
            os.close(fd)
    except OSError:
        return None


def trash_space(owner: Optional[str], root: wf.Root) -> Dict[str, Any]:
    """Size of the workspace Trash: listed ``items`` / ``size``, and folders kept with deleted chats (``chats_size``).
    ``copies``: moving there copies the files, so a big folder takes a while."""
    from src.data import trash
    base = wf._trash_dir(wf.data_owner(owner, root))
    out = {"items": 0, "size": 0, "chats_size": 0, "partial": False, "keep_days": trash.keep_days(),
           "same_disk": True, "copies": False, "source": wf.TRASH_SOURCE}
    try:
        held = next(p for p in (base, *base.parents) if p.exists())
        out["same_disk"] = os.stat(held).st_dev == os.stat(root.path).st_dev
        out["copies"] = not out["same_disk"] or _mount_id(str(held)) != _mount_id(root.path)
    except (OSError, StopIteration):
        pass
    deadline = time.monotonic() + C.WORKSPACE_SPACE_TRASH_SECONDS
    try:
        slots = list(os.scandir(base))
    except OSError:
        return out
    for slot in slots:
        try:
            with open(os.path.join(slot.path, "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            size = _SLOT_SIZES.get(slot.path)
            if size is None:
                size = 0
                for length in _lengths(os.path.join(slot.path, "item")):
                    size += length
                    if time.monotonic() > deadline:
                        out["partial"] = True
                        break
                else:
                    _SLOT_SIZES[slot.path] = size
        except (OSError, ValueError):
            continue
        if meta.get("chat_session"):
            out["chats_size"] += size
        else:
            out["items"] += 1
            out["size"] += size
    have = {s.path for s in slots}
    for path in [p for p in list(_SLOT_SIZES) if os.path.dirname(p) == str(base) and p not in have]:
        _SLOT_SIZES.pop(path, None)
    return out


def view(owner: Optional[str], root: wf.Root, rel: Any = "", *, files: bool = False, months: int = 0,
         hidden: bool = False, fresh: bool = False) -> Dict[str, Any]:
    """What takes space under ``rel``: the size tree, or with ``files`` the biggest files unchanged for ``months``."""
    path, rel = wf.resolve(root, rel, allow_root=True)
    if not path.is_dir():
        raise wf._bad("Not a folder.")
    walk, node = _measured(owner, root, rel, hidden, exact=files, fresh=fresh)
    out: Dict[str, Any] = {
        "root": root.view(), "path": rel, "size": node.size, "files": node.count, "partial": node.partial,
        "measured_at": wf._iso(walk.at), "measured": walk.rel,
        # of the whole folder measured, which may be one above
        "left_out": {"links": walk.links, "denied": walk.denied, "unreadable": walk.unreadable},
        "trash": trash_space(owner, root)}
    try:
        disk = shutil.disk_usage(root.path)
        out["disk"] = {"free": disk.free, "total": disk.total}
    except OSError:
        out["disk"] = None
    if files:
        out["months"] = months
        out["entries"] = [{"name": p.rsplit("/", 1)[-1], "path": p, "kind": wf._kind(p), "size": size, "files": 1,
                           "modified": wf._iso(mtime)} for size, p, mtime in walk.biggest(months)]
        return out
    from src.tools.execution import readable_roots_memo
    with readable_roots_memo():
        out["tree"] = _node(walk, node, rel, node.size, C.WORKSPACE_SPACE_DEPTH, wf._snapshot())
    _mark_rebuildable(root, node, out["tree"])
    return out
