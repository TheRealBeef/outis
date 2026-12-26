"""Queryable map of the app manual, cached per process."""
from __future__ import annotations

import math
import re
import threading
from typing import Any, Dict, Iterable, List, Optional, Tuple

KINDS = ("section", "topic", "tool", "action", "setting", "slash", "builtin", "wizard", "shortcut")
KIND_ALIASES = {
    "sections": "section", "topics": "topic", "subsection": "topic", "subsections": "topic",
    "tools": "tool", "actions": "action", "tool_action": "action", "settings": "setting",
    "slash_command": "slash", "slash_commands": "slash", "command": "slash", "commands": "slash",
    "builtins": "builtin", "automation": "builtin", "automations": "builtin", "job": "builtin",
    "jobs": "builtin", "wizards": "wizard", "shortcuts": "shortcut", "keybind": "shortcut",
}
_COVERAGE_KINDS = (("settings", "setting"), ("slash", "slash"), ("actions", "builtin"),
                   ("wizards", "wizard"), ("shortcuts", "shortcut"))
_REFERENCE_PAGES = {"tool": "Tools", "slash": "Slash commands", "builtin": "Automations built-ins",
                    "wizard": "Wizards"}

PANEL_AREAS: Dict[str, Tuple[str, ...]] = {
    "calendar": ("tasks",), "tasks": ("tasks",), "todos": ("tasks",), "email": ("email",),
    "inbox": ("email",), "mail": ("email",), "library": ("documents", "reference-shelf"),
    "documents": ("documents", "reference-shelf"), "reference": ("reference-shelf",),
    "document": ("documents",), "editor": ("documents",), "wiki": ("wiki", "wiki-structure"),
    "vault": ("vault",), "keys": ("vault",), "secrets": ("vault",), "passwords": ("vault",), "trust": ("trust",),
    "organise": ("organise", "organise_checks"), "tidy": ("organise", "organise_checks"),
    "harvest": ("harvest",), "review": ("system-review",), "home": ("home",), "dashboard": ("home",),
    "dock": ("dock",), "layouts": ("layouts",), "themes": ("themes",), "theme": ("themes",),
    "wizards": ("wizards",), "backups": ("data",), "data": ("data",),
    "automations": ("automations",), "research": ("research",),
    "project": ("projects", "project-progress"), "projects": ("projects", "project-progress"),
    "entities": ("entities", "entity-sources"), "contacts": ("entities",), "memory": ("memory", "rule-checks"),
    "skills": ("integrations",), "notes": ("notes",), "settings": ("settings",), "chat": ("chat",),
    "lookout": ("lookout", "lookout-settings"), "gallery": ("media", "studio_create"),
    "photos": ("media",), "images": ("media",),
    "plans": ("plans",), "hosts": ("hosts",), "models": ("hosts",),
    "workspace": ("workspace", "files"), "files": ("files",), "shell": ("files",), "terminal": ("files",),
    "forge": ("forge",), "git": ("forge",), "forgejo": ("forge",),
    "machines": ("machines",), "claude code": ("machines",), "tmux": ("machines",),
    "phone": ("phone",), "integrations": ("integrations",), "mcp": ("integrations",),
    "approvals": ("safety", "rule-checks"), "rules": ("rule-checks",), "trash": ("safety",), "windows": ("windows", "dock", "layouts", "decisions"),
    "top bar": ("windows", "decisions"), "needs you": ("decisions",), "notifications": ("decisions",),
    "web": ("web",), "browser": ("web",), "visuals": ("visuals",),
    "context": ("context", "context-settings"),
    "sessions": ("agents", "chat"),
    "helpers": ("continuations",), "wakeups": ("continuations",), "continuations": ("continuations",), "loops": ("continuations",),
    "lists": ("lists",), "ticktick": ("ticktick",), "open-items": ("open-items",), "scheduled-send": ("email-jobs",),
    "scheduler": ("automation-runs",), "reading-notes": ("web-reading",), "wiki-review": ("wiki-review",),
    "timeline": ("timeline",),
    "formats": ("formats",), "format": ("formats",),
    "video": ("video",), "videos": ("video",),
    "storyboard": ("storyboard",), "storyboards": ("storyboard",),
    "studio": ("visuals", "studio_create", "studio_library", "cutout_studio"),
}
DEFAULT_LIMIT = 8
AREA_LIMIT = 40
MAX_LIMIT = 40
SUMMARY_CHARS = 160

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)")
_TICKED = re.compile(r"`([^`\n]{1,80})`")
_BOLD = re.compile(r"\*\*([^*\n]{1,60})\*\*")
_WIKILINK = re.compile(r"\[\[([^\[\]|]+?)(?:\|([^\]]*))?\]\]")
_TOKEN = re.compile(r"[a-z0-9_/]+")
_STOP = frozenset({"a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "how", "do", "i",
                   "is", "it", "my", "me", "what", "where", "can", "you", "this", "that", "from", "by", "at"})

