"""Files inside MCP tool results (image / audio blocks, embedded resources) -> the chat's tool-output folder,
so the user can open them again and the agent can show or use them. The model still gets the pixels
(``result["images"]``); the text names each saved path."""
from __future__ import annotations

import base64
import binascii
import logging
import mimetypes
import os
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlsplit

logger = logging.getLogger(__name__)


def _ext(mime: str, name: str = "") -> str:
    """File extension of ``mime`` (a wiki type first), else the resource name's own known one, else bin."""
    from src.vault import file_types
    mime = str(mime or "").split(";")[0].strip().lower()
    for ext, served in file_types.all_types().items():
        if served == mime:
            return ext.lstrip(".")
    own = file_types.ext_of(name)
    if own in file_types.all_types():
        return own.lstrip(".")
    return (mimetypes.guess_extension(mime) or ".bin").lstrip(".") if mime else "bin"


def _bytes(data: Any) -> Optional[bytes]:
    try:
        return base64.b64decode(str(data or ""), validate=False)
    except (binascii.Error, ValueError):
        return None


def collect(content: Any) -> Tuple[List[str], List[Dict[str, str]], List[Dict[str, Any]]]:
    """(text parts, images for the model, saved media) of a result's content blocks, in order.

    media item: {path, kind image|video|audio|file, mime, name}."""
    from src.constants import TOOL_MEDIA_MAX_ITEMS
    from src.tools.output_spill import save_media
    from src.vault import file_types
    texts: List[str] = []
    images: List[Dict[str, str]] = []
    media: List[Dict[str, Any]] = []
    blocks = list(content or ())
    for block in blocks:
        kind = str(getattr(block, "type", "") or "")
        resource = getattr(block, "resource", None)
        if hasattr(block, "text"):
            texts.append(block.text)
            continue
        if isinstance(getattr(resource, "text", None), str):
            texts.append(resource.text)
            continue
        if kind == "resource_link":
            texts.append(f"[Resource: {getattr(block, 'name', '') or 'file'} {getattr(block, 'uri', '')}]")
            continue
        source = resource if resource is not None else block
        data = getattr(source, "blob", None) or getattr(source, "data", None)
        if not data:
            continue
        mime = str(getattr(source, "mimeType", None) or ("image/png" if kind == "image" else ""))
        if mime.startswith("image/"):
            images.append({"data": data, "mimeType": mime})
        name = os.path.basename(unquote(urlsplit(str(getattr(source, "uri", "") or "")).path))
        what = mime.split("/")[0] if mime.split("/")[0] in ("image", "video", "audio") else "file"
        raw = _bytes(data)
        path = None
        if raw is not None and len(media) < TOOL_MEDIA_MAX_ITEMS:
            path = save_media(raw, _ext(mime, name))
        if path is None:
            texts.append(f"[{what.capitalize()} returned ({mime or 'unknown type'}), not saved to a file]")
            continue
        media.append({"path": path, "kind": file_types.group_of(path) if what != "file" else "file",
                      "mime": mime, "name": name or os.path.basename(path)})
        texts.append(f"[{what.capitalize()} saved: {path}]")
    if media:
        texts.append("(The user sees these on the tool card. To show one in your answer: ![caption](its path).)")
    return texts, images, media
