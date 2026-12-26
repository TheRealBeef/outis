"""Fonts, text measurement, wrapping, truncation. Measures with same font files as PNG/SVG output. Word wrap,
char break for long words, ellipsis on line budget.
"""
from __future__ import annotations

import os
from contextvars import ContextVar
from typing import Dict, List, Optional, Sequence, Tuple

ELLIPSIS = "…"

_FONT_FILES: Dict[str, Dict[int, Tuple[str, ...]]] = {
    "mono": {
        300: ("FiraCode-Light.woff2", "DejaVuSansMono.ttf"),
        400: ("FiraCode-Regular.woff2", "DejaVuSansMono.ttf"),
        600: ("FiraCode-SemiBold.woff2", "DejaVuSansMono-Bold.ttf"),
    },
    "sans": {
        400: ("Inter-Regular.woff2", "DejaVuSans.ttf"),
        500: ("Inter-Medium.woff2", "DejaVuSans.ttf"),
        600: ("Inter-SemiBold.woff2", "DejaVuSans-Bold.ttf"),
    },
    "worksans": {
        400: ("WorkSans-Regular.woff2", "DejaVuSans.ttf"),
        500: ("WorkSans-Medium.woff2", "DejaVuSans.ttf"),
        600: ("WorkSans-SemiBold.woff2", "DejaVuSans-Bold.ttf"),
        700: ("WorkSans-Bold.woff2", "DejaVuSans-Bold.ttf"),
    },
    "figtree": {
        600: ("Figtree-SemiBold.woff2", "DejaVuSans-Bold.ttf"),
        700: ("Figtree-Bold.woff2", "DejaVuSans-Bold.ttf"),
        800: ("Figtree-ExtraBold.woff2", "DejaVuSans-Bold.ttf"),
    },
    "opendyslexic": {
        400: ("OpenDyslexic-Regular.woff2", "DejaVuSans.ttf"),
        700: ("OpenDyslexic-Bold.woff2", "DejaVuSans-Bold.ttf"),
    },
    "serif": {
        400: ("DejaVuSerif.ttf", "DejaVuSans.ttf"),
        700: ("DejaVuSerif-Bold.ttf", "DejaVuSans-Bold.ttf"),
    },
}
CSS_FAMILY = {"mono": "'Fira Code', 'DejaVu Sans Mono', monospace",
              "sans": "Inter, 'DejaVu Sans', Arial, sans-serif",
              "worksans": "'Work Sans', 'DejaVu Sans', Arial, sans-serif",
              "figtree": "Figtree, 'Work Sans', 'DejaVu Sans', Arial, sans-serif",
              "opendyslexic": "OpenDyslexic, 'DejaVu Sans', Arial, sans-serif",
              "serif": "'DejaVu Serif', Georgia, serif"}
SVG_FONT_NAME = {"mono": "Fira Code", "sans": "Inter", "worksans": "Work Sans", "figtree": "Figtree",
                 "opendyslexic": "OpenDyslexic", "serif": "DejaVu Serif"}
FAMILY_LABELS = {"worksans": "Work Sans", "figtree": "Figtree", "sans": "Inter", "opendyslexic": "OpenDyslexic",
                 "serif": "Serif (DejaVu)", "mono": "Monospace (Fira Code)"}
HEADING = {"worksans": ("figtree", 800)}
FAMILY_ALIASES = {"monospace": "mono", "fira_code": "mono", "firacode": "mono", "code": "mono", "inter": "sans",
                  "work_sans": "worksans", "open_dyslexic": "opendyslexic", "dyslexic": "opendyslexic"}


HEADING_OVER: ContextVar[Optional[Dict[str, Tuple[str, int]]]] = ContextVar("visual_heading_over", default=None)


def heading(family: str) -> Tuple[str, int]:
    """(family, weight) for headings drawn with body ``family``."""
    over = HEADING_OVER.get()
    if over and family in over:
        return over[family]
    return HEADING.get(family, (family, 700))


FONT_DIRS: List[str] = []

_FONT_CACHE: Dict[Tuple[str, int, int], object] = {}
_PATH_CACHE: Dict[Tuple[str, int], Optional[str]] = {}
_MEASURE_SIZE = 100


def _dirs() -> List[str]:
    if FONT_DIRS:
        return list(FONT_DIRS)
    try:
        from src.constants import STATIC_DIR
        static_fonts = os.path.join(STATIC_DIR, "fonts")
    except Exception:
        static_fonts = ""
    return [d for d in (static_fonts, "/usr/share/fonts/truetype/dejavu") if d]


