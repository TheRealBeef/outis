"""Research draft images, stored server-side.

SSRF-guarded fetch, Pillow check, vision description; served to owner only.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from src.constants import (
    RESEARCH_IMAGE_ALTERNATES, RESEARCH_IMAGE_FETCH_DEADLINE,
    RESEARCH_IMAGE_FETCH_TIMEOUT, RESEARCH_IMAGE_MAX_ASPECT, RESEARCH_IMAGE_MAX_BYTES,
    RESEARCH_IMAGE_MAX_PIXELS, RESEARCH_IMAGE_MIN_SIDE, RESEARCH_IMAGE_TOTAL_SECONDS,
    RESEARCH_IMAGE_VISION_TIMEOUT,
)
from src.settings.read import setting

logger = logging.getLogger(__name__)

_PID_RE = re.compile(r"^[A-Za-z0-9-]{1,128}$")
_NAME_RE = re.compile(r"^[0-9a-f]{32}\.(?:jpg|png|webp)$")
_MIME = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
_FORMATS = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}
LOCAL_SRC_RE = re.compile(
    r"""(?P<q>["'])(?:https?://[^/"'\s]+)?/api/research/projects/(?P<pid>[A-Za-z0-9-]{1,128})/images/"""
    r"""(?P<name>[0-9a-f]{32}\.(?:jpg|png|webp))(?P=q)""")
_INDEX = "index.json"

Fetch = Callable[[str], Optional[Tuple[bytes, str]]]


def local_url(project_id: str, name: str) -> str:
    return f"/api/research/projects/{project_id}/images/{name}"


def mime_for(name: str) -> str:
    return _MIME.get(name.rsplit(".", 1)[-1], "application/octet-stream")


def _root() -> Path:
    from src import constants
    return Path(constants.RESEARCH_IMAGES_DIR)


def topic_dir(project_id: str) -> Optional[Path]:
    if not _PID_RE.fullmatch(str(project_id or "")):
        return None
    return _root() / project_id


# ── download + check ──────────────────────────────────────────────────────
def check_image(data: bytes) -> Optional[str]:
    """Stored extension of acceptable image, else None."""
    if not data or len(data) > RESEARCH_IMAGE_MAX_BYTES:
        return None
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            ext = _FORMATS.get(str(im.format or "").upper())
            w, h = im.size
            if (not ext or w * h > RESEARCH_IMAGE_MAX_PIXELS or min(w, h) < RESEARCH_IMAGE_MIN_SIDE
                    or max(w, h) / max(1, min(w, h)) > RESEARCH_IMAGE_MAX_ASPECT):
                return None
            im.verify()
        return ext
    except Exception:
        return None


def fetch_image(url: str) -> Optional[Tuple[bytes, str]]:
    """(bytes, ext) of checked image, or None. Public https hosts only."""
    if not str(url or "").lower().startswith("https://"):
        return None
    from src.trust.outbound_fetch import _get_public_url
    try:
        resp = _get_public_url(
            url, {"User-Agent": "Outis-research/1.0",
                  "Accept": "image/webp,image/png,image/jpeg;q=0.9,*/*;q=0.1"},
            RESEARCH_IMAGE_FETCH_TIMEOUT, max_redirects=3, max_bytes=RESEARCH_IMAGE_MAX_BYTES,
            deadline_seconds=RESEARCH_IMAGE_FETCH_DEADLINE)
    except Exception as exc:
        logger.debug("research image %s not fetched: %s", url[:200], type(exc).__name__)
        return None
    if resp.status_code != 200 or resp.truncated or not str(resp.url or "").lower().startswith("https://"):
        return None
    ext = check_image(resp.content)
    return (resp.content, ext) if ext else None


def _name_for(data: bytes, ext: str) -> str:
    return hashlib.sha256(data).hexdigest()[:32] + "." + ext


def store_image(project_id: str, data: bytes, ext: str) -> Optional[str]:
    """Content-addressed write under topic dir; returns name."""
    folder = topic_dir(project_id)
    if folder is None or ext not in _MIME:
        return None
    name = _name_for(data, ext)
    path = folder / name
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            tmp = folder / f".{name}.tmp"
            tmp.write_bytes(data)
            os.replace(tmp, path)
    except OSError:
        logger.warning("research image not stored for %s", project_id, exc_info=True)
        return None
    return name


# ── index ─────────────────────────────────────────────────────────────────
def load_index(project_id: str) -> Dict[str, Any]:
    folder = topic_dir(project_id)
    data: Dict[str, Any] = {}
    if folder is not None:
        try:
            data = json.loads((folder / _INDEX).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    if not isinstance(data, dict):
        data = {}
    for key, empty in (("images", {}), ("alternates", {}), ("described", {}),
                       ("urls", {}), ("charts", {})):
        if not isinstance(data.get(key), type(empty)):
            data[key] = empty
    return data


def save_index(project_id: str, data: Dict[str, Any]) -> None:
    folder = topic_dir(project_id)
    if folder is None:
        return
    from core.atomic_io import atomic_write_json
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write_json(str(folder / _INDEX), data)


def _owned(owner: Optional[str], project_id: str) -> bool:
    from core.database import SessionLocal
    from src.research.store import _project_row
    if topic_dir(project_id) is None:
        return False
    with SessionLocal() as db:
        return _project_row(db, owner, project_id) is not None


def _referenced(db, owner: Optional[str], project_id: str, name: str, *, active_only: bool) -> bool:
    """Owner document whose content shows this image."""
    from core.database import Document
    q = db.query(Document.id).filter(Document.owner == (owner or ""),
                                     Document.current_content.contains(local_url(project_id, name)))
    if active_only:
        q = q.filter(Document.is_active == True)  # noqa: E712
    return q.first() is not None


def _may_read(owner: Optional[str], project_id: str, name: str) -> bool:
    if _owned(owner, project_id):
        return True
    from core.database import ResearchProject, SessionLocal
    with SessionLocal() as db:
        if db.query(ResearchProject.id).filter(ResearchProject.id == project_id).first() is not None:
            return False
        return _referenced(db, owner, project_id, name, active_only=True)


def image_file(owner: Optional[str], project_id: str, name: str) -> Optional[Path]:
    """Owner's stored file, else None (missing / foreign: same answer)."""
    if (not _NAME_RE.fullmatch(str(name or "")) or topic_dir(project_id) is None
            or not _may_read(owner, project_id, name)):
        return None
    path = topic_dir(project_id) / name
    try:
        if path.is_file() and not path.is_symlink():
            return path
    except OSError:
        pass
    return None


def topics_in(text: Any) -> set:
    """Topic ids whose images text (doc HTML) references."""
    return {m.group("pid") for m in LOCAL_SRC_RE.finditer(str(text or ""))}


def release_topic(owner: Optional[str], project_id: str) -> int:
    """Delete unreferenced topic images; returns files removed."""
    folder = topic_dir(project_id)
    if folder is None or _owned(owner, project_id) or not folder.is_dir():
        return 0
    from core.database import SessionLocal
    names = [p.name for p in folder.iterdir() if _NAME_RE.fullmatch(p.name)]
    with SessionLocal() as db:
        gone = [n for n in names if not _referenced(db, owner, project_id, n, active_only=False)]
    if len(gone) == len(names):
        remove_topic(project_id)
        return len(gone)
    for n in gone:
        try:
            (folder / n).unlink()
        except OSError:
            logger.warning("research image %s/%s not removed", project_id, n, exc_info=True)
    idx = load_index(project_id)
    for n in gone:
        idx["images"].pop(n, None)
        idx["alternates"].pop(n, None)
        idx["charts"].pop(n, None)
    save_index(project_id, idx)
    return len(gone)


def release_documents(owner: Optional[str], contents: List[Any]) -> None:
    """release_topic for each topic purged docs showed."""
    for pid in set().union(*(topics_in(c) for c in contents)) if contents else ():
        try:
            release_topic(owner, pid)
        except Exception:
            logger.warning("research images of %s not released", pid, exc_info=True)


def remove_topic(project_id: str) -> None:
    """Delete topic's stored images."""
    folder = topic_dir(project_id)
    if folder is None:
        return
    try:
        if folder.is_symlink():
            folder.unlink()
        elif folder.is_dir() and folder.resolve().parent == _root().resolve():
            shutil.rmtree(folder)
    except OSError:
        logger.warning("research images of %s not removed", project_id, exc_info=True)


# ── image reading ─────────────────────────────────────────────────────────
_DESCRIBE_PROMPT = (
    "Describe this image for the writer of a research report, who cannot see it.\n"
    "Text the source page put next to it (written by the page: often missing, generic or wrong):\n"
    "alt text: <<ALT>>\ncaption: <<CAPTION>>\ntitle: <<TITLE>>\n\n"
    "Judge the image itself, not that text. Answer with JSON only, no prose:\n"
    '{"kind": "<KINDS>", '
    '"shows": "one sentence: what the image shows (subjects, data, place, period)", '
    '"text": "the main readable text in it, short; empty if none", '
    '"quality": "good|fair|poor (good: sharp and readable; poor: blurry, cropped, unreadable)", '
    '"page_text": "matches|partly|conflicts|none (does the page text describe this image?)"}\n'
    "kind logo: a brand mark or site badge; ad: an advert or promotion; decorative: a background, divider, "
    "pattern or generic mood picture; stock: a staged stock photo that shows nothing specific."
)
_QUALITIES = ("good", "fair", "poor")
_PAGE_TEXT = ("matches", "partly", "conflicts", "none")
Describe = Callable[[bytes, str, Dict[str, str]], Awaitable[Optional[Dict[str, str]]]]


def _one_line(text: Any, limit: int) -> str:
    from webexplorer.figures import clean_caption
    return clean_caption(str(text or ""))[:limit].strip()


def parse_description(reply: Any) -> Optional[Dict[str, str]]:
    """Vision JSON -> {kind, shows, text, quality, page_text}, or None."""
    from src.constants import RESEARCH_IMAGE_DESCRIPTION_MAX_CHARS, RESEARCH_IMAGE_KINDS
    from src.models.reply_json import reply_json
    data = reply_json(reply)
    if data is None:
        return None
    kind = str(data.get("kind") or "").strip().lower()
    shows = _one_line(data.get("shows"), RESEARCH_IMAGE_DESCRIPTION_MAX_CHARS)
    if not shows and kind not in RESEARCH_IMAGE_KINDS:
        return None
    quality = str(data.get("quality") or "").strip().lower()
    page_text = str(data.get("page_text") or "").strip().lower()
    return {"kind": kind if kind in RESEARCH_IMAGE_KINDS else "other", "shows": shows,
            "text": _one_line(data.get("text"), RESEARCH_IMAGE_DESCRIPTION_MAX_CHARS // 2),
            "quality": quality if quality in _QUALITIES else "fair",
            "page_text": page_text if page_text in _PAGE_TEXT else "none"}


def vision_describer(owner: Optional[str]) -> Optional[Describe]:
    """Image reader when vision model set, else None."""
    try:
        from src.settings.store import load_settings
        settings = load_settings() or {}
        if not settings.get("vision_enabled", True):
            return None
        configured = str(settings.get("vision_model") or "").strip()
        from src.models.endpoints import resolve_role_route
        if not configured and not resolve_role_route("vision", owner=owner):
            return None
        from src.documents.processor import _resolve_vl_model
        url, model, headers = _resolve_vl_model(configured, owner=owner)
    except Exception:
        return None
    if not url or not model:
        return None
    from src.constants import RESEARCH_IMAGE_KINDS, RESEARCH_IMAGE_VISION_MAX_TOKENS

    async def describe(data: bytes, mime: str, hints: Dict[str, str]) -> Optional[Dict[str, str]]:
        from src.models.llm_core import llm_call_async
        prompt = _DESCRIBE_PROMPT.replace("<KINDS>", "|".join(RESEARCH_IMAGE_KINDS))
        for key in ("alt", "caption", "title"):
            prompt = prompt.replace(f"<<{key.upper()}>>", _one_line(hints.get(key), 300) or "(none)")
        b64 = base64.b64encode(data).decode("ascii")
        messages = [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ]}]
        try:
            reply = await llm_call_async(url, model, messages, headers=headers, temperature=0,
                                         max_tokens=RESEARCH_IMAGE_VISION_MAX_TOKENS,
                                         timeout=RESEARCH_IMAGE_VISION_TIMEOUT)
        except Exception as exc:
            logger.debug("research image description failed: %s", type(exc).__name__)
            return None
        return parse_description(reply)

    return describe


def usable(desc: Optional[Dict[str, str]]) -> bool:
    """Keeps image? No description: kept, unverified."""
    from src.constants import RESEARCH_IMAGE_DROP_KINDS
    return not desc or (desc.get("kind") not in RESEARCH_IMAGE_DROP_KINDS and desc.get("quality") != "poor")


# ── candidates + catalog ──────────────────────────────────────────────────
_KIND_RANK = {"chart": 0, "diagram": 0, "map": 0, "table": 0, "photo": 1, "screenshot": 1, "illustration": 1,
              "artwork": 1, "document": 1}


def image_budget(spec: Any = None) -> int:
    """Candidates per draft, scaled by target words."""
    from src.constants import (RESEARCH_IMAGE_CANDIDATES_MIN, RESEARCH_IMAGE_WORDS_PER_CANDIDATE,
                               RESEARCH_IMAGES_MAX_DEFAULT, RESEARCH_IMAGES_MAX_RANGE)
    try:
        ceiling = int(setting("research_images_max") or RESEARCH_IMAGES_MAX_DEFAULT)
    except Exception:
        ceiling = RESEARCH_IMAGES_MAX_DEFAULT
    lo, hi = RESEARCH_IMAGES_MAX_RANGE
    ceiling = max(lo, min(hi, ceiling))
    try:
        words = int(spec.target_words()) if spec is not None else 0
    except Exception:
        words = 0
    return min(ceiling, max(RESEARCH_IMAGE_CANDIDATES_MIN, words // RESEARCH_IMAGE_WORDS_PER_CANDIDATE))


def candidates(sources: List[Dict[str, Any]], cited: Dict[str, int],
               limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Candidates of cited sources, most-cited first."""
    from src.research.synth import source_images
    limit = image_budget() if limit is None else limit
    ranked = sorted((s for s in sources if s.get("included") is not False and cited.get(s.get("id"))),
                    key=lambda s: -int(cited.get(s.get("id"), 0)))
    per = [[dict(c, source=src) for c in source_images(src)] for src in ranked]
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for depth in range(max((len(p) for p in per), default=0)):
        for lst in per:
            if depth < len(lst) and lst[depth]["url"] not in seen and len(out) < limit:
                seen.add(lst[depth]["url"])
                out.append(lst[depth])
    return out


def _rank_key(entry: Dict[str, Any], cited: Dict[str, int]) -> Tuple:
    if entry["verified"]:
        kind = _KIND_RANK.get(entry["kind"], 2)
    else:
        kind = 1 if entry["kind"] != "og" else 2
    return (not entry["verified"], kind, _QUALITIES.index(entry.get("quality") or "fair"),
            entry.get("conflict", False), -int(cited.get(entry.get("source_id"), 0)), entry["order"])


def catalog_entry(cand: Dict[str, Any], url: str, name: str, desc: Optional[Dict[str, str]],
                  order: int) -> Dict[str, Any]:
    """One usable image as writer catalog shows it."""
    src = cand.get("source") or {}
    return {"name": name, "url": url, "src": cand.get("url") or "", "page": src.get("url") or "",
            "source_id": src.get("id"), "source": src, "order": order,
            "kind": (desc or {}).get("kind") or cand.get("kind") or "figure",
            "verified": bool(desc), "shows": (desc or {}).get("shows") or "", "text": (desc or {}).get("text") or "",
            "quality": (desc or {}).get("quality") or "fair",
            "conflict": (desc or {}).get("page_text") == "conflicts",
            **{k: str(cand.get(k) or "") for k in ("alt", "caption", "title", "context")}}


def rank_catalog(entries: List[Dict[str, Any]], cited: Dict[str, int]) -> List[Dict[str, Any]]:
    """Rank best first, ids img1..."""
    out = sorted(entries, key=lambda e: _rank_key(e, cited))
    for n, e in enumerate(out, 1):
        e["id"] = f"img{n}"
    return out


async def build_catalog(owner: Optional[str], project_id: str, sources: List[Dict[str, Any]],
                        cited: Dict[str, int], *, vision: Any = "auto", fetch: Optional[Fetch] = None,
                        emit: Optional[Callable[..., None]] = None,
                        limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """Fetch, check, describe, filter, store candidates. Returns rank_catalog."""
    from src.constants import RESEARCH_IMAGE_CONCURRENCY, RESEARCH_IMAGE_SECONDS_PER_CANDIDATE
    limit = image_budget() if limit is None else limit
    folder = topic_dir(project_id)
    cands = candidates(sources, cited, limit)
    if folder is None or not cands:
        return []
    fetch = fetch or fetch_image
    describe = await asyncio.to_thread(vision_describer, owner) if vision == "auto" else vision
    if emit:
        try:
            emit("write", message=f"Reading {len(cands)} source images"
                 + ("" if describe else " (no vision model: page alt text and captions only)"))
        except Exception:
            logger.debug("research image emit failed", exc_info=True)
    deadline = time.monotonic() + max(RESEARCH_IMAGE_TOTAL_SECONDS, limit * RESEARCH_IMAGE_SECONDS_PER_CANDIDATE)
    idx = load_index(project_id)
    described: Dict[str, Any] = idx["described"]
    urls: Dict[str, str] = idx["urls"]
    sem = asyncio.Semaphore(RESEARCH_IMAGE_CONCURRENCY)
    calls = {"n": 0}

    async def one(order: int, cand: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        async with sem:
            if time.monotonic() > deadline:
                return None
            url = cand["url"]
            known = urls.get(url)
            if known and known in described and not usable(described[known]):
                return None
            data: Optional[bytes] = None
            if known and _NAME_RE.fullmatch(known) and (folder / known).is_file():
                try:
                    data, ext = (folder / known).read_bytes(), known.rsplit(".", 1)[1]
                except OSError:
                    data = None
            if data is None:
                got = await asyncio.to_thread(fetch, url)
                if not got:
                    return None
                data, ext = got
            name = _name_for(data, ext)
            urls[url] = name
            desc = described.get(name)
            if desc is None and describe is not None and calls["n"] < limit \
                    and time.monotonic() < deadline:
                calls["n"] += 1
                desc = await describe(data, _MIME.get(ext, "image/jpeg"),
                                      {k: str(cand.get(k) or "") for k in ("alt", "caption", "title")})
                if desc:
                    described[name] = desc
            if not usable(desc):
                return None
            stored = await asyncio.to_thread(store_image, project_id, data, ext)
            if not stored:
                return None
            return catalog_entry(cand, local_url(project_id, stored), stored, desc, order)

    tasks = [asyncio.ensure_future(one(i, c)) for i, c in enumerate(cands)]
    done, pending = await asyncio.wait(tasks, timeout=max(0.0, deadline - time.monotonic()))
    for t in pending:
        t.cancel()
    entries: List[Dict[str, Any]] = []
    names: set = set()
    for t in sorted(done, key=tasks.index):
        e = None if t.cancelled() or t.exception() else t.result()
        if e and e["name"] not in names:
            names.add(e["name"])
            entries.append(e)
            idx["images"][e["name"]] = {"src": e["src"], "page": e["page"], "caption": e["caption"],
                                        "alt": e["alt"], "source_id": e["source_id"], "kind": e["kind"],
                                        "shows": e["shows"], "verified": e["verified"]}
    await asyncio.to_thread(save_index, project_id, idx)
    return rank_catalog(entries, cited)


def record_placed(project_id: str, entries: List[Dict[str, Any]], used: List[str]) -> None:
    """Give placed images unused alternates."""
    if topic_dir(project_id) is None or not used:
        return
    by_name = {e["name"]: e for e in entries}
    free = [e for e in entries if e["name"] not in set(used)]
    idx = load_index(project_id)
    for name in used:
        mine = by_name.get(name) or {}
        pick = sorted(free, key=lambda e: (e.get("source_id") != mine.get("source_id"), entries.index(e)))
        alts = pick[:RESEARCH_IMAGE_ALTERNATES]
        idx["alternates"][name] = [e["name"] for e in alts]
        free = [e for e in free if e not in alts]
    save_index(project_id, idx)


class DraftImages:
    """write_draft(images=...) for one topic: catalog + Swap alternates."""

    def __init__(self, owner: Optional[str], project_id: str, *, vision: Any = "auto",
                 fetch: Optional[Fetch] = None, limit: Optional[int] = None):
        self.owner, self.project_id, self.vision, self.fetch = owner, project_id, vision, fetch
        self.limit = image_budget() if limit is None else limit

    async def catalog(self, sources: List[Dict[str, Any]], cited: Dict[str, int],
                      emit: Optional[Callable[..., None]] = None) -> List[Dict[str, Any]]:
        return await build_catalog(self.owner, self.project_id, sources, cited, vision=self.vision,
                                   fetch=self.fetch, emit=emit, limit=self.limit)

    async def placed(self, entries: List[Dict[str, Any]], used: List[str]) -> None:
        await asyncio.to_thread(record_placed, self.project_id, entries, used)

    async def store_chart(self, png: bytes, meta: Dict[str, Any]) -> Optional[str]:
        """Store rendered chart like photo; URL or None."""
        return await asyncio.to_thread(store_chart, self.project_id, png, meta)


def store_chart(project_id: str, png: bytes, meta: Dict[str, Any]) -> Optional[str]:
    """Write chart PNG + index charts entry; local URL or None."""
    name = store_image(project_id, png, "png")
    if not name:
        return None
    try:
        idx = load_index(project_id)
        idx["charts"][name] = {k: str(meta.get(k) or "")[:900] for k in ("title", "type", "alt")}
        save_index(project_id, idx)
    except Exception:
        logger.warning("research chart %s not indexed", name, exc_info=True)
    return local_url(project_id, name)


# ── reading back ──────────────────────────────────────────────────────────
def _choice(project_id: str, name: str, meta: Dict[str, Any], desc: Any) -> Dict[str, Any]:
    desc = desc if isinstance(desc, dict) else {}
    page = str(meta.get("page") or "")
    host = re.match(r"^https?://(?:www\.)?([^/:?#]+)", page, re.I)
    return {"name": name, "url": local_url(project_id, name), "page": page if host else "",
            "host": host.group(1) if host else "", "caption": str(meta.get("caption") or ""),
            "alt": str(meta.get("alt") or ""), "kind": str(meta.get("kind") or desc.get("kind") or ""),
            "shows": str(meta.get("shows") or desc.get("shows") or ""),
            "verified": bool(meta.get("verified"))}


def image_choices(owner: Optional[str], project_id: str, name: str) -> Optional[Dict[str, Any]]:
    """Swap image choices for one stored image.

    Owner-only; None when unreadable.
    """
    if not _NAME_RE.fullmatch(str(name or "")) or topic_dir(project_id) is None:
        return None
    owned = _owned(owner, project_id)
    if not owned and not _may_read(owner, project_id, name):
        return None
    folder = topic_dir(project_id)
    idx = load_index(project_id)

    def ok(n: str) -> bool:
        return (n != name and _NAME_RE.fullmatch(n) is not None and (folder / n).is_file()
                and (owned or _may_read(owner, project_id, n)))

    items = {n: _choice(project_id, n, m, idx["described"].get(n))
             for n, m in idx["images"].items() if isinstance(m, dict) and ok(n)}
    alts = [items[n] for n in idx["alternates"].get(name) or [] if n in items]
    return {"alternates": alts, "images": list(items.values())}


def embed_local_images(owner: Optional[str], html_text: str) -> str:
    """Export: owner's stored images -> data URIs."""
    if "/api/research/projects/" not in str(html_text or ""):
        return html_text or ""
    cache: Dict[Tuple[str, str], Optional[str]] = {}

    def repl(m: "re.Match[str]") -> str:
        key = (m.group("pid"), m.group("name"))
        if key not in cache:
            path = image_file(owner, *key)
            try:
                cache[key] = (f"data:{mime_for(key[1])};base64,"
                              + base64.b64encode(path.read_bytes()).decode("ascii")) if path else None
            except OSError:
                cache[key] = None
        uri = cache[key]
        return f"{m.group('q')}{uri}{m.group('q')}" if uri else m.group(0)

    return LOCAL_SRC_RE.sub(repl, html_text)
