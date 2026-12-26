#!/usr/bin/env python3
"""Check Word / PDF exports keep pictures via real LibreOffice.

    docker exec outis python scripts/dev/check_export_images.py

Exit 0: DOCX has 2 pictures at right ratios, PDF >= 2 images; 1 otherwise;
2 when LibreOffice missing.
"""
from __future__ import annotations

import asyncio
import base64
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _photo(size, color) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(im)
    draw.ellipse((size[0] // 4, size[1] // 4, size[0] * 3 // 4, size[1] * 3 // 4), fill=(255, 255, 255))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def _uri(data: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(data).decode()


SAMPLE = (
    "<h1>Export image check</h1><p>Paragraph before the photo.</p>"
    '<figure class="richtext-image"><img class="richtext-image richtext-image-size-60 richtext-image-align-center" '
    'src="{wide}" alt="wide photo"><figcaption class="richtext-image-caption">Caption under the wide photo</figcaption>'
    '</figure><p>Inline <img src="{tall}" alt="tall photo"> photo in a sentence.</p><p>The end.</p>'
)


def _docx_report(label: str, docx: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(docx)) as z:
        names = z.namelist()
        doc = z.read("word/document.xml").decode("utf-8", "replace")
        rels = z.read("word/_rels/document.xml.rels").decode("utf-8", "replace") \
            if "word/_rels/document.xml.rels" in names else ""
    media = [n for n in names if n.startswith("word/media/")]
    extents = [(int(a), int(b)) for a, b in re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', doc)]
    external = len(re.findall(r'TargetMode="External"', rels))
    linked = len(re.findall(r"r:link=", doc))
    print(f"[{label}] media parts: {len(media)} {media}")
    print(f"[{label}] drawings: {len(extents)}  ratios w:h = {[round(a / b, 3) for a, b in extents]}")
    print(f"[{label}] linked (not embedded) pictures: {linked}, external relationships: {external}")
    return {"media": len(media), "extents": extents}


def _pdf_report(pdf: bytes) -> int:
    try:
        from pypdf import PdfReader
    except Exception:
        print("[pdf] pypdf missing; size only:", len(pdf))
        return -1
    try:
        reader = PdfReader(io.BytesIO(pdf))
    except Exception as exc:
        print("[pdf] unreadable PDF:", exc)
        return 0
    total = 0
    for i, page in enumerate(reader.pages, start=1):
        n = 0
        try:
            n = len(page.images)
        except Exception:
            res = page.get("/Resources") or {}
            xo = res.get("/XObject") or {}
            n = sum(1 for k in xo if xo[k].get_object().get("/Subtype") == "/Image")
        total += n
        print(f"[pdf] page {i}: {n} image XObject(s)")
    print(f"[pdf] pages: {len(reader.pages)}, image XObjects: {total}")
    return total


async def main() -> int:
    from src.documents import docx_export, office_convert
    from src.documents.extras import embed_export_images, pdf_html_document
    soffice = office_convert.find_soffice()
    if not soffice:
        print("LibreOffice (soffice) not found on PATH")
        return 2
    try:
        ver = subprocess.run([soffice, "--version"], capture_output=True, text=True, timeout=60).stdout.strip()
    except Exception as exc:
        ver = f"? ({exc})"
    print("soffice:", soffice, "|", ver)
    print("bubblewrap used:", bool(office_convert._bwrap_prefix(Path(ROOT))))

    wide, tall = _photo((800, 500), (40, 90, 160)), _photo((300, 500), (160, 60, 40))
    body = embed_export_images(None, SAMPLE.format(wide=_uri(wide), tall=_uri(tall)))
    html_doc = pdf_html_document("Export image check", body, page_size="A4", margin_mm=20,
                                 orientation="portrait")
    print("export HTML: <img> tags with data: URIs:", len(re.findall(r'<img[^>]+src="data:', html_doc)))

    try:
        old = await office_convert.convert_bytes(html_doc.encode(), ".html", "docx:MS Word 2007 XML",
                                                 stem="document", infilter="HTML (StarWriter)")
        _docx_report("old path: LibreOffice HTML import", old)
    except office_convert.OfficeConvertError as exc:
        print("[old path] conversion failed:", exc)

    ok = True
    try:
        docx = await docx_export.html_to_docx("Export image check", body, page_size="A4", margin_mm=20,
                                              orientation="portrait")
    except Exception as exc:
        print("FAIL: native DOCX writer failed:", exc)
        return 1
    rep = _docx_report("export docx", docx)
    want = [800 / 500, 300 / 500]
    got = [a / b for a, b in rep["extents"]]
    if rep["media"] != 2 or len(got) != 2 or any(abs(g - w) > 0.01 for g, w in zip(got, want)):
        print(f"FAIL: export DOCX should hold 2 pictures with ratios {[round(w, 3) for w in want]}")
        ok = False
    try:
        pdf = await docx_export.docx_to_pdf(docx)
    except office_convert.OfficeConvertError as exc:
        print("FAIL: DOCX -> PDF conversion failed:", exc)
        return 1
    images = _pdf_report(pdf)
    if 0 <= images < 2:
        print("FAIL: the PDF should show 2 images")
        ok = False
    print("RESULT:", "OK" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