def norm_weight(family: str, weight: int) -> int:
    weights = sorted(_FONT_FILES.get(family, _FONT_FILES["mono"]))
    return min(weights, key=lambda w: (abs(w - int(weight or 400)), -w))


def font_path(family: str, weight: int) -> Optional[str]:
    family = family if family in _FONT_FILES else "mono"
    weight = norm_weight(family, weight)
    key = (family, weight)
    if key in _PATH_CACHE and not FONT_DIRS:
        return _PATH_CACHE[key]
    found = None
    for name in _FONT_FILES[family][weight]:
        for d in _dirs():
            path = os.path.join(d, name)
            if os.path.isfile(path):
                found = path
                break
        if found:
            break
    _PATH_CACHE[key] = found
    return found


def font(family: str, weight: int, size: float):
    """Pillow font (truetype if available, else default)."""
    from PIL import ImageFont
    px = max(1, int(round(size)))
    weight = norm_weight(family, weight)
    key = (family, weight, px)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    path = font_path(family, weight)
    found = None
    if path:
        try:
            found = ImageFont.truetype(path, px)
        except Exception:
            found = None
    if found is None:
        try:
            found = ImageFont.load_default(size=px)
        except TypeError:
            found = ImageFont.load_default()
    _FONT_CACHE[key] = found
    return found


def measure(text: str, size: float, weight: int = 400, family: str = "mono") -> float:
    """Advance width in px at ``size``."""
    if not text:
        return 0.0
    f = font(family, weight, _MEASURE_SIZE)
    try:
        return float(f.getlength(text)) * float(size) / _MEASURE_SIZE
    except Exception:
        return len(text) * float(size) * 0.6


def clean(value: object, limit: int = 2000) -> str:
    """One-line display text: whitespace collapsed, control chars dropped."""
    text = "" if value is None else str(value)
    text = "".join(ch if ch.isprintable() or ch in " \t\n" else " " for ch in text)
    return " ".join(text.split())[:limit]


def truncate(text: str, max_width: float, size: float, weight: int = 400, family: str = "mono") -> str:
    """Cut to ``max_width`` with ellipsis."""
    if measure(text, size, weight, family) <= max_width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + ELLIPSIS, size, weight, family) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo].rstrip() + ELLIPSIS) if lo > 0 else ""


def _break_word(word: str, max_width: float, size: float, weight: int, family: str) -> List[str]:
    parts, cur = [], ""
    for ch in word:
        if cur and measure(cur + ch, size, weight, family) > max_width:
            parts.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        parts.append(cur)
    return parts


def wrap(text: str, max_width: float, size: float, weight: int = 400, family: str = "mono",
         max_lines: int = 0) -> List[str]:
    """Greedy word wrap; ``max_lines`` ends last line in ellipsis."""
    text = clean(text)
    if not text:
        return []
    max_width = max(float(max_width), size)
    lines: List[str] = []
    cur = ""
    for word in text.split(" "):
        candidate = f"{cur} {word}" if cur else word
        if measure(candidate, size, weight, family) <= max_width:
            cur = candidate
            continue
        if cur:
            lines.append(cur)
            cur = ""
        if measure(word, size, weight, family) <= max_width:
            cur = word
        else:
            pieces = _break_word(word, max_width, size, weight, family)
            lines.extend(pieces[:-1])
            cur = pieces[-1] if pieces else ""
    if cur:
        lines.append(cur)
    if max_lines and len(lines) > max_lines:
        rest = " ".join(lines[max_lines - 1:])
        lines = lines[:max_lines - 1] + [truncate(rest, max_width, size, weight, family)]
    return lines


def fit(text: str, max_width: float, max_lines: int, sizes: Sequence[float], weight: int = 400,
        family: str = "mono") -> Tuple[float, List[str]]:
    """Largest size from ``sizes`` (descending) fitting ``max_lines``; smallest truncates."""
    sizes = list(sizes) or [16]
    for size in sizes:
        lines = wrap(text, max_width, size, weight, family)
        if len(lines) <= max_lines:
            return size, lines
    size = sizes[-1]
    return size, wrap(text, max_width, size, weight, family, max_lines=max_lines)


def line_height(size: float, ratio: float = 1.4) -> float:
    return round(size * ratio)


def block_height(lines: int, size: float, ratio: float = 1.4) -> float:
    """Height of ``lines`` lines of text at ``size``."""
    if lines <= 0:
        return 0.0
    return line_height(size, ratio) * lines


def ascent(size: float) -> float:
    """Baseline offset from line top (shared approximation)."""
    return round(size * 1.05)
