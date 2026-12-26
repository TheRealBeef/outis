"""The shared LaTeX job. TeX runs only in the sandbox container (TeX Live, dvisvgm, latexmk are in the sandbox
image), over the same SSH transport as video renders (``remote_shell.run_remote``, ``raw``, no venv). The
app writes the inputs into a job folder under the default workspace root (``LATEX_JOBS_FOLDER``), builds
every command line itself (``shlex``-quoted words, never agent or user text) and reads the outputs back.

Two jobs:
- ``equations(items)``: [(tex, display)] -> SVG + box sizes, one ``latex`` + ``dvisvgm`` run for the batch,
  cached by content hash under ``LATEX_CACHE_DIR``. An equation that fails stays source (None).
- ``compile_folder(folder)``: a prepared LaTeX tree (main.tex, theme files, latexmkrc, images) -> main.pdf
  with ``latexmk`` (XeLaTeX).

Every run: ``-no-shell-escape``, ``openin_any=p`` / ``openout_any=p`` (TeX reads and writes only inside the job
folder), ``timeout``. ``run_local`` runs the same script with local TeX for the thumbnail script and tests;
the app never uses it."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src import constants as C

logger = logging.getLogger(__name__)

EQ_VERSION = "2"
TEX_ENV = "export openin_any=p openout_any=p shell_escape=f max_print_line=1000"
LOG_FILE = "build.log"
_EQ_LINE = re.compile(r"^OUTISEQ (\d+) ([\d.]+)pt ([\d.]+)pt ([\d.]+)pt\s*$", re.M)
_ERR_LINE = re.compile(r"^\./eqs\.tex:(\d+):", re.M)
_FORBIDDEN = re.compile(
    r"\\(?:input|include|openin|openout|read|write|immediate|special|catcode|csname|def|edef|gdef|xdef|let|"
    r"futurelet|shipout|newcommand|renewcommand|providecommand|DeclareMathOperator|makeatletter|usepackage|"
    r"documentclass|begin\s*\{\s*document|end\s*\{\s*document|output|everypar|everymath|everydisplay|"
    r"afterassignment|aftergroup|lowercase|uppercase|scantokens|endinput|jobname|loop|uccode|lccode|"
    r"mathcode|delcode|sfcode|font|batchmode|nonstopmode|errorstopmode|scrollmode|tracing\w*|pdf\w+|"
    r"directlua|ExplSyntaxOn|outis\w*|"
    r"includegraphics|graphicspath|XeTeX\w*|href|url|nolinkurl|hyperref|hyperlink|hypertarget|IfFileExists|"
    r"InputIfFileExists|lstinputlisting|verbatiminput|VerbatimInput|import|subimport|addbibresource|"
    r"bibliography|fontspec|set\w*font|new\w*fontfamily|newenvironment|renewenvironment|NewDocumentCommand|"
    r"RenewDocumentCommand|DeclareDocumentCommand|DeclareRobustCommand|ProvideDocumentCommand|"
    r"NewExpandableDocumentCommand|luaexec|luadirect|openin\w*|openout\w*)(?![A-Za-z])")
_ENV_MAP = (("align*", "aligned"), ("align", "aligned"), ("gather*", "gathered"), ("gather", "gathered"),
            ("multline*", "gathered"), ("multline", "gathered"), ("eqnarray*", "aligned"), ("eqnarray", "aligned"))


class LatexError(Exception):
    pass


class NoSandbox(LatexError):
    def __init__(self):
        super().__init__(C.LATEX_NO_SANDBOX)


# ── transport (tests replace these) ───────────────────────────────────────

async def run_remote(script: str, *, timeout: int) -> dict:
    from src.sandbox import remote_shell
    return await remote_shell.run_remote(script, tool="bash", timeout=timeout, raw=True, pyenv=False)


def sandbox_ready() -> bool:
    try:
        from src.sandbox import remote_shell
        return bool(remote_shell.remote_target())
    except Exception:
        return False


def sandbox_dir(path: Path) -> str:
    from src.sandbox.remote_shell import sandbox_path
    sp = sandbox_path(str(path))
    if not sp:
        raise LatexError("The LaTeX job folder is not inside the shared workspace, so the sandbox can't see it.")
    return sp


def jobs_root() -> Path:
    from src.workspace.files import default_root_path
    base = default_root_path()
    if not base:
        raise LatexError("No shared workspace for LaTeX jobs.")
    return Path(base) / C.LATEX_JOBS_FOLDER


def _share(paths: Sequence[Path]) -> None:
    try:
        from src.workspace.files import default_root_path, share_agent_written
        share_agent_written([str(p) for p in paths], ws=default_root_path())
    except Exception:
        logger.debug("latex: share failed", exc_info=True)


def new_job_dir() -> Path:
    root = jobs_root()
    _prune_jobs(root)
    d = root / uuid.uuid4().hex[:12]
    d.mkdir(parents=True, exist_ok=False)
    return d


def _prune_jobs(root: Path) -> None:
    if not root.is_dir():
        return
    cut = time.time() - C.LATEX_JOB_KEEP_SECONDS
    for p in root.iterdir():
        try:
            if p.is_dir() and not p.is_symlink() and p.stat().st_mtime < cut:
                shutil.rmtree(p, ignore_errors=True)
        except OSError:
            pass


# ── scripts (app-built) ───────────────────────────────────────────────────

def _timed(seconds: int, argv: List[str]) -> str:
    return f"timeout -k 5 {int(seconds)} " + shlex.join(argv)


def equations_script(folder: str, *, timeout: int = C.LATEX_EQ_TIMEOUT_SECONDS) -> str:
    """Bash for an equation batch: latex (DVI) then dvisvgm, one SVG per page (``eq-<n>.svg``)."""
    latex = ["latex", "-no-shell-escape", "-interaction=nonstopmode", "-file-line-error", "eqs.tex"]
    svg = ["dvisvgm", "--no-fonts", "--bbox=papersize", "--page=1-", "--precision=3", "--output=eq-%p.svg",
           "eqs.dvi"]
    return (f"cd {shlex.quote(folder)} || exit 1\numask 0002\n{TEX_ENV}\n"
            f"{_timed(timeout, latex)} > {LOG_FILE} 2>&1\n"
            f"test -s eqs.dvi || exit 3\n"
            f"{_timed(timeout, svg)} >> {LOG_FILE} 2>&1\n")


def compile_script(folder: str, *, timeout: int = C.LATEX_DOC_TIMEOUT_SECONDS) -> str:
    """Bash for a document: latexmk with the bundle's own latexmkrc only (``-norc -r``), XeLaTeX."""
    argv = ["latexmk", "-norc", "-r", "latexmkrc", "-xelatex", "-interaction=nonstopmode", "-halt-on-error",
            "-file-line-error", "main.tex"]
    return (f"cd {shlex.quote(folder)} || exit 1\numask 0002\n{TEX_ENV}\n"
            f"{_timed(timeout, argv)} > {LOG_FILE} 2>&1\n")


