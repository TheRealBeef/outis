"""Zip entry safety shared by data import and the wiki archive listing."""
from __future__ import annotations

import re
import zipfile

CHUNK = 1024 * 1024
_ENTRY_RE = re.compile(r"^[^\x00-\x1f]+$")


def safe_name(name: str) -> bool:
    if not name or len(name) > 1024 or name.startswith("/") or "\\" in name or "\x00" in name:
        return False
    parts = name.split("/")
    if parts[0].endswith(":"):
        return False
    return all(p not in ("", ".", "..") for p in (parts[:-1] if name.endswith("/") else parts)) \
        and bool(_ENTRY_RE.match(name.replace("/", "")))


def bomb_entry(info: zipfile.ZipInfo) -> bool:
    """Zip-bomb ratio check (``DATA_IMPORT_MAX_RATIO`` per entry over 1 MiB)."""
    from src.constants import DATA_IMPORT_MAX_RATIO
    return bool(info.file_size > CHUNK and info.compress_size
                and info.file_size / info.compress_size > DATA_IMPORT_MAX_RATIO)
