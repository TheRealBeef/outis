"""Reading list -> private podcast. Outis has no saved-links store, so this is its own list (the "Podcast
queue"): the user (Queue tab), the agent (``overnight_queue add job_kind=podcast``) or an automation adds
links; a ``podcast`` job in the overnight queue reads each page (WebExplorer / built-in fetcher, public-URL
rules), speaks it with the local TTS engine (Settings > Voice) and files one audio episode.

Feed: ``GET /api/podcast/{token}/feed.xml`` (RSS 2.0 + iTunes tags) and ``/api/podcast/{token}/audio/{item}``; the
token is the credential (path, like automation webhooks; stored encrypted, shown in the Queue tab, Rotate makes a
new one); any wrong token / unknown episode answers the same 404.
"""
from __future__ import annotations

import hmac
import io
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import uuid
import wave
from email.utils import format_datetime
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

from src import constants as C
from src.overnight import store

logger = logging.getLogger(__name__)

_MIME = {".mp3": "audio/mpeg", ".wav": "audio/wav"}


def _items(data, owner) -> List[Dict[str, Any]]:
    return store.owner_state(data, owner).setdefault("items", [])


def items(owner: Optional[str]) -> List[Dict[str, Any]]:
    return store.read(lambda data: list(reversed(_items(data, owner))))


def pending(owner: Optional[str]) -> List[Dict[str, Any]]:
    return store.read(lambda data: [i for i in _items(data, owner) if i.get("state") == "new"])


def clean_url(url: Any) -> str:
    text = str(url or "").strip()
    if not re.match(r"^https?://[^\s/]+", text, re.I) or len(text) > 2000:
        raise ValueError("A link must be a full http(s) URL.")
    return text


def add_item(owner: Optional[str], url: Any, *, title: Any = "", added_by: str = "user",
             queue: bool = True) -> Dict[str, Any]:
    """Add a link (an existing one is returned) and queue the podcast job."""
    link = clean_url(url)
    name = str(title or "").strip()[:C.OVERNIGHT_PODCAST_TITLE_CHARS]

    def go(data):
        rows = _items(data, owner)
        for row in rows:
            if row.get("url") == link:
                if row.get("state") == "failed":
                    row.update(state="new", error="")
                return row
        if len(rows) >= C.OVERNIGHT_PODCAST_MAX_ITEMS:
            raise ValueError(f"The reading list is full ({C.OVERNIGHT_PODCAST_MAX_ITEMS} links); remove some first.")
        row = {"id": uuid.uuid4().hex[:12], "url": link, "title": name, "added_at": store._now(),
               "added_by": added_by if added_by in C.OVERNIGHT_CREATORS else "user", "state": "new", "error": ""}
        rows.append(row)
        return row

    row = store.update(go)
    if queue:
        store.enqueue("podcast", {}, owner, created_by=added_by if added_by in C.OVERNIGHT_CREATORS else "user")
    store._ping(owner)
    return row


def remove_item(owner: Optional[str], item_id: str) -> bool:
    def go(data):
        rows = _items(data, owner)
        for row in list(rows):
            if row.get("id") == item_id:
                rows.remove(row)
                return row
        return None
    row = store.update(go)
    if not row:
        return False
    if row.get("file"):
        try:
            os.unlink(os.path.join(store.data_dir_for(owner), row["file"]))
        except OSError:
            pass
    shutil.rmtree(_work_dir(owner, item_id), ignore_errors=True)
    store._ping(owner)
    return True


def _set_item(owner: Optional[str], item_id: str, **fields) -> None:
    def go(data):
        for row in _items(data, owner):
            if row.get("id") == item_id:
                row.update(fields)
    store.update(go)


def token(owner: Optional[str], *, rotate: bool = False) -> str:
    """The feed token (made on first use)."""
    from core.secret_storage import decrypt, encrypt

    def go(data):
        st = store.owner_state(data, owner)
        if st.get("podcast_token") and not rotate:
            return st["podcast_token"]
        st["podcast_token"] = encrypt(secrets.token_urlsafe(32))
        return st["podcast_token"]
    enc = None if rotate else store.read(lambda data: store.owner_state(data, owner).get("podcast_token"))
    return decrypt(enc or store.update(go))


