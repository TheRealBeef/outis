"""Mermaid source -> template fields (flowchart / graph, stateDiagram, sequenceDiagram, timeline, mindmap,
pie). Subset; unsupported diagram kinds and lines get errors naming the line and a fix. The result renders
through the normal template (so ``animate`` works too).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals.schema import VisualError

SUPPORTED = ("flowchart / graph", "stateDiagram", "sequenceDiagram", "timeline", "mindmap", "pie")
_OTHER = {
    "classdiagram": "network (classes as nodes) or flowchart",
    "erdiagram": "network (entities as nodes, relations as labelled links)",
    "gantt": "timeline (one event per task) or a bar chart",
    "journey": "process (one step per stage)",
    "gitgraph": "timeline or flowchart",
    "quadrantchart": "scatter",
    "xychart-beta": "bar or line",
    "xychart": "bar or line",
    "sankey-beta": "flowchart (labelled arrows) or a recipe transfer",
    "requirementdiagram": "flowchart",
    "c4context": "flowchart",
    "block-beta": "flowchart",
    "packet-beta": "table",
    "architecture-beta": "network",
    "kanban": "comparison (columns as options)",
    "radar-beta": "bar",
}
_KEYS = ("source", "mermaid", "code", "text", "diagram")
EXAMPLE = '{"source": "flowchart LR\\n  A[Start] --> B{Ready?}\\n  B -->|yes| C[Ship]\\n  B -->|no| A", "animate": "flow"}'


def describe() -> str:
    return "\n".join([
        "mermaid: Mermaid source drawn as the matching template (same look, any animate mode).",
        "  source*: the Mermaid text (no ``` fence needed); other fields (title, subtitle, note, theme, width, "
        "font, style, animate, numbered, direction) go to the template and win over the source.",
        "  flowchart TD|LR / graph: A[box] B(round) C{diamond} D((circle)) E([stadium]) F[[sub]] G>flag]; "
        "A --> B, A -->|label| B, A -- label --> B, A -.-> B (dashed), A ==> B, A --- B, chains A --> B --> C, "
        "A & B --> C; subgraph Title ... end = colour group; classDef / style / click lines are skipped.",
        "  stateDiagram(-v2): s1 --> s2 : label, [*] --> s1 (start), s1 --> [*] (end), state \"Name\" as s1.",
        "  sequenceDiagram: participant A as Alice, actor B; A->>B: text (sync), A-->>B: reply (dashed), "
        "A-)B: async; Note over A,B: text; autonumber; loop/alt/opt/par headers become notes.",
        "  timeline: title X; 2021 : Event : Another event; section Name.",
        "  mindmap: indented lines under one root, e.g. root((Trip)) / Travel / Train.",
        "  pie: title X; \"Label\" : 42.",
        "  Not supported: " + ", ".join(sorted(_OTHER)) + " (the error names the template to use).",
        "Example: " + EXAMPLE,
    ])


def _err(msg: str, line: int = 0, text: str = "") -> VisualError:
    where = f"mermaid line {line}: " if line else "mermaid: "
    shown = f" ({text.strip()[:120]!r})" if text.strip() else ""
    return VisualError(f"{where}{msg}{shown}.\n\n{describe()}")


def _clean_label(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'`":
        s = s[1:-1]
    s = s.strip("`")
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"</?(b|i|em|strong|u)>", "", s, flags=re.I)
    s = s.replace("**", "").replace("&quot;", '"').replace("#quot;", '"').replace("&amp;", "&")
    return " ".join(s.split())


def _lines(source: str) -> List[Tuple[int, str]]:
    """(line number, text) without comments, directives, frontmatter and fences."""
    raw = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    in_front = False
    for i, ln in enumerate(raw, 1):
        s = ln.rstrip()
        st = s.strip()
        if st.startswith("```"):
            continue
        if st == "---" and (not out or in_front):
            in_front = not in_front
            if in_front:
                out.append((i, "\x00front"))
            continue
        if in_front:
            out.append((i, "\x00" + st))
            continue
        if st.startswith("%%"):
            continue
        if "%%" in s and not st.startswith("%%{"):
            s = s[:s.index("%%")].rstrip()
        out.append((i, s))
    return out


def to_template(fields: Dict[str, Any], notes: Optional[List[str]] = None) -> Tuple[str, Dict[str, Any]]:
    """(template name, template fields) or VisualError."""
    if isinstance(fields, str):
        fields = {"source": fields}
    if not isinstance(fields, dict):
        raise _err("fields must be an object like " + EXAMPLE)
    notes = notes if notes is not None else []
    key = next((k for k in fields if str(k).lower() in _KEYS), None)
    source = fields.get(key) if key else None
    if not isinstance(source, str) or not source.strip():
        raise _err("give the Mermaid text as source, e.g. " + EXAMPLE)
    extra = {k: v for k, v in fields.items() if k != key}
    lines = _lines(source)
    front_title = ""
    body = []
    for n, s in lines:
        if s.startswith("\x00"):
            m = re.match(r"^\x00title:\s*(.+)$", s)
            if m:
                front_title = _clean_label(m.group(1))
            continue
        if s.strip():
            body.append((n, s))
    if not body:
        raise _err("the source is empty after comments; start with a diagram type such as flowchart TD")
    n0, head = body[0]
    rest = body[1:]
    if ";" in head:
        head, tail = head.split(";", 1)
        rest = ([(n0, tail)] if tail.strip() else []) + rest
    word = head.strip().split()[0]
    kind = word.lower()
    if kind in ("flowchart", "graph"):
        template, out = "flowchart", _flowchart(head, rest, notes)
    elif kind in ("statediagram", "statediagram-v2"):
        template, out = "flowchart", _state(rest, notes)
    elif kind == "sequencediagram":
        template, out = "sequence", _sequence(rest, notes)
    elif kind == "timeline":
        template, out = "timeline", _timeline(rest, notes)
    elif kind == "mindmap":
        template, out = "mindmap", _mindmap(rest, notes)
    elif kind == "pie":
        template, out = "pie", _pie(head, rest, notes)
    elif kind in _OTHER:
        raise _err(f"{word} is not supported; supported: {', '.join(SUPPORTED)}. For this one use the "
                   f"{_OTHER[kind]} template with fields instead", n0, head)
    else:
        raise _err(f"unknown diagram type {word!r}; the first line must be one of: flowchart TD, graph LR, "
                   "stateDiagram-v2, sequenceDiagram, timeline, mindmap, pie", n0, head)
    if front_title and not out.get("title"):
        out["title"] = front_title
    out.update(extra)
    return template, out


# ── flowchart ─────────────────────────────────────────────────────────────

_ID = re.compile(r"[A-Za-z0-9_À-￿][\w.À-￿]*")
_SHAPES = [("(((", ")))", "circle"), ("((", "))", "circle"), ("([", "])", "round"), ("[[", "]]", "box"),
           ("[(", ")]", "box"), ("{{", "}}", "box"), ("[/", "/]", "box"), ("[\\", "\\]", "box"),
           ("[/", "\\]", "box"), ("[\\", "/]", "box"), ("[", "]", "box"), ("(", ")", "round"),
           ("{", "}", "diamond"), (">", "]", "note")]
_MID = re.compile(r"(<)?(--|==|-\.)\s+(?![->=.])(.+?)\s+(-{2,}|={2,}|\.-+)([>ox])?(?=\s|$|[\w\"(\[{])")
_PLAIN = re.compile(r"(<)?(-{2,}|={2,}|-\.+-)(>|[ox](?=\s))?")
_STYLE_LINE = re.compile(r"^\s*(classDef|class|style|linkStyle|click|direction|accTitle|accDescr)\b")


class _Flow:
    def __init__(self, notes: List[str]):
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: List[Dict[str, Any]] = []
        self.group: List[str] = []
        self.notes = notes
        self.flags: set = set()

    def node(self, nid: str, label: Optional[str] = None, shape: Optional[str] = None):
        n = self.nodes.get(nid)
        if n is None:
            n = {"id": nid, "label": nid, "shape": "box"}
            if self.group:
                n["group"] = self.group[-1]
            self.nodes[nid] = n
        if label is not None:
            n["label"] = label or nid
            n["shape"] = shape or "box"
        return nid


def _read_node(s: str, pos: int, fl: _Flow, ln: int, text: str) -> Tuple[Optional[str], int]:
    while pos < len(s) and s[pos] == " ":
        pos += 1
    m = _ID.match(s, pos)
    if not m:
        return None, pos
    nid = m.group(0)
    pos = m.end()
    if s.startswith("@{", pos):
        raise _err("the new @{ shape: ... } node syntax is not supported; use A[label], A(label), A{label} or "
                   "A((label))", ln, text)
    opened = ""
    for op, cl, shape in _SHAPES:
        if s.startswith(op, pos):
            opened = opened or op
            j = pos + len(op)
            if j < len(s) and s[j] == '"':
                q = s.find('"', j + 1)
                if q < 0:
                    raise _err("unclosed quote in a node label", ln, text)
                end = s.find(cl, q + 1)
            else:
                end = s.find(cl, j)
            if end < 0:
                continue
            fl.node(nid, _clean_label(s[j:end]), shape)
            pos = end + len(cl)
            break
    else:
        if opened:
            raise _err(f"node {nid} opens {opened} but never closes it", ln, text)
        fl.node(nid)
    if s.startswith(":::", pos):
        m2 = re.match(r":::[\w-]+", s[pos:])
        pos += m2.end() if m2 else 3
        fl.flags.add("class")
    return nid, pos


def _read_group(s: str, pos: int, fl: _Flow, ln: int, text: str) -> Tuple[List[str], int]:
    ids = []
    while True:
        nid, pos = _read_node(s, pos, fl, ln, text)
        if nid is None:
            break
        ids.append(nid)
        k = pos
        while k < len(s) and s[k] == " ":
            k += 1
        if k < len(s) and s[k] == "&":
            pos = k + 1
            continue
        break
    return ids, pos


def _read_edge(s: str, pos: int):
    """(style, label, has_head) and new pos, or None."""
    while pos < len(s) and s[pos] == " ":
        pos += 1
    m = _MID.match(s, pos)
    if m:
        op = m.group(2)
        return ("dashed" if op == "-." else "solid", _clean_label(m.group(3)), bool(m.group(5))), m.end()
    m = _PLAIN.match(s, pos)
    if not m:
        return None, pos
    op = m.group(2)
    head = bool(m.group(3)) or bool(m.group(1))
    style = "dashed" if "." in op else "solid"
    pos = m.end()
    label = ""
    k = pos
    while k < len(s) and s[k] == " ":
        k += 1
    if k < len(s) and s[k] == "|":
        end = s.find("|", k + 1)
        if end < 0:
            return ("bad", "unclosed |label|", False), pos
        label = _clean_label(s[k + 1:end])
        pos = end + 1
    return (style, label, head), pos


def _flow_statement(s: str, fl: _Flow, ln: int, text: str):
    pos = 0
    left, pos = _read_group(s, pos, fl, ln, text)
    if not left:
        raise _err("expected a node id (letters, digits, _) at the start, e.g. A[Start] --> B", ln, text)
    while True:
        edge, pos2 = _read_edge(s, pos)
        if edge is None:
            break
        style, label, head = edge
        if style == "bad":
            raise _err(label, ln, text)
        right, pos = _read_group(s, pos2, fl, ln, text)
        if not right:
            raise _err("an arrow needs a node on both sides, e.g. A --> B", ln, text)
        if not head:
            fl.flags.add("nohead")
        for a in left:
            for b in right:
                e = {"from": a, "to": b}
                if label:
                    e["label"] = label
                if style == "dashed":
                    e["style"] = "dashed"
                fl.edges.append(e)
        left = right
    if s[pos:].strip():
        raise _err(f"could not read {s[pos:].strip()[:40]!r}; arrows are -->, ---, -.->, ==>, with labels "
                   "-->|text| or -- text -->", ln, text)


def _flow_body(rest, fl: _Flow, *, state: bool = False):
    for ln, raw in rest:
        for stmt in [x for x in raw.split(";") if x.strip()]:
            st = stmt.strip()
            low = st.lower()
            if low.startswith("subgraph"):
                m = re.match(r"subgraph\s+(?:(\S+)\s*\[(.+?)\]|\"(.+?)\"|(.+))$", st, re.I)
                title = ""
                if m:
                    title = _clean_label(m.group(2) or m.group(3) or m.group(4) or m.group(1) or "")
                fl.group.append(title or f"group {len(fl.group) + 1}")
                continue
            if low == "end":
                if fl.group:
                    fl.group.pop()
                continue
            if _STYLE_LINE.match(st):
                if low.startswith("direction") and state:
                    d = st.split()[-1].upper() if len(st.split()) > 1 else ""
                    fl.flags.add("dir:" + d)
                fl.flags.add("style")
                continue
            if state:
                _state_statement(st, fl, ln, raw)
            else:
                _flow_statement(st, fl, ln, raw)


def _flow_out(fl: _Flow, direction: str) -> Dict[str, Any]:
    if not fl.edges:
        raise _err("a flowchart needs at least one arrow, e.g. A --> B")
    if "nohead" in fl.flags:
        fl.notes.append("Lines without arrow heads (---) are drawn as arrows.")
    if "style" in fl.flags or "class" in fl.flags:
        fl.notes.append("Mermaid styling (classDef, style, class, click) is not used; the theme colours apply.")
    return {"nodes": list(fl.nodes.values()), "edges": fl.edges, "direction": direction}


def _flowchart(head: str, rest, notes) -> Dict[str, Any]:
    parts = head.split()
    d = parts[1].upper() if len(parts) > 1 else "TB"
    if d not in ("TB", "TD", "BT", "LR", "RL"):
        raise _err(f"unknown direction {parts[1]!r}: TD, TB, BT, LR or RL", 1, head)
    if d in ("BT", "RL"):
        notes.append(f"Direction {d} is drawn as {'TB' if d == 'BT' else 'LR'}.")
    fl = _Flow(notes)
    _flow_body(rest, fl)
    return _flow_out(fl, "LR" if d in ("LR", "RL") else "TB")


# ── stateDiagram ──────────────────────────────────────────────────────────

_STATE_EDGE = re.compile(r"^(\[\*\]|[\w.À-￿]+)\s*-->\s*(\[\*\]|[\w.À-￿]+)\s*(?::\s*(.*))?$")


def _state_statement(st: str, fl: _Flow, ln: int, raw: str):
    m = re.match(r'^state\s+"(.+?)"\s+as\s+(\w+)', st)
    if m:
        fl.node(m.group(2), _clean_label(m.group(1)), "round")
        return
    m = re.match(r"^state\s+(\w+)\s*\{?\s*$", st)
    if m:
        fl.group.append(m.group(1))
        return
    if st == "}":
        if fl.group:
            fl.group.pop()
        return
    if st.lower().startswith("note "):
        fl.flags.add("note")
        return
    m = _STATE_EDGE.match(st)
    if m:
        a, b, label = m.group(1), m.group(2), m.group(3)
        if a == "[*]":
            a = fl.node("start", "Start", "start")
        else:
            fl.node(a) if a in fl.nodes else fl.node(a, a, "round")
        if b == "[*]":
            b = fl.node("end", "End", "end")
        else:
            fl.node(b) if b in fl.nodes else fl.node(b, b, "round")
        e = {"from": a, "to": b}
        if label:
            e["label"] = _clean_label(label)
        fl.edges.append(e)
        return
    m = re.match(r"^([\w.À-￿]+)\s*:\s*(.+)$", st)
    if m:
        nid = m.group(1)
        fl.node(nid, _clean_label(m.group(2)), "round")
        return
    m = re.match(r"^([\w.À-￿]+)$", st)
    if m:
        fl.node(m.group(1), m.group(1), "round")
        return
    raise _err('expected s1 --> s2 : label, [*] --> s1, state "Name" as s1 or s1 : description', ln, raw)


def _state(rest, notes) -> Dict[str, Any]:
    fl = _Flow(notes)
    _flow_body(rest, fl, state=True)
    if "note" in fl.flags:
        notes.append("State notes are not drawn.")
    d = next((f[4:] for f in fl.flags if f.startswith("dir:")), "TB")
    fl.flags.discard("style")
    return _flow_out(fl, "LR" if d in ("LR", "RL") else "TB")


# ── sequenceDiagram ───────────────────────────────────────────────────────

_MSG = re.compile(r"^(.+?)\s*(<<-->>|<<->>|-->>|->>|-->|->|--x|-x|--\)|-\))\s*([+-]?)(.+?)\s*:\s*(.*)$")
_MSG_NOTEXT = re.compile(r"^(.+?)\s*(<<-->>|<<->>|-->>|->>|-->|->|--x|-x|--\)|-\))\s*([+-]?)(.+?)\s*$")
_BLOCKS = ("loop", "alt", "else", "opt", "par", "and", "critical", "option", "break", "rect")


def _sequence(rest, notes) -> Dict[str, Any]:
    names: Dict[str, str] = {}
    order: List[str] = []
    msgs: List[Dict[str, Any]] = []
    out: Dict[str, Any] = {}
    skipped = set()

    def who(token: str) -> str:
        token = _clean_label(token)
        if token not in names:
            names[token] = token
            order.append(token)
        return names[token]

    for ln, raw in rest:
        st = raw.strip()
        low = st.lower()
        m = re.match(r"^(participant|actor)\s+(.+?)(?:\s+as\s+(.+))?$", st, re.I)
        if m:
            pid, alias = _clean_label(m.group(2)), _clean_label(m.group(3) or m.group(2))
            names[pid] = alias
            if alias not in order:
                order.append(alias)
            continue
        if low == "autonumber" or low.startswith("autonumber "):
            out["numbered"] = True
            continue
        m = re.match(r"^title\s*:?\s*(.+)$", st, re.I)
        if m:
            out["title"] = _clean_label(m.group(1))
            continue
        m = re.match(r"^note\s+(left of|right of|over)\s+([^:]+):\s*(.+)$", st, re.I)
        if m:
            over = [who(x) for x in m.group(2).split(",") if x.strip()]
            msgs.append({"note": _clean_label(m.group(3)), "over": over})
            continue
        word = low.split()[0] if low else ""
        if word in _BLOCKS:
            label = st[len(word):].strip()
            msgs.append({"note": f"{word}: {_clean_label(label)}" if label else word, "over": None})
            continue
        if word in ("end", "activate", "deactivate", "box", "create", "destroy", "links", "link", "properties"):
            if word != "end":
                skipped.add(word)
            continue
        m = _MSG.match(st) or _MSG_NOTEXT.match(st)
        if m:
            a, arrow, b = m.group(1), m.group(2), m.group(4)
            text = _clean_label(m.group(5)) if m.re is _MSG else ""
            style = "reply" if arrow.startswith("--") or arrow == "<<-->>" else "sync"
            if arrow in ("-)", "--)"):
                style = "async"
            msgs.append({"from": who(a), "to": who(b), "text": text, "style": style})
            continue
        raise _err("expected A->>B: text, A-->>B: reply, participant A as Alice or Note over A: text", ln, raw)
    if not msgs:
        raise _err("a sequence diagram needs at least one message, e.g. Alice->>Bob: Hello")
    ends = [order[0], order[-1]] if order else []
    for m in msgs:
        if m.get("note") is not None and m.get("over") is None:
            m["over"] = ends
    if skipped:
        notes.append("Skipped: " + ", ".join(sorted(skipped)) + ".")
    out.update({"participants": order, "messages": msgs})
    return out


# ── timeline ──────────────────────────────────────────────────────────────

def _timeline(rest, notes) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    events: List[Dict[str, Any]] = []
    section = ""
    for ln, raw in rest:
        st = raw.strip()
        m = re.match(r"^title\s+(.+)$", st, re.I)
        if m:
            out["title"] = _clean_label(m.group(1))
            continue
        m = re.match(r"^section\s+(.+)$", st, re.I)
        if m:
            section = _clean_label(m.group(1))
            continue
        if st.startswith(":"):
            if not events:
                raise _err("a ': event' line needs a period line before it, e.g. 2021 : Launch", ln, raw)
            events[-1]["_more"] += [_clean_label(x) for x in st[1:].split(":") if x.strip()]
            continue
        parts = [x for x in st.split(":")]
        if len(parts) < 2 or not parts[0].strip():
            raise _err("expected period : event (: more events), e.g. 2021 : Launch : First users", ln, raw)
        items = [_clean_label(x) for x in parts[1:] if x.strip()]
        events.append({"date": _clean_label(parts[0]), "title": items[0] if items else _clean_label(parts[0]),
                       "_more": items[1:], "_section": section})
    if not events:
        raise _err("a timeline needs at least one line like 2021 : Launch")
    clean = []
    for e in events:
        detail = "; ".join(e["_more"])
        if e["_section"]:
            detail = f"{e['_section']}: {detail}" if detail else e["_section"]
        ev = {"date": e["date"], "title": e["title"]}
        if detail:
            ev["detail"] = detail
        clean.append(ev)
    out["events"] = clean
    return out


# ── mindmap ───────────────────────────────────────────────────────────────

_MM_SHAPES = [("((", "))"), ("))", "(("), (")", "("), ("{{", "}}"), ("[", "]"), ("(", ")")]


def _mm_label(s: str) -> str:
    s = re.sub(r":::[\w\s-]+$", "", s.strip()).strip()
    m = _ID.match(s)
    if m:
        rest = s[m.end():]
        for op, cl in _MM_SHAPES:
            if rest.startswith(op) and rest.endswith(cl) and len(rest) >= len(op) + len(cl):
                return _clean_label(rest[len(op):len(rest) - len(cl)])
    for op, cl in _MM_SHAPES:
        if s.startswith(op) and s.endswith(cl) and len(s) >= len(op) + len(cl):
            return _clean_label(s[len(op):len(s) - len(cl)])
    return _clean_label(s)


def _mindmap(rest, notes) -> Dict[str, Any]:
    stack: List[Tuple[int, Dict[str, Any]]] = []
    root = None
    icons = False
    for ln, raw in rest:
        st = raw.strip()
        if st.startswith("::icon"):
            icons = True
            continue
        indent = len(raw) - len(raw.lstrip(" \t"))
        node = {"label": _mm_label(st), "children": []}
        if not node["label"]:
            continue
        if root is None:
            root = node
            stack = [(indent, root)]
            continue
        if indent <= stack[0][0]:
            raise _err("a mind map has one root; indent every other line under it", ln, raw)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        stack[-1][1]["children"].append(node)
        stack.append((indent, node))
    if root is None:
        raise _err("a mind map needs a root line, e.g. root((Topic))")
    if not root["children"]:
        raise _err("a mind map needs at least one branch indented under the root")
    if icons:
        notes.append("Mind map icons are not drawn.")

    def tidy(n):
        kids = [tidy(k) for k in n["children"]]
        return {"label": n["label"], "children": kids} if kids else n["label"]
    r = tidy(root)
    return {"root": r if isinstance(r, dict) else {"label": r, "children": []}}


# ── pie ───────────────────────────────────────────────────────────────────

def _pie(head: str, rest, notes) -> Dict[str, Any]:
    out: Dict[str, Any] = {"donut": False}
    m = re.search(r"\btitle\s+(.+)$", head, re.I)
    if m:
        out["title"] = _clean_label(m.group(1))
    slices = []
    for ln, raw in rest:
        st = raw.strip()
        m = re.match(r"^title\s+(.+)$", st, re.I)
        if m:
            out["title"] = _clean_label(m.group(1))
            continue
        if st.lower() == "showdata":
            continue
        m = re.match(r'^"(.+?)"\s*:\s*([-+]?\d+(?:\.\d+)?)\s*$', st)
        if not m:
            raise _err('expected "Label" : number', ln, raw)
        slices.append({"label": _clean_label(m.group(1)), "value": float(m.group(2))})
    if not slices:
        raise _err('a pie needs slices like "Dogs" : 42')
    out["slices"] = slices
    return out
