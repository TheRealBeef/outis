"""Oversized tool output to file, head+tail preview.

Security: agent can write workspace, so O_NOFOLLOW per dir, O_EXCL file,
prune only spill-pattern regular files.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import shlex
import stat
import contextvars
import threading
import time
from collections import OrderedDict
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional, Tuple

from src.constants import (
    TOOL_MEDIA_MAX_FILE_BYTES, TOOL_MEDIA_MAX_TOTAL_BYTES,
    LEGACY_TOOL_OUTPUT_SPILL_DIRNAME, PRIVATE_FILES_MAX_BYTES, TOOL_OUTPUT_FOLDER, TOOL_OUTPUT_LONG_LINE_CHARS, TOOL_OUTPUT_REUSE_MAX,
    TOOL_OUTPUT_SPILL_DIR, TOOL_OUTPUT_SPILL_MAX_AGE_DAYS, TOOL_OUTPUT_SPILL_MAX_FILE_BYTES,
    TOOL_OUTPUT_SPILL_MAX_TOTAL_BYTES,
)
from core import private_chats
from src.settings.read import setting_bool

logger = logging.getLogger(__name__)
_SAFE = re.compile(r"[^A-Za-z0-9_-]+")
_NAME_CORE = r"\d{8}-\d{6}-[0-9a-f]{8}-[0-9a-f]{8}\.(?:txt|json|md)"
_NAME = re.compile(rf"^{_NAME_CORE}$")
_MEDIA_CORE = r"\d{8}-\d{6}-[0-9a-f]{8}-[0-9a-f]{8}\.(?!txt\b|json\b|md\b)[a-z0-9]{2,5}"
_MEDIA_NAME = re.compile(rf"^{_MEDIA_CORE}$")
_LEGACY_NAME = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{8}-[0-9a-f]{8}\.txt$")
_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_FILE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)
_NOTE_RESERVE = 900
_LEGACY_DONE = threading.Event()
_ORIGIN: contextvars.ContextVar = contextvars.ContextVar("tool_output_spill_origin", default=None)
_RECENT: "OrderedDict[str, Tuple[str, str]]" = OrderedDict()
_RECENT_MAX = 512
_RECENT_LOCK = threading.Lock()
_SAVED: "OrderedDict[str, Tuple[str, str, str, str]]" = OrderedDict()
_BODY: contextvars.ContextVar = contextvars.ContextVar("tool_output_spill_body", default=None)


def spill_enabled() -> bool:
    """``tool_output_spill`` setting."""
    return setting_bool("tool_output_spill")


def _authority():
    try:
        from src.tools.runtime.authority import active_request_authority
        return active_request_authority()
    except Exception:
        return None


def _raw_owner() -> str:
    authority = _authority()
    return str(getattr(authority, "owner", "") or "") if authority is not None else ""


def _raw_session() -> str:
    authority = _authority()
    return str(getattr(authority, "session_id", "") or "") if authority is not None else ""


def owner_folder_name(raw: str) -> str:
    """Collision-free owner folder name ("shared" when none)."""
    raw = str(raw or "")
    label = (_SAFE.sub("_", raw).strip("_")[:40] or "shared")
    return f"{label}-{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]}"


def _owner() -> str:
    """Collision-free name for active owner."""
    return owner_folder_name(_raw_owner())


def _private_dir(session_id: str) -> str | None:
    from core import private_files
    return private_files.folder(session_id, "output")


def own_spill_dir() -> str | None:
    """Active owner's server-only spill folder, if exists; an incognito chat's own one in memory."""
    if private_chats.has(_raw_session()):
        return _private_dir(_raw_session())
    path = os.path.join(os.path.realpath(TOOL_OUTPUT_SPILL_DIR), _owner())
    try:
        st = os.lstat(path)
    except OSError:
        return None
    return path if stat.S_ISDIR(st.st_mode) else None


def _is_inside(base: str, path: str) -> bool:
    try:
        rel = os.path.relpath(path, base)
    except ValueError:
        return False
    return rel == "." or not (rel == ".." or rel.startswith(".." + os.sep) or os.path.isabs(rel))


def _chat_location(raw_owner: str, session_id: str):
    """(Root, parts) of chat's tool-output folder, or None."""
    if not session_id:
        return None
    try:
        from src.workspace import files as wf
        owner = raw_owner or None
        if wf._session_row(owner, session_id)["trashed"]:
            return None
        root, rel = wf.chat_tool_output_location(owner, session_id)
    except Exception as exc:
        logger.debug("tool output: no chat folder for %s (%s)", session_id, exc)
        return None
    folder = os.path.join(root.path, *rel.split("/"))
    try:
        from src.tools.execution import get_active_workspace
        workspace = get_active_workspace()
    except Exception:
        workspace = None
    if workspace and not _is_inside(os.path.realpath(workspace), folder):
        return None
    return root, rel.split("/")