_lock = threading.Lock()
_cache: Dict[str, Any] = {}


def reset_cache() -> None:
    with _lock:
        _cache.clear()


# ── parsing ───────────────────────────────────────────────────────────────

def _plain(text: str) -> str:
    """Markdown line -> plain one-liner (links to names, no bullets)."""
    s = _WIKILINK.sub(lambda m: m.group(2) or m.group(1).split("/")[-1], str(text or ""))
    s = re.sub(r"^\s*(?:[-*+]|\d+\.)\s+", "", s)
    if s.lstrip().startswith("|"):
        cells = [c.strip() for c in s.strip().strip("|").split("|") if c.strip()]
        s = (cells[0] + ": " + "; ".join(cells[1:])) if len(cells) > 1 else " ".join(cells)
    s = s.replace("**", "").replace("`", "")
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > SUMMARY_CHARS:
        s = s[: SUMMARY_CHARS - 3].rstrip() + "..."
    return s


def _tokens(text: str) -> List[str]:
    out = []
    for tok in _TOKEN.findall(str(text or "").lower()):
        tok = tok.strip("/") if tok != "/" else ""
        if not tok or tok in _STOP:
            continue
        out.append(tok)
    return out


def _stem(tok: str) -> str:
    for suffix in ("ies", "es", "s"):
        if len(tok) > 4 and tok.endswith(suffix):
            return tok[: -len(suffix)] + ("y" if suffix == "ies" else "")
    return tok


def parse_sections(body: str) -> List[Dict[str, Any]]:
    """``##``/``###`` sections in order: ``{level, heading, parent, text}``."""
    out: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    parent = ""
    in_fence = False
    for line in (body or "").split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        m = None if in_fence else _HEADING.match(line)
        if m and len(m.group(1)) in (2, 3):
            level, heading = len(m.group(1)), m.group(2).strip()
            if level == 2:
                parent = heading
            current = {"level": level, "heading": heading, "parent": "" if level == 2 else parent, "lines": []}
            out.append(current)
            continue
        if m and len(m.group(1)) == 1:
            current = None
            continue
        if current is not None:
            current["lines"].append(line)
    for sec in out:
        sec["text"] = "\n".join(sec.pop("lines")).strip()
    return out


_LINK_LINE = re.compile(r"^\s*[-*]\s*(?:`[^`]+`(?:,\s*)?)+:\s*\[\[[^\]]+\]\]\s*$")


def _summary(text: str) -> str:
    """First meaningful line under heading, else linked items."""
    linked: List[str] = []
    for line in (text or "").split("\n"):
        if not line.strip() or re.match(r"^\s*\|[\s:|-]+\|\s*$", line):
            continue
        if _LINK_LINE.match(line):
            linked += _TICKED.findall(line.split(":", 1)[0])
            continue
        if line.lstrip().startswith("|") and re.search(r"\|\s*(Action|Name|Key|Setting)\s*\|", line):
            continue
        return _plain(line)
    return _plain("Links: " + ", ".join(linked)) if linked else ""


# ── building ──────────────────────────────────────────────────────────────

def _link(page: str, heading: str = "") -> str:
    from src.constants import VAULT_MANUAL_FOLDER
    return f"{VAULT_MANUAL_FOLDER}/{page}" + (f"#{heading}" if heading else "")


def _mentions(text: str, item: str, kind: str) -> bool:
    if kind == "slash":
        return re.search(r"(?<![\w/])/" + re.escape(item) + r"(?![\w-])", text) is not None
    return f"`{item}`" in text or f"`{item}:" in text or f"`{item} " in text or f"`{item}=" in text


