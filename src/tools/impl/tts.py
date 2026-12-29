"""``text_to_speech`` via configured TTS.

deliver: "chat" (default, play link), "file" (workspace).
"""
from __future__ import annotations

import asyncio
import errno
import hashlib
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Optional

from core import private_chats, private_files
from src.tools.utils import invalid_args, tool_args, tool_err

from src.constants import (
    AGENT_WORKSPACE_DIR, TTS_OUTPUT_DIR, TTS_OUTPUT_MAX_AGE_DAYS, TTS_OUTPUT_MAX_BYTES_PER_OWNER,
    TTS_OUTPUT_MAX_FILES_PER_OWNER, TTS_OUTPUT_SWEEP_SECONDS, TTS_TOOL_MAX_CHARS,
    TTS_TOOL_TIMEOUT_SECONDS,
)

DELIVERIES = ("chat", "file")
_VOICE_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
AUDIO_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _error(message: str) -> dict:
    return tool_err(message, trust="own")


def _invalid(message: str) -> dict:
    return invalid_args(message)


def owner_folder(owner: Optional[str]) -> str:
    """Per-owner audio folder (hashed: no collision or escape)."""
    key = hashlib.sha256(str(owner or "").encode("utf-8")).hexdigest()[:16]
    return os.path.join(TTS_OUTPUT_DIR, key)


def audio_kind(data: bytes) -> tuple[str, str]:
    """(extension, mime) from audio bytes (Kokoro WAV, APIs MP3)."""
    if data[:4] == b"RIFF":
        return "wav", "audio/wav"
    if data[:4] == b"OggS":
        return "ogg", "audio/ogg"
    return "mp3", "audio/mpeg"


def find_audio(owner: Optional[str], audio_id: str) -> Optional[str]:
    """Path of owner's saved ``audio_id``, or None."""
    if not AUDIO_ID_RE.fullmatch(str(audio_id or "")):
        return None
    folder = owner_folder(owner)
    for folder in (folder, *private_files.folders(os.path.basename(folder))):
        for ext in ("mp3", "wav", "ogg"):
            path = os.path.join(folder, f"{audio_id}.{ext}")
            if os.path.isfile(path) and not os.path.islink(path):
                return path
    return None


def _prune(folder: str) -> None:
    """Drop old audio, then oldest beyond per-owner caps."""
    cutoff = time.time() - TTS_OUTPUT_MAX_AGE_DAYS * 86400
    try:
        entries = list(os.scandir(folder))
    except OSError:
        return
    kept = []
    for entry in entries:
        try:
            if not entry.is_file(follow_symlinks=False):
                continue
            st = entry.stat(follow_symlinks=False)
            if st.st_mtime < cutoff:
                os.remove(entry.path)
            else:
                kept.append((st.st_mtime, st.st_size, entry.path))
        except OSError:
            pass
    kept.sort()
    total = sum(size for _m, size, _p in kept)
    while kept and (len(kept) > TTS_OUTPUT_MAX_FILES_PER_OWNER or total > TTS_OUTPUT_MAX_BYTES_PER_OWNER):
        _mtime, size, path = kept.pop(0)
        try:
            os.remove(path)
        except OSError:
            pass
        total -= size


_last_sweep = 0.0


def sweep_all(force: bool = False) -> None:
    """Prune every owner folder, at most once per TTS_OUTPUT_SWEEP_SECONDS."""
    global _last_sweep
    now = time.time()
    if not force and now - _last_sweep < TTS_OUTPUT_SWEEP_SECONDS:
        return
    _last_sweep = now
    try:
        folders = [e.path for e in os.scandir(TTS_OUTPUT_DIR) if e.is_dir(follow_symlinks=False)]
    except OSError:
        return
    for folder in folders:
        _prune(folder)


