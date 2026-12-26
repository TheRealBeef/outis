"""Open items in wiki pages. Pure: parse and edit text.

Structural only, no word lists. Tasks: list items ``- [ ]`` (any bullet, also inside ``>`` quotes; ``[x]``
done, ``[-]`` cancelled, other marks open), ``> [!todo]`` callouts (``[!done]`` = done), page frontmatter
``todo`` (list). Questions: ``- [?]`` and ``> [!question]`` (``faq`` / ``help`` too; ``+`` / ``-`` = fold
only). On the line: due ``📅 YYYY-MM-DD`` / ``due:: YYYY-MM-DD`` (also ``[due:: ...]``), scheduled ``⏳`` /
``scheduled::``, done ``✅`` / ``completion::``, owners ``@Name`` and ``[[links]]``, ``#tags``, block id
``^id``. Nesting by indent (sub-steps of a task). Fenced code ignored. Line numbers count body lines from 1.
"""
from __future__ import annotations

import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from src import constants as C

_FENCE_RE = re.compile(r"^\s*(?:>\s*)*(`{3,}|~{3,})")
_QUOTE_RE = re.compile(r"^((?:[ \t]*>[ \t]?)*)")
_TASK_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<bullet>[-*+]|\d{1,9}[.)])[ \t]+\[(?P<mark>[^\]\n])\][ \t]+(?P<text>\S.*)$")
_CALLOUT_RE = re.compile(r"^\[!(?P<kind>[A-Za-z][\w-]*)\](?P<fold>[+-]?)[ \t]*(?P<title>.*)$")
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
_BLOCK_RE = re.compile(r"[ \t]\^([A-Za-z0-9-]+)[ \t]*$")
_DATE = r"(\d{4}-\d{2}-\d{2})"
_DUE_RES = (re.compile(r"📅️?[ \t]*" + _DATE), re.compile(r"[\[(]?\bdue::[ \t]*" + _DATE + r"[\])]?"))
_SCHED_RES = (re.compile(r"⏳️?[ \t]*" + _DATE), re.compile(r"[\[(]?\bscheduled::[ \t]*" + _DATE + r"[\])]?"))
_DONE_RES = (re.compile(r"✅️?[ \t]*" + _DATE), re.compile(r"[\[(]?\bcompletion::[ \t]*" + _DATE + r"[\])]?"))
_OWNER_RE = re.compile(r"(?<![\w.@/])@([A-Za-z][\w-]*(?:\.[\w-]+)*)")
_LINK_RE = re.compile(r"(?<!!)\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|[^\]\n]*)?\]\]")
_TAG_RE = re.compile(r"(?:(?<=\s)|^)#([A-Za-z][\w/-]*)")
_TODO_CALLOUTS = {"todo": "open", "done": "done"}
_QUESTION_CALLOUTS = ("question", "faq", "help")
_MARKS = {" ": "open", "x": "done", "X": "done", "-": "cancelled"}


class ItemError(ValueError):
    """Bad handle / item gone / wrong kind (message for the model / user)."""


# ── parse ─────────────────────────────────────────────────────────────────

def _quote_prefix(line: str) -> Tuple[str, str]:
    m = _QUOTE_RE.match(line)
    pre = m.group(1) if m else ""
    return (pre, line[len(pre):]) if ">" in pre else ("", line)


def _first(res, text: str) -> Optional[str]:
    for rx in res:
        m = rx.search(text)
        if m:
            return m.group(1)
    return None


def clean_text(text: str) -> str:
    """Item text without date fields, done stamp and block id (task titles, display)."""
    t = _BLOCK_RE.sub("", " " + str(text or ""))
    for rx in _DUE_RES + _SCHED_RES + _DONE_RES:
        t = rx.sub("", t)
    return " ".join(t.split())[:C.OPEN_ITEMS_TEXT_CHARS]