def _pick_section(sections: List[Dict[str, Any]], item: str, kind: str, *,
                  tool: str = "") -> Optional[Dict[str, Any]]:
    """Area-page section best explaining ``item``; never See also."""
    best, best_score = None, 0.0
    for sec in sections:
        if sec["heading"] == "See also" or sec["parent"] == "See also":
            continue
        text = sec["text"]
        head = sec["heading"].lower()
        named = head in (item.lower(), f"/{item.lower()}") or (kind == "tool" and item.lower() in _tokens(head))
        if not named and not _mentions(text, item, kind):
            continue
        score = 1.0
        if named:
            score += 6
        if sec["level"] == 3:
            score += 2
            if sec["parent"] == "Agent tools" and kind in ("tool", "action"):
                score += 1
        if kind == "action" and tool:
            if f"`{tool}`" in text or tool in head:
                score += 2
            elif sec["parent"] == "Agent tools":
                score += 1
        if kind == "tool" and sec["heading"] == "Agent tools":
            score += 0.5
        if score > best_score:
            best, best_score = sec, score
    return best


def _line_mentioning(text: str, item: str, kind: str) -> str:
    for line in (text or "").split("\n"):
        if _mentions(line, item, kind):
            return _plain(line)
    return ""


def _tool_actions() -> Dict[str, List[str]]:
    from src.vault.manual import reference as mr
    out: Dict[str, List[str]] = {}
    for name, fn in mr._schemas().items():
        prop = ((fn.get("parameters") or {}).get("properties") or {}).get("action") or {}
        enum = prop.get("enum") if isinstance(prop, dict) else None
        if isinstance(enum, list) and enum:
            out[name] = [str(a) for a in enum]
    return out


def _tool_summary(tool: str) -> str:
    from src.vault.manual import reference as mr
    fn = mr._schemas().get(tool) or {}
    desc = mr.outis_text(str(fn.get("description") or ""))
    first = re.split(r"(?<=[.!?])\s", re.sub(r"\s+", " ", desc).strip(), maxsplit=1)[0]
    return _plain(first) or "Internal tool (no schema)."


def _entry(area: Dict[str, Any], sec: Optional[Dict[str, Any]], kind: str, **extra: Any) -> Dict[str, Any]:
    page = area["page"]
    heading = sec["heading"] if sec else ""
    text = sec["text"] if sec else ""
    ticked = [t for t in _TICKED.findall(text) if re.fullmatch(r"[\w/.:-]{2,60}", t)]
    words = _tokens(heading) + [t.lower() for t in ticked[:12]] + \
        [b.lower() for b in _BOLD.findall(text)[:8]]
    keywords = list(dict.fromkeys(w for w in words if w))[:20]
    entry = {"area": area["id"], "page": page, "heading": heading, "kind": kind, "tool": "", "action": "",
             "summary": _summary(text) if sec else area.get("summary", ""), "keywords": keywords,
             "link": _link(page, heading), "ref": "", "parent": sec["parent"] if sec else ""}
    entry.update({k: v for k, v in extra.items() if v is not None})
    entry["_text"] = " ".join([page, heading, entry.get("summary", ""), text]).lower()
    entry["_tokens"] = frozenset(_stem(t) for t in _tokens(entry["_text"]))
    entry["_head"] = frozenset(_stem(t) for t in _tokens(" ".join([heading, entry["tool"], entry["action"],
                                                                     str(entry.get("item") or "")])))
    entry["_page"] = frozenset(_stem(t) for t in _tokens(page))
    return entry


