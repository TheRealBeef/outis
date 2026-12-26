#!/usr/bin/env python3
"""Draw static/index.html icons from the registry (static/js/ui/widgets/icons.js).

index.html is parsed before any module runs, so its icons stay inline SVG (no flash, no layout
shift). Each one is `<svg data-icon="name" ...>`; this script redraws them with `icon()`.

    python scripts/dev/sync_index_icons.py           # rewrite static/index.html
    python scripts/dev/sync_index_icons.py --check   # exit 1 when an icon is stale
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
INDEX = REPO_ROOT / "static" / "index.html"
ICONS_JS = REPO_ROOT / "static" / "js" / "ui" / "widgets" / "icons.js"
_SVG = re.compile(r'<svg\b([^>]*\bdata-icon="([\w-]+)"[^>]*)>(.*?)</svg>', re.S)
_ATTR = re.compile(r'([\w:-]+)(?:="([^"]*)")?')
_DRAWN = {"viewBox", "fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin",
          "aria-hidden", "role", "aria-label", "xmlns"}
_ROUTES = re.compile(r"(// icons:route-favicons[^\n]*\n)(.*?)(\n[ \t]*// /icons:route-favicons)", re.S)
_RENDER = r"""
import(process.argv[1]).then((m) => {
  const jobs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
  const routes = Object.fromEntries(Object.entries(m.ROUTE_ICONS).map(([r, n]) => [r, m.iconSvg(n)]));
  process.stdout.write(JSON.stringify({ icons: jobs.map(([n, o]) => m.icon(n, o)), routes }));
});
"""


def _node() -> str:
    node = shutil.which("node")
    if not node:
        raise SystemExit("node not found on PATH")
    return node


def _job(attrs: str, name: str) -> list:
    size = None
    cls = ""
    extra = [f'data-icon="{name}"']
    for k, v in _ATTR.findall(attrs):
        if k in _DRAWN or k == "data-icon":
            continue
        if k == "width":
            size = int(v) if v.isdigit() else v
        elif k == "height":
            continue
        elif k == "class":
            cls = v
        else:
            extra.append(f'{k}="{v}"' if v else k)
    return [name, {"size": size, "cls": cls, "attrs": " ".join(extra)}]


def render(text: str) -> str:
    found = list(_SVG.finditer(text))
    jobs = [_job(m.group(1), m.group(2)) for m in found]
    out = subprocess.run([_node(), "-e", _RENDER, ICONS_JS.as_uri()], input=json.dumps(jobs),
                         capture_output=True, text=True, check=True)
    res = json.loads(out.stdout)
    drawn = res["icons"]
    rm = _ROUTES.search(text)
    if rm:
        indent = re.match(r"[ \t]*", text[text.rfind("\n", 0, rm.start()) + 1:]).group(0)
        rows = ",\n".join(f"{indent}  {json.dumps(r)}: {json.dumps(v)}" for r, v in res["routes"].items())
        table = f"{indent}var SHAPES = {{\n{rows},\n{indent}}};"
        text = text[:rm.start(2)] + table + text[rm.end(2):]
        found = list(_SVG.finditer(text))
    missing = [j[0] for j, d in zip(jobs, drawn) if not d]
    if missing:
        raise SystemExit(f"unknown icon names in index.html: {sorted(set(missing))}")
    parts, last = [], 0
    for m, d in zip(found, drawn):
        parts += [text[last:m.start()], d]
        last = m.end()
    return "".join(parts) + text[last:]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    text = INDEX.read_text(encoding="utf-8")
    new = render(text)
    if args.check:
        if new != text:
            print("static/index.html icons are stale: run scripts/dev/sync_index_icons.py", file=sys.stderr)
            return 1
        return 0
    if new != text:
        INDEX.write_text(new, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
