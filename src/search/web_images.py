"""web_fetch mode=images, a page's pictures listed or saved (Gallery or workspace). Page text stays outside."""
from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

from src.search.web_snapshot import SnapshotError as WebImageError

_EXT = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif", "AVIF": "avif"}
_PICTURE_EXTS = frozenset({*_EXT.values(), "jpeg"})
MAIN = "main"
SAVE_TO = ("gallery", "workspace")


def fetch(url: str) -> Tuple[bytes, str]:
    """(bytes, extension) of one public https picture, fully decoded once in the image worker."""
    from src.constants import (WEB_FETCH_USER_AGENT, WEB_IMAGE_DEADLINE_SECONDS, WEB_IMAGE_MAX_BYTES,
                               WEB_IMAGE_TIMEOUT_SECONDS)
    from src.gallery import image_worker
    from src.trust.outbound_fetch import RefusedBeforeRequest, _get_public_url
    if not url.lower().startswith("https://"):
        raise WebImageError(f"{url}: pictures are read over https only", refused=True)
    try:
        resp = _get_public_url(
            url, {"User-Agent": WEB_FETCH_USER_AGENT,
                  "Accept": "image/webp,image/png,image/jpeg,image/gif;q=0.9,*/*;q=0.1"},
            WEB_IMAGE_TIMEOUT_SECONDS, max_bytes=WEB_IMAGE_MAX_BYTES, deadline_seconds=WEB_IMAGE_DEADLINE_SECONDS)
    except RefusedBeforeRequest as exc:
        raise WebImageError(f"{url}: {exc}", refused=True) from exc
    except Exception as exc:
        raise WebImageError(f"{url}: not fetched ({type(exc).__name__})") from exc
    if resp.status_code != 200:
        raise WebImageError(f"{url}: HTTP {resp.status_code}", read=True)
    if not str(resp.url or url).lower().startswith("https://"):
        raise WebImageError(f"{url}: redirected away from https", read=True)
    if resp.truncated:
        raise WebImageError(f"{url}: larger than {WEB_IMAGE_MAX_BYTES // 1_000_000} MB", read=True)
    try:
        ext = _EXT.get(str(image_worker.check(resp.content).get("format") or "").upper())
    except image_worker.ImageFailed as exc:
        raise WebImageError(f"{url}: not a readable picture", read=True) from exc
    if not ext:
        raise WebImageError(f"{url}: not a png, jpg, webp, gif or avif picture", read=True)
    return resp.content, ext


async def page_pictures(url: str, *, render: Optional[bool] = None) -> List[Dict[str, str]]:
    """``[{"url", "alt", "kind"}]`` of the page through the configured page reader, share picture first."""
    from src.search import webexplorer_client as wx
    if await asyncio.to_thread(wx.backend) == "webexplorer":
        mode = None if render is None else ("always" if render else "never")
        result = await wx.fetch_page(url, render=mode)
        page = result.get("page")
        if not result.get("ok") and not (isinstance(page, dict) and page.get("ok")):
            raise WebImageError(wx.framed_error(url, result), read=page is not None,
                                refused=bool(result.get("refused") or result.get("unavailable")))
        found = page.get("pictures") or page.get("images") or []
    else:
        from src.search.content import fetch_webpage_content
        result = await asyncio.wait_for(asyncio.to_thread(fetch_webpage_content, url, 10), timeout=30)
        found = result.get("pictures") or []
        if not found and result.get("error"):
            raise WebImageError(f"{url}: {result['error']}", read=not result.get("refused"),
                                refused=bool(result.get("refused")))
    from webexplorer.figures import clean_pictures
    return clean_pictures([p for p in found if isinstance(p, dict)])


def _name(url: str, alt: str) -> str:
    stem = os.path.splitext(unquote(urlsplit(url).path).rstrip("/").rsplit("/", 1)[-1])[0]
    return alt.strip() or re.sub(r"[-_+\s]+", " ", stem).strip() or (urlsplit(url).hostname or "Web picture")


def _store(owner: Optional[str], session_id: Optional[str], url: str, alt: str,
           got: Optional[Tuple[bytes, str]] = None) -> Dict[str, Any]:
    from src.vault import gallery
    data, ext = got or fetch(url)
    row = gallery.store_outside(owner, data, ext, name=_name(url, alt), session_id=session_id)
    return {"id": row.id, "path": row.vault_path, "width": row.width, "height": row.height, "url": url, "alt": alt}


