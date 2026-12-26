"""Notes as Obsidian markdown files; files are truth."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import stat as stat_mod
import re
import shutil
import threading
import time
import uuid
from datetime import date, datetime, timezone
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core.text_keys import VAULT_BAD_NAME_CHARS, vault_filename
from core.path_confinement import is_inside
from core.path_policy import RelPathRules, clean_rel_path
from core.jsonutil import loads_or
from src.vault.frontmatter import split_frontmatter  # noqa: F401
from src.settings.read import setting

logger = logging.getLogger(__name__)

_LOCK = threading.RLock()
_OWNER_MARKER = ".outis-owner"
LEGACY_VAULT_OWNER_MARKER = ".odysseus-owner"
_ITEM_TYPES = ("checklist", "todo")
_SAFE_OWNER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$")
_BAD_NAME_CHARS = VAULT_BAD_NAME_CHARS
_TASK_LINE = re.compile(r"^(\s*)[-*+] \[( |x|X)\] ?(.*)$")
_LINK_RE = re.compile(r"(!?)\[\[([^\[\]\n]+?)\]\]")
_INLINE_TAG = re.compile(r"(?:(?<=\s)|^)#([A-Za-z][\w/-]*)")
_FENCE = re.compile(r"^\s*(```|~~~)")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_FM_KEY_LINE = re.compile(r"^([A-Za-z_][\w.-]*)\s*:")


from core.exceptions import VaultError  # noqa: E402,F401


_OUTSIDE = "Path is outside the wiki"
VAULT_REL = RelPathRules(spaces="keep", dot="drop", max_len=None, error=VaultError, message=_OUTSIDE,
                         absolute_message="Path must be relative to the wiki", empty_message=_OUTSIDE)
VAULT_REL_QUIET = RelPathRules(spaces="keep", dot="drop", max_len=None, error=VaultError, message=_OUTSIDE,
                               empty_message=_OUTSIDE)


class VaultAmbiguous(VaultError):
    """Path matches several pages differing only by case."""

    def __init__(self, rel: str, matches: List[str]):
        self.matches = list(matches)
        shown = " and ".join(self.matches)
        super().__init__(f"{rel!r} matches {len(self.matches)} pages that differ only by case: {shown}. "
                         "Pass the exact path, or merge them into one (write_wiki merge).")


class VaultConflict(Exception):
    """File changed on disk since caller loaded it."""

    def __init__(self, message: str, conflict_path: str = "", note: Optional[dict] = None):
        super().__init__(message)
        self.conflict_path = conflict_path
        self.note = note


# ── switches and paths ────────────────────────────────────────────────────

_GENERATION = [0]
_TRACKED = [False]


def bump() -> None:
    _GENERATION[0] += 1


def generation() -> int:
    return _GENERATION[0]


def files_changed(owner) -> None:
    """Vault files / folders changed (a write route, an agent wiki write): whole-vault caches drop and open trees
    refetch, also when no page row changed (empty folder, attachments, file moves)."""
    bump()
    try:
        from core import hooks
        hooks.run("live.publish", str(owner or ""), "wiki", None, "files")
    except Exception:
        pass


def live_tag(page_id, rel: str, digest: str) -> str:
    """``<id8>:<12 hex>`` of a page's path + bytes, sent as a live "wiki" ping ``what`` on every index / delete; an
    open editor whose own save made this tag skips refetching (outside writes differ)."""
    return f"{str(page_id or '')[:8]}:" + hashlib.sha1(f"{rel}\n{digest}".encode("utf-8")).hexdigest()[:12]


def _live_page(sess, owner, page_id, tag: str) -> None:
    """The tag joins this session's "wiki" ping at commit."""
    try:
        from core import hooks
        hooks.run("live.on_commit", sess, str(owner or ""), "wiki", [page_id], tag)
    except Exception:
        pass


def dir_stamps(root: Path, folders: Iterable[str]) -> Dict[str, int]:
    """``{folder: mtime_ns}`` of ``root`` and ``folders`` (-1 = gone). A folder's mtime moves whenever an entry in
    it is added, removed or renamed (atomic page writes too)."""
    out: Dict[str, int] = {}
    for rel in [""] + list(folders):
        try:
            out[rel] = os.stat(root / rel if rel else root).st_mtime_ns
        except OSError:
            out[rel] = -1
    return out


def track_generation(on: bool = True) -> None:
    _TRACKED[0] = bool(on)


def generation_tracked() -> bool:
    return _TRACKED[0]


def enabled() -> bool:
    """Vault is only notes store, always on."""
    return True


def vault_root() -> Path:
    from src import constants
    return Path(constants.VAULT_DIR)


def owner_dir_name(owner: Optional[str]) -> str:
    if owner is None or owner == "":
        return "_default"
    if _SAFE_OWNER.match(owner) and owner not in (".", ".."):
        return owner
    return "user-" + hashlib.sha1(owner.encode("utf-8")).hexdigest()[:12]


def owner_marker_path(root: Path) -> Path:
    """Owner marker of vault folder (legacy marker renamed)."""
    root = Path(root)
    marker = root / _OWNER_MARKER
    if marker.exists():
        return marker
    legacy = root / LEGACY_VAULT_OWNER_MARKER
    if legacy.is_file() and not legacy.is_symlink():
        try:
            os.replace(legacy, marker)
            return marker
        except OSError:
            return legacy
    return marker


def owner_root(owner: Optional[str], *, create: bool = False) -> Path:
    root = vault_root() / owner_dir_name(owner)
    if create:
        root.mkdir(parents=True, exist_ok=True)
        marker = owner_marker_path(root)
        if not marker.exists():
            marker.write_text(json.dumps({"owner": owner}), encoding="utf-8")
    return root


def known_owner_roots() -> List[Tuple[Optional[str], Path]]:
    """(owner, folder) per app-created vault."""
    out = []
    base = vault_root()
    if not base.is_dir():
        return out
    for child in sorted(base.iterdir()):
        marker = owner_marker_path(child)
        if child.is_dir() and not child.is_symlink() and marker.is_file():
            try:
                out.append((json.loads(marker.read_text(encoding="utf-8")).get("owner"), child))
            except Exception:
                continue
    return out


def confine(root: Path, rel: str) -> Path:
    """Absolute path of ``rel`` in ``root``; refuses escapes, hidden parts, outside symlinks."""
    parts = clean_rel_path(rel, VAULT_REL).split("/")
    path = root.joinpath(*parts)
    if not is_inside(root, path):
        raise VaultError("Path is outside the wiki")
    return path


