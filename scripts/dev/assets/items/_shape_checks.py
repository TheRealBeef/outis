"""front-box, patch-outside and dark-rim shape checks over saved packs.

The checks themselves moved into the tooling at the pilot-3 review (``src/gallery/visuals/asset_shape.py``):
``asset_sheet.issues`` / ``check_sheet`` / ``recheck`` now carry them (``shape: ...`` lines and a "Shape check"
row). This module stays as the CLI and as a drop-in for builders that still import ``check_sheet`` from here.

"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), *[".."] * 4))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src import constants as C  # noqa: E402
from src.gallery.visuals.asset_shape import measure, overlay_tile, overlay_tiles, shape_checks  # noqa: E402,F401


def overlay_row(got: List[Tuple[str, Dict[str, Any]]], flags: List[str], width: int = 1600):
    """The "Shape check" row + its flag lines, as one RGB image ``width`` wide (CLI --out)."""
    import textwrap
    from PIL import Image, ImageDraw
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals.asset_shape import SHAPE_ROW
    row = SH._row(SHAPE_ROW, overlay_tiles(got), C.ASSET_SHEET_LIGHT, 1.0, False, 260, width)
    lines = ["Shape check: all clear" if not flags else f"Shape check: {len(flags)} to look at"]
    lines += ["- " + x for x in flags]
    wrapped = [w for ln in lines for w in (textwrap.wrap(ln, 150, subsequent_indent="  ") or [""])]
    foot = Image.new("RGB", (width, 16 * len(wrapped) + 20), C.ASSET_SHEET_LIGHT)
    ImageDraw.Draw(foot).multiline_text((12, 8), "\n".join(wrapped), fill="#1e1a16" if not flags else "#7a2a10",
                                        font=SH._font(13), spacing=3)
    out = Image.new("RGB", (width, row.height + foot.height), C.ASSET_SHEET_LIGHT)
    out.paste(row, (0, 0))
    out.paste(foot, (0, row.height))
    return out


def check_sheet(raw: Dict[str, Any], *, width: int = 1600) -> Tuple[Any, List[str]]:
    """``asset_sheet.check_sheet`` (it now has the shape row and flags itself)."""
    from src.gallery.visuals import asset_sheet as SH
    return SH.check_sheet(raw, width=width)


def _packs(style: str = "", item: str = "") -> List[Tuple[str, Dict[str, Any]]]:
    out = []
    base = C.ASSET_PACKS_DIR
    for st in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        if st not in C.ASSET_STYLES or (style and st != style) or not os.path.isdir(os.path.join(base, st)):
            continue
        for group in sorted(os.listdir(os.path.join(base, st))):
            gp = os.path.join(base, st, group)
            for fn in sorted(os.listdir(gp)) if os.path.isdir(gp) else []:
                if fn.endswith(".json") and (not item or fn[:-5] == item):
                    try:
                        with open(os.path.join(gp, fn), encoding="utf-8") as fh:
                            raw = json.load(fh)
                    except (OSError, ValueError):
                        continue
                    if isinstance(raw, dict):
                        out.append((f"{st}/{fn[:-5]}", raw))
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="front-box + patch-outside shape checks of saved pack items")
    ap.add_argument("--style", default="")
    ap.add_argument("--item", default="")
    ap.add_argument("--out", default="", help="write <style>-<item>-shape.png overlay rows here")
    a = ap.parse_args(argv)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
    n = 0
    for name, raw in _packs(a.style, a.item):
        flags, got = shape_checks(raw)
        n += len(flags)
        print(f"{name}: " + ("clear" if not flags else f"{len(flags)}"))
        for f in flags:
            print("  -", f)
        if a.out and got:
            overlay_row(got, flags).save(os.path.join(a.out, name.replace("/", "-") + "-shape.png"))
    print("shape checks:", n, "flags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
