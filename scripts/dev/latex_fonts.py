#!/usr/bin/env python3
"""Build the fonts the LaTeX export themes bundle (``resources/latex/fonts``).

- Work Sans, Figtree, Fira Code: the app's own woff2 (``static/fonts``) unpacked to TTF with fontTools
  (needs ``fonttools`` + ``brotli``: ``pip install 'fonttools[woff]'``), licences from ``licenses/``.
- TeX Gyre Pagella / Termes / Heros, Latin Modern Math (GUST Font License), Libertinus Serif + Math,
  EB Garamond, Source Sans Pro, Fira Mono (SIL OFL 1.1): OpenType files from a TeX Live install (kpsewhich),
  licence texts from its documentation.

Writes the files named in ``src.documents.latex.themes.FONT_FAMILIES``, ``fonts/licenses/*`` and
``fonts/SOURCES.txt`` (file, source, licence, size, sha256). Commit the results; rerun the thumbnails after.

    python scripts/dev/latex_fonts.py
"""
from __future__ import annotations

import gzip
import hashlib
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from src import constants as C  # noqa: E402
from src.documents.latex.themes import FONT_FAMILIES, FONTS_DIR  # noqa: E402

WOFF2 = {
    "WorkSans-Regular.ttf": "WorkSans-Regular.woff2", "WorkSans-SemiBold.ttf": "WorkSans-SemiBold.woff2",
    "Figtree-SemiBold.ttf": "Figtree-SemiBold.woff2", "Figtree-Bold.ttf": "Figtree-Bold.woff2",
    "FiraCode-Regular.ttf": "FiraCode-Regular.woff2", "FiraCode-SemiBold.ttf": "FiraCode-SemiBold.woff2",
}
# licence file -> candidate sources (first that exists)
LICENCES = {
    "TeXGyre-GUST-FONT-LICENSE.txt": ["/usr/share/texmf/doc/fonts/tex-gyre/GUST-FONT-LICENSE.txt",
                                      "/usr/share/texlive/texmf-dist/doc/fonts/tex-gyre/GUST-FONT-LICENSE.txt"],
    "LatinModern-GUST-FONT-LICENSE.txt": ["/usr/share/texmf/doc/fonts/lm-math/GUST-FONT-LICENSE.txt",
                                          "/usr/share/texlive/texmf-dist/doc/fonts/lm-math/GUST-FONT-LICENSE.txt"],
    "Libertinus-OFL.txt": ["/usr/share/doc/texlive-doc/fonts/libertinus-fonts/OFL.txt.gz",
                           "/usr/share/texlive/texmf-dist/doc/fonts/libertinus-fonts/OFL.txt"],
    "EBGaramond-OFL.txt": ["/usr/share/doc/texlive-doc/fonts/ebgaramond/OFL.txt.gz",
                           "/usr/share/texlive/texmf-dist/doc/fonts/ebgaramond/OFL.txt"],
    "SourceSansPro-OFL.txt": ["/usr/share/doc/texlive-doc/latex/sourcesanspro/LICENSE.txt.gz",
                              "/usr/share/texlive/texmf-dist/doc/latex/sourcesanspro/LICENSE.txt"],
    "FiraMono-OFL.txt": ["/usr/share/doc/texlive-doc/fonts/fira/LICENSE.gz",
                         "/usr/share/texlive/texmf-dist/doc/fonts/fira/LICENSE"],
    "WorkSans-OFL-1.1.txt": [os.path.join(ROOT, "licenses", "WorkSans-OFL-1.1.txt")],
    "Figtree-OFL-1.1.txt": [os.path.join(ROOT, "licenses", "Figtree-OFL-1.1.txt")],
    "FiraCode-OFL-1.1.txt": [os.path.join(ROOT, "licenses", "FiraCode-OFL-1.1.txt")],
}


def _read(path: str) -> bytes:
    with (gzip.open if path.endswith(".gz") else open)(path, "rb") as fh:
        return fh.read()


def _woff2_to_ttf(src: str, dest: str) -> None:
    from fontTools.ttLib import TTFont
    font = TTFont(src)
    font.flavor = None
    font.save(dest)


def main() -> int:
    out = os.path.join(C.LATEX_THEMES_DIR, FONTS_DIR)
    os.makedirs(os.path.join(out, "licenses"), exist_ok=True)
    rows, missing = [], []
    licence_of = {}
    for files, licence in FONT_FAMILIES.values():
        for name in files:
            licence_of[name] = licence
    for name, licence in sorted(licence_of.items()):
        dest = os.path.join(out, name)
        if name in WOFF2:
            src = os.path.join(ROOT, "static", "fonts", WOFF2[name])
            _woff2_to_ttf(src, dest)
            source = f"static/fonts/{WOFF2[name]} (woff2 -> TTF, fontTools)"
        else:
            found = subprocess.run(["kpsewhich", name], capture_output=True, text=True).stdout.strip()
            if not found:
                missing.append(name)
                continue
            shutil.copyfile(found, dest)
            source = found
        data = open(dest, "rb").read()
        rows.append(f"{name}\t{source}\t{licence}\t{len(data)}\t{hashlib.sha256(data).hexdigest()}")
    for licence, candidates in LICENCES.items():
        src = next((c for c in candidates if os.path.isfile(c)), None)
        if src is None:
            missing.append(licence)
            continue
        with open(os.path.join(out, "licenses", licence), "wb") as fh:
            fh.write(_read(src))
    with open(os.path.join(out, "SOURCES.txt"), "w", encoding="utf-8") as fh:
        fh.write("# Fonts bundled with the LaTeX export themes (scripts/dev/latex_fonts.py)\n"
                 "# file\tsource\tlicence (fonts/licenses)\tbytes\tsha256\n" + "\n".join(rows) + "\n")
    total = sum(int(r.split("\t")[3]) for r in rows)
    print(f"{len(rows)} fonts, {total / 1e6:.1f} MB")
    if missing:
        print("missing: " + ", ".join(missing), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
