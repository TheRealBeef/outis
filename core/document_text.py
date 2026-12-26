"""Reader-visible text of stored document content (search index, previews)."""
from __future__ import annotations

import html as _html
import re
from typing import Optional

_COMMENT_RE = re.compile(r"<!--.*?(?:-->|\Z)", re.S)
_BLOCK_TAG_RE = re.compile(
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|td|th|table|thead|tbody|tfoot|caption|blockquote|pre|hr"
    r"|section|article|header|footer|figure|figcaption|dl|dt|dd|details|summary)\b[^>]{0,2000}>",
    re.I)
_TAG_RE = re.compile(r"<[^>]{0,2000}>")
_SPACE_RE = re.compile(r"[ \t\r\f\v]+")


def visible_text(content: Optional[str]) -> str:
    """Reader-visible text: no markers / comments / tags, entities decoded, spaces collapsed."""
    text = _COMMENT_RE.sub(" ", content or "")
    text = _BLOCK_TAG_RE.sub(" ", text)
    text = _TAG_RE.sub("", text)
    text = _html.unescape(text)
    text = _SPACE_RE.sub(" ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()
