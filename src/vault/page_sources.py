"""Wiki page ``sources`` list + footnotes. Display only, not trust."""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

SOURCES_KEY = "sources"


def source_id(url: str) -> str:
    """Stable short footnote id per url."""
    return "s" + hashlib.sha1(str(url or "").strip().encode("utf-8")).hexdigest()[:6]


def entry(url: str, title: str = "") -> Optional[Dict[str, str]]:
    from src.constants import PAGE_SOURCE_TITLE_CHARS
    url = " ".join(str(url or "").split())
    if not url:
        return None
    title = " ".join(str(title or "").split())[:PAGE_SOURCE_TITLE_CHARS]
    return {"id": source_id(url), "url": url, "title": title or url}


def as_list(value: Any) -> List[Dict[str, str]]:
    """Clean ``sources`` entries (bad rows dropped)."""
    out = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict) and str(item.get("url") or "").strip():
            e = entry(item.get("url"), item.get("title") or "")
            if e:
                if item.get("id"):
                    e["id"] = re.sub(r"[^\w-]", "", str(item["id"]))[:32] or e["id"]
                out.append(e)
    return out


def merge(existing: Any, new: Dict[str, str]) -> List[Dict[str, str]]:
    """``existing`` + ``new``, deduped by url, newest last, capped."""
    from src.constants import PAGE_SOURCES_MAX
    rows = [e for e in as_list(existing) if e["url"] != new["url"]]
    return (rows + [new])[-PAGE_SOURCES_MAX:]


def footnote_line(e: Dict[str, str]) -> str:
    title = e.get("title") or e["url"]
    return f"[^{e['id']}]: {title}" + (f" ({e['url']})" if title != e["url"] else "")


def with_footnote(body: str, e: Dict[str, str], *, force: bool = False) -> str:
    """Append ``e`` definition when body cites ``[^id]`` (or ``force``) and lacks one."""
    body = str(body or "")
    ref = f"[^{e['id']}]"
    if f"{ref}:" in body or (not force and ref not in body):
        return body
    return body.rstrip("\n") + "\n\n" + footnote_line(e) + "\n"


def stamp(owner, rel: str, e: Optional[Dict[str, str]]) -> bool:
    """Add ``e`` to page ``rel`` sources (+ footnote def when cited).
    Never raises; caller's actor / job attribute write."""
    if not e or not rel:
        return False
    try:
        from src.vault import editor as vault_editor
        from src.vault import store as vs
        root = vs.owner_root(owner)
        path = vs.confine(root, rel)
        data = path.read_bytes()
        fm_text, body = vs.split_frontmatter(data.decode("utf-8", errors="replace"))
        fm = vs.parse_frontmatter(fm_text)
        sources = merge(fm.get(SOURCES_KEY), e)
        new_body = with_footnote(body, e)
        if sources == fm.get(SOURCES_KEY) and new_body == body:
            return False
        vault_editor.save_page(owner, rel, body=new_body, base_hash=vs._hash(data),
                               set_props={SOURCES_KEY: sources})
        return True
    except Exception:
        logger.debug("page sources not stamped on %s", rel, exc_info=True)
        return False