def build() -> Dict[str, Any]:
    """{"areas": [...], "entries": [...], "pages": {page: [sections]}} (uncached)."""
    from src.vault.manual import installer as manual_installer
    from src.vault.manual import reference as mr
    sources = manual_installer.source_pages()
    tool_names = set(mr.tool_names())
    areas: List[Dict[str, Any]] = []
    entries: List[Dict[str, Any]] = []
    pages: Dict[str, List[Dict[str, Any]]] = {}
    by_id: Dict[str, Dict[str, Any]] = {}
    for area in mr.areas():
        src = sources.get(f"{area['page']}.md")
        if not src:
            continue
        secs = parse_sections(src["body"])
        pages[area["page"]] = secs
        by_id[area["id"]] = area
        areas.append({"area": area["id"], "page": area["page"], "summary": area.get("summary") or src["summary"],
                      "link": _link(area["page"]),
                      "topics": [s["heading"] for s in secs if s["level"] == 3]})
        for i, sec in enumerate(secs):
            if sec["heading"] == "See also":
                continue
            tools = sorted({t for t in _TICKED.findall(sec["text"]) if t in tool_names})
            entry = _entry(area, sec, "topic" if sec["level"] == 3 else "section", tools=tools)
            if not entry["summary"]:
                kids = [s["heading"] for s in secs[i + 1:] if s["parent"] == sec["heading"]]
                entry["summary"] = _plain("Topics: " + ", ".join(kids)) if kids else sec["heading"]
            entries.append(entry)
    from src.constants import MANUAL_AGENT_FOLDER
    for rel, src in sorted(sources.items()):
        if not rel.startswith(MANUAL_AGENT_FOLDER + "/") or not src["area"]:
            continue
        ref = {"id": src["area"], "page": rel[:-3], "summary": src["summary"]}
        secs = parse_sections(src["body"])
        pages[ref["page"]] = secs
        for sec in secs:
            entries.append(_entry(ref, sec, "topic" if sec["level"] == 3 else "section"))
    actions = _tool_actions()
    for tool in sorted(tool_names):
        area_def = mr.area_of("tools", tool)
        if not area_def or area_def["page"] not in pages:
            continue
        secs = pages[area_def["page"]]
        sec = _pick_section(secs, tool, "tool")
        entries.append(_entry(area_def, sec, "tool", tool=tool, summary=_tool_summary(tool),
                              ref=_link("Reference/" + _REFERENCE_PAGES["tool"], tool), tools=[tool]))
        for action in actions.get(tool, []):
            asec = _pick_section(secs, action, "action", tool=tool) or sec
            line = _line_mentioning(asec["text"], action, "action") if asec else ""
            entries.append(_entry(area_def, asec, "action", tool=tool, action=action,
                                  summary=line or f"{tool} action {action}.",
                                  ref=_link("Reference/" + _REFERENCE_PAGES["tool"], tool), tools=[tool]))
    inv = mr.inventory()
    for cov_kind, kind in _COVERAGE_KINDS:
        for item in inv.get(cov_kind) or []:
            area_def = mr.area_of(cov_kind, item)
            if not area_def or area_def["page"] not in pages:
                continue
            sec = _pick_section(pages[area_def["page"]], item, kind)
            line = _line_mentioning(sec["text"], item, kind) if sec else ""
            ref_page = _REFERENCE_PAGES.get(kind)
            ref = _link("Reference/" + ref_page, f"/{item}" if kind == "slash" else item) if ref_page else ""
            label = f"/{item}" if kind == "slash" else item
            entries.append(_entry(area_def, sec, kind, item=label, summary=line or f"{kind} {label}.",
                                  ref=ref, tool=""))
    df: Dict[str, int] = {}
    for e in entries:
        for tok in e["_tokens"]:
            df[tok] = df.get(tok, 0) + 1
    n = max(1, len(entries))
    idf = {tok: math.log((n + 1) / (count + 0.5)) for tok, count in df.items()}
    return {"areas": areas, "entries": entries, "pages": pages, "idf": idf}


def _data() -> Dict[str, Any]:
    with _lock:
        if "data" not in _cache:
            _cache["data"] = build()
        return _cache["data"]


def entries() -> List[Dict[str, Any]]:
    return _data()["entries"]


def area_index() -> List[Dict[str, Any]]:
    return [dict(a) for a in _data()["areas"]]


# ── querying ──────────────────────────────────────────────────────────────

def resolve_areas(value: Any) -> Optional[set]:
    """Area ids for area filter. None = no filter; empty set = no match."""
    values = value if isinstance(value, (list, tuple, set)) else str(value or "").split(",")
    wanted = [str(v or "").strip().lower() for v in values if str(v or "").strip()]
    if not wanted:
        return None
    ids: set = set()
    for raw in wanted:
        ids |= _resolve_one(raw.replace("manual/", "").split("#", 1)[0].strip())
    return ids


def _resolve_one(raw: str) -> set:
    ids = {a["area"] for a in _data()["areas"] if raw in (a["area"], a["page"].lower())}
    if not ids:
        ids = set(PANEL_AREAS.get(raw, ()))
    if not ids:
        ids = {a["area"] for a in _data()["areas"]
               if raw in a["page"].lower() or any(raw == w for w in _tokens(a["page"]))}
    return ids


