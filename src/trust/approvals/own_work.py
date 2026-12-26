"""Deterministic review shortcuts and the per-chat verdict cache.

- Own render copy: a sandbox ``rm`` / ``mv`` whose every changed file is a copy of a Gallery item this chat made
  (same sha256, ``gallery_images.session_id`` = this chat) inside the chat's own folder. The Gallery keeps the
  bytes, so the change is undoable: no model review. Any other file (the user's, another chat's, a glob, a folder)
  goes to the reviewer as before.
- Own frame extraction: ``mkdir -p DIR`` + ``ffmpeg -i VIDEO ... DIR/frame_%03d.png`` where the video, the folder
  and every written image are inside the chat's own folder, no image there yet matches the output name, and
  ffmpeg gets only listed options and filters (no URL / protocol, no other muxer, one output).
- Confirmed delete: a Trash-backed delete (``TRASH_BACKED_DELETES``) in a turn that follows a structured user
  approval: the last user message chose an ask_user option the agent marked ``act``, or the chat's active plan was
  approved by the user. Never the user's words.
- Verdict cache: one chat, one user message, one call shape (shell: the whitespace-normalised command; other tools:
  the exact call) -> one reviewer verdict (run / block). With no new user
  message the authorization cannot have changed, so the same call gets the same answer.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from collections import OrderedDict
from typing import Any, Optional

logger = logging.getLogger(__name__)

_RM_FLAGS = frozenset({"-f", "-v", "-fv", "-vf", "--force", "--verbose"})
_MV_FLAGS = frozenset({"-f", "-v", "-fv", "-vf", "--force", "--verbose"})
_GLOB = frozenset("*?[")

OWN_RENDER_REASON = ("Changes only copies of Gallery items this chat made (the Gallery keeps the bytes): "
                     "runs without review.")
FRAME_EXTRACT_REASON = ("Extracts frames of a video in this chat's folder into new images in the same folder: "
                        "runs without review.")
CONFIRMED_DELETE_REASON = ("Delete to the Trash after the user's go-ahead ({how}): runs without review; "
                           "restorable from the Trash.")


def _home() -> Optional[dict]:
    from core import hooks
    return next((r for r in hooks.run("reviewer.turn_home") if r), None)


def _host_path(raw: str, cwd: str, sandbox_root: str, host_root: str) -> Optional[str]:
    """Host path of sandbox path ``raw`` (relative to sandbox ``cwd``); None outside the workspace mount."""
    path = os.path.normpath(raw if raw.startswith("/") else os.path.join(cwd, raw))
    if path != sandbox_root and not path.startswith(sandbox_root.rstrip("/") + "/"):
        return None
    rel = os.path.relpath(path, sandbox_root)
    return os.path.realpath(os.path.join(host_root, rel))


def _sha256(path: str) -> Optional[str]:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _chat_render(path: str, home: str, session_id: str, owner: Any) -> bool:
    """``path`` is a regular file in the chat folder whose bytes are a Gallery item this chat made."""
    from core.path_confinement import is_inside
    if not path or not is_inside(home, path) or os.path.islink(path) or not os.path.isfile(path):
        return False
    digest = _sha256(path)
    if not digest:
        return False
    from core.database import GalleryImage, SessionLocal
    with SessionLocal() as db:
        q = db.query(GalleryImage.id).filter(GalleryImage.file_hash == digest,
                                             GalleryImage.session_id == session_id)
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        return q.first() is not None


def own_render_change(tool_name: Any, content: Any, run_security: Any) -> Optional[str]:
    """Reason when this sandbox bash call only reads and removes / renames this chat's own render copies."""
    from src.trust.approvals import reviewer as R
    session_id = str(getattr(run_security, "session_id", "") or "")
    if tool_name != "bash" or not session_id or not R.sandbox_shell(tool_name, content):
        return None
    text = R._bash_command(tool_name, content)
    if text:
        text = R._HARMLESS_REDIRECT.sub(" ", text)
    if not text or not R._plain_single_line(R._unquoted_view(text)):
        return None
    parts = R._shell_parts(text)
    home = _home() or {}
    host_home, host_root = home.get("path"), home.get("root")
    if not parts or not host_home or not host_root:
        return None
    from src.constants import WORKSPACE_MOUNT
    sandbox_root = (os.environ.get("OUTIS_SHELL_WORKDIR") or WORKSPACE_MOUNT).rstrip("/") or "/"
    cwd = home.get("sandbox") or sandbox_root
    owner = getattr(run_security, "owner", None) or None
    changed = 0

    def own(raw: str) -> bool:
        return _chat_render(_host_path(raw, cwd, sandbox_root, host_root) or "", host_home, session_id, owner)

    for words in parts:
        texts = [w.text for w in words]
        if any(w.glob_start for w in words) or any(ch in _GLOB for t in texts[1:] for ch in t):
            return None
        cmd, args = texts[0], texts[1:]
        if cmd == "cd":
            if len(args) != 1 or args[0].startswith("-"):
                return None
            cwd = os.path.normpath(args[0] if args[0].startswith("/") else os.path.join(cwd, args[0]))
            continue
        if cmd in ("rm", "mv"):
            flags = [a for a in args if a.startswith("-")]
            operands = [a for a in args if not a.startswith("-")]
            if any(f not in (_RM_FLAGS if cmd == "rm" else _MV_FLAGS) for f in flags) or "--" in args:
                return None
            if cmd == "rm":
                if not operands or not all(own(o) for o in operands):
                    return None
            else:
                if len(operands) != 2 or not own(operands[0]):
                    return None
                dst = _host_path(operands[1], cwd, sandbox_root, host_root)
                from core.path_confinement import is_inside
                if not dst or not is_inside(host_home, dst) or os.path.isdir(dst):
                    return None
                if os.path.lexists(dst) and not own(operands[1]):
                    return None
            changed += 1
            continue
        if not R._ro_words_ok(words, allow_code=False):
            return None
    return OWN_RENDER_REASON if changed else None


