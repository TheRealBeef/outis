"""Rules and preferences lines on the Rules page and project pages.

Structure only, never wording. Rules page ``Profile/Rules.md``:
- lines before any ``##`` heading, under ``## Rules`` or under any other ``##`` heading: rules, always on;
- ``## Preferences``: preferences, always on;
- ``## When using <tool>``: rules (``### Preferences`` sub-heading or a ``kind:pref`` line comment: preferences),
  only in turns whose offered tool set holds that tool (or a tool of that family);
- ``## In <Folder>/``: same kinds, added to the first wiki result in that folder per turn;
- ``## Preferences on request``: ``### <description>`` + lines (preferences, or rules by a ``kind:rule`` line
  comment); the descriptions form a small index the agent opens with ``find_wiki read``.
A project page (the folder note ``<Category>/<Project>/<Project>.md`` of its wiki folder) uses ``## Rules``, ``## Preferences``, ``## When using`` and
``## In`` the same way, in that project's chats only; its other sections are not operators.
A line comment ``kind:rule`` / ``kind:pref`` overrides the section's kind.

Line handle (``id``): ``<page id>#<sha256(text)[:12]>``, the same key as the shown / used rows (kind ``rule``).
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

RULE, PREF = "rule", "pref"
ALWAYS, TOOL, FOLDER, REQUEST = "always", "tool", "folder", "request"
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_ITEM = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+")
_COMMENT = re.compile(r"\s*<!--.*?-->", re.S)
_KIND_MARK = re.compile(r"(?<![\w:])kind:(rule|pref)(?![\w-])")
_FROM = re.compile(r"(?<![\w:])from:m:([A-Za-z0-9_-]+)")
_AS_OF = re.compile(r"\bas of (\d{4}-\d{2}-\d{2})\)?\s*$")


class LineError(ValueError):
    """Line gone, changed meanwhile, or the change is not allowed; ``status`` for routes."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ── sections ──────────────────────────────────────────────────────────────

def _prefix(name: str, word: str) -> Optional[str]:
    low, w = name.lower(), word.lower() + " "
    return name[len(w):].strip() if low.startswith(w) and name[len(w):].strip() else None


def tool_name(text: str) -> str:
    """``<tool>`` of a ``When using`` heading: backticks / trailing words stripped."""
    return str(text or "").strip().strip("`").strip().split()[0].strip("`") if str(text or "").strip() else ""


def folder_name(text: str) -> str:
    """``<Folder>`` of an ``In <Folder>/`` heading, without slashes at either end."""
    return str(text or "").strip().strip("`").strip().strip("/").strip()


def section_of(h2: Optional[str], *, project: bool) -> Optional[Tuple[str, str, str]]:
    """(anchor, target, default kind) for the ``##`` heading ``h2`` (None = before any heading);
    None = not an operator section (project page: Goals, Progress, Notes, ...)."""
    from src.constants import (VAULT_FOLDER_RULES_PREFIX, VAULT_ON_REQUEST_HEADING, VAULT_PREFERENCES_HEADING,
                               VAULT_RULES_HEADING, VAULT_TOOL_RULES_PREFIX)
    if h2 is None:
        return None if project else (ALWAYS, "", RULE)
    name = h2.strip()
    low = name.lower()
    if low == VAULT_RULES_HEADING.lower():
        return ALWAYS, "", RULE
    if low == VAULT_PREFERENCES_HEADING.lower():
        return ALWAYS, "", PREF
    if low == VAULT_ON_REQUEST_HEADING.lower():
        return None if project else (REQUEST, "", PREF)
    tool = _prefix(name, VAULT_TOOL_RULES_PREFIX)
    if tool is not None and tool_name(tool):
        return TOOL, tool_name(tool), RULE
    folder = _prefix(name, VAULT_FOLDER_RULES_PREFIX)
    if folder is not None and folder.rstrip().endswith("/") and folder_name(folder):
        return FOLDER, folder_name(folder), RULE
    return None if project else (ALWAYS, "", RULE)


