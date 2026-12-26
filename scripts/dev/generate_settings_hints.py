#!/usr/bin/env python3
"""Write the settings hints the web shows (static/js/settings/cardDefs.js) as JSON.

    python scripts/dev/generate_settings_hints.py [--check]

Reads every object literal in cardDefs.js that has ``key: '<setting>'`` and a plain string
``hint: '...'`` (template literals with ``${}`` and computed hints skipped). Output:
resources/settings/hints.json ({key: hint}, sorted); GET /api/auth/settings/specs serves it.
A key listed twice with different hints keeps the first.
--check: exit 1 when the file differs from what cardDefs.js gives now.
"""
import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SOURCE_PATH = REPO_ROOT / "static" / "js" / "settings" / "cardDefs.js"
EXTRA_SOURCES = (REPO_ROOT / "static" / "js" / "settings" / "visualDefs.js",)
OUTPUT_PATH = REPO_ROOT / "resources" / "settings" / "hints.json"

_REGEX_AFTER = set("(,=:[!&|?{};+-*%<>~^") | {"return", "typeof", "case"}
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0"}


def _string(src: str, i: int) -> tuple[str, int, bool]:
    """String literal at i -> (value, end index, plain). Template with ${} is not plain."""
    q = src[i]
    out, j, plain = [], i + 1, True
    while j < len(src):
        c = src[j]
        if c == "\\":
            n = src[j + 1]
            if n == "u":
                if src[j + 2] == "{":
                    end = src.index("}", j)
                    out.append(chr(int(src[j + 3:end], 16)))
                    j = end + 1
                else:
                    out.append(chr(int(src[j + 2:j + 6], 16)))
                    j += 6
                continue
            if n == "x":
                out.append(chr(int(src[j + 2:j + 4], 16)))
                j += 4
                continue
            if n == "\n":
                j += 2
                continue
            out.append(_ESCAPES.get(n, n))
            j += 2
            continue
        if q == "`" and c == "$" and src[j + 1:j + 2] == "{":
            plain = False
            depth, j = 1, j + 2
            while depth and j < len(src):
                if src[j] in "'\"`":
                    _, j, _ = _string(src, j)
                    continue
                depth += {"{": 1, "}": -1}.get(src[j], 0)
                j += 1
            continue
        if c == q:
            return "".join(out), j + 1, plain
        out.append(c)
        j += 1
    raise ValueError(f"unterminated string at {i}")


def _tokens(src: str):
    """(kind, value, plain) tokens: str, punct, word. Comments and regex literals dropped."""
    i, prev = 0, None
    while i < len(src):
        c = src[i]
        if c.isspace():
            i += 1
        elif src.startswith("//", i):
            i = src.find("\n", i) if "\n" in src[i:] else len(src)
        elif src.startswith("/*", i):
            i = src.index("*/", i) + 2
        elif c in "'\"`":
            val, i, plain = _string(src, i)
            prev = ("str", val, plain)
            yield prev
        elif c == "/" and (prev is None or (prev[0] == "punct" and prev[1] in _REGEX_AFTER)
                           or (prev[0] == "word" and prev[1] in _REGEX_AFTER)):
            j, in_class = i + 1, False
            while j < len(src):
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    in_class = True
                elif src[j] == "]":
                    in_class = False
                elif src[j] == "/" and not in_class:
                    break
                j += 1
            i = j + 1
            while i < len(src) and src[i].isalpha():
                i += 1
            prev = ("word", "<regex>", True)
        elif c.isalnum() or c in "_$":
            j = i
            while j < len(src) and (src[j].isalnum() or src[j] in "_$"):
                j += 1
            prev = ("word", src[i:j], True)
            yield prev
            i = j
        else:
            prev = ("punct", c, True)
            yield prev
            i += 1


def extract(src: str) -> dict[str, str]:
    """{setting key: hint} from cardDefs.js source."""
    toks = list(_tokens(src))
    out: dict[str, str] = {}
    stack: list[dict] = []
    for n, (kind, val, plain) in enumerate(toks):
        if kind != "punct":
            continue
        if val in "{[(":
            stack.append({"_obj": val == "{"})
        elif val in "}])":
            frame = stack.pop() if stack else {}
            if frame.get("_obj") and isinstance(frame.get("key"), str) and isinstance(frame.get("hint"), str):
                out.setdefault(frame["key"], frame["hint"])
        elif val == ":" and stack and stack[-1].get("_obj") and n >= 1 and n + 2 < len(toks):
            name = toks[n - 1]
            value, after = toks[n + 1], toks[n + 2]
            if (name[0] == "word" and name[1] in ("key", "hint") and value[0] == "str" and value[2]
                    and after[0] == "punct" and after[1] in ",}"):
                stack[-1].setdefault(name[1], value[1])
    return dict(sorted(out.items()))


def render() -> str:
    hints = extract(SOURCE_PATH.read_text(encoding="utf-8"))
    for extra in EXTRA_SOURCES:
        for key, hint in extract(extra.read_text(encoding="utf-8")).items():
            hints.setdefault(key, hint)
    return json.dumps(dict(sorted(hints.items())), indent=1, ensure_ascii=False) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="fail when the JSON is stale")
    args = ap.parse_args(argv)
    text = render()
    current = OUTPUT_PATH.read_text(encoding="utf-8") if OUTPUT_PATH.exists() else ""
    if args.check:
        if current != text:
            print(f"{OUTPUT_PATH.relative_to(REPO_ROOT)} is stale: run {Path(__file__).relative_to(REPO_ROOT)}")
            return 1
        return 0
    if current != text:
        OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT_PATH.write_text(text, encoding="utf-8")
        print(f"wrote {OUTPUT_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