def _write_new(path: str, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def _save_for_chat(owner: Optional[str], data: bytes, session_id: Optional[str] = None) -> tuple[str, str]:
    folder = owner_folder(owner)
    if private_chats.private_work(session_id):
        folder = private_files.folder(session_id, os.path.basename(folder))
        if folder is None:
            raise OSError(errno.EROFS, "nothing of a Nobody chat is stored, and there is no memory folder")
    os.makedirs(folder, exist_ok=True)
    sweep_all()
    audio_id = secrets.token_hex(16)
    ext, _mime = audio_kind(data)
    _write_new(os.path.join(folder, f"{audio_id}.{ext}"), data)
    _prune(folder)
    return audio_id, ext


def _save_to_workspace(raw_path: str, data: bytes) -> str:
    from src.tools.execution import _display_tool_path, _resolve_tool_path, get_active_workspace
    ext, _mime = audio_kind(data)
    if raw_path:
        path = _resolve_tool_path(raw_path)
        if not path.lower().endswith(f".{ext}"):
            raise ValueError(f"the audio is {ext.upper()}; use a path ending in .{ext}")
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        base = get_active_workspace() or AGENT_WORKSPACE_DIR
        path = _resolve_tool_path(os.path.join(base, "speech", f"speech-{stamp}.{ext}"))
    if os.path.lexists(path):
        raise ValueError("that file already exists; pick another path")
    folder = os.path.dirname(path)
    made = [] if os.path.isdir(folder) else [folder]
    os.makedirs(folder, exist_ok=True)
    _write_new(path, data)
    from src.workspace import files as ws_files
    ws_files.share_agent_written([path], made_dirs=made)
    return _display_tool_path(path)


def _service():
    from src.speech.tts.service import get_tts_service
    return get_tts_service()


async def do_text_to_speech(content: Any, *, owner: Optional[str] = None, session_id: Optional[str] = None,
                            service=None) -> dict:
    try:
        args = tool_args(content, text_key="text", fallback=lambda text: {"text": text})
    except ValueError as exc:
        return _error(str(exc))
    text = str(args.get("text") or "").strip()
    if not text:
        return _invalid("text_to_speech needs `text` (what to say).")
    asked_chars = len(text)
    truncated = asked_chars > TTS_TOOL_MAX_CHARS
    text = text[:TTS_TOOL_MAX_CHARS]
    deliver = str(args.get("deliver") or "chat").strip().lower()
    if deliver not in DELIVERIES:
        return _invalid(f"deliver must be one of: {', '.join(DELIVERIES)}.")
    voice = str(args.get("voice") or "").strip() or None
    if voice and not _VOICE_RE.fullmatch(voice):
        return _invalid("voice must be a voice name such as af_heart or alloy.")
    svc = service or _service()
    if not getattr(svc, "available", False):
        why = svc.unavailable_reason() if hasattr(svc, "unavailable_reason") else ""
        return _error(why or "Text to speech is off or not set up (Settings > Voice).")
    from src.speech.errors import SpeechError
    try:
        data = await asyncio.wait_for(
            asyncio.to_thread(svc.synthesize, text, True, voice), TTS_TOOL_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return _error("Text to speech timed out.")
    except SpeechError as exc:
        return _error(f"Text to speech failed: {exc.message}")
    except Exception as exc:
        return _error(f"Text to speech failed: {type(exc).__name__}")
    if not data:
        return _error("Text to speech produced no audio.")
    fallback = svc.stored_voice_note() if voice is None and hasattr(svc, "stored_voice_note") else ""

    def _told(result: dict) -> dict:
        from src.tools import outcome
        if truncated:
            outcome.set_outcome(result, "partial", f"spoke {len(text)} of {asked_chars} characters")
            outcome.add_note(result, "lost", f"text past {TTS_TOOL_MAX_CHARS} characters was not spoken; "
                                             "call again with the rest")
        if fallback:
            outcome.set_outcome(result, "changed", "different voice")
            outcome.add_note(result, "changed", fallback)
        return result

    if deliver == "chat":
        try:
            audio_id, ext = await asyncio.to_thread(_save_for_chat, owner, data, session_id)
        except OSError as exc:
            return _error(f"Could not keep the audio: {exc.strerror or type(exc).__name__}")
        return _told({
            "output": f"Spoke {len(text)} characters; the audio is in the chat (Play audio link).",
            "exit_code": 0,
            "audio_id": audio_id,
            "audio_url": f"/api/tts/audio/{audio_id}",
            "audio_format": ext,
        })
    try:
        shown = await asyncio.to_thread(_save_to_workspace, str(args.get("path") or "").strip(), data)
    except (ValueError, OSError) as exc:
        return _error(f"Could not save the audio: {exc}")
    return _told({"output": f"Saved the speech audio to {shown}.", "exit_code": 0, "path": shown})