def _agent_name(real: str) -> str:
    """Agent-facing path: turn ``/workspace`` alias, else default workspace, else real path."""
    try:
        from src.tools.execution import _display_tool_path, get_active_workspace
        if get_active_workspace():
            shown = _display_tool_path(real)
            if shown.startswith("/workspace"):
                return shown
    except Exception:
        pass
    try:
        from src.workspace.files import agent_path
        return agent_path(real)
    except Exception:
        return real


def _prune(folder_fd: int, cap: int = TOOL_OUTPUT_SPILL_MAX_TOTAL_BYTES) -> None:
    now = time.time()
    entries = []
    media = []
    try:
        with os.scandir(folder_fd) as it:
            for entry in it:
                if _MEDIA_NAME.match(entry.name) and entry.is_file(follow_symlinks=False):
                    try:
                        media.append((entry.name, entry.stat(follow_symlinks=False)))
                    except OSError:
                        pass
                    continue
                if not _NAME.match(entry.name) or not entry.is_file(follow_symlinks=False):
                    continue
                try:
                    entries.append((entry.name, entry.stat(follow_symlinks=False)))
                except OSError:
                    pass
    except OSError:
        return
    keep = []
    for name, st in entries:
        if now - st.st_mtime > TOOL_OUTPUT_SPILL_MAX_AGE_DAYS * 86400:
            try:
                os.unlink(name, dir_fd=folder_fd)
            except OSError:
                pass
        else:
            keep.append((name, st))
    _prune_total(folder_fd, keep, cap)
    _prune_total(folder_fd, media, TOOL_MEDIA_MAX_TOTAL_BYTES)


def _prune_total(folder_fd: int, entries: list, cap: int) -> None:
    """Oldest files go until ``entries`` fit ``cap`` bytes."""
    total = sum(st.st_size for _, st in entries)
    for name, st in sorted(entries, key=lambda item: item[1].st_mtime):
        if total <= cap:
            break
        try:
            os.unlink(name, dir_fd=folder_fd)
            total -= st.st_size
        except OSError:
            pass


def drop_legacy_spills(root: Optional[str] = None) -> int:
    """Prune old spill files. Never follows links or raises; returns count."""
    if root is None:
        try:
            from src.workspace.files import default_root_path
            root = default_root_path()
        except Exception:
            root = None
    if not root:
        return 0
    removed = 0
    fds: list[int] = []
    try:
        fds.append(os.open(root, _DIR_FLAGS))
        try:
            fds.append(os.open(LEGACY_TOOL_OUTPUT_SPILL_DIRNAME, _DIR_FLAGS, dir_fd=fds[0]))
        except OSError:
            return 0
        legacy = fds[1]
        with os.scandir(legacy) as it:
            owners = [e.name for e in it if e.is_dir(follow_symlinks=False)]
        for name in owners:
            try:
                ofd = os.open(name, _DIR_FLAGS, dir_fd=legacy)
            except OSError:
                continue
            try:
                with os.scandir(ofd) as it:
                    files = [e.name for e in it if _LEGACY_NAME.match(e.name) and e.is_file(follow_symlinks=False)]
                for fname in files:
                    try:
                        os.unlink(fname, dir_fd=ofd)
                        removed += 1
                    except OSError:
                        pass
            finally:
                os.close(ofd)
            try:
                os.rmdir(name, dir_fd=legacy)
            except OSError:
                pass
        try:
            os.rmdir(LEGACY_TOOL_OUTPUT_SPILL_DIRNAME, dir_fd=fds[0])
        except OSError:
            pass
    except OSError as exc:
        logger.debug("tool output: old spill folder not cleaned (%s)", exc)
    finally:
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
    if removed:
        logger.info("tool output: removed %d old spill file(s) from %s/%s", removed, root,
                    LEGACY_TOOL_OUTPUT_SPILL_DIRNAME)
    return removed