def normalize_kind(value: Any) -> str:
    k = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return KIND_ALIASES.get(k, k)


def _split_tool(value: Any) -> Tuple[str, str]:
    """Tool spec in any accepted form -> (tool, action)."""
    raw = str(value or "").strip().lower()
    if not raw:
        return "", ""
    raw = raw.replace("action=", " ").replace("action:", " ")
    parts = [p for p in re.split(r"[\s.:#/]+", raw) if p]
    return (parts[0], parts[1] if len(parts) > 1 else "") if parts else ("", "")


def query(*, query: str = "", area: Any = "", tool: str = "", action: str = "", panel: str = "",
          kind: str = "", limit: Optional[int] = None) -> Dict[str, Any]:
    """Filter map -> {"entries", "total", "areas", "error"?}; no filter: {"index"}."""
    tool_name, tool_action = _split_tool(tool)
    action = str(action or "").strip().lower() or tool_action
    kind_n = normalize_kind(kind)
    q = str(query or "").strip()
    panel = str(panel or "").strip().lower()
    if not any((q, area, tool_name, action, panel, kind_n)):
        return {"index": area_index()}
    if kind_n and kind_n not in KINDS:
        return {"error": f"Unknown kind '{kind}'. Kinds: {', '.join(KINDS)}."}
    area_ids = resolve_areas(area)
    if area_ids is not None and not area_ids:
        return {"error": f"No manual area '{area}'. Areas: "
                         + ", ".join(a["area"] for a in _data()["areas"]) + "."}
    panel_ids: Optional[set] = None
    panel_words: List[str] = []
    if panel:
        panel_ids = set(PANEL_AREAS.get(panel, ())) or (resolve_areas(panel) or set())
        if not panel_ids:
            panel_words = [_stem(t) for t in _tokens(panel)]
    words = [_stem(t) for t in _tokens(q)]
    area_only = area_ids is not None and not (q or tool_name or action or panel or kind_n)
    if limit is None:
        limit = AREA_LIMIT if area_only else DEFAULT_LIMIT
    limit = max(1, min(int(limit), MAX_LIMIT))
    idf = _data()["idf"]
    scored = []
    for order, e in enumerate(entries()):
        if area_ids is not None and e["area"] not in area_ids:
            continue
        if panel_ids is not None and panel_ids and e["area"] not in panel_ids:
            continue
        if panel_words and not all(w in e["_tokens"] for w in panel_words):
            continue
        if kind_n and e["kind"] != kind_n:
            continue
        if area_only and e["kind"] not in ("section", "topic"):
            continue
        score = 0.0
        if tool_name:
            if e["tool"] == tool_name:
                score += 6 if e["kind"] == "tool" and not action else 4
            elif tool_name in (e.get("tools") or ()):
                score += 2
            else:
                continue
        if action:
            if e["kind"] == "action" and e["action"] == action:
                score += 6
            elif e["kind"] == "action" or action not in e["_tokens"]:
                continue
        if words:
            hit = [w for w in words if w in e["_tokens"]]
            if not hit:
                continue
            score += sum(2 * idf.get(w, 1.0) for w in hit)
            score += sum(2 * idf.get(w, 1.0) for w in words if w in e["_head"])
            score += sum(0.5 * idf.get(w, 1.0) for w in words if w in e["_page"])
            score += 3 * len(hit) / len(words)
        if panel and e["heading"] == "Where in the UI":
            score += 3
        score += {"topic": 0.6, "tool": 0.5, "action": 0.4, "section": 0.3}.get(e["kind"], 0.0)
        scored.append((-score, order, e))
    scored.sort(key=lambda r: (r[0], r[1]))
    if area_only:
        scored.sort(key=lambda r: r[1])
    if not (tool_name or action or kind_n):
        seen, unique = set(), []
        for row in scored:
            if row[2]["link"] not in seen:
                seen.add(row[2]["link"])
                unique.append(row)
        scored = unique
    out = [public(e) for _s, _o, e in scored[:limit]]
    return {"entries": out, "total": len(scored), "areas": sorted(area_ids) if area_ids else None}


