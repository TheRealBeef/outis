#!/usr/bin/env python3
"""Generated inventory of app UI surfaces (static scan).

    python scripts/dev/panel_inventory.py            # write docs/panels.md
    python scripts/dev/panel_inventory.py --check    # exit 1 when docs/panels.md is stale
    python scripts/dev/panel_inventory.py --json     # machine-readable inventory on stdout

``inventory(root)`` returns the ``--json`` dict.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = Path("docs") / "panels.md"

INFRA_FILES = {
    "ui/window/modalManager.js", "ui/window/toolWindowButtons.js", "ui/boot/keyboardShortcuts.js",
    "chat/slashCommands.js", "ui/window/uiVisibility.js", "ui/window/chrome.js",
    "ui/window/toolWindowZOrder.js", "ui/window/registry.js", "ui/widgets/a11y.js", "app.js",
    "ui/window/escMenuStack.js", "ui/widgets/contextMenu.js",
}

SURFACE_SUFFIXES = ("modal", "overlay", "dialog", "popup", "pane", "drawer",
                    "sheet", "popover", "wizard", "window")
_SURFACE_ID = r"[A-Za-z][\w-]*-(?:" + "|".join(SURFACE_SUFFIXES) + r")"
_SURFACE_TOKEN_RE = re.compile(r"^(?:modal|share-sheet|[\w-]+-(?:" + "|".join(SURFACE_SUFFIXES) + r"))$")

RENDERER_RE = re.compile(
    r"^_?(?:render|build|make|create|draw|populate|paint)\w*"
    r"(?:Row|Rows|List|Item|Items|Card|Cards|Grid|Tree|Tile|Tiles|Table|Entries|Entry)$")

DIALOG_HELPERS = ("styledConfirm", "styledPrompt", "styledAlert", "styledSelect")


_REGEX_PREV = set("(,=:[!&|?{};+-*%<>~^")
_REGEX_WORDS = {"return", "typeof", "case", "do", "else", "in", "of", "new", "delete", "void", "throw", "yield", "await"}


def mask_js(src: str) -> str:
    out = list(src)
    n = len(src)
    i = 0
    tpl = []
    prev = ""
    word = ""

    def blank(a: int, b: int) -> None:
        for k in range(a, min(b, n)):
            if out[k] != "\n":
                out[k] = " "

    def scan_template(j: int) -> int:
        """j: first char inside template. Returns index after it ends or after `${`."""
        while j < n:
            ch = src[j]
            if ch == "\\":
                blank(j, j + 2)
                j += 2
                continue
            if ch == "`":
                return j + 1
            if ch == "$" and j + 1 < n and src[j + 1] == "{":
                tpl.append(0)
                return j + 2
            blank(j, j + 1)
            j += 1
        return n

    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if c == "/" and nxt == "/":
            j = src.find("\n", i)
            j = n if j < 0 else j
            blank(i, j)
            i = j
            continue
        if c == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            blank(i, j)
            i = j
            continue
        if c in "'\"":
            j = i + 1
            while j < n and src[j] != c and src[j] != "\n":
                j += 2 if src[j] == "\\" else 1
            blank(i + 1, j)
            i = j + 1
            prev, word = c, ""
            continue
        if c == "`":
            i = scan_template(i + 1)
            prev, word = "`", ""
            continue
        if c == "/" and (prev == "" or prev in _REGEX_PREV or word in _REGEX_WORDS):
            j = i + 1
            in_class = False
            while j < n and src[j] != "\n":
                ch = src[j]
                if ch == "\\":
                    j += 2
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    break
                j += 1
            blank(i + 1, j)
            i = j + 1
            prev, word = "/", ""
            continue
        if c == "{" and tpl:
            tpl[-1] += 1
        elif c == "}" and tpl:
            if tpl[-1] == 0:
                tpl.pop()
                i = scan_template(i + 1)
                prev, word = "`", ""
                continue
            tpl[-1] -= 1
        if c.isalnum() or c in "_$":
            j = i
            while j < n and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            word = src[i:j]
            prev = "a"
            i = j
            continue
        if not c.isspace():
            prev, word = c, ""
        i += 1
    return "".join(out)


def match_close(masked: str, open_idx: int) -> int:
    """Index of the bracket closing masked[open_idx] ('(' / '{' / '['), or -1."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    o = masked[open_idx]
    c = pairs[o]
    depth = 0
    for k in range(open_idx, len(masked)):
        ch = masked[k]
        if ch == o:
            depth += 1
        elif ch == c:
            depth -= 1
            if depth == 0:
                return k
    return -1


