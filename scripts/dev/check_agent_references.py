#!/usr/bin/env python3
"""Run every example in the agent library references (resources/manual/Agent/*.md).

Fenced blocks run by their info word: ``python`` (a script in its own folder, outis_anim importable),
``latex`` (XeLaTeX by default; first line ``% engine: lualatex|pdflatex|latex`` picks another; the Outis theme
classes and fonts are copied in), ``svg`` (parsed; no scripts, no outside references) and ``json`` holding a Lottie
document (structure check). ``python norun`` / ``text`` / ``bash`` blocks are not run. ``python inputs=a.pose.json``
names files an earlier tool call made; the checker puts a stand-in there first (``*.pose.json``: a 17-joint walk).

Needs an interpreter with the sandbox's libraries (manim 0.22, numpy, Pillow, matplotlib) and TeX Live:

    python scripts/dev/check_agent_references.py --python $TMPDIR/refs/venv/bin/python [--page Manim] [--keep DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGES = ROOT / "resources" / "manual" / "Agent"
OUTIS_ANIM = ROOT / "docker" / "sandbox" / "outis_anim.py"
LATEX = ROOT / "resources" / "latex"
FENCE = re.compile(r"^```([^\n`]*)\n(.*?)^```\s*$", re.S | re.M)
RUN_KINDS = ("python", "latex", "svg", "json")


def blocks(text: str):
    for m in FENCE.finditer(text):
        info = m.group(1).strip().split()
        kind = info[0].lower() if info else ""
        if kind in RUN_KINDS and "norun" not in info[1:]:
            inputs = [n for w in info[1:] if w.startswith("inputs=") for n in w[7:].split(",") if n]
            yield kind, m.group(2), text[:m.start()].count("\n") + 1, inputs


def _stand_in(path: Path) -> None:
    """A file an earlier tool call would have made (only the shapes the pages name)."""
    import math
    if not path.name.endswith(".pose.json"):
        raise SystemExit(f"inputs={path.name}: no stand-in for this kind of file (add one to _stand_in)")
    frames = []
    for i in range(24):
        ph = 2 * math.pi * i / 12
        frames.append([[round(300 + 40 * math.sin(ph + j), 1), round(100 + 12 * j, 1), 0.9] for j in range(17)])
    path.write_text(json.dumps({"version": 1, "subject": "biped", "fps": 24, "width": 640, "height": 360,
                                "frames": frames}), encoding="utf-8")


def run_python(code: str, work: Path, python: str, timeout: int, inputs=()) -> str:
    for name in inputs:
        _stand_in(work / name)
    (work / "example.py").write_text(code, encoding="utf-8")
    shutil.copy(OUTIS_ANIM, work / "outis_anim.py")
    env = dict(os.environ, MPLCONFIGDIR=str(work / ".mpl"), MPLBACKEND="Agg", OUTIS_ANIM_QUALITY="draft")
    p = subprocess.run([python, "example.py"], cwd=work, env=env, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        return (p.stdout + p.stderr)[-3000:]
    return check_outputs(work)


def check_outputs(work: Path) -> str:
    """Fields an example wrote must pass the visual tools' own validation (when this runs in the app's venv)."""
    try:
        sys.path.insert(0, str(ROOT))
        from src.gallery.visuals import validate_any
    except Exception:  # noqa: BLE001
        return ""
    for path in sorted(work.glob("*.field.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        try:
            validate_any("field", doc)
        except Exception as exc:  # noqa: BLE001
            return f"{path.name}: {str(exc).splitlines()[0:2]}"
    for folder in sorted(work.glob("*.frames")):
        if not (folder / "frames.json").is_file() or not any(folder.glob("*.png")):
            return f"{folder.name}: no frames.json / PNG frames"
    return ""


def run_latex(code: str, work: Path, timeout: int) -> str:
    m = re.match(r"%\s*engine:\s*(\w+)", code)
    engine = m.group(1) if m else "xelatex"
    for f in LATEX.iterdir():
        if f.is_file():
            shutil.copy(f, work / f.name)
    shutil.copytree(LATEX / "fonts", work / "fonts")
    (work / "main.tex").write_text(code, encoding="utf-8")
    p = subprocess.run([engine, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                       cwd=work, capture_output=True, text=True, timeout=timeout)
    if p.returncode == 0 and any(s in code for s in ("\\ref", "\\pageref", "]{outis-")):
        p = subprocess.run([engine, "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "main.tex"],
                           cwd=work, capture_output=True, text=True, timeout=timeout)
    out = "main.dvi" if engine == "latex" else "main.pdf"
    if p.returncode != 0 or not (work / out).is_file():
        return p.stdout[-3000:]
    return ""


def check_svg(code: str) -> str:
    try:
        root = ET.fromstring(code)
    except ET.ParseError as exc:
        return f"not XML: {exc}"
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in ("script", "foreignObject"):
            return f"<{tag}> not allowed"
        for k, v in el.attrib.items():
            if k.rsplit("}", 1)[-1] == "href" and not str(v).startswith("#"):
                return f"outside reference {v}"
            if k.startswith("on"):
                return f"event attribute {k}"
    return ""


def _prop_ok(prop, where: str) -> str:
    if not isinstance(prop, dict) or "k" not in prop:
        return f"{where}: property needs k"
    if prop.get("a") == 1:
        keys = prop["k"]
        if not isinstance(keys, list) or not keys:
            return f"{where}: animated property needs keyframes"
        ts = [k.get("t") for k in keys]
        if ts != sorted(ts):
            return f"{where}: keyframes not in time order"
        for k in keys[:-1]:
            if not k.get("h") and ("i" not in k or "o" not in k):
                return f"{where}: keyframe at t={k.get('t')} needs i / o easing"
    return ""


def _shapes_ok(items, where: str) -> str:
    for n, it in enumerate(items or []):
        if it.get("ty") == "gr":
            if not it.get("it") or it["it"][-1].get("ty") != "tr":
                return f"{where}[{n}]: group must end with its tr transform"
            bad = _shapes_ok(it["it"], f"{where}[{n}].it")
            if bad:
                return bad
        for key in ("p", "s", "r", "c", "o", "w", "ks", "e"):
            if isinstance(it.get(key), dict):
                bad = _prop_ok(it[key], f"{where}[{n}].{key}")
                if bad:
                    return bad
    return ""


def check_lottie(code: str) -> str:
    try:
        doc = json.loads(code)
    except ValueError as exc:
        return f"not JSON: {exc}"
    if not isinstance(doc, dict) or "layers" not in doc or not ({"fr", "ip", "op", "v"} & set(doc)):
        return ""
    for key in ("fr", "ip", "op", "w", "h", "layers"):
        if key not in doc:
            return f"missing {key}"
    for n, layer in enumerate(doc["layers"]):
        for key in ("ty", "ip", "op", "ks"):
            if key not in layer:
                return f"layers[{n}] missing {key}"
        for key, prop in layer["ks"].items():
            bad = _prop_ok(prop, f"layers[{n}].ks.{key}")
            if bad:
                return bad
        if layer["ty"] == 4:
            bad = _shapes_ok(layer.get("shapes"), f"layers[{n}].shapes")
            if bad:
                return bad
    return ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--python", default=sys.executable, help="interpreter with manim / numpy / Pillow / matplotlib")
    ap.add_argument("--page", action="append", help="page stem (repeatable); default all")
    ap.add_argument("--keep", help="keep each example's folder (renders) under this directory")
    ap.add_argument("--timeout", type=int, default=300)
    args = ap.parse_args()
    pages = sorted(PAGES.glob("*.md"))
    if args.page:
        pages = [p for p in pages if p.stem in args.page]
    base = Path(args.keep) if args.keep else Path(tempfile.mkdtemp(prefix="agent-refs-"))
    failed = total = 0
    for page in pages:
        for n, (kind, code, line, inputs) in enumerate(blocks(page.read_text(encoding="utf-8")), 1):
            total += 1
            work = base / re.sub(r"[^\w]+", "_", page.stem) / f"{n:02d}-{kind}"
            shutil.rmtree(work, ignore_errors=True)
            work.mkdir(parents=True)
            t0 = time.time()
            try:
                if kind == "python":
                    err = run_python(code, work, args.python, args.timeout, inputs)
                elif kind == "latex":
                    err = run_latex(code, work, args.timeout)
                elif kind == "svg":
                    err = check_svg(code)
                    (work / "example.svg").write_text(code, encoding="utf-8")
                else:
                    err = check_lottie(code)
                    (work / "example.json").write_text(code, encoding="utf-8")
            except subprocess.TimeoutExpired:
                err = f"timed out after {args.timeout} s"
            status = "FAIL" if err else "ok"
            print(f"{status:4} {page.name}:{line} {kind} ({time.time() - t0:.1f} s)")
            if err:
                failed += 1
                print("     " + err.strip().replace("\n", "\n     "))
    print(f"{total - failed}/{total} examples passed; folders under {base}")
    if not args.keep:
        shutil.rmtree(base, ignore_errors=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