LATEXMKRC = """# latexmk settings for this export: XeLaTeX, no shell escape. Run: latexmk
$pdf_mode = 5;
$xelatex = 'xelatex -no-shell-escape -interaction=nonstopmode -file-line-error %O %S';
$bibtex_use = 0;
@default_files = ('main.tex');
"""


async def _run(folder: Path, script: str, timeout: int) -> Dict[str, Any]:
    res = await run_remote(script, timeout=timeout + 30)
    return res if isinstance(res, dict) else {"exit_code": 1, "output": str(res)}


def run_local(folder: Path, script: str, timeout: int) -> Dict[str, Any]:
    """Same script with local TeX (thumbnail script, tests). Not used by the app."""
    try:
        p = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=timeout + 30, check=False)
    except subprocess.TimeoutExpired:
        return {"exit_code": 124, "output": "timed out"}
    return {"exit_code": p.returncode, "output": (p.stdout + p.stderr)[-4000:]}


def local_tex_available() -> bool:
    return all(shutil.which(x) for x in ("latex", "dvisvgm", "latexmk", "xelatex"))


# ── equations ─────────────────────────────────────────────────────────────

def normalise(tex: str, display: bool) -> Optional[str]:
    """Equation source ready for the batch, or None when it may not run (forbidden command, unbalanced)."""
    s = str(tex or "").strip()
    # ^^5c etc. is TeX's hex escape (a backslash, brace, ...) that would pass the command check; a double
    # superscript is a TeX error anyway
    if not s or len(s) > C.LATEX_EQ_MAX_CHARS or "^^" in s or _FORBIDDEN.search(s):
        return None
    for old, new in _ENV_MAP:
        s = s.replace("\\begin{" + old + "}", "\\begin{" + new + "}").replace("\\end{" + old + "}",
                                                                             "\\end{" + new + "}")
    s = re.sub(r"\\begin\{equation\*?\}|\\end\{equation\*?\}", "", s)
    s = re.sub(r"\\(?:label|tag\*?)\s*\{[^{}]*\}", "", s).replace("\\nonumber", "").replace("\\notag", "")
    depth = 0
    esc = False
    for ch in s:
        if esc:
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return None
    if depth or "\n\n" in s.replace("\r", ""):
        return None
    return s.strip() or None