class ConfinedReader:
    """``confine`` for a pass over many pages: one realpath per folder, not per file."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.real_root = os.path.realpath(self.root)
        self._dirs: Dict[str, bool] = {}

    def path(self, rel: str) -> Path:
        return self.lstat(rel)[0]

    def lstat(self, rel: str):
        """(confined path, its ``os.lstat``; None when missing): the link check and the file stat in one call."""
        parts = clean_rel_path(rel, VAULT_REL_QUIET).split("/")
        parent = "/".join(parts[:-1])
        ok = self._dirs.get(parent)
        if ok is None:
            ok = self._dirs[parent] = not parent or is_inside(self.real_root, self.root.joinpath(*parts[:-1]))
        path = self.root.joinpath(*parts)
        try:
            st = os.lstat(path)
        except OSError:
            st = None
        if not ok or (st is not None and stat_mod.S_ISLNK(st.st_mode)):
            raise VaultError("Path is outside the wiki")
        return path, st

    def read(self, rel: str) -> str:
        return self.path(rel).read_text(encoding="utf-8", errors="replace")


def rel_path(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def safe_filename(title: str) -> str:
    """Title -> file stem (no extension)."""
    return vault_filename(title)


def normalize_media_folder(value: Any) -> str:
    """Clean ``vault_media_folder``; ValueError when unsafe or internal."""
    from src.constants import VAULT_INTERNAL_FOLDERS
    if not isinstance(value, str):
        raise ValueError("The wiki media folder must be a folder name")
    raw = value.replace("\\", "/").strip().strip("/")
    if not raw or re.match(r"^[A-Za-z]:", raw) or re.search(r"[\x00-\x1f]", raw):
        raise ValueError("The wiki media folder must be a folder inside the wiki")
    parts = [p.strip() for p in raw.split("/") if p.strip() not in ("", ".")]
    if not parts or any(p == ".." or p.startswith(".") or _BAD_NAME_CHARS.search(p) for p in parts):
        raise ValueError("The wiki media folder must be a folder inside the wiki (no hidden or .. parts)")
    from src.constants import VAULT_AUTOMATION_FOLDER, VAULT_INBOX_FOLDER
    kept = {f.lower() for f in (*VAULT_INTERNAL_FOLDERS, VAULT_INBOX_FOLDER,
                                VAULT_AUTOMATION_FOLDER)}
    if parts[0].lower() in kept:
        raise ValueError(f"{parts[0]}/ is kept by the app; pick another wiki media folder")
    return "/".join(parts)


def media_folder() -> str:
    """Wiki media folder; VAULT_ATTACHMENTS_FOLDER fallback."""
    from src.constants import VAULT_ATTACHMENTS_FOLDER
    try:
        return normalize_media_folder(setting("vault_media_folder"))
    except Exception:
        return VAULT_ATTACHMENTS_FOLDER


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _internal_props(rel: Optional[str]) -> frozenset:
    """Frontmatter keys internal at ``rel`` (none in exempt folders)."""
    from src.constants import VAULT_INTERNAL_PROPS, VAULT_INTERNAL_PROPS_EXEMPT_FOLDERS
    top = str(rel or "").replace("\\", "/").strip("/").split("/", 1)[0].casefold()
    if top and top in {f.casefold() for f in VAULT_INTERNAL_PROPS_EXEMPT_FOLDERS}:
        return frozenset()
    return VAULT_INTERNAL_PROPS


def user_hash(fm: Dict[str, Any], body: str, rel: Optional[str] = None) -> str:
    """Hash of what the user sees (body + frontmatter without internal keys)."""
    skip = _internal_props(rel)
    shown = {str(k): v for k, v in (fm or {}).items() if k not in skip}
    text = json.dumps(shown, sort_keys=True, default=str) + "\n" + str(body or "").rstrip("\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def text_user_hash(text: str, rel: Optional[str] = None) -> str:
    fm_text, body = split_frontmatter(text or "")
    return user_hash(parse_frontmatter(fm_text), body, rel)


def internal_only_change(old_text: Optional[str], new_text: Optional[str], rel: Optional[str] = None) -> bool:
    """``old`` -> ``new`` changed only internal frontmatter (VAULT_INTERNAL_PROPS)."""
    if old_text is None or new_text is None or old_text == new_text or not _internal_props(rel):
        return False
    return text_user_hash(old_text, rel) == text_user_hash(new_text, rel)


def _atomic_write(path: Path, text: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        old = path.read_bytes() if path.is_file() else None
    except OSError:
        old = None
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return _history().record_write(path, old, text)


def _history():
    """per-file versions."""
    from src.vault import history as vault_history
    return vault_history


def case_taken(path: Path, *, ignore: Optional[Path] = None) -> bool:
    """``path`` or a name differing only by case exists in its folder (``ignore`` aside)."""
    if path.exists() and not (ignore is not None and _same(path, ignore)):
        return True
    want = path.name.casefold()
    try:
        names = os.listdir(path.parent)
    except OSError:
        return False
    skip = ignore.name if ignore is not None and _same(ignore.parent, path.parent) else None
    return any(n.casefold() == want and n != skip for n in names)


def _same(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return str(a) == str(b)


def _unique(path: Path, *, taken: Iterable[Path] = (), ignore: Optional[Path] = None) -> Path:
    """Free name for ``path``: case-only twins count as taken (Obsidian / sync on macOS, Windows)."""
    taken = {str(p).casefold() for p in taken}
    if not case_taken(path, ignore=ignore) and str(path).casefold() not in taken:
        return path
    stem, suffix = path.stem, path.suffix
    n = 2
    while True:
        cand = path.with_name(f"{stem} {n}{suffix}")
        if not case_taken(cand, ignore=ignore) and str(cand).casefold() not in taken:
            return cand
        n += 1


def case_variants(root: Path, rel: str) -> List[str]:
    """Existing paths equal to ``rel`` ignoring case, exact first."""
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    found: List[Tuple[Path, str]] = [(root, "")]
    for part in parts:
        want, nxt = part.casefold(), []
        for base, prefix in found:
            try:
                names = os.listdir(base)
            except OSError:
                continue
            for n in sorted(names):
                if n.casefold() == want and not n.startswith("."):
                    nxt.append((base / n, f"{prefix}/{n}" if prefix else n))
        found = nxt
        if not found:
            return []
    out = [r for _b, r in found]
    exact = "/".join(parts)
    return sorted(out, key=lambda r: r != exact)


def find_existing(root: Path, rel: str) -> Path:
    """``rel`` confined; missing exact path -> the one case variant; several -> VaultAmbiguous."""
    path = confine(root, rel)
    if path.exists():
        return path
    variants = case_variants(root, rel)
    if len(variants) > 1:
        raise VaultAmbiguous(str(rel), variants)
    return confine(root, variants[0]) if variants else path


def fold_folder(root: Path, folder: str) -> str:
    """``folder`` spelled like an existing folder differing only by case (``work`` -> ``Work``)."""
    parts = [p for p in str(folder or "").replace("\\", "/").split("/") if p not in ("", ".")]
    base, out = root, []
    for i, part in enumerate(parts):
        if not (base / part).is_dir():
            try:
                twins = sorted(n for n in os.listdir(base)
                               if n.casefold() == part.casefold() and (base / n).is_dir())
            except OSError:
                twins = []
            if len(twins) == 1:
                part = twins[0]
            elif not twins:
                out.extend(parts[i:])
                break
        out.append(part)
        base = base / part
    return "/".join(out)


def pick_case(paths: Iterable[str], want: str) -> Optional[str]:
    """``want`` among ``paths``: exact, else the one case variant; several -> VaultAmbiguous."""
    paths = list(paths)
    if want in paths:
        return want
    low = want.casefold()
    folded = sorted({p for p in paths if p.casefold() == low})
    if len(folded) > 1:
        raise VaultAmbiguous(want, folded)
    return folded[0] if folded else None


def case_twin_groups(paths: Iterable[str]) -> List[List[str]]:
    """Groups of paths equal ignoring case (2+ each)."""
    by: Dict[str, List[str]] = {}
    for p in paths:
        by.setdefault(str(p).casefold(), []).append(str(p))
    return sorted((sorted(g) for g in by.values() if len(g) > 1), key=lambda g: g[0].casefold())


# ── frontmatter ───────────────────────────────────────────────────────────

def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def parse_frontmatter(fm_text: Optional[str]) -> Dict[str, Any]:
    if not fm_text:
        return {}
    import copy
    return copy.deepcopy(_parsed_frontmatter(fm_text))


@lru_cache(maxsize=1024)
def _parsed_frontmatter(fm_text: str) -> Dict[str, Any]:
    """One YAML parse per distinct frontmatter (a page write parses the same text ~5 times)."""
    try:
        import yaml
        data = yaml.safe_load(fm_text)
    except Exception:
        return {}
    return _plain(data) if isinstance(data, dict) else {}


def _emit_value(value: Any, *, in_list: bool = False) -> str:
    """YAML value reading back as exactly ``value``."""
    import yaml
    if isinstance(value, list):
        return "[" + ", ".join(_emit_value(v, in_list=True) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{json.dumps(str(k), ensure_ascii=False)}: {_emit_value(v, in_list=True)}"
                               for k, v in value.items()) + "}"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    s = str(value)
    if s and "\n" not in s and _reads_back_plain(s, in_list):
        return s
    return json.dumps(s, ensure_ascii=False)


@lru_cache(maxsize=4096)
def _reads_back_plain(s: str, in_list: bool) -> bool:
    """``s`` unquoted reads back as itself (memo: same values re-emitted on every write)."""
    import yaml
    try:
        # List item must read back alone in ``[...]``
        probe, want = (f"k: [{s}]", {"k": [s]}) if in_list else (f"k: {s}", {"k": s})
        return yaml.safe_load(probe) == want
    except Exception:
        return False


def _fm_blocks(fm_text: str) -> List[Tuple[Optional[str], List[str]]]:
    """Top-level key blocks: [(key or None, lines)], file order."""
    blocks: List[Tuple[Optional[str], List[str]]] = []
    for line in (fm_text or "").split("\n"):
        m = _FM_KEY_LINE.match(line)
        if m:
            blocks.append((m.group(1), [line]))
        elif blocks:
            blocks[-1][1].append(line)
        else:
            blocks.append((None, [line]))
    return blocks


def edit_frontmatter(fm_text: Optional[str], updates: Dict[str, Any], remove: Iterable[str] = ()) -> str:
    """Change only named keys; other lines byte-for-byte."""
    remove = set(remove)
    blocks = _fm_blocks(fm_text or "") if fm_text else []
    seen = set()
    out: List[str] = []
    for key, lines in blocks:
        if key in remove and key not in updates:
            continue
        if key in updates:
            if key in seen:
                continue
            seen.add(key)
            out.append(f"{key}: {_emit_value(updates[key])}")
            continue
        out.extend(lines)
    for key, value in updates.items():
        if key not in seen:
            out.append(f"{key}: {_emit_value(value)}")
    while out and not out[-1].strip():
        out.pop()
    return "\n".join(out)


def join_frontmatter(fm_text: str, body: str) -> str:
    body = body or ""
    text = f"---\n{fm_text}\n---\n{body}" if fm_text else body
    return text if text.endswith("\n") else text + "\n"


# ── body: task lists, links, tags ─────────────────────────────────────────

def _without_code(body: str) -> List[str]:
    """Body lines, fenced blocks blanked, inline code removed."""
    out, in_fence = [], False
    for line in (body or "").split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
            out.append("")
            continue
        out.append("" if in_fence else _INLINE_CODE.sub("", line))
    return out


def sub_outside_code(pattern: "re.Pattern", text: str, repl) -> str:
    """``pattern.sub`` skipping fenced and inline code; line ends kept."""
    out, in_fence = [], False
    for line in text.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence or "[[" not in line:
            out.append(line)
            continue
        parts, pos = [], 0
        for m in _INLINE_CODE.finditer(line):
            parts.append(pattern.sub(repl, line[pos:m.start()]))
            parts.append(m.group(0))
            pos = m.end()
        parts.append(pattern.sub(repl, line[pos:]))
        out.append("".join(parts))
    return "\n".join(out)


def split_tasks(body: str) -> Tuple[str, List[dict]]:
    """(text without top-level task lines, [{text, done}])."""
    rest, items, in_fence = [], [], False
    for line in (body or "").split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else _TASK_LINE.match(line)
        if m and not m.group(1):
            items.append({"text": m.group(3).rstrip(), "done": m.group(2).lower() == "x"})
        else:
            rest.append(line)
    return "\n".join(rest).strip("\n"), items


def task_lines(items: Optional[list]) -> str:
    lines = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        text = re.sub(r"\s*\n\s*", " ", str(item.get("text") or "")).strip()
        done = bool(item.get("done") or item.get("checked"))
        lines.append(f"- [{'x' if done else ' '}] {text}".rstrip())
    return "\n".join(lines)


def in_plans_folder(path: Any) -> bool:
    """``path`` under ``Plans/``, case-insensitive."""
    from src.constants import VAULT_PLANS_FOLDER
    parts = [p for p in str(path or "").replace("\\", "/").split("/") if p.strip() not in ("", ".")]
    return bool(parts) and parts[0].strip().casefold() == VAULT_PLANS_FOLDER.casefold()


def is_plan_page(path: Any = None, fm: Any = None) -> bool:
    """The one "is chat plan note" test. True under ``Plans/`` or ``type: plan`` with ``plan`` id (``fm``: dict or
    row JSON).
    """
    if in_plans_folder(path):
        return True
    if isinstance(fm, str):
        try:
            fm = loads_or(fm, {})
        except ValueError:
            return False
    if not isinstance(fm, dict):
        return False
    return str(fm.get("type") or "").strip().lower() == "plan" and bool(str(fm.get("plan") or "").strip())


def is_plan_row(row: Any) -> bool:
    """``is_plan_page`` of a ``vault_pages`` row."""
    return is_plan_page(getattr(row, "path", ""), getattr(row, "frontmatter", None))


def split_link(inner: str) -> Tuple[str, str, str]:
    """``[[...]]`` inside as (target, heading, alias); ``\\|`` separates alias."""
    target, _, alias = str(inner or "").partition("|")
    if target.endswith("\\"):
        target = target[:-1]
    target, _, heading = target.partition("#")
    return target.strip(), heading.strip(), alias.strip()


def parse_links(body: str) -> List[dict]:
    """[{target, heading, alias, kind}] per [[...]] outside code."""
    out = []
    for line in _without_code(body):
        for m in _LINK_RE.finditer(line):
            target, heading, alias = split_link(m.group(2))
            if not target:
                continue
            out.append({"target": target, "heading": heading.strip() or None,
                        "alias": alias.strip() or None, "kind": "embed" if m.group(1) else "link"})
    return out


def inline_tags(body: str) -> List[str]:
    tags = []
    for line in _without_code(body):
        if line.lstrip().startswith("#") and re.match(r"^\s*#+\s", line):
            continue
        for m in _INLINE_TAG.finditer(line):
            if m.group(1) not in tags:
                tags.append(m.group(1))
    return tags


def _as_list(value: Any) -> List[str]:
    if value is None or value == "":
        return []
    if isinstance(value, str):
        value = re.split(r"[,\s]+", value)
    if not isinstance(value, list):
        value = [value]
    out = []
    for v in value:
        s = str(v or "").strip().lstrip("#")
        if s and s not in out:
            out.append(s)
    return out


# ── note row <-> file ─────────────────────────────────────────────────────

def _attachment_name(note_id: str, image_url: str) -> str:
    base = os.path.basename(str(image_url or "").split("?")[0]) or "image.png"
    base = safe_filename(base)
    return f"{str(note_id)[:8]}-{base}"


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return str(value) if value else None


def _parse_dt(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        s = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt
    except Exception:
        return None


_MANAGED = (
    ("type", "note_type", "note"),
    ("tags", "label", None),
    ("color", "color", None),
    ("pinned", "pinned", False),
    ("archived", "archived", False),
    ("source", "source", "user"),
    ("session", "session_id", None),
    ("image", "image_url", None),
    ("gallery", "gallery_id", None),
    ("agent_session", "agent_session_id", None),
)


def render_note(note: Dict[str, Any], existing_text: Optional[str] = None,
                *, attachment: Optional[str] = None, touch: bool = True,
                stem: Optional[str] = None) -> str:
    """File text for note row; unmanaged keys kept from ``existing_text``."""
    fm_text, _old_body = split_frontmatter(existing_text or "")
    updates: Dict[str, Any] = {"id": note["id"]}
    remove = set()
    for key, col, default in _MANAGED:
        value = note.get(col)
        if col == "label":
            value = _as_list(value) or None
        if value in (None, "", []) or value == default:
            remove.add(key)
        else:
            updates[key] = value
    title = str(note.get("title") or "")
    # Keep title when file name can't carry it
    if title and (safe_filename(title) != title or (stem is not None and stem != title)):
        updates["title"] = title
    else:
        remove.add("title")
    existing = parse_frontmatter(fm_text)
    if not existing.get("created") and note.get("created_at"):
        updates["created"] = _iso(note.get("created_at"))
    if touch or not existing.get("updated"):
        if note.get("updated_at"):
            updates["updated"] = _iso(note.get("updated_at"))
    elif existing.get("updated"):
        remove.discard("updated")
    body_parts = []
    if attachment:
        body_parts.append(f"![[{attachment}]]")
    content = str(note.get("content") or "").strip("\n")
    if content:
        body_parts.append(content)
    if note.get("note_type") in _ITEM_TYPES:
        items = note.get("items")
        if isinstance(items, str):
            try:
                items = json.loads(items)
            except Exception:
                items = None
        lines = task_lines(items)
        if lines:
            body_parts.append(lines)
    return join_frontmatter(edit_frontmatter(fm_text, updates, remove), "\n\n".join(body_parts))


_FM_ID_LINE = re.compile(r"""^id:[ \t]*["']?([A-Za-z0-9][A-Za-z0-9_.:-]{0,127})["']?[ \t]*$""", re.MULTILINE)


def _salvaged_id(fm_text: str) -> Optional[str]:
    """``id:`` from unparseable frontmatter (page keeps id)."""
    m = _FM_ID_LINE.search(fm_text or "")
    return m.group(1) if m else None


def note_fields_from_file(text: str, path_rel: str, fm: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Note column values for file (``id`` may be None). ``fm``: its frontmatter already parsed (index row of
    this exact file), else parsed here."""
    fm_text, body = split_frontmatter(text)
    if fm is None:
        fm = parse_frontmatter(fm_text)
    stem = Path(path_rel).stem
    note_type = str(fm.get("type") or "note")
    content = body
    image_url = fm.get("image")
    lines = content.split("\n")
    if image_url and lines and re.match(r"^!\[\[[^\]]+\]\]\s*$", lines[0]):
        content = "\n".join(lines[1:]).lstrip("\n")
    items = None
    if note_type in _ITEM_TYPES:
        content, task_items = split_tasks(content)
        items = json.dumps(task_items)
    content = content.strip("\n")

    def _bool(v):
        return v is True or str(v).strip().lower() in ("true", "yes", "1")

    tags = _as_list(fm.get("tags"))
    page_id = str(fm.get("id")).strip() if fm.get("id") else None
    if page_id is None and fm_text and not fm:
        page_id = _salvaged_id(fm_text)
    return {
        "id": page_id,
        "title": str(fm.get("title") or stem),
        "content": content or None,
        "items": items,
        "note_type": note_type,
        "color": fm.get("color") or None,
        "label": " ".join(tags) or None,
        "pinned": _bool(fm.get("pinned")),
        "archived": _bool(fm.get("archived")),
        "source": str(fm.get("source") or "user"),
        "session_id": fm.get("session") or None,
        "image_url": str(image_url) if image_url else None,
        "gallery_id": fm.get("gallery") or None,
        "agent_session_id": fm.get("agent_session") or None,
        "created_at": _parse_dt(fm.get("created")),
        "updated_at": _parse_dt(fm.get("updated")),
    }


_COLS = ("id", "owner", "title", "content", "items", "note_type", "color", "label", "pinned",
         "archived", "source", "session_id", "image_url", "gallery_id",
         "agent_session_id", "created_at", "updated_at")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _from_ts(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, timezone.utc).replace(tzinfo=None)


# ── index helpers ─────────────────────────────────────────────────────────

def _session_for(bind):
    from sqlalchemy.orm import Session
    sess = Session(bind=bind)
    sess.info["vault_sync"] = True
    return sess


def _default_session():
    from core import database
    sess = database.SessionLocal()
    sess.info["vault_sync"] = True
    return sess


def _index_page(sess, owner, page_id: str, root: Path, path: Path, text: str, data: bytes):
    from core.database import VaultPage
    fm_text, body = split_frontmatter(text)
    fm = parse_frontmatter(fm_text)
    st = path.stat()
    tags = _as_list(fm.get("tags"))
    for t in inline_tags(body):
        if t not in tags:
            tags.append(t)
    row = sess.get(VaultPage, page_id)
    from src.vault import moc as vault_moc
    old_hash = row.hash if row is not None else None
    if row is None:
        row = VaultPage(id=page_id, owner=owner)
        sess.add(row)
    row.owner = owner
    row.path = rel_path(root, path)
    row.title = str(fm.get("title") or path.stem)
    row.aliases = json.dumps(_as_list(fm.get("aliases")))
    row.tags = json.dumps(tags)
    row.frontmatter = json.dumps(fm, default=str)
    row.mtime_ns = st.st_mtime_ns
    row.size = st.st_size
    row.hash = _hash(data)
    row.indexed_at = _utcnow()
    _live_page(sess, owner, page_id, live_tag(page_id, row.path, row.hash))
    from src.vault import unconfirmed as vault_unconfirmed
    row.unconfirmed = vault_unconfirmed.count(body)
    from src.vault import open_items_store
    items = open_items_store.index_value(row.path, fm, body)
    if items != row.open_items:
        row.open_items = items
        open_items_store.note_changed(owner)
    try:
        from src.entities import vault_entities
        if vault_entities.is_entity_page(fm):
            vault_entities.on_indexed(sess, owner, page_id, row.path, fm, body, row.hash)
    except Exception as exc:
        logger.warning("Entity index of %s failed: %s", page_id, exc)
    try:
        from src.vault import memories as vault_memories
        if vault_memories.is_memory_page(fm):
            vault_memories.on_indexed(sess, owner, page_id, row.path, fm, body, row.hash)
    except Exception as exc:
        logger.warning("Memory index of %s failed: %s", page_id, exc)
    try:
        from src.plans import pages as plan_pages
        if plan_pages.is_plan_page(fm):
            plan_pages.on_indexed(owner, page_id, fm, body)
    except Exception as exc:
        logger.warning("Plan note read-in of %s failed: %s", page_id, exc)
    try:
        from src.timeline import index as timeline_index
        timeline_index.on_indexed(sess, owner, page_id, row.path, fm, body, row.hash)
    except Exception as exc:
        logger.warning("Timeline index of %s failed: %s", page_id, exc)
    if row.hash != old_hash:
        try:
            from src.constants import VAULT_PROFILE_FOLDER
            if str(row.path or "").lower().startswith(VAULT_PROFILE_FOLDER.lower() + "/"):
                from src.vault import rule_checks
                rule_checks.page_changed(owner, row.path)
        except Exception as exc:
            logger.debug("Rule checks after %s failed: %s", page_id, exc)
    try:
        from src.vault import search as vault_search
        vault_search.reindex_page(sess, owner, page_id, row.title, body, row.hash, fm, tags,
                                  _as_list(fm.get("aliases")))
    except Exception as exc:
        logger.debug("Vault search reindex of %s failed: %s", page_id, exc)
    if vault_moc.line_changed(owner, page_id, fm, body, row.mtime_ns, row.hash != old_hash):
        try:
            sess.flush()
            vault_moc.reindex_linking(sess, owner, page_id, path.stem)
        except Exception as exc:
            logger.debug("MOC reindex after %s failed: %s", page_id, exc)
    return row, body


def _frontmatter_links(fm: Dict[str, Any]) -> List[dict]:
    """``[[links]]`` in frontmatter values."""
    out = []
    for key, value in (fm or {}).items():
        if key == "id":
            continue
        for v in value if isinstance(value, list) else [value]:
            if isinstance(v, str) and "[[" in v:
                out.extend(link for link in parse_links(v) if link["kind"] == "link")
    return out


def _store_links(sess, owner, page_id: str, body: str):
    from core.database import VaultLink, VaultPage
    sess.query(VaultLink).filter(VaultLink.src_id == page_id).delete(synchronize_session=False)
    sess.info.setdefault(RELINK_SRCS_KEY, set()).add(page_id)
    links = parse_links(body)
    page = sess.get(VaultPage, page_id)
    if page is not None:
        try:
            seen = {(l["target"].lower(), l["heading"], l["kind"]) for l in links}
            for link in _frontmatter_links(loads_or(page.frontmatter, {})):
                sig = (link["target"].lower(), link["heading"], link["kind"])
                if sig not in seen:
                    seen.add(sig)
                    links.append(link)
        except ValueError:
            pass
    for link in links:
        sess.add(VaultLink(owner=owner, src_id=page_id, target=link["target"],
                           heading=link["heading"], kind=link["kind"]))
    from src.vault import doc_links
    doc_links.store(sess, owner, page_id, body)


def _noext(p: str) -> str:
    return p[:-3] if p.lower().endswith(".md") else p


class PageIndex(list):
    """``[(id, path, aliases)]`` list plus lookup tables."""

    def __init__(self, pages=()):
        super().__init__(pages)
        self.by_suffix: Dict[str, list] = {}
        self.by_stem: Dict[str, list] = {}
        self.by_alias: Dict[str, list] = {}
        for pid, p, aliases in self:
            self._index(pid, p, aliases)

    def _index(self, pid, p, aliases, drop: bool = False) -> None:
        parts = _noext(p).lower().split("/")
        stem = parts[-1] if p.lower().endswith(".md") else Path(p).stem.lower()
        entries = [(self.by_suffix, "/".join(parts[i:])) for i in range(len(parts))]
        entries.append((self.by_stem, stem))
        entries += [(self.by_alias, a) for a in {str(a).lower() for a in (aliases or [])}]
        for table, key in entries:
            if drop:
                rows = table.get(key)
                if rows:
                    rows[:] = [r for r in rows if r != (pid, p)]
                    if not rows:
                        del table[key]
            else:
                table.setdefault(key, []).append((pid, p))

    def update(self, pid, old, new) -> None:
        """One page added / removed / renamed / re-aliased (old / new = (path, aliases) or None)."""
        if old:
            self._index(pid, old[0], old[1], drop=True)
        if new:
            self._index(pid, new[0], new[1])


def resolve_target(target: str, pages, source: str = "") -> Optional[str]:
    """Obsidian link resolution from ``source`` page."""
    cands = resolve_candidates(target, pages, source)
    return cands[0][0] if cands else None


def folder_of(path: str) -> str:
    return path.rsplit("/", 1)[0].lower() if "/" in str(path or "") else ""


def resolve_candidates(target: str, pages, source: str = "") -> List[Tuple[str, str]]:
    """Every page ``target`` can mean, ``[(id, path)]``; first = pick. Order mirrored by static/js/vault/editor.js
    _resolve.
    """
    from src.constants import VAULT_TOOL_FOLDERS
    t = str(target or "").strip().replace("\\", "/")
    if t.lower().endswith(".md"):
        t = t[:-3]
    if not t:
        return []
    tl = t.lower()
    if "." in os.path.basename(t) and not t.lower().endswith(".md"):
        ext = os.path.splitext(t)[1].lower()
        if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".pdf", ".mp3", ".mp4", ".canvas",
                   ".m4v", ".mov", ".webm", ".mkv"):
            return []
    index = pages if isinstance(pages, PageIndex) else PageIndex(pages)
    home = folder_of(source) if source else None

    def order(cands):
        return sorted(cands, key=lambda c: (home is not None and folder_of(c[1]) != home,
                                            c[1].split("/", 1)[0] in VAULT_TOOL_FOLDERS and "/" in c[1],
                                            c[1].count("/"), len(c[1]), c[1]))
    if "/" in t:
        cands = order(index.by_suffix.get(tl.lstrip("/"), ()))
        exact = [c for c in cands if _noext(c[1]).lower() == tl.lstrip("/")]
        exact.sort(key=lambda c: _noext(c[1]) != t.lstrip("/"))
        return exact if exact or tl.startswith("/") else cands
    stems = sorted(order(index.by_stem.get(tl, ())), key=lambda c: Path(c[1]).stem != t)
    seen = {pid for pid, _p in stems}
    return stems + [c for c in order(index.by_alias.get(tl, ())) if c[0] not in seen]


def _owner_filter(query, column, owner):
    """Named owner = own rows; None / '' = ownerless rows (NULL and '')."""
    from core.owner_identity import owner_clause
    return query.filter(owner_clause(column, owner, empty="ownerless"))


MOVED_LINKS_KEY = "vault_moved_links"


def take_moved_links(sess) -> List[Dict[str, str]]:
    """Session relinks ``[{path, target, was, now}]``, then forgotten."""
    out, seen = [], set()
    for m in sess.info.pop(MOVED_LINKS_KEY, []) or []:
        key = (m["path"], m["target"].lower())
        if key not in seen and m["was"] != m["now"]:
            seen.add(key)
            out.append(m)
    return sorted(out, key=lambda m: (m["target"].lower(), m["path"].lower()))


def _outside_moves_path(owner) -> Path:
    from src import constants
    return Path(constants.VAULT_HISTORY_DIR) / owner_dir_name(owner) / constants.VAULT_OUTSIDE_MOVES_FILE


def _read_outside_moves(path: Path) -> List[Dict[str, str]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [m for m in data if isinstance(m, dict)] if isinstance(data, list) else []


_OUTSIDE_MOVES_LOCK = threading.Lock()


def note_outside_moves(owner, moved: List[Dict[str, str]]) -> None:
    """Keep scan-repointed links until editor shows them."""
    from src.constants import VAULT_OUTSIDE_MOVES_MAX
    if not moved:
        return
    path = _outside_moves_path(owner)
    with _OUTSIDE_MOVES_LOCK:
        kept = {(m.get("path", ""), str(m.get("target", "")).lower()): m for m in _read_outside_moves(path)}
        for m in moved:
            key = (m["path"], m["target"].lower())
            first = kept.get(key, {}).get("was") or m["was"]
            kept[key] = {**m, "was": first}
        out = [m for m in kept.values() if m.get("was") != m.get("now")][-VAULT_OUTSIDE_MOVES_MAX:]
        try:
            from core.json_store import write_json
            write_json(path, out)
        except OSError as exc:
            logger.warning("Could not keep the outside link moves of %s: %s", owner_dir_name(owner), exc)


def take_outside_moves(owner) -> List[Dict[str, str]]:
    """Kept moves, sorted; then forgotten."""
    path = _outside_moves_path(owner)
    with _OUTSIDE_MOVES_LOCK:
        moved = _read_outside_moves(path)
        if moved:
            try:
                path.unlink()
            except OSError:
                pass
    moved = [m for m in moved if all(isinstance(m.get(k), str) for k in ("path", "target", "was", "now"))]
    return sorted(moved, key=lambda m: (m["target"].lower(), m["path"].lower()))


RELINK_SRCS_KEY = "vault_relink_srcs"
_RELINK_SNAP: Dict[str, Tuple[Dict[str, Any], Dict[str, Tuple[str, Tuple[str, ...]]], Any, Any]] = {}

# page-set change log kept by the database itself (every writer, session and process): each insert, delete or
# change of path / aliases / owner on vault_pages adds (owner, page id, random tag) per owner touched. The
# newest row per owner is its epoch; a kept index holds the (seq, tag) it saw, so a rolled-back write (seq
# reused, other tag) never passes for one it saw.
_CHANGE_LOG = "vault_page_changes"
_EPOCH_TRIGGERS = ("vault_pages_log_ins", "vault_pages_log_del", "vault_pages_log_upd")


def _log_row(alias: str) -> str:
    return (f"INSERT INTO {_CHANGE_LOG} (owner_key, page_id, n) "
            f"VALUES (coalesce({alias}.owner, ''), {alias}.id, random());")


_EPOCH_DDL = (
    "DROP TRIGGER IF EXISTS vault_pages_epoch_ins", "DROP TRIGGER IF EXISTS vault_pages_epoch_del",
    "DROP TRIGGER IF EXISTS vault_pages_epoch_upd", "DROP TABLE IF EXISTS vault_page_epoch",
    f"CREATE TABLE IF NOT EXISTS {_CHANGE_LOG} (seq INTEGER PRIMARY KEY AUTOINCREMENT, owner_key TEXT NOT NULL, "
    "page_id TEXT, n INTEGER NOT NULL)",
    f"CREATE INDEX IF NOT EXISTS ix_{_CHANGE_LOG}_owner_seq ON {_CHANGE_LOG} (owner_key, seq)",
    f"CREATE TRIGGER IF NOT EXISTS vault_pages_log_ins AFTER INSERT ON vault_pages BEGIN {_log_row('NEW')} END",
    f"CREATE TRIGGER IF NOT EXISTS vault_pages_log_del AFTER DELETE ON vault_pages BEGIN {_log_row('OLD')} END",
    "CREATE TRIGGER IF NOT EXISTS vault_pages_log_upd AFTER UPDATE OF path, aliases, owner ON vault_pages BEGIN "
    f"{_log_row('OLD')} {_log_row('NEW')} END",
)
_RESET = "*"
_LOG_DELTA_MAX = 500
_LOG_KEEP = 20_000


def _page_epoch(sess, owner):
    """(seq, tag) of the owner's newest page-set change, read in the caller's transaction; None = unknown, scan
    the pages. Missing triggers (new or rebuilt database) are made and a reset row logged."""
    from sqlalchemy import text as _sql
    try:
        if sess.get_bind().dialect.name != "sqlite":
            return None
        names = ", ".join(f"'{t}'" for t in _EPOCH_TRIGGERS)
        have = sess.execute(_sql(f"SELECT count(*) FROM sqlite_master WHERE type = 'trigger' AND name IN ({names})"
                                 )).scalar()
        if have != len(_EPOCH_TRIGGERS):
            for ddl in _EPOCH_DDL:
                sess.execute(_sql(ddl))
            sess.execute(_sql(f"INSERT INTO {_CHANGE_LOG} (owner_key, page_id, n) VALUES (:r, NULL, random())"),
                         {"r": _RESET})
        q = _sql(f"SELECT seq, n FROM {_CHANGE_LOG} WHERE owner_key IN (:o, :r) ORDER BY seq DESC LIMIT 1")
        row = sess.execute(q, {"o": owner or "", "r": _RESET}).first()
        if row is None:
            sess.execute(_sql(f"INSERT INTO {_CHANGE_LOG} (owner_key, page_id, n) VALUES (:o, NULL, random())"),
                         {"o": owner or ""})
            row = sess.execute(q, {"o": owner or "", "r": _RESET}).first()
        return int(row[0]), int(row[1])
    except Exception:
        logger.debug("vault page change log unavailable", exc_info=True)
        return None


def _changed_since(sess, owner, kept, now) -> Optional[set]:
    """Page ids changed since ``kept`` (seq, tag) up to ``now``; None when that can't be told (kept row gone or
    replaced, a reset, too many changes): scan the pages."""
    from sqlalchemy import text as _sql
    try:
        tag = sess.execute(_sql(f"SELECT n FROM {_CHANGE_LOG} WHERE seq = :s"), {"s": kept[0]}).scalar()
        if tag is None or int(tag) != kept[1]:
            return None
        rows = sess.execute(_sql(f"SELECT owner_key, page_id FROM {_CHANGE_LOG} WHERE owner_key IN (:o, :r) "
                                 "AND seq > :a AND seq <= :b LIMIT :m"),
                            {"o": owner or "", "r": _RESET, "a": kept[0], "b": now[0], "m": _LOG_DELTA_MAX + 1}).all()
    except Exception:
        logger.debug("vault page change log unreadable", exc_info=True)
        return None
    if len(rows) > _LOG_DELTA_MAX or any(o == _RESET or pid is None for o, pid in rows):
        return None
    if now[0] // 1000 != kept[0] // 1000:
        try:
            sess.execute(_sql(f"DELETE FROM {_CHANGE_LOG} WHERE seq < :s"), {"s": now[0] - _LOG_KEEP})
        except Exception:
            logger.debug("vault page change log not pruned", exc_info=True)
    return {pid for _o, pid in rows}


def _name_keys(path: str, aliases: Iterable[str]) -> set:
    """Every link key that can name this page: path suffixes, stem, aliases (lower, no .md)."""
    parts = _noext(path).lower().split("/")
    out = {"/".join(parts[i:]) for i in range(len(parts))}
    out.add(Path(path).stem.lower())
    out.update(str(a).lower() for a in aliases or ())
    return out


def _target_key(target: str) -> str:
    t = str(target or "").strip().replace("\\", "/")
    return _noext(t).lower().lstrip("/")


def relink_owner(sess, owner) -> None:
    """Re-resolve link targets. Only links a page-set change can affect (pages added, removed, renamed or
    re-aliased since the last relink, plus this write's new links); a content-only write of a page
    re-resolves its own links only. First call per owner: every link."""
    from core.database import VaultLink
    from sqlalchemy import bindparam, text as _sql
    new_srcs = {o.src_id for o in list(sess.new) if isinstance(o, VaultLink)} | sess.info.pop(RELINK_SRCS_KEY, set())
    sess.flush()
    owner_sql = "owner IS NULL" if owner is None else "owner = :o"
    params = {} if owner is None else {"o": owner}
    try:
        snap_key = f"{id(sess.get_bind())}|{owner or ''}"
    except Exception:
        snap_key = f"?|{owner or ''}"
    epoch = _page_epoch(sess, owner)
    held = _RELINK_SNAP.get(snap_key)
    snap_raw, snap, pages, snap_epoch = held if held else (None, None, None, None)
    if held and epoch is not None and epoch == snap_epoch:
        if new_srcs:
            _resolve_links(sess, owner, new_srcs, set(), set(), snap, pages, full=False)
        return
    batch = getattr(_RELINK_BATCH, "keys", None)
    if batch is not None and held and new_srcs:
        ids = sorted(new_srcs)
        own = {}
        from core.database import in_chunks
        for part in in_chunks(ids):
            own.update((pid, (path, aliases)) for pid, path, aliases in sess.execute(
                _sql(f"SELECT id, path, aliases FROM vault_pages WHERE {owner_sql} AND id IN :ids").bindparams(
                    bindparam("ids", expanding=True)), {**params, "ids": part}).all())
        if all(pid in own and snap_raw.get(pid) == own[pid] for pid in new_srcs):
            batch.add((snap_key, owner))
            _resolve_links(sess, owner, new_srcs, set(), set(), snap, pages, full=False)
            return
    changed = (_changed_since(sess, owner, snap_epoch, epoch)
               if held and epoch is not None and snap_epoch is not None else None)
    if changed is not None:
        raw = dict(snap_raw)
        ids = sorted(changed)
        got = {}
        from core.database import in_chunks
        for part in in_chunks(ids):
            got.update((pid, (path, aliases)) for pid, path, aliases in sess.execute(
                _sql(f"SELECT id, path, aliases FROM vault_pages WHERE {owner_sql} AND id IN :ids").bindparams(
                    bindparam("ids", expanding=True)), {**params, "ids": part}).all())
        for pid in ids:
            if pid in got:
                raw[pid] = got[pid]
            else:
                raw.pop(pid, None)
    else:
        raw = {pid: (path, aliases) for pid, path, aliases in sess.execute(
            _sql(f"SELECT id, path, aliases FROM vault_pages WHERE {owner_sql}"), params).all()}
    full = snap is None
    if not full and not new_srcs and raw == snap_raw:
        _RELINK_SNAP[snap_key] = (snap_raw, snap, pages, epoch)
        return

    def _norm(row) -> Tuple[str, Tuple[str, ...]]:
        path, aliases = row
        return path, (tuple(sorted({str(a).lower() for a in json.loads(aliases)}))
                      if aliases and aliases != "[]" else ())
    if full:
        cur = {pid: _norm(row) for pid, row in raw.items()}
        delta: set = set()
    elif raw == snap_raw:
        cur, delta = snap, set()
    else:
        cur = dict(snap)
        if changed is not None:
            gone = {pid for pid in changed if pid not in raw}
            moved = {pid for pid in changed if pid in raw and snap_raw.get(pid) != raw[pid]}
        else:
            gone = set(snap_raw) - set(raw)
            moved = {pid for pid, row in raw.items() if snap_raw.get(pid) != row}
        for pid in gone:
            cur.pop(pid, None)
        for pid in moved:
            cur[pid] = _norm(raw[pid])
        delta = {pid for pid in gone | moved if cur.get(pid) != snap.get(pid)}
    if not full and not delta and not new_srcs:
        _RELINK_SNAP[snap_key] = (raw, cur, pages, epoch)
        return
    if full:
        pages = PageIndex((pid, path, list(al)) for pid, (path, al) in cur.items())
    else:
        for pid in delta:
            pages.update(pid, snap.get(pid), cur.get(pid))
    keys: set = set()
    for pid in delta:
        for ver in (cur.get(pid), snap.get(pid) if snap else None):
            if ver:
                keys |= _name_keys(ver[0], ver[1])
    _resolve_links(sess, owner, new_srcs, delta, keys, cur, pages, full=full)
    _RELINK_SNAP[snap_key] = (raw, cur, pages, epoch)


def _resolve_links(sess, owner, new_srcs: set, delta: set, keys: set, cur: Dict[str, Any], pages: Any, *,
                   full: bool) -> None:
    """Re-resolve link rows of ``new_srcs`` / ``delta`` pages and rows naming ``keys`` (every row when ``full``)."""
    from core.database import VaultLink
    from sqlalchemy import func, or_
    touched_srcs = new_srcs | delta
    resolved_by_target: Dict[Tuple[str, str], Optional[str]] = {}
    changed = []
    q = _owner_filter(sess.query(VaultLink.pk, VaultLink.target, VaultLink.target_id, VaultLink.src_id),
                      VaultLink.owner, owner)
    if not full:
        names = sorted({v for k in keys for v in (k, k + ".md", "/" + k, "/" + k + ".md")})
        conds = []
        from core.database import in_chunks
        for part in in_chunks(names):
            conds.append(func.lower(VaultLink.target).in_(part))
        srcs = sorted(touched_srcs)
        for part in in_chunks(srcs):
            conds.append(VaultLink.src_id.in_(part))
        q = q.filter(or_(*conds)) if conds else q.filter(VaultLink.pk.is_(None))
    for pk, target, target_id, src_id in q.all():
        if not full and src_id not in touched_srcs and _target_key(target) not in keys:
            continue
        src = cur[src_id][0] if src_id in cur else ""
        key = (target, folder_of(src))
        if key not in resolved_by_target:
            resolved_by_target[key] = resolve_target(target, pages, src)
        resolved = resolved_by_target[key]
        if target_id != resolved:
            changed.append({"pk": pk, "target_id": resolved})
            if (target_id in cur and resolved in cur
                    and target_id in {i for i, _p in resolve_candidates(target, pages, src)}):
                sess.info.setdefault(MOVED_LINKS_KEY, []).append(
                    {"path": src, "target": str(target).strip(), "was": cur[target_id][0], "now": cur[resolved][0]})
    if changed:
        sess.bulk_update_mappings(VaultLink, changed)
        for obj in list(sess.identity_map.values()):
            if isinstance(obj, VaultLink):
                sess.expire(obj, ["target_id"])


_RELINK_BATCH = threading.local()


@contextmanager
def relink_batch():
    """Many content writes in this thread: each resolves only its own links while the page set stays as kept; one
    relink per owner at the end. Same link rows after the batch as relinking every write."""
    if getattr(_RELINK_BATCH, "keys", None) is not None:
        yield
        return
    _RELINK_BATCH.keys = set()
    try:
        yield
    finally:
        done, _RELINK_BATCH.keys = _RELINK_BATCH.keys, None
        for _key, owner in done:
            sess = _default_session()
            try:
                with _LOCK:
                    relink_owner(sess, owner)
                    sess.commit()
            except Exception:
                sess.rollback()
                logger.warning("vault relink after batch failed", exc_info=True)
            finally:
                sess.close()


# ── app -> file ───────────────────────────────────────────────────────────

def _find_upload_file(image_url: str, owner: Optional[str] = None) -> Optional[Path]:
    from src.constants import UPLOAD_DIR
    from core.upload_refs import INTERNAL_UPLOAD_URL_RE
    m = INTERNAL_UPLOAD_URL_RE.search(str(image_url or ""))
    if not m:
        return None
    name = m.group(1)
    try:
        from src.tools.utils import get_upload_handler
        handler = get_upload_handler()
    except Exception:
        handler = None
    if handler is not None:
        info = handler.get_upload_info(name)
        if info is None or (info.get("owner") or None) != (owner or None):
            return None
        if info.get("workspace"):
            stored = handler.stored_path(name)
            return Path(stored) if stored else None
    base = os.path.realpath(UPLOAD_DIR)
    if not os.path.isdir(base):
        return None
    for root, dirs, files in os.walk(base, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        if name in files:
            path = os.path.realpath(os.path.join(root, name))
            if is_inside(base, path, allow_root=False) and os.path.isfile(path):
                return Path(path)
    return None


def _ensure_attachment(root: Path, note: Dict[str, Any]) -> Optional[str]:
    """Copy note image into wiki media folder; returns name."""
    url = note.get("image_url")
    if not url:
        return None
    name = _attachment_name(note["id"], url)
    dest = root / media_folder() / name
    if dest.exists():
        return name
    src = _find_upload_file(url, note.get("owner"))
    if src is None:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return name


def _default_folder(note: Dict[str, Any]) -> str:
    from src.constants import VAULT_INBOX_FOLDER
    return VAULT_INBOX_FOLDER


def _link_key(target: str) -> str:
    """Link target comparable form: "/" separators, no ".md", case-folded."""
    return _noext(str(target or "").strip().replace("\\", "/").strip("/")).strip().casefold()


def _rename_links(sess, owner, root: Path, page_id: str, old_stem: str, new_stem: str, *,
                  old_rel: Optional[str] = None, new_rel: Optional[str] = None) -> Dict[str, Any]:
    """Rewrite owner's links to ``page_id`` that would go stale (``_relink_pages``); linking MOCs re-indexed once
    at the end ."""
    from src.vault import moc as vault_moc
    from src.constants import VAULT_BOOKKEEPING_LINKS
    with vault_moc.deferred(sess), _history().bookkeeping(VAULT_BOOKKEEPING_LINKS):
        return _relink_pages(sess, owner, root, page_id, old_stem, new_stem, old_rel=old_rel, new_rel=new_rel)


def _relink_pages(sess, owner, root: Path, page_id: str, old_stem: str, new_stem: str, *,
                  old_rel: Optional[str] = None, new_rel: Optional[str] = None) -> Dict[str, Any]:
    """Rewrite owner's links to ``page_id`` that would go stale.
    Returns ``{"pages": [paths], "links": n, "missed": [{"page", "link"}]}``.
    """
    from core.database import VaultLink, VaultPage
    stats: Dict[str, Any] = {"pages": [], "links": 0, "missed": []}
    old_key, new_name = old_stem.casefold(), new_stem
    new_path = _noext(new_rel.replace("\\", "/").strip("/")) if new_rel else None
    if old_stem == new_stem and (new_rel is None or old_rel is None or _link_key(old_rel) == _link_key(new_rel)):
        return stats

    def _stale(key: str) -> bool:
        """Link written as ``key`` needs rewrite after move?"""
        if key.rsplit("/", 1)[-1] != old_key:
            return False
        if "/" not in key:
            return old_stem != new_stem
        if new_path is None:
            return old_stem != new_stem
        low = new_path.casefold()
        return not (low == key or low.endswith("/" + key))

    def _new_target(target: str) -> str:
        t = target.strip()
        md = ".md" if t.lower().endswith(".md") else ""
        key = _link_key(t)
        if "/" in key and new_path is not None:
            return new_path + md
        prefix = t.replace("\\", "/").rsplit("/", 1)[0] + "/" if "/" in key else ""
        return prefix + new_name + md

    wanted: Dict[str, set] = {}
    for l in sess.query(VaultLink).filter(VaultLink.target_id == page_id).all():
        if l.src_id != page_id and _stale(_link_key(l.target)):
            wanted.setdefault(l.src_id, set()).add(_link_key(l.target))
    old_full = _link_key(old_rel) if old_rel else None
    for l in sess.query(VaultLink).filter(VaultLink.src_id == page_id).all():
        key = _link_key(l.target)
        if l.target_id not in (None, page_id) or not _stale(key):
            continue
        if "/" in key and old_full is not None and not (old_full == key or old_full.endswith("/" + key)):
            continue
        wanted.setdefault(page_id, set()).add(key)
    for src, keys in wanted.items():
        page = sess.get(VaultPage, src)
        if page is None:
            continue
        path = root / page.path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            stats["missed"].extend({"page": page.path, "link": k} for k in sorted(keys))
            continue
        done: set = set()
        count = 0

        def sub(m: "re.Match") -> str:
            nonlocal count
            inner = m.group(2)
            cut = len(inner)
            for sep in ("\\|", "|", "#"):
                i = inner.find(sep)
                if i != -1:
                    cut = min(cut, i)
            target, rest = inner[:cut], inner[cut:]
            key = _link_key(target)
            if key not in keys:
                return m.group(0)
            new = _new_target(target)
            if new == target.strip():
                return m.group(0)
            done.add(key)
            count += 1
            return m.group(1) + "[[" + new + rest + "]]"
        new_text = sub_outside_code(_LINK_RE, text, sub)
        stats["missed"].extend({"page": page.path, "link": k} for k in sorted(keys - done))
        if new_text == text:
            continue
        _atomic_write(path, new_text)
        _, body = _index_page(sess, owner, page.id, root, path, new_text, new_text.encode("utf-8"))
        _store_links(sess, owner, page.id, body)
        stats["pages"].append(page.path)
        stats["links"] += count
    return stats


def write_note(sess, note: Dict[str, Any], *, expected_hash: Optional[str] = None) -> Dict[str, Any]:
    """Write one note row's file. Returns {path, hash, conflict_path?}.
    Hash mismatch: conflict copy written, VaultConflict raised.
    """
    from core.database import VaultPage
    owner = note.get("owner")
    root = owner_root(owner, create=True)
    page = sess.get(VaultPage, note["id"])
    cur_path = None
    disk_text = None
    if page is not None:
        try:
            cur_path = confine(root, page.path)
        except VaultError:
            cur_path = None
        if cur_path is not None and cur_path.is_file():
            disk_bytes = cur_path.read_bytes()
            disk_hash = _hash(disk_bytes)
            disk_text = disk_bytes.decode("utf-8", errors="replace")
            stale = (expected_hash and expected_hash != disk_hash) or (page.hash and page.hash != disk_hash)
            if stale:
                copy = _write_conflict_copy(root, cur_path, note)
                # disk version wins: sync row and index to it
                _ingest(sess, owner, root, cur_path, disk_text, disk_bytes, page_id=page.id)
                raise VaultConflict("The note changed on disk; your version was saved as a copy.",
                                    conflict_path=rel_path(root, copy))
        elif cur_path is not None:
            cur_path = None
    attachment = _ensure_attachment(root, note)
    if attachment is None and note.get("image_url") and disk_text:
        first = split_frontmatter(disk_text)[1].split("\n", 1)[0]
        if first.strip() == f"![[{_attachment_name(note['id'], note['image_url'])}]]":
            attachment = _attachment_name(note["id"], note["image_url"])
    stem = safe_filename(note.get("title") or "")
    if cur_path is not None:
        folder = cur_path.parent
        target = cur_path if cur_path.stem == stem else _unique(folder / f"{stem}.md", ignore=cur_path)
    else:
        target = _unique(root / fold_folder(root, _default_folder(note)) / f"{stem}.md")
    text = render_note(note, disk_text, attachment=attachment, touch=False, stem=target.stem)
    if disk_text is not None and text != disk_text:
        text = render_note(note, disk_text, attachment=attachment, touch=True, stem=target.stem)
    if cur_path is not None and target != cur_path:
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(cur_path, target)
        _history().record_move(cur_path, target)
    if disk_text != text or not target.exists():
        _atomic_write(target, text)
    data = target.read_bytes()
    _, body = _index_page(sess, owner, note["id"], root, target, data.decode("utf-8", errors="replace"), data)
    _store_links(sess, owner, note["id"], body)
    if cur_path is not None and target != cur_path:
        sess.flush()
        _rename_links(sess, owner, root, note["id"], cur_path.stem, target.stem)
    sess.flush()
    relink_owner(sess, owner)
    return {"path": rel_path(root, target), "hash": _hash(data)}


def name_date(owner: Any = None, now_utc: Optional[datetime] = None) -> str:
    """``17 Nov 2026``: the owner's day for generated page names. The time goes in ``created`` (frontmatter,
    ``created_stamp``); a name collision gets a number (``_unique``)."""
    from core.timefmt import label_date_short, user_now
    from src.settings.user_time import owner_zone_scope
    with owner_zone_scope(owner):
        local = user_now(now_utc)
    return label_date_short(local, zone=local.tzinfo, year=True)


def created_stamp(now_utc: Optional[datetime] = None) -> str:
    """``created`` frontmatter value of a generated page: now, ISO UTC with ``Z``."""
    from core.timefmt import user_now
    return _iso(user_now(now_utc).astimezone(timezone.utc).replace(microsecond=0))


def _write_conflict_copy(root: Path, cur_path: Path, note: Dict[str, Any]) -> Path:
    stamp = name_date(note.get("owner"))
    copy = _unique(cur_path.with_name(f"{cur_path.stem} (conflict {stamp}).md"))
    fields = dict(note)
    fields["title"] = copy.stem
    fields["created_at"] = created_stamp()
    text = render_note(fields, None)
    fm_text, body = split_frontmatter(text)
    text = join_frontmatter(edit_frontmatter(fm_text, {}, remove={"id"}), body)
    _atomic_write(copy, text)
    return copy


def delete_note_file(sess, note_id: str, owner) -> None:
    """Move deleted note's file to .trash/, drop index."""
    from core.database import VaultLink, VaultPage
    from src.constants import VAULT_TRASH_FOLDER
    page = sess.get(VaultPage, note_id)
    if page is None:
        return
    root = owner_root(owner)
    try:
        path = confine(root, page.path)
    except VaultError:
        path = None
    if path is not None and path.is_file():
        trash = root / VAULT_TRASH_FOLDER
        trash.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        os.replace(path, _unique(trash / path.name))
        _history().record_delete(path, data)
        from src.vault import attachments as vault_attachments
        vault_attachments.trash_dir(owner, root, page.path, note_id)
    sess.query(VaultLink).filter(VaultLink.src_id == note_id).delete(synchronize_session=False)
    _live_page(sess, owner, page.id, f"{str(page.id)[:8]}:gone")
    _timeline_prune(sess, [page.id])
    sess.delete(page)
    sess.flush()
    relink_owner(sess, owner)


def _timeline_prune(sess, page_ids=None) -> None:
    """Timeline index rows of removed pages go with them (None = every orphan)."""
    try:
        from src.timeline import index as timeline_index
        timeline_index.prune(sess, page_ids)
    except Exception as exc:
        logger.warning("Timeline index prune failed: %s", exc)


def page_hash(note_id: str, sess=None) -> Optional[str]:
    from core.database import VaultPage
    own = sess is None
    sess = sess or _default_session()
    try:
        page = sess.get(VaultPage, note_id)
        return page.hash if page else None
    except Exception:
        return None
    finally:
        if own:
            sess.close()


def precheck(sess, note_id: str, expected_hash: Optional[str]) -> None:
    """Raise VaultConflict when file changed since load or indexing (409)."""
    from core.database import VaultPage
    if not enabled():
        return
    page = sess.get(VaultPage, note_id)
    if page is None:
        return
    try:
        path = confine(owner_root(page.owner), page.path)
    except VaultError:
        return
    if not path.is_file():
        return
    disk_hash = _hash(path.read_bytes())
    if (expected_hash and expected_hash != disk_hash) or (page.hash and page.hash != disk_hash):
        raise VaultConflict("The note changed on disk since you opened it.")


# ── file -> app (scanner) ─────────────────────────────────────────────────

def _iter_md(root: Path):
    for _rel, path, _st in _iter_md_stat(root):
        yield path


def _iter_md_stat(root: Path):
    """``(rel, Path, stat)`` of every page file. Scandir + string paths, one stat per file (os.walk + pathlib + a
    second stat cost ~0.3 s per scan at 10k pages; every watched change rescans)."""
    from src.constants import VAULT_MAX_FILE_BYTES, VAULT_SKILLS_FOLDER

    def walk(dir_path: str, prefix: str, descend: bool = True):
        try:
            with os.scandir(dir_path) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError:
            return
        subdirs = []
        for e in entries:
            if e.name.startswith("."):
                continue
            try:
                if e.is_symlink():
                    continue
                if e.is_dir():
                    subdirs.append(e)
                    continue
                if not e.name.lower().endswith(".md"):
                    continue
                st = e.stat()
            except OSError:
                continue
            if st.st_size > VAULT_MAX_FILE_BYTES:
                continue
            yield prefix + e.name, Path(e.path), st
        if not descend:
            return
        for e in subdirs:
            yield from walk(e.path, prefix + e.name + "/", descend=bool(prefix) or e.name != VAULT_SKILLS_FOLDER)
    yield from walk(str(root), "")


def _ingest(sess, owner, root: Path, path: Path, text: str, data: bytes, *, page_id: str) -> None:
    """Index one file (no echo to disk)."""
    _, body = _index_page(sess, owner, page_id, root, path, text, data)
    _store_links(sess, owner, page_id, body)
    sess.flush()


def _is_utf8(data: bytes) -> bool:
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _add_id(path: Path, text: str, new_id: str) -> Tuple[str, bytes]:
    fm_text, body = split_frontmatter(text)
    new_text = join_frontmatter(edit_frontmatter(fm_text, {"id": new_id}), body) if fm_text is not None \
        else join_frontmatter(f"id: {new_id}", text)
    _atomic_write(path, new_text)
    return new_text, new_text.encode("utf-8")


_FS_SNAPS: Dict[Any, Dict[str, Tuple[int, int]]] = {}


def _page_rel_ok(rel: str) -> bool:
    """Same files ``_iter_md_stat`` yields: .md, no hidden part, not inside a Skills/<name>/ bundle."""
    from src.constants import VAULT_SKILLS_FOLDER
    parts = rel.split("/")
    if not rel.lower().endswith(".md") or any(p.startswith(".") or not p for p in parts):
        return False
    return not (len(parts) > 2 and parts[0] == VAULT_SKILLS_FOLDER)


def _entries_for(root: Path, prev: Dict[str, Tuple[int, int]], changed: set):
    """``(entries, snapshot)`` from the last snapshot plus the watcher's changed paths (files, or folders
    whose pages all count as changed)."""
    from src.constants import VAULT_MAX_FILE_BYTES
    touched = set()
    for rel in changed:
        if rel == "":
            continue
        touched.add(rel)
        prefix = rel + "/"
        touched.update(k for k in prev if k.startswith(prefix))
    snap = dict(prev)
    entries = []
    for rel in sorted(touched):
        if not _page_rel_ok(rel):
            continue
        path = root / rel
        try:
            st = os.lstat(path)
        except OSError:
            snap.pop(rel, None)
            continue
        if not stat_mod.S_ISREG(st.st_mode) or st.st_size > VAULT_MAX_FILE_BYTES:
            snap.pop(rel, None)
            continue
        entries.append((rel, path, st))
        snap[rel] = (st.st_mtime_ns, st.st_size)
    return entries, snap


def scan_owner(owner, *, bind=None, incremental: bool = False) -> Dict[str, int]:
    """Sync index to one owner's vault files. ``incremental`` (the poll): files compared with the last scan's
    (mtime, size); none changed = no database work, a few = only those pages (the app's own writes are
    already indexed: unchanged by mtime). Big changes, resets and startup scan everything."""
    from core.database import VaultLink, VaultPage
    from src.constants import VAULT_MASS_DELETE_RATIO, VAULT_SCAN_INCREMENTAL_MAX
    stats = {"added": 0, "changed": 0, "removed": 0, "unchanged": 0}
    root = owner_root(owner)
    if not root.is_dir():
        return stats
    with _LOCK:
        snap_key = (id(bind) if bind is not None else 0, owner_dir_name(owner), str(root))
        prev = _FS_SNAPS.get(snap_key) if incremental else None
        from src.vault import watch as vault_watch
        changed = vault_watch.changes(str(root)) if incremental else None
        if prev is not None and changed is not None:
            entries, snap = _entries_for(root, prev, changed)
        else:
            entries = list(_iter_md_stat(root))
            snap = {rel: (st.st_mtime_ns, st.st_size) for rel, _path, st in entries}
        only: Optional[set] = None
        if prev is not None:
            touched = {r for r, v in snap.items() if prev.get(r) != v} | (prev.keys() - snap.keys())
            if not touched:
                stats["unchanged"] = len(snap)
                return stats
            if len(touched) <= VAULT_SCAN_INCREMENTAL_MAX:
                only = touched
            elif changed is not None:
                entries = list(_iter_md_stat(root))
                snap = {rel: (st.st_mtime_ns, st.st_size) for rel, _path, st in entries}
        sess = _session_for(bind) if bind is not None else _default_session()
        try:
            q = _owner_filter(sess.query(VaultPage), VaultPage.owner, owner)
            pages = {p.path: p for p in (q.filter(VaultPage.path.in_(sorted(only))) if only is not None else q).all()}
            by_id = {p.id: p for p in pages.values()}

            def lookup(page_id):
                if page_id in by_id or only is None:
                    return by_id.get(page_id)
                found = _owner_filter(sess.query(VaultPage), VaultPage.owner, owner).filter(
                    VaultPage.id == page_id).first()
                if found is not None:
                    by_id[page_id] = found
                return found
            seen_ids = set()
            from src.vault import moc as vault_moc
            vault_moc.begin_pass(sess)
            for rel, path, st in entries:
                if only is not None and rel not in only:
                    continue
                page = pages.get(rel)
                if page is not None and page.mtime_ns == st.st_mtime_ns and page.size == st.st_size:
                    seen_ids.add(page.id)
                    stats["unchanged"] += 1
                    continue
                data = path.read_bytes()
                text = data.decode("utf-8", errors="replace")
                if page is not None and page.hash == _hash(data):
                    page.mtime_ns, page.size = st.st_mtime_ns, st.st_size
                    seen_ids.add(page.id)
                    stats["unchanged"] += 1
                    continue
                fm_id = note_fields_from_file(text, rel)["id"]
                if page is not None and fm_id == page.id:
                    page_id = page.id
                elif fm_id and fm_id not in seen_ids and (
                        (holder := lookup(fm_id)) is None or not (root / holder.path).is_file()
                        or holder.path == rel):
                    page_id = fm_id
                    old = lookup(fm_id)
                    if old is not None and old.path != rel:
                        pages.pop(old.path, None)
                elif not _is_utf8(data):
                    page_id = page.id if page is not None else str(uuid.uuid4())
                else:
                    page_id = str(uuid.uuid4())
                    with _history().actor("external", reason="changed outside Outis"):
                        text, data = _add_id(path, text, page_id)
                existing = sess.get(VaultPage, page_id)
                stats["changed" if existing is not None else "added"] += 1
                with _history().default_actor("external", reason="changed outside Outis"):
                    _ingest(sess, owner, root, path, text, data, page_id=page_id)
                _history().record_external(path, data, page_id)
                pages[rel] = sess.get(VaultPage, page_id)
                by_id[page_id] = pages[rel]
                seen_ids.add(page_id)
            missing = [p for p in by_id.values() if p.id not in seen_ids
                       and (only is None or (p.path in only and p.path not in snap))]
            total = len(by_id)
            if only is None and missing and total >= 4 and len(missing) > total * VAULT_MASS_DELETE_RATIO:
                logger.warning("Vault scan for %s: %d of %d notes missing on disk; deleting none "
                               "(is the vault folder mounted?)", owner_dir_name(owner), len(missing), total)
            else:
                for page in missing:
                    _history().record_external_delete(owner, page.id, page.path)
                    try:
                        from src.entities import vault_entities
                        vault_entities.on_page_removed(sess, owner, page.id)
                    except Exception as exc:
                        logger.warning("Entity index removal of %s failed: %s", page.id, exc)
                    from src.vault import memories as vault_memories
                    vault_memories.on_page_removed(sess, owner, page.id)
                    sess.query(VaultLink).filter(VaultLink.src_id == page.id).delete(synchronize_session=False)
                    _live_page(sess, owner, page.id, f"{str(page.id)[:8]}:gone")
                    _timeline_prune(sess, [page.id])
                    sess.delete(page)
                    stats["removed"] += 1
            sess.flush()
            if stats["added"] or stats["changed"] or stats["removed"]:
                relink_owner(sess, owner)
            vault_moc.end_pass(sess)
            sess.commit()
            note_outside_moves(owner, take_moved_links(sess))
            _FS_SNAPS[snap_key] = snap
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()
    return stats


def scan_all(*, bind=None, incremental: bool = False) -> Dict[str, Dict[str, int]]:
    out = {}
    if not enabled():
        return out
    for owner, _root in known_owner_roots():
        try:
            out[owner_dir_name(owner)] = scan_owner(owner, bind=bind, incremental=incremental)
        except Exception as exc:
            logger.warning("Vault scan for %s failed: %s", owner_dir_name(owner), exc)
    return out


# ── read API helpers (tree, page, backlinks) ──────────────────────────────

_DIR_LISTINGS: Dict[str, tuple] = {}


def tree(owner) -> List[dict]:
    """Folders and .md files of owner vault (no hidden). Scandir with string paths (os.walk + pathlib per entry
    cost ~0.4 s at 25k entries); same order: a folder, its files sorted, its folders sorted."""
    root = owner_root(owner)
    out: List[dict] = []
    if not root.is_dir():
        return out

    def visit(path: str, rel: str) -> None:
        try:
            stamp = os.stat(path).st_mtime_ns
        except OSError:
            return
        hit = _DIR_LISTINGS.get(path)
        if hit is not None and hit[0] == stamp:
            files, dirs = hit[1], hit[2]
        else:
            try:
                with os.scandir(path) as it:
                    entries = list(it)
            except OSError:
                return
            files, dirs = [], []
            for e in entries:
                if e.name.startswith("."):
                    continue
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir(follow_symlinks=False):
                        dirs.append(e.name)
                    else:
                        files.append(e.name)
                except OSError:
                    continue
            files.sort()
            dirs.sort()
            if len(_DIR_LISTINGS) > 200000:
                _DIR_LISTINGS.clear()
            _DIR_LISTINGS[path] = (stamp, files, dirs)
        if rel:
            out.append({"type": "folder", "path": rel})
        for name in files:
            out.append({"type": "page" if name.lower().endswith(".md") else "file",
                        "path": f"{rel}/{name}" if rel else name})
        for name in dirs:
            visit(os.path.join(path, name), f"{rel}/{name}" if rel else name)
    visit(str(root), "")
    return out


def read_page(owner, rel: str, sess=None) -> dict:
    from core.database import VaultPage
    from src.constants import VAULT_MAX_FILE_BYTES
    root = owner_root(owner)
    path = find_existing(root, rel)
    if not path.is_file() or path.suffix.lower() != ".md":
        raise VaultError("Page not found")
    if path.stat().st_size > VAULT_MAX_FILE_BYTES:
        raise VaultError("Page is too large")
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    fm_text, body = split_frontmatter(text)
    own = sess is None
    sess = sess or _default_session()
    try:
        page = _owner_filter(sess.query(VaultPage), VaultPage.owner, owner).filter(
            VaultPage.path == rel_path(root, path)).first()
        return {"path": rel_path(root, path), "id": page.id if page else None, "title": path.stem,
                "frontmatter": parse_frontmatter(fm_text), "body": body, "hash": _hash(data),
                "links": parse_links(body),
                "frontmatter_text": fm_text or ""}
    finally:
        if own:
            sess.close()


def backlinks(owner, page_id: str, sess=None) -> List[dict]:
    from core.database import VaultLink, VaultPage
    own = sess is None
    sess = sess or _default_session()
    try:
        links = _owner_filter(sess.query(VaultLink), VaultLink.owner, owner).filter(
            VaultLink.target_id == page_id).all()
        out, seen = [], set()
        for link in links:
            if link.src_id in seen:
                continue
            seen.add(link.src_id)
            page = sess.get(VaultPage, link.src_id)
            if page is not None:
                out.append({"id": page.id, "path": page.path, "title": page.title, "kind": link.kind})
        return sorted(out, key=lambda r: r["path"].lower())
    finally:
        if own:
            sess.close()


def wipe_notes(*, bind=None) -> int:
    """Admin wipe: pages to .trash/wipe-<stamp>/, index cleared. Returns count."""
    from core.database import VaultLink, VaultPage
    from src.constants import VAULT_TRASH_FOLDER
    moved = 0
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with _LOCK:
        for _owner, root in known_owner_roots():
            dest = root / VAULT_TRASH_FOLDER / f"wipe-{stamp}"
            for path in list(_iter_md(root)):
                if _is_entity_file(path) or _is_memory_file(path):
                    continue
                target = dest / path.relative_to(root)
                target.parent.mkdir(parents=True, exist_ok=True)
                data = path.read_bytes()
                os.replace(path, target)
                _history().record_delete(path, data)
                moved += 1
        sess = _session_for(bind) if bind is not None else _default_session()
        try:
            from src.entities import vault_entities
            keep = {p.id for p in sess.query(VaultPage).all()
                    if vault_entities.is_entity_page(loads_or(p.frontmatter, {}))
                    or str(loads_or(p.frontmatter, {}).get("type") or "").lower() == "memory"}
            sess.query(VaultLink).filter(~VaultLink.src_id.in_(keep)).delete(synchronize_session=False)
            sess.query(VaultPage).filter(~VaultPage.id.in_(keep)).delete(synchronize_session=False)
            _timeline_prune(sess)
            sess.commit()
        finally:
            sess.close()
    return moved


def _is_memory_file(path: Path) -> bool:
    """``type: memory`` page (saved memories)."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        return str(parse_frontmatter(split_frontmatter(text)[0]).get("type") or "").lower() == "memory"
    except Exception:
        return False


def _is_entity_file(path: Path) -> bool:
    try:
        from src.entities import vault_entities
        text = path.read_text(encoding="utf-8", errors="replace")
        return vault_entities.is_entity_page(parse_frontmatter(split_frontmatter(text)[0]))
    except Exception:
        return False


def refresh_if_stale(sess, note_id: str) -> bool:
    """Read in note file if changed on disk. True if it did."""
    from core.database import VaultPage
    if not enabled():
        return False
    page = sess.get(VaultPage, note_id)
    if page is None:
        return False
    try:
        path = confine(owner_root(page.owner), page.path)
    except VaultError:
        return False
    try:
        if path.is_file() and _hash(path.read_bytes()) == page.hash:
            return False
    except OSError:
        return False
    owner = page.owner
    scan_owner(owner, bind=sess.get_bind())
    sess.expire_all()
    return True


def save_conflict(sess, note: Dict[str, Any]) -> str:
    """Write caller's version as conflict copy, read disk in. Returns copy path."""
    from core.database import VaultPage
    page = sess.get(VaultPage, note["id"])
    owner = page.owner if page is not None else note.get("owner")
    root = owner_root(owner, create=True)
    with _LOCK:
        if page is not None:
            try:
                cur = confine(root, page.path)
            except VaultError:
                cur = root / _default_folder(note) / f"{safe_filename(note.get('title'))}.md"
        else:
            cur = root / _default_folder(note) / f"{safe_filename(note.get('title'))}.md"
        copy = _write_conflict_copy(root, cur, note)
    scan_owner(owner, bind=sess.get_bind())
    sess.expire_all()
    return rel_path(root, copy)


def meta_for(sess, ids: Iterable[str]) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    """{note id: (file hash, vault path)} for notes API."""
    from core.database import VaultPage
    ids = [i for i in ids if i]
    if not ids or not enabled():
        return {}
    try:
        rows = sess.query(VaultPage.id, VaultPage.hash, VaultPage.path).filter(VaultPage.id.in_(ids)).all()
    except Exception:
        return {}
    return {r[0]: (r[1], r[2]) for r in rows}


_UPKEEP_AT = [0.0]


def _scan_and_mirror(incremental: bool = False) -> None:
    """Scan every vault.  owner-less entity pages adopted first. ``incremental`` (poll / watch): changed files
    only, and the upkeep below at most every VAULT_UPKEEP_SECONDS."""
    import time as _time
    from src.constants import VAULT_UPKEEP_SECONDS
    from src.data import maintenance as data_maintenance
    if data_maintenance.active():
        return
    upkeep = not incremental or _time.monotonic() - _UPKEEP_AT[0] >= VAULT_UPKEEP_SECONDS
    if upkeep:
        _UPKEEP_AT[0] = _time.monotonic()
        try:
            from src.entities import vault_entities
            vault_entities.move_shared_entities()
        except Exception as exc:
            logger.warning("Moving shared entities into the user's vault failed: %s", exc)
    scan_all(incremental=incremental)
    if not upkeep:
        return
    try:
        from src.vault.manual import installer as manual_installer
        manual_installer.install_all()
    except Exception as exc:
        logger.warning("Manual install failed: %s", exc)
    _history().maybe_prune()
    try:
        from src.vault import memories as vault_memories
        vault_memories.maintain()
    except Exception as exc:
        logger.debug("Memory index upkeep failed: %s", exc)
    try:
        from src.research import vault as research_vault
        research_vault.backfill_once()
    except Exception as exc:
        logger.warning("Research notebook backfill failed: %s", exc)


async def sync_loop() -> None:
    """Startup scan, then watch outside edits."""
    import asyncio
    from src.constants import VAULT_SCAN_SECONDS
    if not enabled():
        return
    try:
        await asyncio.to_thread(_scan_and_mirror)
    except Exception as exc:
        logger.warning("Vault startup sync failed: %s", exc)
    try:
        from watchfiles import awatch
    except Exception:
        awatch = None
    if awatch is not None:
        try:
            vault_root().mkdir(parents=True, exist_ok=True)
            async for _changes in awatch(str(vault_root()), step=500, debounce=1500):
                try:
                    await asyncio.to_thread(_scan_and_mirror, True)
                except Exception as exc:
                    logger.warning("Vault scan failed: %s", exc)
            return
        except Exception as exc:
            logger.warning("Vault file watch stopped (%s); polling instead", exc)
    while True:
        last = time.monotonic()
        await _wait_for_change(last)
        try:
            await asyncio.to_thread(_scan_and_mirror, True)
        except Exception as exc:
            logger.warning("Vault scan failed: %s", exc)


def _watched_fds() -> Optional[list]:
    from src.vault import watch as vault_watch
    roots = []
    for owner, _root in known_owner_roots():
        root = owner_root(owner)
        if root.is_dir():
            roots.append(str(root))
    return vault_watch.armed_fds(roots)


async def _wait_for_change(last: float) -> None:
    """Return when a vault scan is due (see sync_loop)."""
    import asyncio
    from src.constants import VAULT_SCAN_SECONDS, VAULT_UPKEEP_SECONDS
    try:
        fds = await asyncio.to_thread(_watched_fds)
    except Exception:
        fds = None
    loop = asyncio.get_running_loop()
    changed = asyncio.Event()
    added = []
    if fds:
        try:
            for fd in fds:
                dup = os.dup(fd)  # own copy: a watch closed meanwhile can't hand its number to another file
                added.append(dup)
                loop.add_reader(dup, changed.set)
        except (NotImplementedError, OSError, ValueError, RuntimeError):
            fds = None
    try:
        if not fds:
            await asyncio.sleep(VAULT_SCAN_SECONDS)
            return
        try:
            await asyncio.wait_for(changed.wait(), timeout=VAULT_UPKEEP_SECONDS)
        except asyncio.TimeoutError:
            return
    finally:
        for fd in added:
            try:
                loop.remove_reader(fd)
            except (OSError, ValueError, RuntimeError):
                pass
            try:
                os.close(fd)
            except OSError:
                pass
    await asyncio.sleep(max(0.0, last + VAULT_SCAN_SECONDS - time.monotonic()))