def _sub_kind(h3: Optional[str], default: str) -> str:
    from src.constants import VAULT_PREFERENCES_HEADING, VAULT_RULES_HEADING
    low = str(h3 or "").strip().lower()
    if low == VAULT_PREFERENCES_HEADING.lower():
        return PREF
    if low == VAULT_RULES_HEADING.lower():
        return RULE
    return default


def _digest(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:12]


def parse(body: str, *, project: bool = False) -> List[Dict[str, Any]]:
    """Operator blocks of a Rules page / project page body, in page order:
    ``{kind, anchor, target, heading, text, raw, start, end, memory, as_of, digest, sub}``. ``text`` = the
    block without comments; ``start`` / ``end`` = body line span (end exclusive); ``heading`` items are the
    user's own grouping headings (kept for the message's structure)."""
    lines = (body or "").split("\n")
    out: List[Dict[str, Any]] = []
    sec = section_of(None, project=project)
    h3: Optional[str] = None
    fence = False
    cur: Optional[Dict[str, Any]] = None

    def close(end: int) -> None:
        nonlocal cur
        if cur is None:
            return
        while end > cur["start"] and not lines[end - 1].strip():
            end -= 1
        raw = "\n".join(lines[cur["start"]:end]).rstrip()
        text = _COMMENT.sub("", raw).rstrip()
        if text.strip():
            comments = " ".join(re.findall(r"<!--(.*?)-->", raw, re.S))
            mark = _KIND_MARK.search(comments)
            ref = _FROM.search(comments)
            when = _AS_OF.search(text.split("\n", 1)[0])
            kind = mark.group(1) if mark else cur["kind"]
            out.append({**cur, "kind": kind, "text": text, "raw": raw, "end": end,
                        "memory": ref.group(1) if ref else "", "as_of": when.group(1) if when else "",
                        "digest": _digest(text)})
        cur = None

    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(("```", "~~~")):
            fence = not fence
            if cur is None and sec is not None:
                cur = {"anchor": sec[0], "target": sec[1], "kind": _sub_kind(h3, sec[2]), "heading": False,
                       "start": i, "sub": h3 or ""}
            continue
        m = None if fence else _HEADING.match(line)
        if m:
            close(i)
            level, title = len(m.group(1)), m.group(2).strip()
            if level <= 2:
                sec = section_of(title, project=project)
                h3 = None
                if sec is not None and sec[0] == ALWAYS and level == 2 and _user_heading(title):
                    out.append({"anchor": ALWAYS, "target": "", "kind": sec[2], "heading": True,
                                "text": line.rstrip(), "raw": line.rstrip(), "start": i, "end": i + 1, "memory": "",
                                "as_of": "", "digest": _digest(line), "sub": ""})
            else:
                h3 = title
                if sec is not None and sec[0] == REQUEST:
                    continue
                if sec is not None and _sub_kind(title, "") == "" and sec[0] in (ALWAYS, TOOL, FOLDER):
                    out.append({"anchor": sec[0], "target": sec[1], "kind": sec[2], "heading": True,
                                "text": line.rstrip(), "raw": line.rstrip(), "start": i, "end": i + 1,
                                "memory": "", "as_of": "", "digest": _digest(line), "sub": ""})
            continue
        if sec is None:
            continue
        if fence:
            continue
        if not stripped:
            close(i)
            continue
        if _ITEM.match(line) or cur is None:
            close(i)
            target = h3 if sec[0] == REQUEST else sec[1]
            if sec[0] == REQUEST and not h3:
                continue
            cur = {"anchor": sec[0], "target": target or "", "kind": _sub_kind(h3, sec[2]) if sec[0] != REQUEST
                   else PREF, "heading": False, "start": i, "sub": h3 or ""}
    close(len(lines))
    return out


