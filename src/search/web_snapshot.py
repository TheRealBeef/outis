"""web_fetch mode=snapshot, page -> Markdown file (workspace) or wiki page. Text stays outside."""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

SAVE_TO = ("workspace", "wiki")


class SnapshotError(Exception):
    def __init__(self, message: str, *, read: bool = False, refused: bool = False):
        super().__init__(message)
        self.read = read
        self.refused = refused


def _title_of(url: str, text: str, given: str) -> str:
    if given:
        return given
    for line in (text or "").splitlines():
        line = line.strip().lstrip("#").strip()
        if line:
            if len(line) <= 120:
                return line
            break
    parts = urlsplit(url)
    return (parts.netloc + parts.path.rstrip("/")) or "Web page"


def _clean_title(title: str) -> str:
    title = re.sub(r"[\x00-\x1f\x7f]+", " ", str(title or "")).strip()
    return re.sub(r"\s+", " ", title)[:160] or "Web page"


async def read_page(url: str, *, render: Optional[bool] = None) -> Tuple[str, str, str]:
    """(text, final_url, title) via WebExplorer, else built-in fetcher (public-URL rules in both)."""
    from src.constants import WEB_FETCH_HARD_MAX_BYTES, WEBEXPLORER_MAX_CHARS_LIMIT
    from src.search import webexplorer_client as wx
    if await asyncio.to_thread(wx.backend) == "webexplorer":
        mode = None if render is None else ("always" if render else "never")
        result = await wx.fetch_page(url, max_chars=WEBEXPLORER_MAX_CHARS_LIMIT, render=mode)
        if not result.get("ok"):
            raise SnapshotError(wx.framed_error(url, result), read=result.get("page") is not None,
                                refused=bool(result.get("refused") or result.get("unavailable")))
        page = result["page"]
        return str(page.get("text") or ""), str(page.get("final_url") or url), ""
    from src.search.content import fetch_webpage_content
    result = await asyncio.wait_for(
        asyncio.to_thread(fetch_webpage_content, url, 10, 0, WEB_FETCH_HARD_MAX_BYTES), timeout=45)
    text = str(result.get("content") or "").strip()
    if not text:
        err = str(result.get("error") or "no readable text content")
        raise SnapshotError(f"{url}: {err}", read=not result.get("refused"), refused=bool(result.get("refused")))
    return text, url, str(result.get("title") or "")


def _front_matter(props: Dict[str, Any]) -> str:
    lines = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in props.items()] + ["---", ""]
    return "\n".join(lines)


def markdown(title: str, text: str) -> str:
    body = (text or "").strip()
    return f"# {title}\n\n{body}\n" if not body.startswith("# ") else body + "\n"


async def snapshot(url: str, *, save_to: str, owner: Optional[str], session_id: Optional[str],
                   folder: str = "", path: str = "", title: str = "",
                   render: Optional[bool] = None) -> Dict[str, Any]:
    """Fetch and save. Returns {where, title, chars, final_url, fetched}."""
    if save_to not in SAVE_TO:
        raise SnapshotError(f"save_to is {' or '.join(SAVE_TO)}")
    text, final_url, fetched_title = await read_page(url, render=render)
    title = _clean_title(_title_of(final_url, text, title or fetched_title))
    fetched = datetime.now(timezone.utc).isoformat(timespec="seconds")
    props: Dict[str, Any] = {"title": title, "source": "web", "source_url": final_url, "fetched": fetched,
                             "trust": "untrusted"}
    if final_url != url:
        props["requested_url"] = url
    body = markdown(title, text)
    if save_to == "workspace":
        from src.tools.impl.document_export import save_to_workspace
        from src.vault.store import safe_filename
        where = await asyncio.to_thread(
            save_to_workspace, path, f"web/{safe_filename(title)}.md",
            (_front_matter(props) + body).encode("utf-8"), owner=owner, outside=True,
            label=f"web snapshot of {final_url}"[:200])
    else:
        where = await asyncio.to_thread(_save_wiki, owner, session_id, folder, title, body,
                                        {k: v for k, v in props.items() if k != "title"})
    return {"where": where, "title": title, "chars": len(text), "final_url": final_url, "fetched": fetched}


def _save_wiki(owner, session_id, folder: str, title: str, body: str, props: Dict[str, Any]) -> str:
    from src.constants import SHARE_INBOX_FOLDER, VAULT_INTERNAL_FOLDERS
    from src.vault import editor as vault_editor, history as vault_history, trust as vault_trust
    folder = str(folder or "").strip().strip("/") or SHARE_INBOX_FOLDER
    top = folder.split("/", 1)[0]
    if top.startswith(".") or top.lower() in {f.split("/", 1)[0].lower() for f in VAULT_INTERNAL_FOLDERS}:
        raise SnapshotError(f"{top}/ is kept by the app; pick another wiki folder.")
    if session_id:
        props = {**props, "session": session_id}
    with vault_history.actor("agent", session=session_id, reason="web snapshot", trust=vault_trust.GENERATED):
        page = vault_editor.create_page(owner, folder, title, body, props)
    return str(page.get("path") or "")