def owner_for_token(tok: str) -> Tuple[bool, Optional[str]]:
    """(found, owner) for a feed token; constant-time compare against each owner's token."""
    if not tok or len(tok) > 200:
        return False, None
    from core.secret_storage import decrypt
    owners = store.read(lambda data: {k: v.get("podcast_token") for k, v in data["owners"].items()
                                      if isinstance(v, dict) and v.get("podcast_token")})
    hit: Tuple[bool, Optional[str]] = (False, None)
    for key, enc in owners.items():
        try:
            plain = decrypt(enc)
        except Exception:
            continue
        if hmac.compare_digest(plain.encode(), tok.encode()):
            hit = (True, key or None)
    return hit


def feed_xml(owner: Optional[str], base: str, tok: str) -> str:
    ready = [i for i in items(owner) if i.get("state") == "ready" and i.get("file")]
    ready.sort(key=lambda i: i.get("ready_at") or "", reverse=True)
    ready = ready[:C.OVERNIGHT_PODCAST_FEED_ITEMS]
    root = f"{base.rstrip('/')}/api/podcast/{tok}"
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">', "<channel>",
           "<title>Outis reading list</title>", f"<link>{escape(base or '/')}</link>",
           "<description>Articles from your Outis reading list, read aloud overnight.</description>",
           "<language>en</language>", "<itunes:explicit>false</itunes:explicit>"]
    for it in ready:
        ext = os.path.splitext(it["file"])[1]
        when = _parse(it.get("ready_at"))
        desc = it["url"] + (" (cut: the article was longer than the episode limit)" if it.get("cut") else "")
        out += ["<item>", f"<title>{escape(it.get('title') or it['url'])}</title>",
                f"<guid isPermaLink=\"false\">{escape(it['id'])}</guid>",
                f"<link>{escape(it['url'])}</link>", f"<description>{escape(desc)}</description>",
                f"<enclosure url=\"{escape(root)}/audio/{escape(it['id'])}{ext}\" "
                f"length=\"{int(it.get('bytes') or 0)}\" type=\"{_MIME.get(ext, 'audio/mpeg')}\"/>"]
        if when:
            out.append(f"<pubDate>{format_datetime(when)}</pubDate>")
        if it.get("seconds"):
            out.append(f"<itunes:duration>{int(it['seconds'])}</itunes:duration>")
        out.append("</item>")
    out += ["</channel>", "</rss>"]
    return "\n".join(out)


def _parse(iso: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def audio_file(owner: Optional[str], name: str) -> Optional[Tuple[str, str]]:
    """(path, mime) of a ready episode ``<id><ext>``; None when unknown."""
    stem, ext = os.path.splitext(str(name or ""))
    for it in items(owner):
        if it.get("id") == stem and it.get("state") == "ready" and it.get("file") == f"{stem}{ext}":
            path = os.path.join(store.data_dir_for(owner), it["file"])
            if os.path.isfile(path):
                return path, _MIME.get(ext, "audio/mpeg")
    return None


def _work_dir(owner: Optional[str], item_id: str) -> str:
    return os.path.join(store.data_dir_for(owner), "work", item_id)


def split_text(text: str, limit: int = C.OVERNIGHT_PODCAST_CHUNK_CHARS) -> List[str]:
    """Pieces of at most ``limit`` characters, cut at sentence ends (else at a space, else hard)."""
    text = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    parts: List[str] = []
    for para in [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]:
        while len(para) > limit:
            cut = max(para.rfind(". ", 0, limit), para.rfind("! ", 0, limit), para.rfind("? ", 0, limit))
            if cut < limit // 3:
                cut = para.rfind(" ", 0, limit)
            cut = cut + 1 if cut > 0 else limit
            parts.append(para[:cut].strip())
            para = para[cut:].strip()
        if parts and len(parts[-1]) + len(para) + 1 <= limit:
            parts[-1] = f"{parts[-1]} {para}"
        elif para:
            parts.append(para)
    return parts


def combine(parts: List[bytes]) -> Tuple[bytes, str, Optional[float]]:
    """(audio, ext, seconds): WAV pieces joined frame by frame (then MP3 when ffmpeg is there), else bytes
    joined (MP3 frames from a speech host)."""
    if parts and all(p[:4] == b"RIFF" for p in parts):
        out = io.BytesIO()
        frames = 0
        rate = 0
        with wave.open(out, "wb") as w:
            for n, piece in enumerate(parts):
                with wave.open(io.BytesIO(piece), "rb") as r:
                    if n == 0:
                        w.setparams(r.getparams())
                        rate = r.getframerate()
                    data = r.readframes(r.getnframes())
                    frames += r.getnframes()
                    w.writeframes(data)
        seconds = frames / rate if rate else None
        wav = out.getvalue()
        mp3 = _to_mp3(wav)
        return (mp3, ".mp3", seconds) if mp3 else (wav, ".wav", seconds)
    return b"".join(parts), ".mp3", None


def _to_mp3(wav: bytes) -> Optional[bytes]:
    if not shutil.which("ffmpeg"):
        return None
    try:
        res = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "wav", "-i", "pipe:0",
                              "-codec:a", "libmp3lame", "-q:a", "5", "-f", "mp3", "pipe:1"],
                             input=wav, capture_output=True, timeout=600, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return res.stdout if res.returncode == 0 and res.stdout else None