def _user_heading(title: str) -> bool:
    """A ``##`` heading on the Rules page that is no fixed section (the user's own grouping)."""
    from src.constants import VAULT_PREFERENCES_HEADING, VAULT_RULES_HEADING
    return title.strip().lower() not in (VAULT_RULES_HEADING.lower(), VAULT_PREFERENCES_HEADING.lower())


# ── pages ─────────────────────────────────────────────────────────────────

def items(page: Dict[str, Any], scope: str, body: str, *, project: bool) -> List[Dict[str, Any]]:
    """Parsed blocks of one page with page fields: ``scope`` (global / project), ``page``, ``path``, ``item``
    (= line ``id``, the shown / used key)."""
    out = []
    for b in parse(body, project=project):
        item = f"{page['id']}#{b['digest']}"
        out.append({**b, "scope": scope, "page": page["id"], "path": page.get("path") or "", "item": item,
                    "id": item})
    return out


def _drop_bare_headings(lines: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A grouping heading with no line after it in its group is no rule."""
    keep = []
    for n, i in enumerate(lines):
        if i["heading"] and not any(not j["heading"] and j["scope"] == i["scope"] and j["anchor"] == i["anchor"]
                                    and j["target"] == i["target"] for j in lines[n + 1:]):
            continue
        keep.append(i)
    return keep


def tool_matches(target: str, offered: Iterable[str]) -> bool:
    """``When using <target>`` applies: the tool itself is offered, or ``target`` names a tool family with an
    offered member (``tools.turn_contract.FAMILY_TOOLS`` via the core hook ``rule_checks.families``: tools live
    above the vault)."""
    names = {str(n) for n in offered or ()}
    if not target or not names:
        return False
    canon = {n[len("mcp__email__"):] if n.startswith("mcp__email__") else n for n in names} | names
    if target in canon:
        return True
    from core import hooks
    got = hooks.run("rule_checks.families")
    families = (got[0] if got else None) or {}
    fam = families.get(target) or families.get(target.lower())
    return bool(fam and set(fam) & canon)


def offered_tools(items_: Iterable[Dict[str, Any]], offered: Iterable[str]) -> List[str]:
    """Targets of the tool sections in ``items_`` that apply to ``offered`` (page order, once each)."""
    out: List[str] = []
    offered = list(offered or ())
    for i in items_:
        if i["anchor"] == TOOL and i["target"] not in out and tool_matches(i["target"], offered):
            out.append(i["target"])
    return out


def in_folder(target: str, rel: str) -> bool:
    """Page ``rel`` lies in folder ``target`` or below it (case-insensitive)."""
    t = folder_name(target).lower()
    r = str(rel or "").replace("\\", "/").strip("/").lower()
    return bool(t) and r.startswith(t + "/")


# ── message ───────────────────────────────────────────────────────────────

def _texts(rows: List[Dict[str, Any]]) -> List[str]:
    return [i["text"] for i in rows]


def _group(lines: List[Dict[str, Any]], label_rules: str, label_prefs: str) -> List[str]:
    out: List[str] = []
    rules = [i for i in lines if i["kind"] == RULE]
    prefs = [i for i in lines if i["kind"] == PREF]
    if any(not i["heading"] for i in rules):
        out.append(label_rules)
        out.extend(_texts(rules))
    if any(not i["heading"] for i in prefs):
        out.append(label_prefs)
        out.extend(_texts(prefs))
    return out


def shown(lines: List[Dict[str, Any]], tools: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """The lines a turn's always-on message carries: always anchors, plus the tool sections that apply to
    ``tools`` (None = none). Request lines and folder sections never."""
    use = set(offered_tools(lines, tools)) if tools is not None else set()
    return _drop_bare_headings([i for i in lines if i["anchor"] == ALWAYS
                                or (i["anchor"] == TOOL and i["target"] in use)])


def render(lines: List[Dict[str, Any]], project: str = "", tools: Optional[Iterable[str]] = None
           ) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    """(always-on message text or None, lines shown). Order: global rules, global preferences, tool sections
    (offered tools), project rules / preferences, project tool sections, the on-request index."""
    from src.constants import KNOWLEDGE_RULES_FRAMING, VAULT_TOOL_RULES_PREFIX
    use = shown(lines, tools)
    body: List[str] = []
    for scope in ("global", "project"):
        mine = [i for i in use if i["scope"] == scope]
        name = f"Project {project}" if project else "Project"
        head = ("Rules:", "Preferences:") if scope == "global" else (f"{name} rules:", f"{name} preferences:")
        body.extend(_group([i for i in mine if i["anchor"] == ALWAYS], *head))
        for target in dict.fromkeys(i["target"] for i in mine if i["anchor"] == TOOL):
            group = [i for i in mine if i["anchor"] == TOOL and i["target"] == target]
            where = f" ({name.lower()})" if scope == "project" else ""
            label = f"{VAULT_TOOL_RULES_PREFIX} {target}{where}"
            body.extend(_group(group, f"{label}, rules:", f"{label}, preferences:"))
    index = list(dict.fromkeys(i["target"] for i in lines if i["anchor"] == REQUEST and i["target"]))
    if not body and not index:
        return None, []
    from src.vault.library import ALWAYS_HEAD, rules_rel
    out = [ALWAYS_HEAD + " " + KNOWLEDGE_RULES_FRAMING]
    out.extend(body)
    if index:
        out.append("Rules and preferences on request, by kind of task (before such a task open the one that fits: "
                   f"find_wiki read {rules_rel()} heading \"<name>\"):")
        out.extend(f"- {d}" for d in index)
    return "\n".join(out), [i for i in use if not i["heading"]]


def always_chars(lines: List[Dict[str, Any]]) -> int:
    """Characters of the always-on rules and preferences in ``lines`` (budget, tool / folder / request
    sections excluded)."""
    return sum(len(i["text"]) + 1 for i in lines if i["anchor"] == ALWAYS)


# ── listing and editing (Memory window, list reviews) ─────────────────────

def _pages(owner) -> List[Tuple[Dict[str, Any], str, str, bool]]:
    """[(page row, scope, project name, project page)] of the Rules page and every project page."""
    from src.vault import library
    out = []
    rules = library.find(owner, library.RULES)
    if rules is not None:
        out.append((rules, "global", "", False))
    try:
        from src.projects import store as projects
        rows = {p["id"]: p for p in projects.list_projects(owner, "all") if p.get("id")}
    except Exception:
        rows = {}
    for pid, rel in library.project_pages(owner).items():
        if pid not in rows:
            continue
        page = library._page_at(owner, rel)
        if page is not None:
            out.append((page, f"project:{pid}", rows[pid].get("name") or page.get("title") or "", True))
    return out


def _read(owner, path: str) -> Tuple[bytes, str]:
    from src.vault import store as vs
    data = vs.confine(vs.owner_root(owner or None), path).read_bytes()
    return data, data.decode("utf-8", errors="replace")


def lines(owner, *, scope: Optional[str] = None, with_stats: bool = True) -> Dict[str, Any]:
    """Every rules / preferences line of the owner: ``{lines: [{id, kind, anchor, target, scope, project,
    text, as_of, memory, path, page, hash, line, shown, used, trusted}], budget: {global, target, projects}}``.
    ``scope``: only ``global`` / ``project:<pj-id>`` lines. Headings are left out. Current page text (what
    the user edits); ``trusted`` False = waits in Trust (the turn keeps the last trusted text)."""
    from src.constants import KNOWLEDGE_ALWAYS_ON_TARGET_CHARS
    from src.vault import library, store as vs, trust as vault_trust
    out: List[Dict[str, Any]] = []
    budget: Dict[str, Any] = {"target": KNOWLEDGE_ALWAYS_ON_TARGET_CHARS, "global": 0, "projects": {}}
    for page, sc, name, project in _pages(owner):
        if scope and sc != scope:
            continue
        try:
            data, text = _read(owner, page["path"])
        except Exception:
            continue
        digest = vs._hash(data)
        trusted = vault_trust.is_trusted(vault_trust.page_level(owner or None, page["id"], digest))
        got = items(page, "project" if project else "global", library._split(text)[1], project=project)
        chars = always_chars(got)
        if project:
            budget["projects"][sc.split(":", 1)[1]] = chars
        else:
            budget["global"] = chars
        for i in got:
            if i["heading"]:
                continue
            out.append({"id": i["id"], "kind": i["kind"], "anchor": i["anchor"], "target": i["target"],
                        "scope": sc, "project": name, "text": _plain(i["text"]), "raw": i["raw"],
                        "as_of": i["as_of"], "memory": i["memory"], "path": page["path"], "page": page["id"],
                        "hash": digest, "line": i["start"] + 1, "trusted": trusted, "shown": 0, "used": 0,
                        "corrected": 0})
    if with_stats and out:
        from src.vault import uses
        st = uses.outcomes(owner, "rule", [o["id"] for o in out])
        for o in out:
            o.update(st.get(o["id"]) or {})
    return {"lines": out, "budget": budget}


def _plain(text: str) -> str:
    """Line text for lists: the item marker, the "(as of ...)" note and spacing dropped."""
    first = _ITEM.sub("", text, count=1)
    first = re.sub(r"\s*\((?:inferred by [^,()]*, )?as of \d{4}-\d{2}-\d{2}\)\s*$", "", first.strip())
    return " ".join(first.split())


def find_line(owner, line_id: str) -> Tuple[Dict[str, Any], Dict[str, Any], bytes, str, bool]:
    """(line, page, file bytes, body, project page) for handle ``<page id>#<digest>``; LineError 404."""
    from src.vault import library
    pid, _, digest = str(line_id or "").partition("#")
    if not pid or not digest:
        raise LineError("line id is <page id>#<digest> (from the lines list)", 400)
    for page, sc, _name, project in _pages(owner):
        if page["id"] != pid:
            continue
        data, text = _read(owner, page["path"])
        body = library._split(text)[1]
        for i in items(page, "project" if project else "global", body, project=project):
            if i["digest"] == digest and not i["heading"]:
                return i, page, data, body, project
        break
    raise LineError("That line is gone or changed; reload the list.", 404)


def _set_mark(raw: str, kind: str) -> str:
    """``raw`` with its comment carrying ``kind:<kind>`` (added when it has no comment)."""
    first, sep, rest = raw.partition("\n")
    m = re.search(r"<!--(.*?)-->", first)
    if m:
        inner = _KIND_MARK.sub("", m.group(1)).strip().rstrip(";").strip()
        inner = (inner + "; " if inner else " ") + f"kind:{kind} "
        first = first[:m.start()] + "<!--" + (inner if inner.startswith(" ") else " " + inner) + "-->" + first[m.end():]
    else:
        first = first.rstrip() + f" <!-- kind:{kind} -->"
    return first + sep + rest


def _new_raw(line: Dict[str, Any], text: str, owner: Any = None, also: Iterable[str] = ()) -> str:
    """The block rewritten with new ``text``: item marker, "(as of today)" and the block's comments kept
    (plus a comment of ``also`` marker tokens it lacks). ``as of`` stays ISO (a marker ``_AS_OF`` and fold
    read) but is the owner's day."""
    from src.vault import provenance
    from core.timefmt import user_today
    from src.settings.user_time import owner_zone_scope
    text = " ".join(str(text or "").split()).replace("<!--", "<! --").replace("-->", "-- >")
    if not text:
        raise LineError("Write the line's text, or delete it.")
    comments = " ".join(f"<!--{c}-->" for c in re.findall(r"<!--(.*?)-->", line["raw"], re.S))
    extra = provenance.comment(t for t in dict.fromkeys(also) if t not in set(provenance.tokens(line["raw"])))
    comments = " ".join(c for c in (comments, extra) if c)
    marker = (_ITEM.match(line["raw"]) or re.match("", "")).group(0) or "- "
    with owner_zone_scope(owner):
        today = user_today().isoformat()
    return f"{marker}{text} (as of {today})" + (f" {comments}" if comments else "")


def edit_line(owner, line_id: str, *, text: Optional[str] = None, kind: Optional[str] = None,
              base_hash: Optional[str] = None, author: str = "user", session: Optional[str] = None,
              delete: bool = False, also: Iterable[str] = ()) -> Dict[str, Any]:
    """Change one line: new ``text``, ``kind`` (rule <-> pref: "Make rule" / "Make preference"), or
    ``delete``. Always-on lines move between ``## Rules`` and ``## Preferences``; tool / folder lines take a
    ``kind:`` comment; an on-request preference made a rule moves to ``## Rules``. One page write (history,
    Undo). -> ``{ok, line (new id or None), path, budget: {chars, target, over}}``. LineError on a stale
    ``base_hash`` (409), a gone line (404) or a bad kind."""
    from src.constants import (KNOWLEDGE_ALWAYS_ON_TARGET_CHARS, VAULT_PREFERENCES_HEADING, VAULT_PROJECT_SECTIONS,
                               VAULT_RULES_HEADING, VAULT_RULES_PAGE_SECTIONS)
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs
    if kind is not None and kind not in (RULE, PREF):
        raise LineError("kind is rule or pref")
    line, page, data, body, project = find_line(owner, line_id)
    if base_hash and base_hash != vs._hash(data):
        raise LineError("The page changed meanwhile; reload the list.", 409)
    lines_ = body.split("\n")
    raw = line["raw"] if text is None else _new_raw(line, text, owner, also)
    want = kind or line["kind"]
    moving = not delete and want != line["kind"] and (line["anchor"] == ALWAYS or
                                                      (line["anchor"] == REQUEST and want == RULE))
    if not delete and want != line["kind"] and not moving:
        raw = _set_mark(raw, want)
    if delete or moving:
        rest = lines_[:line["start"]] + lines_[line["end"]:]
        new_body = "\n".join(rest)
        if moving:
            heading = VAULT_RULES_HEADING if want == RULE else VAULT_PREFERENCES_HEADING
            order = tuple(VAULT_PROJECT_SECTIONS) if project else tuple(VAULT_RULES_PAGE_SECTIONS)
            new_body = library._with_rule(new_body, raw, heading, order)
    else:
        new_body = "\n".join(lines_[:line["start"]] + raw.split("\n") + lines_[line["end"]:])
    if new_body.strip("\n") == body.strip("\n"):
        return {"ok": True, "line": line["id"], "path": page["path"], "unchanged": True}
    level = None
    if author != "user":
        from src.vault import trust as vault_trust
        level = vault_trust.AGENT
    job = vault_history.current().get("job")
    with vault_history.actor(author, reason="rule line", session=session, trust=level, job=job):
        vault_editor.save_page(owner or None, page["path"], body=new_body.strip("\n") + "\n",
                               base_hash=vs._hash(data))
    scope = "project" if project else "global"
    after = [i for i in items(page, scope, new_body, project=project) if not i["heading"]]
    new_id = None
    if not delete:
        digest = _digest(_COMMENT.sub("", raw).rstrip())
        new_id = next((i["id"] for i in after if i["digest"] == digest), None)
    chars = always_chars(after)
    if not project:
        library.note_budget(owner, chars if chars > KNOWLEDGE_ALWAYS_ON_TARGET_CHARS else 0)
    return {"ok": True, "line": new_id, "path": page["path"],
            "budget": {"chars": chars, "target": KNOWLEDGE_ALWAYS_ON_TARGET_CHARS,
                       "over": chars > KNOWLEDGE_ALWAYS_ON_TARGET_CHARS}}


def merged_raw(owner, rows: List[Dict[str, Any]], text: str) -> str:
    """Block for ``text`` standing in for ``rows``: the first one's marker and comments plus the others' provenance."""
    from src.vault import provenance
    return _new_raw(rows[0], text, owner, [t for r in rows[1:] for t in provenance.tokens(r["raw"])])


def _put(body: str, line: Dict[str, Any], *, project: bool) -> Tuple[str, str]:
    """(body with ``line`` ``{kind, anchor, target, raw}`` in its section, the line's digest)."""
    from src.constants import VAULT_ON_REQUEST_HEADING
    from src.vault import library
    kind, anchor, target, raw = line["kind"], line["anchor"], str(line.get("target") or ""), line["raw"]
    if not _ITEM.match(raw):
        raw = "- " + raw.lstrip()
    digest = _digest(_COMMENT.sub("", raw).rstrip())
    if anchor == REQUEST:
        if project or not target:
            raise LineError("On request: a Rules page line with a description.")
        raw = _set_mark(raw, RULE) if kind == RULE else raw
        same = [i for i in parse(body) if i["anchor"] == REQUEST and i["target"].casefold() == target.casefold()]
        if same:
            rows = body.split("\n")
            return "\n".join(rows[:same[-1]["end"]] + [raw] + rows[same[-1]["end"]:]), digest
        return library._with_rule(body, f"### {target}\n\n{raw}", VAULT_ON_REQUEST_HEADING, ()), digest
    heading, order = library.operator_heading(kind, "project:" if project else "global",
                                              f"{anchor}:{target}" if anchor in (TOOL, FOLDER) else "")
    if anchor in (TOOL, FOLDER):
        raw = _set_mark(raw, kind)
    return library._with_rule(body, raw, heading, order), digest


def regroup(owner, take: Iterable[Iterable[str]], put: Iterable[Dict[str, Any]], *, author: str = "system",
            reason: str = "rule line") -> Dict[str, Any]:
    """Lines ``take`` (``(id, anchor)``; the same text twice in a section goes twice) off their pages and ``put`` (``{page, kind, anchor, target?, raw}``) on theirs, one
    write per page, pages that gain a line first. LineError before any write when a line is gone or would not land
    where it should. -> ``{put: [[new line id, anchor], ...]}``."""
    from src.constants import KNOWLEDGE_ALWAYS_ON_TARGET_CHARS
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs, trust as vault_trust
    pages = {p["id"]: (p, project) for p, _scope, _name, project in _pages(owner)}
    work: Dict[str, Dict[str, Any]] = {}

    def page(pid: str) -> Dict[str, Any]:
        if pid not in pages:
            raise LineError("That page is gone; reload the list.", 404)
        if pid not in work:
            data, text = _read(owner, pages[pid][0]["path"])
            work[pid] = {"hash": vs._hash(data), "body": library._split(text)[1], "gains": False}
        return work[pid]

    cut: Dict[str, set] = {}
    for lid, anchor in take:
        pid, _, digest = str(lid).partition("#")
        cut.setdefault(pid, set()).add((digest, anchor))
    for pid, wanted in cut.items():
        w = page(pid)
        found = [i for i in parse(w["body"], project=pages[pid][1])
                 if not i["heading"] and (i["digest"], i["anchor"]) in wanted]
        if {(i["digest"], i["anchor"]) for i in found} != wanted:
            raise LineError("That line is gone or changed; reload the list.", 404)
        rows = w["body"].split("\n")
        for i in reversed(found):
            del rows[i["start"]:i["end"]]
        w["body"] = "\n".join(rows)
    placed: List[List[str]] = []
    for line in put:
        w, project = page(line["page"]), pages[line["page"]][1]
        w["body"], digest = _put(w["body"], line, project=project)
        w["gains"] = True
        if not any(i["digest"] == digest and i["anchor"] == line["anchor"] and i["kind"] == line["kind"]
                   for i in parse(w["body"], project=project)):
            raise LineError("The line would not land in that section.", 409)
        placed.append([f"{line['page']}#{digest}", line["anchor"]])
    level = None if author == "user" else vault_trust.AGENT
    for pid, w in sorted(work.items(), key=lambda kv: not kv[1]["gains"]):
        row, project = pages[pid]
        with vault_history.actor(author, reason=reason, trust=level, job=vault_history.current().get("job")):
            vault_editor.save_page(owner or None, row["path"], body=w["body"].strip("\n") + "\n", base_hash=w["hash"])
        if not project:
            chars = always_chars([i for i in parse(w["body"]) if not i["heading"]])
            library.note_budget(owner, chars if chars > KNOWLEDGE_ALWAYS_ON_TARGET_CHARS else 0)
    return {"put": placed}


CHOICES = ("rule", "pref", "global", "keep")


def apply_choice(owner, line_id: str, choice: str, also: Iterable[str] = ()) -> Dict[str, Any]:
    """The user's answer to a lifting proposal about one line: ``rule`` / ``pref`` (Make rule / Make
    preference), ``global`` (a project line moved to the Rules page, same kind and anchor: copied there, then
    removed from its project page and from the project lines ``also`` (the same line on other project pages);
    every write in the caller's round job, one Undo), ``keep`` (nothing). -> ``{ok, changed, path?, removed}``."""
    from src.constants import VAULT_RULES_PAGE_SECTIONS
    from src.vault import editor as vault_editor, history as vault_history, library, store as vs
    if choice not in CHOICES:
        raise LineError("choice is rule, pref, global or keep")
    if choice == "keep":
        return {"ok": True, "changed": False}
    if choice in (RULE, PREF):
        out = edit_line(owner, line_id, kind=choice)
        return {"ok": True, "changed": not out.get("unchanged"), "path": out.get("path")}
    line, _page, _data, _body, project = find_line(owner, line_id)
    if not project:
        return {"ok": True, "changed": False}
    rules = library.ensure_pages(owner).get(library.RULES)
    if rules is None:
        raise LineError("the wiki is off", 409)
    data, text = _read(owner, rules["path"])
    body = library._split(text)[1]
    same = lambda i: (not i["heading"] and i["anchor"] == line["anchor"] and i["target"] == line["target"]
                      and _plain(i["text"]).casefold() == _plain(line["text"]).casefold())
    changed = False
    if not any(same(i) for i in items(rules, "global", body, project=False)):
        anchor = f"{line['anchor']}:{line['target']}" if line["anchor"] in (TOOL, FOLDER) else ""
        heading, order = library.operator_heading(line["kind"], "global", anchor)
        raw = _new_raw({**line, "raw": _COMMENT.sub("", line["raw"])}, _plain(line["text"]), owner)
        if anchor and line["kind"] == PREF:
            raw = _set_mark(raw, PREF)
        new_body = library._with_rule(body, raw, heading, order or tuple(VAULT_RULES_PAGE_SECTIONS))
        with vault_history.actor("user", reason="rule line", job=vault_history.current().get("job")):
            vault_editor.save_page(owner or None, rules["path"], body=new_body, base_hash=vs._hash(data))
        changed = True
    removed = 0
    for lid in dict.fromkeys([line_id, *[str(x) for x in also or () if x]]):
        try:
            other, _p, _d, _b, on_project = find_line(owner, lid)
        except LineError:
            continue
        if not on_project or other["kind"] != line["kind"] or not (
                other["anchor"] == line["anchor"] and other["target"] == line["target"]):
            continue
        edit_line(owner, lid, delete=True)
        removed += 1
    return {"ok": True, "changed": changed or bool(removed), "path": rules["path"], "removed": removed}