def tool_pointers(names: Iterable[str]) -> List[str]:
    """Granted / detailed tools -> one ``Manual/<Page>#<Heading>: tools`` line per section."""
    by_tool = {e["tool"]: e["link"] for e in entries() if e["kind"] == "tool"}
    groups: Dict[str, List[str]] = {}
    for name in names:
        link = by_tool.get(str(name or ""))
        if link and name not in groups.setdefault(link, []):
            groups[link].append(name)
    return [f"- {link}: {', '.join(tools)}" for link, tools in groups.items() if tools]


def public(entry: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in entry.items() if not k.startswith("_")}


# ── text for the agent ────────────────────────────────────────────────────

def _entry_line(e: Dict[str, Any]) -> str:
    what = e["kind"]
    if e.get("tool"):
        what += f" {e['tool']}" + (f" action={e['action']}" if e.get("action") else "")
    elif e.get("item"):
        what += f" {e['item']}"
    line = f"- {e['link']} ({e['area']}; {what})"
    if e.get("summary"):
        line += f": {e['summary']}"
    return line


def render(result: Dict[str, Any]) -> str:
    if "index" in result:
        lines = ["Manual areas. Narrow with find_wiki action=manual and area / tool / panel / kind / query; "
                 "read a section with find_wiki action=read target=\"Manual/<Page>#<Heading>\"."]
        lines += [f"- {a['area']}: {a['link']}: {a['summary']}" for a in result["index"]]
        return "\n".join(lines)
    rows = result.get("entries") or []
    if not rows:
        return ("No manual entries match. Try fewer filters, another word, or find_wiki action=manual "
                "with no filters for the area list.")
    head = (f"Manual map: {len(rows)} of {result.get('total', len(rows))} matches. Read one before acting: "
            "find_wiki action=read target=\"<link>\".")
    return "\n".join([head] + [_entry_line(e) for e in rows])


def section_text(page: str, heading: str, *, limit: int = 0) -> str:
    """One shipped area-page section; '' when absent."""
    from src.vault import extras as vault_extras
    from src.vault.manual import installer as manual_installer
    src = manual_installer.source_pages().get(f"{page}.md")
    if not src:
        return ""
    text = vault_extras._section(src["body"], heading) or ""
    if limit and len(text) > limit:
        text = text[:limit].rsplit("\n", 1)[0].rstrip() + "\n..."
    return text


def sections_for(areas: Iterable[str], words: str = "", *, max_sections: int = 2,
                 chars: int = 2400, agent_tools: bool = False) -> List[Dict[str, str]]:
    """Most relevant shipped sections for a pane, at most ``chars`` total; ``agent_tools``: the primary
    page's Agent tools section too (the pane's area guide)."""
    ids = [a for a in areas if a]
    if not ids:
        return []
    by_area = {a["area"]: a for a in _data()["areas"]}
    picks: List[Tuple[str, str]] = []
    primary = by_area.get(ids[0])
    if primary:
        picks.append((primary["page"], "Where in the UI"))
        if agent_tools:
            picks.append((primary["page"], "Agent tools"))
            max_sections += 1
    if words.strip():
        found = query(query=words, area=ids, kind="topic", limit=max_sections)
        for e in found.get("entries") or []:
            picks.append((e["page"], e["heading"]))
    elif primary and primary["topics"]:
        picks.append((primary["page"], primary["topics"][0]))
    out: List[Dict[str, str]] = []
    budget = chars
    seen = set()
    for page, heading in picks:
        if len(out) >= max_sections or budget <= 200 or (page, heading) in seen:
            continue
        seen.add((page, heading))
        text = section_text(page, heading, limit=budget)
        if not text:
            continue
        budget -= len(text)
        out.append({"id": _link(page, heading), "text": text})
    return out


def item_section(kind: str, item: str, *, chars: int = 1200) -> Optional[Dict[str, str]]:
    """Section explaining one item -> {"id", "text"} or None."""
    kind = normalize_kind(kind)
    label = f"/{item}" if kind == "slash" and not str(item).startswith("/") else str(item)
    for e in entries():
        if e["kind"] != kind or not e["heading"]:
            continue
        if (e.get("item") or e.get("tool")) == label:
            text = section_text(e["page"], e["heading"], limit=chars)
            return {"id": e["link"], "text": text} if text else None
    return None