class Source:
    def __init__(self, root: Path, rel: str, text: str, is_js: bool):
        self.rel = rel
        self.name = rel.rsplit("/", 1)[-1]
        self.js_rel = rel.removeprefix("static/js/")
        stem = self.name.rsplit(".", 1)[0]
        self.stem = (rel.rsplit("/", 2)[-2] if stem == "index" and "/" in rel else stem).lower()
        self.text = text
        self.masked = mask_js(text) if is_js else text
        self._line_starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self._funcs = None

    def line(self, offset: int) -> int:
        lo, hi = 0, len(self._line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self._line_starts[mid] <= offset:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    def loc(self, offset: int) -> str:
        return f"{self.rel}:{self.line(offset)}"

    def functions(self) -> list[tuple[str, int, int]]:
        """(name, body_start, body_end) for named functions / arrows / methods."""
        if self._funcs is not None:
            return self._funcs
        m = self.masked
        found = []
        pats = [
            re.compile(r"\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)\s*\("),
            re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?function\b[^(]*\("),
            re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\("),
            re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?[A-Za-z_$][\w$]*\s*=>\s*\{"),
            re.compile(r"(?m)^[ \t]+(?:async\s+)?(?:static\s+)?([A-Za-z_$][\w$]*)\s*\("),
            re.compile(r"(?m)^[ \t]*([A-Za-z_$][\w$]*)\s*:\s*(?:async\s+)?(?:function\s*)?\("),
        ]
        skip = {"if", "for", "while", "switch", "catch", "function", "return", "with", "else"}
        # arrow: None = either, True = needs `=>`, False = must not have one.
        arrow_rule = [False, False, True, None, False, None]
        for pat, need_arrow in zip(pats, arrow_rule):
            for mt in pat.finditer(m):
                name = mt.group(1)
                if name in skip:
                    continue
                end = mt.end()
                if m[end - 1] == "{":
                    body = end - 1
                else:
                    close = match_close(m, end - 1)
                    if close < 0:
                        continue
                    rest = re.match(r"\s*(=>\s*)?\{", m[close + 1:close + 40])
                    if not rest:
                        continue
                    if need_arrow is not None and bool(rest.group(1)) != need_arrow:
                        continue
                    body = close + rest.end()
                stop = match_close(m, body)
                if stop < 0:
                    continue
                found.append((name, mt.start(), body, stop))
        uniq = {}
        for name, start, body, stop in found:
            uniq.setdefault((body, stop), (name, start, body, stop))
        self._funcs = sorted(uniq.values(), key=lambda f: f[1])
        return self._funcs

    def enclosing_function(self, offset: int) -> str:
        best = None
        for name, _start, body, stop in self.functions():
            if body <= offset <= stop and (best is None or body > best[1]):
                best = (name, body)
        return best[0] if best else ""


def load_sources(root: Path) -> tuple[Source, list[Source], list[Source]]:
    index = Source(root, "static/index.html", (root / "static/index.html").read_text(encoding="utf-8"), False)
    js = []
    for p in sorted((root / "static/js").rglob("*.js")):
        if "vendor" in p.parts or p.name.endswith(".min.js"):
            continue
        rel = p.relative_to(root).as_posix()
        js.append(Source(root, rel, p.read_text(encoding="utf-8", errors="replace"), True))
    css = []
    css_dir = root / "static/css"
    if css_dir.is_dir():
        for p in sorted(css_dir.glob("*.css")):
            css.append(Source(root, p.relative_to(root).as_posix(), p.read_text(encoding="utf-8", errors="replace"), False))
    return index, js, css


def _by_name(js: list[Source], name: str) -> Source | None:
    for s in js:
        if s.rel == f"static/js/{name}":
            return s
    return None


def _object_block(src: Source, anchor_re: str, opener: str = "{") -> str:
    m = re.search(anchor_re, src.masked)
    if not m:
        return ""
    start = src.masked.find(opener, m.end() - 1)
    end = match_close(src.masked, start) if start >= 0 else -1
    return src.text[start:end + 1] if end > 0 else ""


def _str_list(s: str) -> list[str]:
    return re.findall(r"['\"]([^'\"]+)['\"]", s or "")


def collect_registry(js: list[Source]) -> list[dict]:
    """WINDOWS rows of static/js/ui/window/registry.js."""
    src = _by_name(js, "ui/window/registry.js")
    rows = []
    if not src:
        return rows
    block = _object_block(src, r"export\s+const\s+WINDOWS\s*=\s*\[", "[")
    for obj in re.findall(r"\{[^{}]*\}", block):
        row = {}
        for m in re.finditer(r"\b(\w+)\s*:\s*('[^']*'|\"[^\"]*\"|null|true|false)", obj):
            raw = m.group(2)
            row[m.group(1)] = None if raw == "null" else (raw == "true" if raw in ("true", "false") else raw[1:-1])
        if row.get("key"):
            rows.append(row)
    return rows


def _launchers(row: dict) -> list[str]:
    """Controls that open a registry window: its `opener` id, then its stripe icon (by key)."""
    out = [i for i in (row.get("opener"),) if i]
    if row.get("el") and not row.get("popup"):
        out.append(f'.dock-stripe-btn[data-key="{row["key"]}"]')
    return out


def _sel(launcher: str) -> str:
    """Launcher id or selector -> CSS selector."""
    return launcher if launcher[:1] in "#.[" else f"#{launcher}"


def collect_tool_windows(js: list[Source]) -> list[dict]:
    rows = []
    for r in collect_registry(js):
        if r.get("of") or not r.get("el"):
            continue
        rows.append({
            "key": r["key"], "element": r["el"], "mode": r.get("mode") or "",
            "launchers": _launchers(r), "close": r.get("close") or "",
            "source": "ui/window/registry.js",
        })
    mm = _by_name(js, "ui/window/modalManager.js")
    if mm:
        block = _object_block(mm, r"const\s+_AUTO_WIRE\s*=\s*new\s+Set\(", opener="[")
        known = {r["element"] for r in rows} | {"notes-panel"}
        for el_id in _str_list(block):
            if el_id in known:
                continue
            rows.append({"key": el_id.replace("-modal", "").replace("-overlay", ""), "element": el_id,
                         "mode": "", "launchers": [], "close": "", "source": "ui/window/modalManager.js _AUTO_WIRE"})
    return rows


def collect_shortcuts(js: list[Source]) -> list[dict]:
    src = _by_name(js, "ui/boot/keyboardShortcuts.js")
    if not src:
        return []
    defaults = {}
    for m in re.finditer(r"(\w+)\s*:\s*'([^']*)'", _object_block(src, r"const\s+_defaultKeybinds\s*=\s*\{")):
        defaults[m.group(1)] = m.group(2)
    rows = [{"action": action, "default": combo, "clicks": ""} for action, combo in defaults.items()]
    for r in collect_registry(js):
        if r.get("of") or r.get("slash") is False:
            continue
        rows.append({"action": f"open_{r['key']}", "default": r.get("combo") or "",
                     "clicks": (_launchers(r) or [""])[0]})
    return rows


def collect_window_toggle(js: list[Source]) -> dict:
    """Window element -> what the Toggle Window shortcut reopens."""
    if not _by_name(js, "ui/boot/keyboardShortcuts.js"):
        return {}
    out = {"settings-modal": "settings"}
    for r in collect_registry(js):
        if r.get("el") and not r.get("of"):
            out.setdefault(r["el"], r["key"])
    return out


def collect_open_targets(js: list[Source]) -> dict:
    """/open <key> -> launcher ids (a view lists its window's launchers)."""
    rows = collect_registry(js)
    by_key = {r["key"]: r for r in rows}
    out = {}
    for r in rows:
        if r.get("slash") is False:
            continue
        target = by_key.get(r.get("of") or "", r)
        out[r["key"]] = _launchers(target)
    return out


def collect_context_menus(js: list[Source]) -> list[dict]:
    rows = []
    for s in js:
        for m in re.finditer(r"\bregisterContextMenu\s*\(", s.masked):
            if re.search(r"function\s+$", s.masked[max(0, m.start() - 20):m.start()]):
                continue
            open_idx = m.end() - 1
            close = match_close(s.masked, open_idx)
            if close < 0:
                continue
            call = s.text[open_idx + 1:close]
            sel = re.match(r"\s*(['\"`])(.*?)\1", call, re.S)
            target = sel.group(2) if sel else call.split(",", 1)[0].strip()
            opts = sorted(set(re.findall(r"\b(order|longPress|skip)\s*:", call)))
            rows.append({
                "selector": target, "file": s.rel, "line": s.line(m.start()),
                "mirrors_dots_menu": bool(re.search(r"itemsFromDropdown|itemsFromButtons|_menuItems|MenuItems|RowItems|_rpMenuItems|_contextItems", call)),
                "options": opts,
            })
    rows.sort(key=lambda r: (r["file"], r["line"]))
    return rows


def _defined_ids(index: Source, js: list[Source]) -> dict[str, list[str]]:
    """element id -> locations where it is created (markup or JS)."""
    out: dict[str, list[str]] = {}
    for m in re.finditer(r"\sid=\"([\w-]+)\"", index.text):
        out.setdefault(m.group(1), []).append(index.loc(m.start()))
    for s in js:
        for m in re.finditer(r"(?:\.id\s*=\s*['\"]([\w-]+)['\"])|(?:\sid=\\?[\"']([\w-]+)\\?[\"'])", s.text):
            out.setdefault(m.group(1) or m.group(2), []).append(s.loc(m.start()))
        for m in re.finditer(r"buildToolWindow\(\s*\{[^}]*?\bid:\s*['\"]([\w-]+)['\"]", s.text):
            out.setdefault(m.group(1), []).append(s.loc(m.start()))
    return out


def _element_end(html: str, start: int, tag: str) -> int:
    """Offset of the tag closing the element that opens at `start`."""
    depth = 0
    for m in re.finditer(rf"<(/?){tag}\b[^>]*?(/?)>", html[start:]):
        if m.group(2):
            continue
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return start + m.start()
    return len(html)


_Z_RULES: dict[tuple, list[tuple[list[str], str]]] = {}


def _z_rules(css: list[Source]) -> list[tuple[list[str], str]]:
    """(last compound of each selector, z-index) for every rule that sets z-index."""
    key = tuple((s.rel, hash(s.text)) for s in css)
    if key not in _Z_RULES:
        rules = []
        for s in css:
            text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), s.text, flags=re.S)
            for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", text):
                z = re.search(r"z-index\s*:\s*([^;]+)", m.group(2))
                if not z:
                    continue
                lasts = [re.split(r"[\s>+~]+", part.strip())[-1] for part in m.group(1).split(",") if part.strip()]
                rules.append((lasts, z.group(1).strip()))
        _Z_RULES.clear()
        _Z_RULES[key] = rules
    return _Z_RULES[key]


def _css_z(css: list[Source], token: str) -> list[str]:
    """z-index values of CSS rules that style `token` (#id or .class) itself."""
    vals = []
    pat = re.compile(re.escape(token) + r"(?![\w-])")
    for lasts, v in _z_rules(css):
        if any(pat.search(last) for last in lasts) and v not in vals:
            vals.append(v)
    return vals


_GENERIC_CLASSES = {"modal", "hidden", "modal-content", "open", "active", "visible"}
_NON_CONTAINER_TAGS = {"button", "a", "input", "span", "label", "svg", "select", "textarea", "img", "option", "path"}


def _surface_kind(el_id: str, classes: list[str]) -> str:
    for c in [el_id] + classes:
        if c == "modal":
            return "modal"
        for suf in SURFACE_SUFFIXES:
            if c and c.endswith("-" + suf):
                return suf
    return "modal" if "modal" in classes else "dialog"


def collect_surfaces(index: Source, js: list[Source], css: list[Source]) -> list[dict]:
    """Dialogs, overlays, popups, panes, sheets: one row per surface, grouped by building JS function."""
    raw = []

    def hit(src, offset, el_id, classes, role, fn):
        classes = [c for c in classes if c and "$" not in c and "{" not in c]
        raw.append({"id": el_id, "classes": classes, "role": role, "file": src.rel,
                    "loc": src.loc(offset), "fn": fn, "offset": offset})

    for m in re.finditer(r"<(\w+)\b([^>]*)>", index.text):
        tag, attrs = m.group(1).lower(), m.group(2)
        if tag in _NON_CONTAINER_TAGS:
            continue
        idm = re.search(r"\sid=\"([\w-]+)\"", attrs)
        clm = re.search(r"\sclass=\"([^\"]*)\"", attrs)
        classes = clm.group(1).split() if clm else []
        role = bool(re.search(r"role=\"(?:alert)?dialog\"", attrs))
        el_id = idm.group(1) if idm else ""
        if not (("modal" in classes) or role or (el_id and re.fullmatch(_SURFACE_ID, el_id))):
            continue
        fn = ""
        if raw and raw[-1]["file"] == index.rel and index.line(m.start()) - index.line(raw[-1]["offset"]) <= 3:
            fn = raw[-1]["fn"]
        hit(index, m.start(), el_id, classes, role, fn or f"markup@{index.line(m.start())}")

    for s in js:
        t = s.text
        for m in re.finditer(r"\.id\s*=\s*['\"](" + _SURFACE_ID + r")['\"]", t):
            hit(s, m.start(), m.group(1), [], False, s.enclosing_function(m.start()))
        for m in re.finditer(r"styledDialog\(\{\s*id:\s*['\"](" + _SURFACE_ID + r")['\"]", t):
            hit(s, m.start(), m.group(1), [], True, s.enclosing_function(m.start()))
        for m in re.finditer(r"className\s*=\s*['\"]([^'\"]+)['\"]", t):
            classes = m.group(1).split()
            if any(_SURFACE_TOKEN_RE.match(c) for c in classes):
                hit(s, m.start(), "", classes, False, s.enclosing_function(m.start()))
        for m in re.finditer(r"<(?:div|section|aside|dialog|form)\b[^>`]*>", t):
            seg = m.group(0)
            cm = re.search(r"class=\\?[\"']([^\"'\\]*)", seg)
            classes = cm.group(1).split() if cm else []
            role = bool(re.search(r"role=\\?[\"'](?:alert)?dialog", seg))
            idm = re.search(r"\sid=\\?[\"']([\w-]+)", seg)
            el_id = idm.group(1) if idm else ""
            surf = any(_SURFACE_TOKEN_RE.match(c) for c in classes)
            if not (surf or role or (el_id and re.fullmatch(_SURFACE_ID, el_id))):
                continue
            hit(s, m.start(), el_id if el_id and re.fullmatch(_SURFACE_ID, el_id) else "", classes, role,
                s.enclosing_function(m.start()))
        for m in re.finditer(r"setAttribute\(\s*['\"]role['\"]\s*,\s*['\"](?:alert)?dialog['\"]", t):
            hit(s, m.start(), "", [], True, s.enclosing_function(m.start()))

    groups: dict[tuple, list[dict]] = {}
    for r in raw:
        key = (r["file"], r["fn"]) if r["fn"] else (r["file"], r["loc"])
        groups.setdefault(key, []).append(r)

    out = []
    for (file, _k), hits in groups.items():
        role = any(h["role"] for h in hits)
        fn = hits[0]["fn"]
        ids = []
        for h in hits:
            if h["id"] and h["id"] not in ids:
                ids.append(h["id"])
        specific = []
        for h in hits:
            for c in h["classes"]:
                if c in _GENERIC_CLASSES or c.startswith("modal-") or c in specific:
                    continue
                specific.append(c)
        names = [f"#{i}" for i in ids]
        if not names:
            for h in sorted(hits, key=lambda h: h["offset"]):
                surf = [c for c in h["classes"] if c not in _GENERIC_CLASSES and _SURFACE_TOKEN_RE.match(c)]
                if surf:
                    names = [f".{surf[-1]}"]
                    break
        if not names:
            first = next((c for c in specific), "")
            names = [f".{first}" if first else (".modal" if any("modal" in h["classes"] for h in hits) else "[role=dialog]")]
        for name in names:
            h0 = next((h for h in hits if (name == f"#{h['id']}") or (name[1:] in h["classes"])), hits[0])
            classes = h0["classes"] or specific
            out.append({"name": name, "kind": _surface_kind(name[1:] if name[0] in "#." else "", classes),
                        "defined_at": h0["loc"], "file": file,
                        "built_by": "static markup" if fn.startswith("markup@") else fn,
                        "role_dialog": role, "classes": specific})
    for r in out:
        token = r["name"] if r["name"][0] in "#." else ""
        z = _css_z(css, token) if token and token != ".modal" else []
        if not z:
            for c in r["classes"]:
                z = _css_z(css, "." + c)
                if z:
                    break
        r["z_index"] = z
    out.sort(key=lambda r: (r["file"], r["name"], r["defined_at"]))
    return out


def collect_tabs(index: Source, js: list[Source]) -> list[dict]:
    rows = {}
    pat = re.compile(r"\b(data-(?:[a-z]+-)*?(?:[a-z]*tab))=\\?[\"']([A-Za-z0-9_-]+)\\?[\"']")
    for s in [index] + js:
        for m in pat.finditer(s.text):
            attr, value = m.group(1), m.group(2)
            if attr.startswith("data-go-") or value in {"X", "N"} or len(value) < 2:
                continue
            key = (attr, value)
            label = ""
            lt = s.text.rfind("<", 0, m.start())
            tm = re.match(r"<(\w+)", s.text[lt:lt + 20]) if lt >= 0 else None
            if not tm or ">" in s.text[lt:m.start()]:
                continue
            if tm:
                tag_end = s.text.find(">", m.end())
                close = s.text.find(f"</{tm.group(1)}>", tag_end)
                if tag_end > 0 and 0 < close - tag_end < 1500:
                    inner = s.text[tag_end + 1:close]
                    inner = re.sub(r"\$\{[^}]*\}", " ", inner)
                    label = re.sub(r"<[^>]+>", " ", inner)
                    label = re.sub(r"&[#\w]+;|['\"+`]|\\n", " ", label)
                    label = re.sub(r"\s+", " ", label).strip()[:40]
            if key in rows:
                if label and not rows[key]["label"]:
                    rows[key]["label"] = label
                if s.rel not in rows[key]["files"]:
                    rows[key]["files"].append(s.rel)
                continue
            rows[key] = {"group": attr, "value": value, "label": label,
                         "defined_at": s.loc(m.start()), "files": [s.rel],
                         "opener": f'[{attr}="{value}"]'}
    return sorted(rows.values(), key=lambda r: (r["group"], r["defined_at"]))


def _selector_tokens(sel: str) -> list[str]:
    """Class names of each selector's last compound (attribute names when it has none)."""
    toks = []
    for part in re.split(r"\s*,\s*", sel):
        comp = part.strip().split()[-1] if part.strip() else ""
        classes = re.findall(r"\.([\w-]+)", comp)
        toks += classes or re.findall(r"\[([\w-]+)", comp)
    return toks


def collect_renderers(js: list[Source], menus: list[dict], file_window: dict[str, str]) -> list[dict]:
    menu_tokens = [(r, _selector_tokens(r["selector"])) for r in menus]
    rows = []
    for s in js:
        for name, start, body, stop in s.functions():
            if not RENDERER_RE.match(name):
                continue
            text = s.text[body:stop]
            win = file_window.get(s.rel, "")
            hits = set()
            for reg, toks in menu_tokens:
                same_area = reg["file"] == s.rel or (win and file_window.get(reg["file"]) == win)
                if same_area and any(re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", text) for t in toks):
                    hits.add(reg["selector"])
            rows.append({
                "function": name, "file": s.rel, "line": s.line(start), "window": win,
                "context_menu": sorted(hits),
                "empty_state": bool(re.search(r"empty|renderEmpty|emptyState|['\"`>]\s*No \w", text, re.I)),
                "dots_menu": bool(re.search(r"(?:\.\.\.|…|&hellip;|more-btn|menu-btn|kebab|dropdown)", text, re.I)),
            })
    rows.sort(key=lambda r: (r["file"], r["line"]))
    return rows


def import_graph(js: list[Source]) -> dict[str, set[str]]:
    known = {s.rel for s in js}
    graph: dict[str, set[str]] = {}
    for s in js:
        base = s.rel.rsplit("/", 1)[0]
        deps = set()
        for m in re.finditer(r"""(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s+)['"](\.{1,2}/[^'"]+)['"]""", s.text):
            parts = (base + "/" + m.group(1)).split("/")
            norm = []
            for part in parts:
                if part == "..":
                    if norm:
                        norm.pop()
                elif part and part != ".":
                    norm.append(part)
            rel = "/".join(norm)
            if rel in known:
                deps.add(rel)
        graph[s.rel] = deps
    return graph


def _window_files(windows: list[dict], js: list[Source], graph: dict[str, set[str]],
                  tab_values: dict[str, set[str]] | None = None) -> dict[str, str]:
    """File -> window key by shortest import path from window's own files; ties via tab name, else unassigned."""
    by_name = {s.rel: s for s in js}
    tab_values = tab_values or {}
    dist: dict[str, dict[str, int]] = {}
    own: dict[str, set[str]] = {}
    for w in windows:
        seeds = {loc.rsplit(":", 1)[0] for loc in w["defined_at"] if loc.startswith("static/js/")}
        own[w["key"]] = set(seeds)
        stems = {by_name[f].stem for f in seeds if f in by_name} or {w["key"].lower()}
        seeds |= {s.rel for s in js for stem in stems
                  if s.name.lower().startswith(stem) or f"/{stem}/" in s.rel.lower()}
        seeds = {f for f in seeds if f in by_name and by_name[f].js_rel not in INFRA_FILES}
        frontier, seen = sorted(seeds), {f: 0 for f in seeds}
        depth = 0
        while frontier:
            depth += 1
            nxt = []
            for f in frontier:
                for d in sorted(graph.get(f, ())):
                    if d not in seen and by_name[d].js_rel not in INFRA_FILES:
                        seen[d] = depth
                        nxt.append(d)
            frontier = nxt
        for f, d in seen.items():
            cur = dist.setdefault(f, {})
            cur[w["key"]] = min(d, cur.get(w["key"], d))
    out = {}
    for f, per in sorted(dist.items()):
        best = min(per.values())
        keys = sorted(k for k, d in per.items() if d == best)
        elements = {next(w["element"] for w in windows if w["key"] == k) for k in keys}
        if len(keys) == 1 or (len(elements) == 1 and best == 0):
            out[f] = keys[0]
            continue
        builders = [k for k in keys if f in own.get(k, ())]
        if len(builders) == 1:
            out[f] = builders[0]
            continue
        stem = by_name[f].stem
        named = [k for k in keys if stem in tab_values.get(k, set())]
        if len(named) == 1:
            out[f] = named[0]
    return out


def collect_dialog_helpers(js: list[Source]) -> list[dict]:
    rows = []
    for helper in DIALOG_HELPERS:
        defined = ""
        files = []
        calls = 0
        for s in js:
            if re.search(rf"export\s+(?:async\s+)?function\s+{helper}\b", s.masked):
                defined = s.rel
            n = len(re.findall(rf"\b{helper}\s*\(", s.masked)) - len(re.findall(rf"function\s+{helper}\s*\(", s.masked))
            if n > 0:
                calls += n
                files.append(s.rel.removeprefix("static/js/"))
        if defined:
            rows.append({"helper": helper, "defined_in": defined, "calls": calls, "files": sorted(files)})
    return rows


def inventory(root: Path = REPO_ROOT) -> dict:
    """Whole inventory as plain data (``--json``)."""
    root = Path(root)
    index, js, css = load_sources(root)
    defined = _defined_ids(index, js)
    windows = collect_tool_windows(js)
    shortcuts = collect_shortcuts(js)
    toggle = collect_window_toggle(js)
    open_targets = collect_open_targets(js)
    menus = collect_context_menus(js)

    by_button = {}
    for w in windows:
        for b in w["launchers"]:
            by_button.setdefault(b, w["key"])
        w["defined_at"] = defined.get(w["element"], [])[:3]

    tabs = collect_tabs(index, js)
    index_windows, seen_el = [], set()
    for w in windows:  # first key wins for a shared element (memory/skills)
        m = re.search(rf"<(\w+)[^>]*\sid=\"{re.escape(w['element'])}\"", index.text)
        if m and w["element"] not in seen_el:
            seen_el.add(w["element"])
            end = _element_end(index.text, m.start(), m.group(1))
            index_windows.append((index.line(m.start()), index.line(end), w["key"]))
    index_windows.sort()

    def index_window(line: int) -> str:
        return next((k for a, b, k in reversed(index_windows) if a <= line <= b), "")

    graph = import_graph(js)
    # First pass: tabs in window's own files; they break distance ties.
    first = _window_files(windows, js, graph)
    tab_values: dict[str, set[str]] = {}
    for t in tabs:
        path, line = t["defined_at"].rsplit(":", 1)
        if path == index.rel:
            t["window"] = index_window(int(line))
        else:
            t["window"] = first.get(path, "")
        if t["window"]:
            tab_values.setdefault(t["window"], set()).add(t["value"].lower())
    file_window = _window_files(windows, js, graph, tab_values)
    for t in tabs:
        path = t["defined_at"].rsplit(":", 1)[0]
        if path != index.rel:
            t["window"] = file_window.get(path, "")

    for m in menus:
        m["window"] = file_window.get(m["file"], "")
    for w in windows:
        el_id = w["element"]
        keys = {x["key"] for x in windows if x["element"] == el_id}
        w["owner_files"] = sorted(f for f, k in file_window.items() if k in keys)
        w["context_menus"] = sorted({m["selector"] for m in menus if m["window"] in keys or f"#{el_id}" in m["selector"]})
        w["opener_selector"] = ", ".join(_sel(b) for b in w["launchers"])
        w["slash_open"] = sorted(n for n, ids in open_targets.items() if set(ids) & set(w["launchers"]))
        w["shortcuts"] = sorted(r["action"] for r in shortcuts if r["clicks"] and r["clicks"] in w["launchers"])
        if el_id in toggle:
            w["shortcuts"].append("settings (window toggle)")
        w["z_index"] = _css_z(css, f"#{el_id}")
    for r in shortcuts:
        r["window"] = by_button.get(r["clicks"], "")

    surfaces = collect_surfaces(index, js, css)
    tool_ids = {f"#{w['element']}" for w in windows}
    for r in surfaces:
        r["tool_window"] = r["name"] in tool_ids
        if r["file"] == index.rel:
            r["window"] = "" if r["tool_window"] else index_window(int(r["defined_at"].rsplit(":", 1)[1]))
            r["window"] = r["window"] if not r["tool_window"] else next(
                (w["key"] for w in windows if f"#{w['element']}" == r["name"]), "")
        else:
            r["window"] = file_window.get(r["file"], "")
    return {
        "tool_windows": windows,
        "surfaces": surfaces,
        "tabs": tabs,
        "context_menus": menus,
        "renderers": collect_renderers(js, menus, file_window),
        "shortcuts": shortcuts,
        "open_targets": [{"name": k, "launchers": v, "window": next((by_button[b] for b in v if b in by_button), "")}
                         for k, v in sorted(open_targets.items())],
        "dialog_helpers": collect_dialog_helpers(js),
        "file_window": dict(sorted(file_window.items())),
    }


def _cell(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (list, tuple)):
        v = ", ".join(f"`{x}`" if x else "" for x in v)
        return v.replace("|", "\\|") or "-"
    v = str(v)
    return v.replace("|", "\\|") if v else "-"


def _code(v: str) -> str:
    return f"`{v}`" if v else "-"


def _table(headers: list[str], rows: list[list]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(_cell(c) if not (isinstance(c, str) and c.startswith("`")) else c.replace("|", "\\|") for c in r) + " |")
    return out


def render_markdown(inv: dict) -> str:
    L = ["# Panel inventory", "",
         "Generated by `scripts/dev/panel_inventory.py` (todo X0). Do not edit by hand: rerun",
         "`python scripts/dev/panel_inventory.py` after UI changes; `--check` fails when this file is stale,",
         "`--json` prints the same data for sweep scripts.", "",
         "Columns are static-scan heuristics: *context menu* = a `registerContextMenu` selector whose",
         "row class appears in the renderer (or a registration in the window's own files); *empty state* =",
         "the renderer mentions an empty/\"No ...\" state; *built by* = enclosing JS function.", ""]
    s = inv
    kinds = {}
    for r in s["surfaces"]:
        kinds[r["kind"]] = kinds.get(r["kind"], 0) + 1
    L += ["## Summary", "",
          f"- Tool windows: {len(s['tool_windows'])}",
          f"- Dialogs / overlays / popups: {len(s['surfaces'])} ("
          + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) + ")",
          f"- Tabs: {len(s['tabs'])} in {len({t['group'] for t in s['tabs']})} groups",
          f"- Context-menu registrations: {len(s['context_menus'])}",
          f"- List/row renderers: {len(s['renderers'])} "
          f"({sum(1 for r in s['renderers'] if r['context_menu'])} with a context menu, "
          f"{sum(1 for r in s['renderers'] if r['empty_state'])} with an empty state)",
          f"- Keyboard shortcuts: {len(s['shortcuts'])}", ""]

    L += ["## Tool windows", ""]
    L += _table(["Window", "Element", "Built in", "Opener selector", "/open", "Shortcut", "Close", "Context menus", "z-index"],
                [[w["key"] + (f" ({w['mode']} mode)" if w["mode"] else ""), _code("#" + w["element"]),
                  w["defined_at"] or [w["source"]], _code(w["opener_selector"]), w["slash_open"], w["shortcuts"],
                  _code(w["close"]), w["context_menus"], ", ".join(w["z_index"])] for w in s["tool_windows"]])
    L += ["", "Each JS file belongs to the window whose own files import it most directly",
          "(`--json` lists them as `owner_files`); shared modules belong to none.", ""]
    L += ["", "## Dialogs, overlays and popups", ""]
    L += _table(["Surface", "Kind", "Window", "Defined at", "Built by", "role=dialog", "Tool window", "z-index"],
                [[_code(r["name"]), r["kind"], r["window"], r["defined_at"], _code(r["built_by"]), r["role_dialog"],
                  r["tool_window"], ", ".join(r["z_index"])] for r in s["surfaces"]])
    L += ["", "Shared dialog helpers:", ""]
    L += _table(["Helper", "Defined in", "Calls", "Files"],
                [[_code(h["helper"]), h["defined_in"], str(h["calls"]), h["files"]] for h in s["dialog_helpers"]])
    L += ["", "## Tabs", ""]
    L += _table(["Window", "Group", "Tab", "Label", "Defined at", "Opener selector"],
                [[t["window"], _code(t["group"]), t["value"], t["label"], t["defined_at"], _code(t["opener"])]
                 for t in s["tabs"]])
    L += ["", "## Context menus", ""]
    L += _table(["Selector", "Window", "Registered at", "Mirrors ... menu", "Options"],
                [[_code(m["selector"]), m["window"], f"{m['file']}:{m['line']}", m["mirrors_dots_menu"], m["options"]]
                 for m in s["context_menus"]])
    L += ["", "## List and row renderers", ""]
    L += _table(["Renderer", "Window", "Defined at", "Context menu", "Empty state", "... menu"],
                [[_code(r["function"]), r["window"], f"{r['file']}:{r['line']}", r["context_menu"], r["empty_state"],
                  r["dots_menu"]]
                 for r in s["renderers"]])
    L += ["", "## Keyboard shortcuts", ""]
    L += _table(["Action", "Default", "Clicks", "Window"],
                [[_code(r["action"]), _code(r["default"]), _code(_sel(r["clicks"]) if r["clicks"] else ""), r["window"]]
                 for r in s["shortcuts"]])
    L += ["", "## /open targets", ""]
    L += _table(["Name", "Clicks first of", "Window"],
                [[_code(o["name"]), o["launchers"], o["window"]] for o in s["open_targets"]])
    return "\n".join(L).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(REPO_ROOT), help="repository root (default: this checkout)")
    ap.add_argument("--out", default=None, help="markdown path (default: <root>/docs/panels.md)")
    ap.add_argument("--check", action="store_true", help="exit 1 when the markdown file is missing or stale")
    ap.add_argument("--json", action="store_true", help="print the inventory as JSON instead of writing markdown")
    args = ap.parse_args(argv)
    root = Path(args.root)
    out = Path(args.out) if args.out else root / DEFAULT_OUT
    inv = inventory(root)
    if args.json:
        json.dump(inv, sys.stdout, indent=2)
        sys.stdout.write("\n")
        return 0
    md = render_markdown(inv)
    if args.check:
        current = out.read_text(encoding="utf-8") if out.exists() else None
        if current != md:
            print(f"{out} is stale: run python scripts/dev/panel_inventory.py", file=sys.stderr)
            return 1
        print(f"{out} is up to date")
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(f"wrote {out} ({len(inv['tool_windows'])} tool windows, {len(inv['surfaces'])} surfaces, "
          f"{len(inv['tabs'])} tabs, {len(inv['context_menus'])} context menus, {len(inv['renderers'])} renderers)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
