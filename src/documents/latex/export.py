"""The "LaTeX (.tex + PDF)" export. ``build_tree`` turns export HTML into a LaTeX tree that compiles anywhere
with XeLaTeX (main.tex, the theme's class + shared files, latexmkrc, images/); ``export_zip`` compiles it in
the sandbox (``job.compile_files``) and zips tree + PDF. Without a sandbox, or when TeX fails, the zip still
holds the sources (plus the build log on a failure) and ``pdf`` says why."""
from __future__ import annotations

import io
import logging
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional

from src import constants as C
from src.documents.latex import job, themes
from src.documents.latex.convert import convert, esc

logger = logging.getLogger(__name__)

PDF_OK, PDF_NO_SANDBOX, PDF_FAILED = "ok", "no_sandbox", "failed"
README = """This folder holds a LaTeX export from Outis.

Build: latexmk        (uses latexmkrc: XeLaTeX, no shell escape)
   or: xelatex main.tex  (run twice for the contents and page count)

Theme: {theme} ({variation}), class file {cls}. Needs a TeX Live 2022 or newer with fontspec, unicode-math,
tcolorbox, tabularray, titlesec, fancyhdr, lastpage, fvextra and marginnote. A missing font file falls back to
TeX Gyre / Latin Modern.
The fonts this theme uses are in fonts/ (licences in fonts/licenses: SIL OFL 1.1 and the GUST Font License), so
this folder typesets the same PDF on any machine.
"""


@dataclass
class Export:
    files: Dict[str, bytes]
    theme: str
    variation: str
    kind: str


def _date_label(when: Optional[datetime] = None) -> str:
    try:
        from core.timefmt import label_date_short
        return label_date_short(when or datetime.now(timezone.utc), year=True)
    except Exception:
        d = when or datetime.now(timezone.utc)
        return f"{d.day} {d:%b %Y}"


def build_tree(title: str, body_html: str, *, cover: Optional[Dict[str, str]] = None,
               theme: Optional[str] = None, variation: Optional[str] = None, accent: Optional[str] = None,
               ink: Optional[str] = None, paper: str = "a4", when: Optional[datetime] = None) -> Export:
    """LaTeX tree for one document. ``cover`` given = research report (kind report)."""
    research = cover is not None
    kind = themes.kind_of(research)
    theme, variation = themes.resolve(kind, theme, variation)
    res = convert(body_html, research=research, drop_title=research)
    doc_title = " ".join(str((cover or {}).get("title") or res.title or title or "Document").split())
    date = _date_label(when)
    head = [themes.class_line(kind, theme, variation, accent=accent, ink=ink, paper=paper),
            f"\\title{{{esc(doc_title)}}}", f"\\date{{{esc(date)}}}",
            f"\\outisshorttitle{{{esc(_short(doc_title))}}}"]
    if research:
        head += ["\\outiskicker{Research report}",
                 f"\\outissubtitle{{{esc(_clean(cover.get('subtitle')))}}}",
                 f"\\outismeta{{{esc(_clean(cover.get('meta')))}}}",
                 f"\\outischoice{{{esc(_clean(cover.get('choice')))}}}",
                 f"\\outiscontents{{{1 if res.sections >= 3 else 0}}}"]
    lines = head + ["\\begin{document}", "\\outismaketitle", "", res.body.rstrip()]
    if res.refs:
        widest = str(len(res.refs))
        lines += ["", f"\\begin{{outisrefs}}{{{widest}}}"]
        for key, ref_title, url, detail in res.refs:
            lines.append(f"\\outisref{{{key}}}{{{esc(ref_title)}}}{{{_url_arg(url)}}}{{{esc(detail)}}}")
        lines.append("\\end{outisrefs}")
    if research:
        about = []
        if _clean(cover.get("subtitle")):
            about.append(f"\\textbf{{Question.}} {esc(_clean(cover.get('subtitle')))}\\par")
        if _clean(cover.get("meta")):
            about.append(f"\\textbf{{Draft.}} {esc(_clean(cover.get('meta')))}\\par")
        if _clean(cover.get("choice")):
            about.append(f"\\textbf{{Choices.}} {esc(_clean(cover.get('choice')))}\\par")
        about.append(f"\\textbf{{Exported.}} {esc(date)}, from the Outis research window; "
                     f"{len(res.refs)} sources in the list above.\\par")
        lines += ["", "\\begin{outisabout}", *about, "\\end{outisabout}"]
    lines += ["\\end{document}", ""]
    files: Dict[str, bytes] = {"main.tex": "\n".join(lines).encode("utf-8"),
                               "latexmkrc": job.LATEXMKRC.encode("utf-8")}
    files.update(themes.theme_files(theme))
    files.update(themes.font_files(theme, variation))
    files.update(res.images)
    files["README.txt"] = README.format(theme=theme, variation=themes.variation_label(theme, variation),
                                        cls=f"outis-{theme}.cls").encode("utf-8")
    return Export(files=files, theme=theme, variation=variation, kind=kind)


def source_html(doc, images) -> str:
    """Export HTML of a stored document for the converter (not sanitised: the converter escapes all text and
    keeps only data-URI images and http(s) / mailto links). ``images`` inlines images as data URIs."""
    import html as _html
    from src.documents.comments import _RICH_LANGS
    lang = (getattr(doc, "language", "") or "").lower()
    content = getattr(doc, "current_content", "") or ""
    if lang in _RICH_LANGS:
        return images(content)
    if lang == "markdown":
        import markdown as _md
        from src.documents.latex.mathsrc import protect_markdown
        md_text, restore = protect_markdown(content)
        return images(restore(_md.markdown(md_text, extensions=["extra", "sane_lists"])))
    return f"<pre>{_html.escape(content)}</pre>"


def _clean(v) -> str:
    return " ".join(str(v or "").split())


def _short(title: str) -> str:
    return title if len(title) <= 60 else title[:57].rstrip() + "..."


def _url_arg(url: str) -> str:
    from src.documents.latex.convert import esc_url
    return esc_url(url) if url else ""


async def export_zip(exp: Export, stem: str, *, compile_pdf: bool = True) -> Dict[str, object]:
    """{data: zip bytes, pdf: ok | no_sandbox | failed, log}. The PDF sits beside the sources as <stem>.pdf."""
    pdf: Optional[bytes] = None
    state, log = PDF_NO_SANDBOX, ""
    if compile_pdf and job.sandbox_ready():
        try:
            pdf, log = await job.compile_files(exp.files)
            state = PDF_OK if pdf else PDF_FAILED
        except job.NoSandbox:
            state = PDF_NO_SANDBOX
        except job.LatexError as exc:
            state, log = PDF_FAILED, str(exc)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in sorted(exp.files.items()):
            zf.writestr(f"{stem}/{name}", data)
        if pdf:
            zf.writestr(f"{stem}/{stem}.pdf", pdf)
        elif state == PDF_FAILED and log:
            zf.writestr(f"{stem}/build-errors.txt", log)
    return {"data": buf.getvalue(), "pdf": state, "log": log}


def pdf_note(state: str) -> str:
    return {PDF_OK: "typeset PDF included",
            PDF_NO_SANDBOX: "no PDF: " + C.LATEX_NO_SANDBOX,
            PDF_FAILED: "no PDF: TeX stopped with an error (build-errors.txt in the zip)"}.get(state, "")
