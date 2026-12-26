#!/usr/bin/env python3
"""first-page thumbnails of every LaTeX export theme x variation for the export dialog.

Compiles the sample document / report (tests/helpers/latex_samples.py) with local TeX (XeLaTeX, latexmk,
the same script the sandbox job runs) and writes ``LATEX_THUMBS_DIR/<kind>-<theme>-<variation>.png``
(``LATEX_THUMB_WIDTH`` px wide, palette PNG). Needs TeX Live and pdftoppm on this machine; commit the images.

    python scripts/dev/latex_thumbnails.py            # all
    python scripts/dev/latex_thumbnails.py --only memo
"""
from __future__ import annotations

import argparse
import asyncio
import io
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from src import constants as C  # noqa: E402
from src.documents.latex import export, job, themes  # noqa: E402
from tests.helpers import latex_samples  # noqa: E402


def first_page_png(pdf: bytes, width: int) -> bytes:
    from PIL import Image
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "doc.pdf")
        with open(path, "wb") as fh:
            fh.write(pdf)
        subprocess.run(["pdftoppm", "-f", "1", "-l", "1", "-r", "110", "-png", path, os.path.join(d, "p")],
                       check=True, capture_output=True)
        page = next(os.path.join(d, n) for n in sorted(os.listdir(d)) if n.startswith("p") and n.endswith(".png"))
        with Image.open(page) as im:
            im = im.convert("RGB")
            h = round(im.height * width / im.width)
            small = im.resize((width, h), Image.LANCZOS)
            buf = io.BytesIO()
            small.quantize(colors=96, method=Image.MEDIANCUT).save(buf, "PNG", optimize=True)
            return buf.getvalue()


def build(kind: str, theme: str, variation: str):
    if kind == "report":
        exp = export.build_tree("Report", latex_samples.report_html(), cover=latex_samples.REPORT_COVER,
                                theme=theme, variation=variation)
    else:
        exp = export.build_tree("Document", latex_samples.document_html(), theme=theme, variation=variation)
    pdf, log = asyncio.run(job.compile_files(exp.files, local=True))
    if not pdf:
        return kind, theme, variation, None, log
    return kind, theme, variation, first_page_png(pdf, C.LATEX_THUMB_WIDTH), ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="substring of <kind>-<theme>-<variation>")
    ap.add_argument("--jobs", type=int, default=6)
    args = ap.parse_args()
    if not job.local_tex_available() or not shutil.which("pdftoppm"):
        print("needs latex, xelatex, latexmk, dvisvgm and pdftoppm", file=sys.stderr)
        return 2
    os.makedirs(C.LATEX_THUMBS_DIR, exist_ok=True)
    todo = [(k, t, v) for k in C.LATEX_KINDS for t in themes.KIND_THEMES[k] for v in themes.VARIATIONS
            if args.only in f"{k}-{t}-{v}"]
    failed = 0
    with ThreadPoolExecutor(args.jobs) as ex:
        for kind, theme, variation, png, log in ex.map(lambda a: build(*a), todo):
            name = themes.thumb_name(kind, theme, variation)
            if png is None:
                failed += 1
                print(f"FAILED {name}\n{log}", file=sys.stderr)
                continue
            with open(os.path.join(C.LATEX_THUMBS_DIR, name), "wb") as fh:
                fh.write(png)
            print(f"{name} {len(png) // 1024} KB")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