async def _text_of(ctx, item: Dict[str, Any], work: str) -> Tuple[str, str, bool]:
    path = os.path.join(work, "text.json")
    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        return saved["text"], saved["title"], bool(saved.get("cut"))
    except (OSError, ValueError, KeyError):
        pass
    from src.search.web_snapshot import read_page
    text, _final, title = await read_page(item["url"])
    text = str(text or "").strip()
    if not text:
        raise ValueError("the page has no readable text")
    cut = len(text) > C.OVERNIGHT_PODCAST_TEXT_MAX_CHARS
    text = text[:C.OVERNIGHT_PODCAST_TEXT_MAX_CHARS]
    title = (item.get("title") or title or item["url"])[:C.OVERNIGHT_PODCAST_TITLE_CHARS]
    os.makedirs(work, exist_ok=True)
    from core.atomic_io import atomic_write_json
    atomic_write_json(path, {"text": text, "title": title, "cut": cut})
    return text, title, cut


async def build(ctx, item: Dict[str, Any], tts) -> bool:
    """One episode, resumable piece by piece. True when made; False when this link failed (noted on it)."""
    owner = ctx.owner
    work = _work_dir(owner, item["id"])
    try:
        text, title, cut = await _text_of(ctx, item, work)
    except Exception as exc:  # noqa: BLE001
        _set_item(owner, item["id"], state="failed", error=str(exc)[:300])
        return False
    pieces = [f"{title}."] + split_text(text)
    for n, piece in enumerate(pieces):
        part = os.path.join(work, f"part-{n:05d}.bin")
        if os.path.exists(part):
            continue
        audio = await ctx.thread(tts.synthesize, piece, use_cache=False)
        tmp = part + ".tmp"
        with open(tmp, "wb") as f:
            f.write(audio)
        os.replace(tmp, part)
        ctx.checkpoint(cursor={"item": item["id"], "part": n}, note=f"{title}: part {n + 1} of {len(pieces)}")
    blobs = []
    for n in range(len(pieces)):
        with open(os.path.join(work, f"part-{n:05d}.bin"), "rb") as f:
            blobs.append(f.read())
    audio, ext, seconds = await ctx.thread(combine, blobs)
    name = f"{item['id']}{ext}"
    dest = os.path.join(store.data_dir_for(owner), name)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest + ".tmp", "wb") as f:
        f.write(audio)
    os.replace(dest + ".tmp", dest)
    _set_item(owner, item["id"], state="ready", file=name, bytes=len(audio), seconds=seconds, title=title,
              cut=cut, chars=len(text), ready_at=store._now(), error="")
    shutil.rmtree(work, ignore_errors=True)
    ctx.result(f"Episode: {title}", "#open=automations&tab=queue")
    return True


async def run(ctx) -> str:
    from src.overnight.kinds import JobError
    from src.speech.tts.service import get_tts_service
    tts = get_tts_service()
    why = tts.unavailable_reason()
    if why:
        raise JobError(f"Text to speech is not available: {why}")
    todo = pending(ctx.owner)
    if not todo:
        return "Nothing new on the reading list."
    made = failed = 0
    ctx.progress(done=0, total=len(todo))
    for n, item in enumerate(todo):
        if await build(ctx, item, tts):
            made += 1
        else:
            failed += 1
        ctx.checkpoint(cursor={"item": None}, done=n + 1, total=len(todo))
    return f"{made} episode(s) ready" + (f", {failed} link(s) failed" if failed else "") + "."