def _store_file(owner: Optional[str], path: str, url: str, alt: str,
                got: Optional[Tuple[bytes, str]] = None) -> Dict[str, Any]:
    """Workspace file, marked outside. ``path`` = folder, or a file name when it ends in a picture extension."""
    from src.tools.impl.document_export import save_to_workspace
    from src.vault.store import safe_filename
    data, ext = got or fetch(url)
    stem, given = os.path.splitext(path)
    if given.lower().lstrip(".") in _PICTURE_EXTS:
        target = f"{stem}.{ext}"
    else:
        name = f"{safe_filename(_name(url, alt)[:60])}.{ext}"
        target = f"{path.rstrip('/')}/{name}" if path else ""
    where = save_to_workspace(target, "" if target else f"web/{name}", data, owner=owner, outside=True,
                              label=f"web picture from {url}"[:200])
    return {"path": where, "bytes": len(data), "url": url, "alt": alt}


def _wanted(save: Any) -> List[Any]:
    """``save`` as "main", list numbers and URLs."""
    from src.constants import WEB_IMAGE_SAVE_MAX
    from src.trust.url_safety import has_embedded_credentials, normalize_fetch_url
    items = save if isinstance(save, list) else [save]
    out: List[Any] = []
    for item in items:
        if isinstance(item, bool) or item in (None, ""):
            continue
        text = str(item).strip()
        if text.lower() == MAIN:
            out.append(MAIN)
        elif text.isdigit() and int(text) > 0:
            out.append(int(text))
        elif "://" in text and normalize_fetch_url(text) and not has_embedded_credentials(text):
            out.append(normalize_fetch_url(text))
        else:
            raise WebImageError(f"save: \"{MAIN}\", numbers from the list or picture URLs, not {text[:80]!r}",
                                refused=True)
    if len(out) > WEB_IMAGE_SAVE_MAX:
        raise WebImageError(f"save: at most {WEB_IMAGE_SAVE_MAX} pictures per call", refused=True)
    return list(dict.fromkeys(out))


async def run(url: str, *, save: Any = None, owner: Optional[str] = None, session_id: Optional[str] = None,
              render: Optional[bool] = None, save_to: str = "gallery", path: str = "") -> Dict[str, Any]:
    """{"found": pictures of the page, "saved": Gallery rows or workspace files, "failed": reasons}. ``url`` may be a picture itself."""
    if save_to not in SAVE_TO:
        raise WebImageError(f"save_to is {' or '.join(SAVE_TO)} for pictures", refused=True)
    wanted = _wanted(save)
    from src.vault.store import VaultError
    direct = [w for w in wanted if isinstance(w, str) and w != MAIN]
    found: List[Dict[str, str]] = []
    picked: List[Tuple[str, str, Optional[Tuple[bytes, str]]]] = []
    failed: List[str] = []
    if not wanted or len(direct) < len(wanted):
        looks = os.path.splitext(urlsplit(url).path)[1].lower().lstrip(".") in _PICTURE_EXTS
        got = None
        if looks:
            try:
                got = await asyncio.to_thread(fetch, url)
            except WebImageError as exc:
                if exc.refused:
                    raise
        if got is None:
            try:
                found = await page_pictures(url, render=render)
            except WebImageError as exc:
                if exc.refused or looks:
                    raise
                try:
                    got = await asyncio.to_thread(fetch, url)
                except WebImageError:
                    raise exc from None
        if got is not None and not wanted:
            found = [{"url": url, "alt": "", "kind": "image"}]
        for want in wanted:
            if want in direct:
                continue
            index = 0 if want == MAIN else want - 1
            if got is not None:
                picked.append((url, "", got))
            elif index < len(found):
                picked.append((found[index]["url"], found[index]["alt"], None))
            else:
                failed.append(f"no picture {want}: the page has {len(found)}")
    alts = {p["url"]: p["alt"] for p in found}
    picked += [(u, alts.get(u, ""), None) for u in direct]
    saved = []
    for src, alt, got in {p[0]: p for p in picked}.values():
        try:
            saved.append(await (asyncio.to_thread(_store_file, owner, path, src, alt, got) if save_to == "workspace"
                                else asyncio.to_thread(_store, owner, session_id, src, alt, got)))
        except (WebImageError, VaultError, OSError, ValueError) as exc:
            failed.append(str(exc))
    return {"found": found, "saved": saved, "failed": failed}