def _fields(text: str) -> Dict[str, Any]:
    owners = [m.group(1).rstrip(".") for m in _OWNER_RE.finditer(text)]
    links = [m.group(1).strip() for m in _LINK_RE.finditer(text)]
    tags = [m.group(1) for m in _TAG_RE.finditer(text)]
    block = _BLOCK_RE.search(text)
    out: Dict[str, Any] = {"text": clean_text(text)}
    for key, res in (("due", _DUE_RES), ("scheduled", _SCHED_RES), ("done_on", _DONE_RES)):
        val = _first(res, text)
        if val:
            out[key] = val
    if owners:
        out["owners"] = list(dict.fromkeys(owners))
    if links:
        out["links"] = list(dict.fromkeys(links))
    if tags:
        out["tags"] = list(dict.fromkeys(tags))
    if block:
        out["block"] = block.group(1)
    return out


def _indent_width(s: str) -> int:
    return len(s.replace("\t", "    "))


def parse(body: Any, frontmatter: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Every item: {line, type, status, form list | callout | fm, text, heading, parent, depth, due, scheduled,
    done_on, owners, links, tags, block, children}. ``line`` 1-based in the body (fm items: 0, ``n`` = index)."""
    lines = str(body or "").split("\n")
    items: List[Dict[str, Any]] = []
    heading = ""
    fence: Optional[str] = None
    stack: List[Tuple[int, str, Dict[str, Any]]] = []
    callout: Optional[Dict[str, Any]] = None
    callout_pre = ""
    i = 0
    while i < len(lines):
        raw = lines[i]
        n = i + 1
        i += 1
        fm = _FENCE_RE.match(raw)
        if fence is not None:
            if fm and fm.group(1).startswith(fence):
                fence = None
            continue
        if fm:
            fence = fm.group(1)[0] * 3
            continue
        pre, line = _quote_prefix(raw)
        if callout is not None and not pre.startswith(callout_pre.rstrip()):
            callout = None
        if not pre:
            hm = _HEADING_RE.match(line)
            if hm:
                heading, stack, callout = hm.group(2).strip(), [], None
                continue
        if pre:
            cm = _CALLOUT_RE.match(line.strip())
            if cm and line.strip():
                kind, fold = cm.group("kind").lower(), cm.group("fold")
                title = cm.group("title").strip()
                callout = None
                if kind in _TODO_CALLOUTS or kind in _QUESTION_CALLOUTS:
                    text, j = title, i
                    if not text:
                        while j < len(lines):
                            p2, l2 = _quote_prefix(lines[j])
                            if not p2:
                                break
                            if l2.strip() and not _TASK_RE.match(l2):
                                text = l2.strip()
                                break
                            if _TASK_RE.match(l2):
                                break
                            j += 1
                    if text:
                        is_q = kind in _QUESTION_CALLOUTS
                        item = {"line": n, "type": "question" if is_q else "task", "form": "callout",
                                "status": "open" if is_q else _TODO_CALLOUTS[kind],
                                "heading": heading, "depth": 0, **_fields(text)}
                        items.append(item)
                        callout, callout_pre = item, pre
                stack = []
                continue
        tm = _TASK_RE.match(line)
        if not tm:
            if line.strip() and not pre and not line[:1].isspace():
                stack = []
            continue
        mark = tm.group("mark")
        indent = _indent_width(tm.group("indent"))
        while stack and (stack[-1][1] != pre or stack[-1][0] >= indent):
            stack.pop()
        parent = stack[-1][2] if stack else (callout if callout is not None and pre else None)
        is_q = mark == "?"
        item = {"line": n, "type": "question" if is_q else "task", "form": "list",
                "status": "open" if is_q else _MARKS.get(mark, "open"), "heading": heading,
                "depth": (parent.get("depth", 0) + 1) if parent else 0, **_fields(tm.group("text"))}
        if parent is not None:
            item["parent"] = parent["line"]
            parent["children"] = parent.get("children", 0) + 1
        items.append(item)
        stack.append((indent, pre, item))
        if len(items) >= C.OPEN_ITEMS_PAGE_MAX:
            break
    todo = (frontmatter or {}).get("todo")
    for k, entry in enumerate(todo if isinstance(todo, list) else [] if todo in (None, "") else [todo]):
        text = " ".join(str(entry or "").split())
        if text and len(items) < C.OPEN_ITEMS_PAGE_MAX:
            items.append({"line": 0, "n": k + 1, "type": "task", "form": "fm", "status": "open", "heading": "",
                          "depth": 0, **_fields(text)})
    return items


# ── handles ───────────────────────────────────────────────────────────────

def handle(path: str, item: Dict[str, Any]) -> str:
    """``Page#L12``, ``Page#^block`` when the line has one, ``Page#todo2`` for frontmatter to-dos."""
    page = str(path or "")[:-3] if str(path or "").lower().endswith(".md") else str(path or "")
    if item.get("form") == "fm":
        return f"{page}#todo{item.get('n', 1)}"
    if item.get("block"):
        return f"{page}#^{item['block']}"
    return f"{page}#L{item['line']}"


def split_handle(ref: Any) -> Tuple[str, str]:
    """(page ref, anchor) of a handle. Raises ItemError."""
    text = str(ref or "").strip()
    if text.startswith("[[") and text.endswith("]]"):
        text = text[2:-2]
    page, sep, anchor = text.rpartition("#")
    if not sep or not page.strip() or not re.fullmatch(r"L\d+|\^[A-Za-z0-9-]+|todo\d+", anchor.strip()):
        raise ItemError("An item handle is Page#L<line>, Page#^<block id> or Page#todo<n> (from a query).")
    return page.strip(), anchor.strip()


def plain(body: Any, anchor: str) -> Optional[Dict[str, Any]]:
    """A line that is no item (an answered question) by ``L<n>`` / ``^block``: {line, form} for ``cut``."""
    lines = str(body or "").split("\n")
    n = None
    if anchor.startswith("L") and anchor[1:].isdigit() and 0 < int(anchor[1:]) <= len(lines):
        n = int(anchor[1:])
    elif anchor.startswith("^"):
        n = next((k + 1 for k, l in enumerate(lines) if (m := _BLOCK_RE.search(l)) and m.group(1) == anchor[1:]), None)
    if n is None or not lines[n - 1].strip() or _HEADING_RE.match(lines[n - 1]):
        return None
    pre, line = _quote_prefix(lines[n - 1])
    return {"line": n, "form": "callout" if pre and _CALLOUT_RE.match(line.strip()) else "list", "type": "line",
            "text": clean_text(line.strip().lstrip("-*+ ")), "status": "settled"}


def find(items: List[Dict[str, Any]], anchor: str) -> Dict[str, Any]:
    """The item an anchor names. Raises ItemError."""
    for it in items:
        if anchor.startswith("^") and it.get("block") == anchor[1:]:
            return it
        if anchor.startswith("L") and it.get("form") != "fm" and str(it["line"]) == anchor[1:]:
            return it
        if anchor.startswith("todo") and it.get("form") == "fm" and str(it.get("n")) == anchor[4:]:
            return it
    raise ItemError(f"No open item at #{anchor} (the page changed?): query again for fresh handles.")


# ── edit (body text in, body text out) ────────────────────────────────────

def _lines(body: str) -> List[str]:
    return str(body or "").split("\n")


def _with_field(line: str, rx_list, value: Optional[str], emoji: str) -> str:
    """Set (``value``) or drop (None) a date field; a new one goes before the block id."""
    for rx in rx_list:
        if rx.search(line):
            if value is None:
                gone = rx.sub("", line, count=1)
                lead = gone[:len(gone) - len(gone.lstrip())]
                return lead + re.sub(r"[ \t]{2,}", " ", gone[len(lead):]).rstrip()
            return rx.sub(lambda m: m.group(0).replace(m.group(1), value), line, count=1)
    if value is None:
        return line
    block = _BLOCK_RE.search(line)
    if block:
        return line[:block.start()].rstrip() + f" {emoji} {value}" + line[block.start():]
    return line.rstrip() + f" {emoji} {value}"


def block_end(lines: List[str], item: Dict[str, Any]) -> int:
    """Index (0-based, exclusive) after the item's own lines: its sub-steps / the callout body."""
    idx = item["line"] - 1
    pre, line = _quote_prefix(lines[idx])
    if item.get("form") == "callout":
        j = idx + 1
        while j < len(lines) and _quote_prefix(lines[j])[0].rstrip() and \
                _quote_prefix(lines[j])[0].startswith(pre.rstrip()):
            j += 1
        return j
    tm = _TASK_RE.match(line)
    indent = _indent_width(tm.group("indent")) if tm else _indent_width(line[:len(line) - len(line.lstrip())])
    j = idx + 1
    while j < len(lines):
        p2, l2 = _quote_prefix(lines[j])
        if p2 != pre or not l2.strip():
            if not l2.strip() and j + 1 < len(lines):
                p3, l3 = _quote_prefix(lines[j + 1])
                if p3 == pre and l3.strip() and _indent_width(l3[:len(l3) - len(l3.lstrip())]) > indent:
                    j += 1
                    continue
            break
        if _indent_width(l2[:len(l2) - len(l2.lstrip())]) <= indent:
            break
        j += 1
    return j


def set_done(body: str, item: Dict[str, Any], done: bool, today: str) -> str:
    """Tick / untick a task line (``✅ date`` added / dropped) or a todo callout (``[!todo]`` <-> ``[!done]``)."""
    if item.get("form") == "fm":
        raise ItemError("A page to-do (frontmatter todo) is done by removing it: use tick.")
    lines = _lines(body)
    idx = item["line"] - 1
    pre, line = _quote_prefix(lines[idx])
    if item.get("form") == "callout":
        if item["type"] != "task":
            raise ItemError("That is a question: answer it.")
        new = re.sub(r"\[!(todo|done)\]", "[!done]" if done else "[!todo]", line, count=1, flags=re.I)
    else:
        tm = _TASK_RE.match(line)
        if not tm:
            raise ItemError("That line is no longer a task: query again.")
        if item["type"] == "question" and done:
            raise ItemError("That is a question: answer it.")
        a, b = tm.start("mark"), tm.end("mark")
        new = line[:a] + ("x" if done else " ") + line[b:]
        new = _with_field(new, _DONE_RES, today if done else None, "✅")
    lines[idx] = pre + new
    return "\n".join(lines)


def _settled(text: str, answer: str, statement: str) -> str:
    """Question text -> ``Q → answer`` or the agent's settled statement; block id, owners and tags kept."""
    block = _BLOCK_RE.search(text)
    tail = block.group(0).rstrip() if block else ""
    core = text[:block.start()].rstrip() if block else text.rstrip()
    if not statement:
        return f"{core} → {answer}{tail}"
    keep = [f"@{o}" for o in (m.group(1) for m in _OWNER_RE.finditer(core)) if f"@{o}" not in statement]
    keep += [f"#{g}" for g in (m.group(1) for m in _TAG_RE.finditer(core)) if f"#{g}" not in statement]
    return " ".join([statement] + keep) + tail


def answer(body: str, item: Dict[str, Any], text: str, today: str, statement: str = "") -> str:
    """Settle a question in place: list ``- [?] Q`` -> ``- Q → answer`` (marker gone, sub-lines kept); callout ``>
    [!question]`` -> ``> [!note]`` whose question line reads ``Q → answer``. ``statement`` = the settled
    sentence instead of Q + answer."""
    if item["type"] != "question":
        raise ItemError("That is a task, not a question.")
    words = " ".join(str(text or "").split())[:C.OPEN_ITEMS_ANSWER_CHARS]
    statement = " ".join(str(statement or "").split())[:C.OPEN_ITEMS_ANSWER_CHARS]
    if not words and not statement:
        raise ItemError("Write the answer.")
    lines = _lines(body)
    idx = item["line"] - 1
    pre, line = _quote_prefix(lines[idx])
    if item.get("form") == "callout":
        cm = _CALLOUT_RE.match(line.strip())
        if not cm:
            raise ItemError("That callout is no longer a question: query again.")
        lead = line[:len(line) - len(line.lstrip())]
        title = cm.group("title").strip()
        if title:
            lines[idx] = pre + f"{lead}[!note] " + _settled(title, words, statement)
        else:
            lines[idx] = pre + f"{lead}[!note]"
            j = idx + 1
            while j < len(lines):
                p2, l2 = _quote_prefix(lines[j])
                if not p2:
                    break
                if l2.strip() and not _TASK_RE.match(l2):
                    ind = l2[:len(l2) - len(l2.lstrip())]
                    lines[j] = p2 + ind + _settled(l2.strip(), words, statement)
                    break
                j += 1
    else:
        tm = _TASK_RE.match(line)
        if not tm:
            raise ItemError("That line is no longer a question: query again.")
        lines[idx] = pre + tm.group("indent") + tm.group("bullet") + " " + _settled(tm.group("text"), words, statement)
    return "\n".join(lines)


def cut(body: str, item: Dict[str, Any]) -> Tuple[str, List[str]]:
    """Remove the item with its sub-steps; (new body, removed lines dedented to the margin)."""
    lines = _lines(body)
    idx = item["line"] - 1
    end = block_end(lines, item)
    taken = lines[idx:end]
    rest = lines[:idx] + lines[end:]
    pre = _quote_prefix(taken[0])[0] if item.get("form") == "list" else ""
    if pre:
        taken = [_quote_prefix(t)[1] for t in taken]
    first = taken[0]
    lead = first[:len(first) - len(first.lstrip())]
    out = [t[len(lead):] if t.startswith(lead) else t.lstrip() for t in taken]
    return "\n".join(rest), out


def paste(body: str, block: List[str], heading: Optional[str] = None) -> str:
    """Append ``block`` at the end of the section under ``heading`` (made at the end if missing), else the end."""
    lines = _lines(body.rstrip("\n"))
    if heading:
        want = heading.strip().lstrip("#").strip().casefold()
        at = None
        for k, line in enumerate(lines):
            hm = _HEADING_RE.match(line)
            if hm and hm.group(2).strip().casefold() == want:
                at = k
                level = len(hm.group(1))
                j = k + 1
                while j < len(lines):
                    h2 = _HEADING_RE.match(lines[j])
                    if h2 and len(h2.group(1)) <= level:
                        break
                    j += 1
                while j > k + 1 and not lines[j - 1].strip():
                    j -= 1
                lines[j:j] = block
                return "\n".join(lines) + "\n"
        if at is None:
            lines += ["", f"## {heading.strip().lstrip('#').strip()}"] + block
            return "\n".join(lines) + "\n"
    if lines and lines[-1].strip() and not _TASK_RE.match(_quote_prefix(lines[-1])[1]):
        lines.append("")
    return "\n".join(lines + block) + "\n"


def new_block_id() -> str:
    return C.OPEN_ITEM_BLOCK_PREFIX + secrets.token_hex(3)


def schedule_line(body: str, item: Dict[str, Any], day: str) -> Tuple[str, str]:
    """``📅 day`` on the line (replacing a due field) and a block id; (new body, block id)."""
    if item.get("form") == "fm":
        raise ItemError("A page to-do (frontmatter todo) can't be scheduled; move it into the page first.")
    lines = _lines(body)
    idx = item["line"] - 1
    pre, line = _quote_prefix(lines[idx])
    new = _with_field(line, _DUE_RES, day, "📅")
    block = item.get("block")
    if not block:
        block = new_block_id()
        new = new.rstrip() + f" ^{block}"
    lines[idx] = pre + new
    return "\n".join(lines), block


def unschedule_line(body: str, item: Dict[str, Any], prev_due: Optional[str]) -> str:
    """Drop the scheduled date (back to ``prev_due`` when the line had one) and an app-made block id."""
    lines = _lines(body)
    idx = item["line"] - 1
    pre, line = _quote_prefix(lines[idx])
    new = _with_field(line, _DUE_RES, prev_due or None, "📅")
    if str(item.get("block") or "").startswith(C.OPEN_ITEM_BLOCK_PREFIX):
        new = _BLOCK_RE.sub("", new).rstrip()
    lines[idx] = pre + new
    return "\n".join(lines)