_MKDIR_FLAGS = frozenset({"-p", "-v", "-pv", "-vp", "--parents", "--verbose"})
_FF_FLAGS = frozenset({"-hide_banner", "-nostdin", "-y", "-n", "-an", "-sn", "-dn", "-stats", "-nostats"})
_FF_WITH_VALUE = frozenset({"-loglevel", "-v", "-ss", "-t", "-to", "-r", "-frames:v", "-vframes", "-q:v",
                            "-qscale:v", "-vsync", "-fps_mode", "-s", "-pix_fmt", "-start_number", "-threads",
                            "-map", "-update"})
_FF_FILTER_OPTS = frozenset({"-vf", "-filter:v"})
_FF_CODEC_OPTS = frozenset({"-c:v", "-vcodec", "-codec:v"})
_FF_IMAGE_CODECS = frozenset({"png", "mjpeg", "libwebp", "bmp", "tiff"})
_FF_FILTERS = frozenset({"fps", "scale", "select", "thumbnail", "crop", "tile", "setpts", "format", "transpose",
                         "hflip", "vflip", "pad", "trim", "null"})
_FF_VIDEO_EXT = frozenset({".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".gif", ".mpg", ".mpeg", ".ogv"})
_FF_IMAGE_EXT = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"})
_FF_SEQ = re.compile(r"%(?:0?[0-9])?d")


def _filters_ok(graph: str) -> bool:
    """Every filter of a ``-vf`` chain is a listed frame transform; quotes / escapes split as ffmpeg does."""
    names, buf, quoted, i = [], [], False, 0
    while i < len(graph):
        ch = graph[i]
        if ch == "\\":
            buf.append(graph[i:i + 2])
            i += 2
            continue
        if ch == "'":
            quoted = not quoted
        elif ch in ",;" and not quoted:
            names.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if quoted:
        return False
    names.append("".join(buf))
    for seg in names:
        seg = re.sub(r"^\s*(?:\[[A-Za-z0-9_]+\]\s*)*", "", seg)
        name = seg.split("=", 1)[0].strip()
        if name not in _FF_FILTERS:
            return False
    return bool(names)


def _ffmpeg_frames(args: list) -> Optional[tuple]:
    """(input, output) of a frame-extraction ffmpeg call made only of listed options; None otherwise."""
    inputs, outputs, i = [], [], 0
    while i < len(args):
        word = args[i]
        i += 1
        if word in _FF_FLAGS:
            continue
        if word == "-i" or word in _FF_WITH_VALUE or word in _FF_FILTER_OPTS or word in _FF_CODEC_OPTS \
                or word == "-f":
            if i >= len(args):
                return None
            value = args[i]
            i += 1
            if word == "-i":
                inputs.append(value)
            elif word in _FF_FILTER_OPTS and not _filters_ok(value):
                return None
            elif word in _FF_CODEC_OPTS and value not in _FF_IMAGE_CODECS:
                return None
            elif word == "-f" and value != "image2":
                return None
            continue
        if word.startswith("-"):
            return None
        outputs.append(word)
    if len(inputs) != 1 or len(outputs) != 1:
        return None
    src, dst = inputs[0], outputs[0]
    if ":" in src or ":" in dst or src.startswith("-") or "%" in src:
        return None
    if os.path.splitext(src)[1].lower() not in _FF_VIDEO_EXT:
        return None
    if os.path.splitext(dst)[1].lower() not in _FF_IMAGE_EXT or "%" in _FF_SEQ.sub("", dst):
        return None
    return src, dst


def _name_taken(host_dst: str) -> bool:
    """An entry in the output folder already matches the output name (or pattern)."""
    folder, base = os.path.split(host_dst)
    pattern = re.compile("".join(r"[0-9]+" if _FF_SEQ.fullmatch(part) else re.escape(part)
                                 for part in re.split(r"(%(?:0?[0-9])?d)", base)))
    try:
        return any(pattern.fullmatch(name) for name in os.listdir(folder))
    except FileNotFoundError:
        return False
    except OSError:
        return True


def own_frame_extraction(tool_name: Any, content: Any, run_security: Any) -> Optional[str]:
    """Reason when this sandbox bash call only makes folders and extracts video frames inside the chat folder."""
    from core.path_confinement import is_inside
    from src.trust.approvals import reviewer as R
    session_id = str(getattr(run_security, "session_id", "") or "")
    if tool_name != "bash" or not session_id or not R.sandbox_shell(tool_name, content):
        return None
    text = R._bash_command(tool_name, content)
    if text:
        text = R._HARMLESS_REDIRECT.sub(" ", text)
    if not text or not R._plain_single_line(R._unquoted_view(text)):
        return None
    parts = R._shell_parts(text)
    home = _home() or {}
    host_home, host_root = home.get("path"), home.get("root")
    if not parts or not host_home or not host_root:
        return None
    from src.constants import WORKSPACE_MOUNT
    sandbox_root = (os.environ.get("OUTIS_SHELL_WORKDIR") or WORKSPACE_MOUNT).rstrip("/") or "/"
    cwd = home.get("sandbox") or sandbox_root

    def inside(raw: str) -> Optional[str]:
        host = _host_path(raw, cwd, sandbox_root, host_root)
        return host if host and is_inside(host_home, host) else None

    extracted = 0
    for words in parts:
        texts = [w.text for w in words]
        if any(w.glob_start for w in words) or any(ch in _GLOB for t in texts[1:] for ch in t):
            return None
        cmd, args = texts[0], texts[1:]
        if cmd == "cd":
            if len(args) != 1 or args[0].startswith("-"):
                return None
            cwd = os.path.normpath(args[0] if args[0].startswith("/") else os.path.join(cwd, args[0]))
            continue
        if cmd == "mkdir":
            dirs = [a for a in args if not a.startswith("-")]
            if not dirs or any(a not in _MKDIR_FLAGS for a in args if a.startswith("-")):
                return None
            if not all(inside(d) for d in dirs):
                return None
            continue
        if cmd == "ffmpeg":
            found = _ffmpeg_frames(args)
            if found is None:
                return None
            src, dst = (inside(p) for p in found)
            if not src or not dst or not os.path.isfile(src) or os.path.islink(src):
                return None
            if not is_inside(host_home, os.path.dirname(dst), allow_root=True) or _name_taken(dst):
                return None
            extracted += 1
            continue
        if not R._ro_words_ok(words, allow_code=False):
            return None
    return FRAME_EXTRACT_REASON if extracted else None


def _last_user_meta(messages) -> dict:
    for m in reversed(list(messages or [])):
        get = m.get if isinstance(m, dict) else (lambda k, d=None, _m=m: getattr(_m, k, d))
        if get("role") == "user":
            meta = get("metadata") or {}
            if isinstance(meta, dict) and (meta.get("_harness_control") or meta.get("trusted") is False):
                continue
            return meta if isinstance(meta, dict) else {}
    return {}


def confirmed_delete(tool_name: Any, content: Any, run_security: Any, messages) -> Optional[str]:
    """Reason when a Trash-backed delete follows the user's structured go-ahead in this chat."""
    from src.trust.capabilities import TRASH_BACKED_DELETES, _action_from_content
    if not isinstance(tool_name, str) or tool_name not in TRASH_BACKED_DELETES:
        return None
    try:
        action = _action_from_content(tool_name, content)
    except Exception:
        return None
    if action not in TRASH_BACKED_DELETES[tool_name]:
        return None
    if _last_user_meta(messages).get("question_act"):
        return CONFIRMED_DELETE_REASON.format(how="they chose a go-ahead option of the question")
    session_id = getattr(run_security, "session_id", None)
    if not session_id:
        return None
    try:
        from src.plans import store as plans
        from src.trust.approvals.reviewer import _plan_approver
        plan = plans.active_plan(getattr(run_security, "owner", None) or None, session_id)
    except Exception:
        logger.debug("confirmed delete: plan not read", exc_info=True)
        return None
    if plan and plan.get("kind") == "plan" and plan.get("status") == "approved" \
            and _plan_approver(plan) == "the user":
        return CONFIRMED_DELETE_REASON.format(how="they approved this chat's plan")
    return None


def skip_reason(run_security: Any, tool_name: Any, content: Any, messages) -> Optional[str]:
    """Deterministic reason this held call needs no model review; None = review as usual."""
    try:
        return (own_render_change(tool_name, content, run_security)
                or own_frame_extraction(tool_name, content, run_security)
                or confirmed_delete(tool_name, content, run_security, messages))
    except Exception:
        logger.debug("own-work check failed; reviewing", exc_info=True)
        return None


_CACHE: "OrderedDict[tuple, tuple]" = OrderedDict()
_LOCK = threading.Lock()
CACHED_ACTIONS = frozenset({"run", "block"})


from src.constants import SHELL_TOOLS as _SHELL_TOOLS  # noqa: E402


def _shell_text(content: Any) -> str:
    text = str(content or "")
    if text.lstrip().startswith("{"):
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            text = str(payload.get("command") or payload.get("code") or payload.get("cmd") or text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def _key(run_security: Any, tool_name: Any, content: Any, gate_action: str, plan_mode: bool) -> Optional[tuple]:
    scope = str(getattr(run_security, "session_id", "") or "") or str(getattr(run_security, "run_id", "") or "")
    if not scope:
        return None
    turn = str(getattr(run_security, "turn_message_id", "") or "") or str(getattr(run_security, "run_id", "") or "")
    from src.trust.approvals.decision_log import fingerprint
    try:
        if tool_name in _SHELL_TOOLS:
            shape = fingerprint(tool_name, _shell_text(content))
        else:
            shape = fingerprint(tool_name, content)
    except Exception:
        return None
    return (scope, turn, gate_action, bool(plan_mode), shape)


def cached_verdict(run_security: Any, tool_name: Any, content: Any, gate_action: str,
                   plan_mode: bool = False) -> Optional[tuple]:
    """(action, reason, info) of an earlier verdict on this call shape for the same user message; None if none."""
    key = _key(run_security, tool_name, content, gate_action, plan_mode)
    if key is None:
        return None
    with _LOCK:
        hit = _CACHE.get(key)
        if hit is not None:
            _CACHE.move_to_end(key)
    return hit


def remember_verdict(run_security: Any, tool_name: Any, content: Any, gate_action: str, plan_mode: bool,
                     action: str, why: str, info: dict) -> None:
    if action not in CACHED_ACTIONS or not isinstance(info, dict) or info.get("failed"):
        return
    key = _key(run_security, tool_name, content, gate_action, plan_mode)
    if key is None:
        return
    from src.constants import REVIEW_VERDICT_CACHE_MAX
    kept = {k: info[k] for k in ("action", "reason", "held", "risk", "authorization", "model", "hard", "plan")
            if k in info}
    with _LOCK:
        _CACHE[key] = (action, why, kept)
        _CACHE.move_to_end(key)
        while len(_CACHE) > REVIEW_VERDICT_CACHE_MAX:
            _CACHE.popitem(last=False)


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()