_CUT_MARKER = "\n\n... [{n} bytes of the middle not kept in this file] ...\n\n"


def _file_bytes(text: str) -> bytes:
    """Bytes written: whole text, or head 3/4 + marker + tail 1/4 past max (UTF-8 safe)."""
    data = text.encode("utf-8", errors="replace")
    limit = TOOL_OUTPUT_SPILL_MAX_FILE_BYTES
    if len(data) <= limit:
        return data
    marker = _CUT_MARKER.format(n=len(data)).encode("utf-8")
    room = max(0, limit - len(marker))
    head_n = room * 3 // 4
    tail_n = room - head_n
    head = data[:head_n].decode("utf-8", errors="ignore").encode("utf-8")
    tail = data[len(data) - tail_n:].decode("utf-8", errors="ignore").encode("utf-8") if tail_n else b""
    cut = len(data) - len(head) - len(tail)
    return head + _CUT_MARKER.format(n=cut).encode("utf-8") + tail


def _extension(text: str, whole: bool, markdown: bool) -> str:
    """``json`` for whole JSON object/array, ``md`` if producer says, else ``txt``."""
    if whole and text.lstrip()[:1] in ("{", "["):
        try:
            if isinstance(json.loads(text), (dict, list)):
                return "json"
        except ValueError:
            pass
    return "md" if markdown else "txt"


def _chat_dir_name(session_id: str) -> str:
    """server-only spill subfolder of one chat (removed with the chat)."""
    return "chat-" + _SAFE.sub("_", str(session_id))[:80]