def cache_key(tex: str, display: bool) -> str:
    raw = f"{EQ_VERSION}|{C.LATEX_EQ_PT}|{int(bool(display))}|{tex}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _cache_paths(key: str) -> Tuple[Path, Path]:
    d = Path(C.LATEX_CACHE_DIR) / key[:2]
    return d / f"{key}.svg", d / f"{key}.json"


def cache_get(key: str) -> Optional[Dict[str, Any]]:
    svg, meta = _cache_paths(key)
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        info["svg"] = svg.read_text(encoding="utf-8")
        os.utime(meta)
        return info
    except (OSError, ValueError):
        return None


def cache_put(key: str, info: Dict[str, Any]) -> None:
    svg, meta = _cache_paths(key)
    try:
        svg.parent.mkdir(parents=True, exist_ok=True)
        svg.write_text(info["svg"], encoding="utf-8")
        meta.write_text(json.dumps({k: info[k] for k in ("width_pt", "height_pt", "depth_pt", "display")}),
                        encoding="utf-8")
    except OSError:
        logger.debug("latex: cache write failed", exc_info=True)


def prune_cache() -> None:
    root = Path(C.LATEX_CACHE_DIR)
    if not root.is_dir():
        return
    metas = sorted(root.glob("*/*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for meta in metas[C.LATEX_CACHE_MAX_ENTRIES:]:
        meta.unlink(missing_ok=True)
        meta.with_suffix(".svg").unlink(missing_ok=True)


def equations_tex(items: List[Tuple[str, bool]]) -> Tuple[str, List[Tuple[int, int]]]:
    """Batch source + each equation's (first line, last line) in it."""
    pad = C.LATEX_EQ_PAD_PT
    head = [
        f"\\documentclass[{C.LATEX_EQ_PT}pt]{{article}}",
        "\\usepackage[utf8]{inputenc}",
        "\\usepackage{amsmath,amssymb}",
        "\\IfFileExists{mathtools.sty}{\\usepackage{mathtools}}{}",
        "\\IfFileExists{bm.sty}{\\usepackage{bm}}{}",
        "\\pagestyle{empty}",
        f"\\hoffset=-1in \\voffset=-1in \\newdimen\\outispad \\outispad={pad}pt",
        "\\newbox\\outisbox",
        "\\newcommand\\outisship[2]{\\setbox\\outisbox\\hbox{#2}%",
        " \\dimen0=\\wd\\outisbox \\advance\\dimen0 by 2\\outispad",
        " \\dimen2=\\ht\\outisbox \\advance\\dimen2 by \\dp\\outisbox \\advance\\dimen2 by 2\\outispad",
        " \\typeout{OUTISEQ #1 \\the\\wd\\outisbox\\space\\the\\ht\\outisbox\\space\\the\\dp\\outisbox}%",
        " \\shipout\\vbox{\\special{papersize=\\the\\dimen0,\\the\\dimen2}\\kern\\outispad",
        "  \\hbox{\\kern\\outispad\\box\\outisbox}}}",
        "\\begin{document}",
    ]
    lines = list(head)
    spans: List[Tuple[int, int]] = []
    for n, (tex, display) in enumerate(items, 1):
        first = len(lines) + 1
        body = tex.replace("\r", "").split("\n")
        if display:
            lines.append(f"\\outisship{{{n}}}{{$\\displaystyle\\begin{{gathered}}%")
            lines.extend(body)
            lines.append("\\end{gathered}$}%")
        else:
            lines.append(f"\\outisship{{{n}}}{{$%")
            lines.extend(body)
            lines.append("$}%")
        spans.append((first, len(lines)))
    lines.append("\\end{document}")
    return "\n".join(lines) + "\n", spans


def parse_batch(log: str, spans: List[Tuple[int, int]]) -> Tuple[List[Tuple[int, float, float, float]], set]:
    """([(equation n, wd, ht, dp)] in page order, equation numbers that raised an error)."""
    sizes = [(int(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)))
             for m in _EQ_LINE.finditer(log)]
    bad = set()
    for m in _ERR_LINE.finditer(log):
        line = int(m.group(1))
        for n, (a, b) in enumerate(spans, 1):
            if a <= line <= b + 1:
                bad.add(n)
                break
        else:
            bad.add(0)
    return sizes, bad


async def _batch(items: List[Tuple[str, bool]], *, local: bool) -> Tuple[Dict[int, Dict[str, Any]], set]:
    """One latex + dvisvgm run. ({n: info} for clean equations, failed numbers)."""
    d = new_job_dir() if not local else Path(_local_dir())
    try:
        src, spans = equations_tex(items)
        (d / "eqs.tex").write_text(src, encoding="utf-8")
        if local:
            res = await asyncio.to_thread(run_local, d, equations_script(str(d)), C.LATEX_EQ_TIMEOUT_SECONDS)
        else:
            _share([d, d / "eqs.tex"])
            res = await _run(d, equations_script(sandbox_dir(d)), C.LATEX_EQ_TIMEOUT_SECONDS)
        log = ""
        for name in ("eqs.log", LOG_FILE):
            try:
                log += (d / name).read_text(encoding="utf-8", errors="replace") + "\n"
            except OSError:
                pass
        if res.get("exit_code") == 124:
            raise LatexError("Typesetting the equations ran past the time limit.")
        sizes, bad = parse_batch(log, spans)
        out: Dict[int, Dict[str, Any]] = {}
        for page, (n, wd, ht, dp) in enumerate(sizes, 1):
            if n in bad:
                continue
            svg_path = d / f"eq-{page}.svg"
            if not svg_path.is_file():
                bad.add(n)
                continue
            out[n] = {"svg": svg_path.read_text(encoding="utf-8"), "width_pt": wd + 2 * C.LATEX_EQ_PAD_PT,
                      "height_pt": ht + dp + 2 * C.LATEX_EQ_PAD_PT, "depth_pt": dp + C.LATEX_EQ_PAD_PT,
                      "display": items[n - 1][1]}
        for n in range(1, len(items) + 1):
            if n not in out:
                bad.add(n)
        return out, bad
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _local_dir() -> str:
    import tempfile
    return tempfile.mkdtemp(prefix="outis-latex-")


async def equations(items: Sequence[Tuple[str, bool]], *, local: bool = False) -> List[Optional[Dict[str, Any]]]:
    """[(tex, display)] -> per item {svg, width_pt, height_pt, depth_pt, display} or None (stays source).

    Raises ``NoSandbox`` when there is no sandbox (and not ``local``)."""
    items = list(items)[:C.LATEX_EQ_MAX]
    results: List[Optional[Dict[str, Any]]] = [None] * len(items)
    todo: Dict[str, List[int]] = {}
    srcs: Dict[str, Tuple[str, bool]] = {}
    for i, (tex, display) in enumerate(items):
        norm = normalise(tex, display)
        if norm is None:
            continue
        key = cache_key(norm, display)
        hit = await asyncio.to_thread(cache_get, key)
        if hit is not None:
            results[i] = hit
            continue
        todo.setdefault(key, []).append(i)
        srcs[key] = (norm, bool(display))
    if not todo:
        return results
    if not local and not sandbox_ready():
        raise NoSandbox()
    keys = list(todo)
    batch = [srcs[k] for k in keys]
    got, bad = await _batch(batch, local=local)
    if bad and len(bad) < len(batch) + (1 if 0 in bad else 0):
        clean = [n for n in range(1, len(batch) + 1) if n not in bad]
        got2, _bad2 = await _batch([batch[n - 1] for n in clean], local=local) if clean else ({}, set())
        got = {clean[m - 1]: info for m, info in got2.items()}
    for n, info in got.items():
        key = keys[n - 1]
        await asyncio.to_thread(cache_put, key, info)
        for i in todo[key]:
            results[i] = info
    await asyncio.to_thread(prune_cache)
    return results


def svg_png(svg: str) -> Optional[bytes]:
    """PNG of an equation SVG (rsvg-convert in the app image); None without it."""
    from src.documents import diagram_png
    if not diagram_png.available():
        return None
    try:
        return diagram_png.svg_to_png(svg, zoom=C.LATEX_EQ_PNG_ZOOM)
    except diagram_png.DiagramError:
        return None


# ── documents ─────────────────────────────────────────────────────────────

def write_tree(folder: Path, files: Dict[str, bytes]) -> List[Path]:
    """Write ``files`` (relative names, no ``..``) under ``folder``; returns written paths."""
    out = []
    for name, data in files.items():
        rel = Path(name)
        if rel.is_absolute() or ".." in rel.parts:
            raise LatexError(f"bad file name {name!r}")
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        out.append(p)
    return out


async def compile_files(files: Dict[str, bytes], *, local: bool = False) -> Tuple[Optional[bytes], str]:
    """(main.pdf bytes or None, build log tail) for a LaTeX tree. Raises ``NoSandbox`` without a sandbox."""
    if not local and not sandbox_ready():
        raise NoSandbox()
    d = Path(_local_dir()) if local else new_job_dir()
    try:
        written = write_tree(d, files)
        if local:
            res = await asyncio.to_thread(run_local, d, compile_script(str(d)), C.LATEX_DOC_TIMEOUT_SECONDS)
        else:
            dirs = {p.parent for p in written}
            _share([d, *sorted(dirs), *written])
            res = await _run(d, compile_script(sandbox_dir(d)), C.LATEX_DOC_TIMEOUT_SECONDS)
        pdf = d / "main.pdf"
        log = _log_tail(d)
        if res.get("exit_code") == 124:
            return None, f"LaTeX ran past the time limit ({C.LATEX_DOC_TIMEOUT_SECONDS} s).\n" + log
        if res.get("exit_code") or not pdf.is_file():
            return None, log or str(res.get("output") or res.get("error") or "")[-2000:]
        return pdf.read_bytes(), log
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _log_tail(d: Path) -> str:
    """Error lines of main.log (file:line: message + context), else the end of the build log."""
    try:
        text = (d / "main.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    errs = [ln for ln in text.splitlines() if re.match(r"^(?:\./main\.tex:\d+:|!)", ln)]
    if errs:
        return "\n".join(errs[:12])
    try:
        return (d / LOG_FILE).read_text(encoding="utf-8", errors="replace")[-2000:]
    except OSError:
        return ""