def _server_folder(owner: str, session_id: str = "") -> list[int]:
    """Open fds down to ``TOOL_OUTPUT_SPILL_DIR/<owner>`` (0700), ``/<chat-sid>`` when the spill has a chat."""
    spill_root = os.path.realpath(TOOL_OUTPUT_SPILL_DIR)
    parent, leaf = os.path.split(spill_root)
    os.makedirs(parent, exist_ok=True)
    fds = [os.open(parent, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_CLOEXEC", 0))]
    try:
        for name in (leaf, owner, *([_chat_dir_name(session_id)] if session_id else [])):
            try:
                os.mkdir(name, 0o700, dir_fd=fds[-1])
            except FileExistsError:
                pass
            fds.append(os.open(name, _DIR_FLAGS, dir_fd=fds[-1]))
    except OSError:
        for fd in fds:
            os.close(fd)
        raise
    return fds


def _save(text: str, *, owner: str | None = None, session_id: str | None = None,
          markdown: bool = False) -> Optional[Tuple[str, str]]:
    """(agent path, real path) of new spill file, or None."""
    if not _LEGACY_DONE.is_set():
        _LEGACY_DONE.set()
        drop_legacy_spills()
    raw_owner = str(owner) if owner else _raw_owner()
    sid = str(session_id) if session_id else ("" if owner else _raw_session())
    data = _file_bytes(text)
    ext = _extension(text, len(data) == len(text.encode("utf-8", errors="replace")), markdown)
    return _write(data, ext, raw_owner, sid)


def _write(data: bytes, ext: str, raw_owner: str, sid: str, *, chat_only: bool = False) -> Optional[Tuple[str, str]]:
    """New file in the chat's tool-output folder, else (not ``chat_only``) the server-only one."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    name = f"{stamp}-{hashlib.sha256(data).hexdigest()[:8]}-{secrets.token_hex(4)}.{ext}"
    private = private_chats.private_work(sid)
    place = None if private else _chat_location(raw_owner, sid)
    if place is None and chat_only:
        return None
    fds: list[int] = []
    try:
        if private:
            folder = _private_dir(sid)
            if folder is None:
                return None
            fds.append(os.open(folder, _DIR_FLAGS))
            mode = 0o600
        elif place is not None:
            from src.workspace import files as wf
            root, parts = place
            fds.append(wf._open_dir(root, parts, create=True))
            folder = os.path.join(root.path, *parts)
            mode = 0o644
        else:
            fds.extend(_server_folder(owner_folder_name(raw_owner), sid))
            folder = os.path.join(os.path.realpath(TOOL_OUTPUT_SPILL_DIR), owner_folder_name(raw_owner),
                                  *([_chat_dir_name(sid)] if sid else []))
            mode = 0o600
        folder_fd = fds[-1]
        fd = os.open(name, _FILE_FLAGS, mode, dir_fd=folder_fd)
        if place is not None:
            from src.workspace.files import _share_new_file
            _share_new_file(fd, folder_fd)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        _prune(folder_fd, PRIVATE_FILES_MAX_BYTES if private else TOOL_OUTPUT_SPILL_MAX_TOTAL_BYTES)
    except Exception as exc:
        logger.warning("Tool output not saved to a file (%s)", exc)
        return None
    finally:
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass
    real = os.path.join(folder, name)
    shown = _agent_name(real) if place is not None else real
    with _RECENT_LOCK:
        _RECENT[shown] = (real, raw_owner)
        _RECENT.move_to_end(shown)
        while len(_RECENT) > _RECENT_MAX:
            _RECENT.popitem(last=False)
    label = _ORIGIN.get()
    if label:
        _mark(real, raw_owner, label, shown)
    return shown, real


def _mark(real: str, raw_owner: str, label: str, shown: str) -> bool:
    try:
        from src.workspace.files import mark_tool_output_outside
        return mark_tool_output_outside(raw_owner or None, real, label, display=shown)
    except Exception:
        return False


@contextmanager
def origin(label: Optional[str]) -> Iterator[None]:
    """In-tool spills marked outside with ``label``; None/"" = trusted."""
    token = _ORIGIN.set(label or None)
    try:
        yield
    finally:
        _ORIGIN.reset(token)


def outside_label(tool_name: Any, result: Any, content: Any = None) -> Optional[str]:
    """Spill label for untrusted result, None if trusted. Error = untrusted."""
    try:
        from src.trust.capabilities import process_source_label, tool_result_should_arm_gate
        if not tool_result_should_arm_gate(tool_name, result, content):
            return None
        source = process_source_label(tool_name, result, content)
        return f"{source if isinstance(source, str) and source else tool_name or 'tool'} output"
    except Exception:
        return f"{tool_name or 'tool'} output"


def _spill_paths(text: str) -> list[str]:
    out = []
    for hit in _SPILLED_PATH.finditer(str(text or "")):
        path = hit.group(1).strip()
        if path and path not in out:
            out.append(path)
    return out


def mark_text_spills(text: Any, label: Optional[str]) -> int:
    """Mark spill files named in preview as outside. Returns files marked."""
    if not label:
        return 0
    marked = 0
    for path in _spill_paths(text if isinstance(text, str) else json.dumps(text, default=str)):
        with _RECENT_LOCK:
            hit = _RECENT.get(path)
        if hit and _mark(hit[0], hit[1], label, path):
            marked += 1
    return marked


def save_media(data: bytes, ext: str) -> Optional[str]:
    """An image / audio / file a tool returned -> agent path in this chat's tool-output folder; None when the chat
    has no folder, or it is empty / too large (never cut: half a picture is no picture)."""
    ext = re.sub(r"[^a-z0-9]", "", str(ext or "").lower())[:5]
    if not data or len(data) > TOOL_MEDIA_MAX_FILE_BYTES or len(ext) < 2 or ext in ("txt", "json", "md"):
        return None
    out = _write(data, ext, _raw_owner(), _raw_session(), chat_only=True)
    return out[0] if out else None


def _mark_media(result: Any, label: Optional[str]) -> int:
    """Saved media of an untrusted result -> marked outside, like its text spills."""
    items = result.get("media") if isinstance(result, dict) else None
    marked = 0
    for item in items if label and isinstance(items, list) else ():
        path = item.get("path") if isinstance(item, dict) else None
        with _RECENT_LOCK:
            hit = _RECENT.get(path)
        marked += int(bool(hit and _mark(hit[0], hit[1], label, path)))
    return marked


def mark_result_spills(tool_name: Any, result: Any, content: Any = None) -> int:
    """Mark in-tool spills outside when result untrusted."""
    if isinstance(result, dict) and result.get("media"):
        _mark_media(result, outside_label(tool_name, result, content))
    try:
        text = json.dumps(result, default=str, ensure_ascii=False) if not isinstance(result, str) else result
    except (TypeError, ValueError):
        text = str(result)
    if SPILL_MARKER not in text:
        return 0
    return mark_text_spills(text, outside_label(tool_name, result, content))


_SHELL_SPILL_NAME = re.compile(rf"{_NAME_CORE}|{_MEDIA_CORE}")


def shell_read_tag(owner: Any, command: Any) -> Optional[dict]:
    """Shell command naming outside spill file -> trust dict, else None."""
    text = str(command or "")
    if TOOL_OUTPUT_FOLDER not in text and not _SHELL_SPILL_NAME.search(text):
        return None
    try:
        from src.workspace import files as wf
        entries = wf._prov_read().get(wf.owner_key(str(owner or "") or None)) or {}
    except Exception:
        return {"trust_source": "stored_outside"}  # fail closed
    names = set(_SHELL_SPILL_NAME.findall(text))
    wild = any(ch in text for ch in "*?[") and TOOL_OUTPUT_FOLDER in text
    for path, entry in entries.items():
        if not (entry or {}).get("outside") or not (entry or {}).get("label"):
            continue
        if os.path.basename(path) in names or (wild and f"{os.sep}{TOOL_OUTPUT_FOLDER}{os.sep}" in path):
            return {"trust_source": "stored_outside"}
    return None


def save(text: str, *, owner: str | None = None, session_id: str | None = None,
         markdown: bool = False) -> str | None:
    """Write new spill file; agent path or None."""
    out = _save(text, owner=owner, session_id=session_id, markdown=markdown)
    return out[0] if out else None


SPILL_MARKER = "; output saved to "


_SPILLED_PATH = re.compile(re.escape(SPILL_MARKER) + rf"(.*?{_NAME_CORE})(?=[.;] |\.?$)", re.S)


def spilled_path(text: str) -> str | None:
    """Spill path named in :func:`spill_text` preview, else None."""
    text = str(text or "")
    if SPILL_MARKER not in text:
        return None
    hit = _SPILLED_PATH.search(text)
    if hit:
        return hit.group(1).strip() or None
    start = text.find(SPILL_MARKER) + len(SPILL_MARKER)
    ends = [i for i in (text.find(". ", start), text.find("; ", start)) if i >= 0]
    end = min(ends) if ends else -1
    path = text[start:end if end >= 0 else None].strip()
    return path or None


def shell_path(path: str, real: str | None = None) -> str | None:
    """Where agent shell sees spill ``path``, or None."""
    text = str(path or "")
    if not text:
        return None
    try:
        from src.sandbox.remote_shell import remote_target
        remote = bool(remote_target())
    except Exception:
        remote = False
    if not remote:
        return text if text == "/workspace" or text.startswith("/workspace/") else None
    if not real:
        try:
            from src.tools.execution import _resolve_tool_path
            real = _resolve_tool_path(text) if text.startswith("/workspace") else os.path.realpath(text)
        except Exception:
            real = os.path.realpath(text)
    default_root = os.environ.get("OUTIS_WORKSPACE_DEFAULT", "").strip()
    if not default_root:
        return None
    root = os.path.realpath(default_root)
    if not _is_inside(root, os.path.realpath(real)):
        return None
    rel = os.path.relpath(os.path.realpath(real), root)
    workdir = os.environ.get("OUTIS_SHELL_WORKDIR", "/workspace").rstrip("/") or "/workspace"
    return workdir if rel == "." else workdir + "/" + rel.replace(os.sep, "/")


def _longest_line(text: str) -> int:
    longest = start = 0
    while True:
        end = text.find("\n", start)
        longest = max(longest, (len(text) if end < 0 else end) - start)
        if end < 0:
            return longest
        start = end + 1


def _note(text: str, shown: int, path: str, real: str | None = None, reason: str = "",
          capture_cut: int | None = None) -> str:
    lines = text.count("\n") + 1
    truncated_file = len(text.encode("utf-8", errors="replace")) > TOOL_OUTPUT_SPILL_MAX_FILE_BYTES
    mb = TOOL_OUTPUT_SPILL_MAX_FILE_BYTES / 1_000_000
    size = f"{len(text)} chars, {lines} lines"
    if capture_cut:
        held = (f"the command printed more than {capture_cut / 1_000_000:g} MB and only the first "
                f"{capture_cut / 1_000_000:g} MB were captured: the file holds that part, not the whole output. ")
    elif truncated_file:
        held = (f"the file keeps the first {mb * 0.75:g} MB and the last {mb * 0.25:g} MB (the middle is cut). ")
    else:
        held = "the file holds the whole output. "
    shell = shell_path(path, real)
    q = shlex.quote(shell) if shell else ""
    jq = " JSON: `jq` works on it." if path.endswith(".json") and shell else ""
    longest = _longest_line(text)
    if longest > TOOL_OUTPUT_LONG_LINE_CHARS:
        # One huge line (minified SVG / JSON): line tools would print it whole
        long_line = (f"It has a line of {longest} chars: line tools (sed -n, tail -n, cat, read_file lines) print "
                     "that line whole. ")
        if shell:
            how = (long_line + f"Read slices: `head -c 4000 {q}`, `tail -c 4000 {q}`, "
                   f"`grep -o -b -E '.{{0,80}}PATTERN.{{0,80}}' {q} | head`, `cut -c1-4000 {q}`.{jq}")
        else:
            how = long_line + ("The grep tool with a short pattern finds the place; your shell does not see this "
                               "folder.")
    elif shell:
        how = (f"Read only what you need (read-only, runs without asking): `sed -n '1,200p' {q}`, "
               f"`grep -n PATTERN {q}`, `tail -n 100 {q}`; read_file offset/limit (lines) and the grep "
               f"tool work on it too.{jq}")
    else:
        how = ("Read only what you need: read_file with offset/limit (lines) or the grep tool on that path"
               " (your shell does not see this folder).")
    why = f"{reason}; " if reason else ""
    return (f"\n\n... [output truncated: {why}{len(text) - shown} of {size} not shown{SPILL_MARKER}{path}; "
            f"{held}{how} Don't rerun the command.] ...\n\n")


def _scrub(text: str) -> str:
    """Mask bound vault secrets before write."""
    from src.trust.keyvault.bound_values import active_scrubber
    scrubber = active_scrubber()
    return scrubber.scrub(text) if scrubber else text


def spill_file(text: str, *, owner: str | None = None, session_id: str | None = None,
               markdown: bool = False, outside: Optional[str] = None) -> str | None:
    """Save whole ``text`` (scrubbed) for a caller writing its own pointer; agent path, None when off
    or failed. ``outside``: label marking the file outside content."""
    saved = spill_file_paths(text, owner=owner, session_id=session_id, markdown=markdown, outside=outside)
    return saved[0] if saved else None


def spill_file_paths(text: str, *, owner: str | None = None, session_id: str | None = None,
                     markdown: bool = False, outside: Optional[str] = None) -> Optional[Tuple[str, str]]:
    """:func:`spill_file` as (agent path, real path), for callers that later check the file."""
    if not spill_enabled():
        return None
    saved = _save(_scrub(text), owner=owner, session_id=session_id, markdown=markdown)
    if saved is None:
        return None
    path, real = saved
    if outside:
        with _RECENT_LOCK:
            raw_owner = (_RECENT.get(path) or ("", ""))[1]
        _mark(real, raw_owner, outside, path)
    return path, real


def pinned_file_paths(text: str, *, owner: str | None, session_id: str | None,
                      stem: str) -> Optional[Tuple[str, str]]:
    """(agent path, real path) of ``<stem>-<sha256[:12]>.md`` in the chat's tool-output folder, made once per
    content. The name is fixed by the content (the same text always gets the same path, so a pointer naming
    it keeps its bytes) and is outside the pruned pattern (``_NAME``): it stays until the chat's folder goes
    (chat trash / purge). None without a chat folder or when spilling is off."""
    if not spill_enabled() or not session_id:
        return None
    raw_owner = str(owner) if owner else _raw_owner()
    private = _private_dir(str(session_id)) if private_chats.private_work(session_id) else ""
    place = None if private else _chat_location(raw_owner, str(session_id))
    if private is None or not (private or place):
        return None
    data = _file_bytes(_scrub(text))
    name = f"{stem}-{hashlib.sha256(data).hexdigest()[:12]}.md"
    from src.workspace import files as wf
    try:
        folder_fd = os.open(private, _DIR_FLAGS) if private else wf._open_dir(*place, create=True)
    except Exception as exc:
        logger.warning("Pinned file not saved (%s)", exc)
        return None
    try:
        try:
            st = os.stat(name, dir_fd=folder_fd, follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                return None
        except FileNotFoundError:
            try:
                fd = os.open(name, _FILE_FLAGS, 0o644, dir_fd=folder_fd)
            except FileExistsError:
                fd = None
            if fd is not None:
                if not private:
                    wf._share_new_file(fd, folder_fd)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(data)
    except Exception as exc:
        logger.warning("Pinned file not saved (%s)", exc)
        return None
    finally:
        os.close(folder_fd)
    real = os.path.join(private, name) if private else os.path.join(place[0].path, *place[1], name)
    shown = real if private else _agent_name(real)
    with _RECENT_LOCK:
        _RECENT[shown] = (real, raw_owner)
        _RECENT.move_to_end(shown)
        while len(_RECENT) > _RECENT_MAX:
            _RECENT.popitem(last=False)
    return shown, real


def drop_chat_spills(session_id: str) -> int:
    """Hook ``session.deleted``: remove the deleted chat's server-only spill folder under every owner (its
    chat-folder spills and pinned files go with the chat's workspace folder). Folders removed."""
    if not session_id:
        return 0
    import shutil
    root = os.path.realpath(TOOL_OUTPUT_SPILL_DIR)
    name = _chat_dir_name(session_id)
    removed = 0
    try:
        owners = [e.path for e in os.scandir(root) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return 0
    for owner_dir in owners:
        folder = os.path.join(owner_dir, name)
        if os.path.isdir(folder) and not os.path.islink(folder):
            shutil.rmtree(folder, ignore_errors=True)
            removed += int(not os.path.exists(folder))
    return removed


def keep_alive(real: str) -> bool:
    """File still there: mtime bumped (age / size pruning drop oldest first). False when gone."""
    try:
        if not stat.S_ISREG(os.lstat(real).st_mode):
            return False
        os.utime(real, follow_symlinks=False)
        return True
    except (OSError, NotImplementedError):
        return False


def _remember(text: str, saved: Tuple[str, str], owner: str | None, session_id: str | None) -> None:
    key = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
    raw_owner = str(owner) if owner else _raw_owner()
    sid = str(session_id) if session_id else ("" if owner else _raw_session())
    with _RECENT_LOCK:
        _SAVED[key] = (saved[0], saved[1], raw_owner, sid)
        _SAVED.move_to_end(key)
        while len(_SAVED) > TOOL_OUTPUT_REUSE_MAX:
            _SAVED.popitem(last=False)


def _reused(owner: str | None, session_id: str | None) -> Optional[Tuple[str, str]]:
    """File already holding the body of the result being spilled (``body``), same owner / chat, still there."""
    key = _BODY.get()
    if not key:
        return None
    with _RECENT_LOCK:
        hit = _SAVED.get(key)
    if not hit:
        return None
    raw_owner = str(owner) if owner else _raw_owner()
    sid = str(session_id) if session_id else ("" if owner else _raw_session())
    if (hit[2], hit[3]) != (raw_owner, sid) or not keep_alive(hit[1]):
        return None
    label = _ORIGIN.get()
    if label:
        _mark(hit[1], raw_owner, label, hit[0])
    return hit[0], hit[1]


@contextmanager
def body(text: Any) -> Iterator[None]:
    """A spill inside names the file that already holds ``text`` (the result body the card saved) instead of
    writing a second copy."""
    key = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest() if isinstance(text, str) and text \
        else None
    token = _BODY.set(key)
    try:
        yield
    finally:
        _BODY.reset(token)


def spill_text(text: str, preview_chars: int | None = None, *, owner: str | None = None,
               session_id: str | None = None, markdown: bool = False, reason: str = "",
               capture_cut: int | None = None) -> str | None:
    """Save spill, return head+tail preview; None when off or failed. ``reason``: why, in note.
    ``capture_cut``: the output was already cut at capture (chars), said in the note."""
    if not spill_enabled():
        return None
    if preview_chars is None:
        from src.tools.budget import current
        preview_chars = current().preview_chars
    text = _scrub(text)
    saved = _reused(owner, session_id) or _save(text, owner=owner, session_id=session_id, markdown=markdown)
    if saved is None:
        return None
    path, real = saved
    budget = max(0, min(int(preview_chars), len(text)))
    head_len = int(budget * 0.7)
    tail_len = budget - head_len
    head = text[:head_len]
    nl = head.rfind("\n")
    if nl > head_len // 2:
        head = head[:nl + 1]
    tail = text[-tail_len:] if tail_len > 0 else ""
    nl = tail.find("\n")
    if 0 <= nl < len(tail) // 2:
        tail = tail[nl + 1:]
    return head + _note(text, len(head) + len(tail), path, real, reason, capture_cut) + tail


def save_full(text: str) -> str | None:
    """Whole text saved in the chat's tool-output folder (a cut chat card links it); path, or None when off /
    failed."""
    if not spill_enabled():
        return None
    saved = _save(_scrub(text))
    if saved:
        _remember(text, saved, None, None)
    return saved[0] if saved else None


def preview(text: str, limit: int, capture_cut: int | None = None) -> str | None:
    """``_truncate`` hook: spill preview past ``limit``; None when off/failed/too small."""
    if not spill_enabled() or limit < _NOTE_RESERVE * 2:
        return None
    from src.tools.budget import current
    out = spill_text(text, min(current().preview_chars, max(0, limit - _NOTE_RESERVE)), capture_cut=capture_cut)
    if out is None:
        return None
    return out if len(out) <= limit else out[:limit]


def _output_cap() -> int:
    """per-result size of active turn (src/tools/budget.py)."""
    from src.tools.budget import current
    return current().result_chars


def _register() -> None:
    from src.tools.utils import register_output_cap_hook, register_spill_hook
    register_spill_hook(preview)
    register_output_cap_hook(_output_cap)


_register()
