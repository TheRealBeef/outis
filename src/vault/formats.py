"""Formats = writing guides brought in before writing.

Guides ``Formats/<name>.md`` are the owner's own pages (none shipped; a renamed one is still found by its old
name, which the page keeps as an alias); a project tailors one with ``<project spot>/Formats/<name>.md`` whose frontmatter ``format_mode`` says
``extends`` (generic text + the project's additions) or ``replaces``. A guide enters a turn only when chosen
explicitly: a chat Format chip (ref kind ``format``), an automation's ``context.format``, a skill page's
``format``, ``find_wiki format``; a project chat gets its ``Log`` guide and, with the Code section on,
``Repo conventions`` (each only as the project's version or once refined; a bare stub is named only). Only
trusted text goes to the model (an untrusted edit: the newest trusted version; none = left out, said so).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from src import constants as C

logger = logging.getLogger(__name__)

REF_KIND = "format"
LABEL = C.FORMATS_CONTEXT_LABEL

REFINE_INSTRUCTIONS = (
    "## Format guide chat\n"
    "This chat refines one writing guide (a Format: how a kind of document is written, brought in before "
    "writing one); its current text is below (refreshed every turn, it wins over older reads). Work it out with "
    "the user: ask for real examples of their writing of this kind and what they like or dislike in them, then "
    "turn that into the guide's structure (sections, order, lengths), registers (where terse, where fluid), "
    "wording habits (verbatim phrases, punctuation, units, language), precision rules and what never to do. "
    "Keep it a guide of tendencies with short quoted examples, not a template to fill in. Ask before assuming "
    "(ask_user question cards, a few at a time). Small changes apply directly with write_wiki edit / "
    "replace_section (undoable, page history); a whole new text only as write_wiki propose_rewrite {path, "
    "content = the whole new body, reason}. A project's version (in the project's Formats/ folder) says in "
    "frontmatter format_mode whether it extends the generic guide (holds only the project's additions) or "
    "replaces it. When the guide is no longer a stub, remove its stub property (set_props remove [stub]) and "
    "its 'Stub:' line.")
KICKOFF = "Let's refine this writing guide: ask me what you need to know first."


# ── names and places ──────────────────────────────────────────────────────

def clean_name(name: Any) -> str:
    """Guide name from a chip / field / tool arg ('Formats/Log.md', '[[Log]]' -> 'Log'); '' when unusable."""
    s = " ".join(str(name or "").split()).strip().strip("[]").strip()
    for pre in (C.VAULT_FORMATS_FOLDER + "/",):
        if s.lower().startswith(pre.lower()):
            s = s[len(pre):]
    if s.lower().endswith(".md"):
        s = s[:-3]
    s = s.strip()
    if not s or "/" in s or "\\" in s or s.startswith(".") or len(s) > C.FORMAT_NAME_MAX:
        return ""
    return s


def project_folder(owner: Any, pid: Optional[str], *, create: bool = False) -> str:
    """``<spot>/Formats`` of the project ('' when it has no wiki folder and not ``create``)."""
    if not pid:
        return ""
    from src.projects import spot as project_spot
    try:
        spot = project_spot.spot_path(owner or None, pid, create=create)
    except Exception:
        logger.debug("project spot of %s not read", pid, exc_info=True)
        spot = ""
    return f"{spot}/{C.FORMATS_PROJECT_SUBFOLDER}" if spot else ""


def _root(owner: Any) -> Path:
    from src.vault import store as vs
    return vs.owner_root(owner or None)


def _scan(owner: Any, folder: str) -> Dict[str, Dict[str, str]]:
    """{lower name: {name, path}} of the guide pages directly in ``folder``."""
    if not folder:
        return {}
    from src.vault import store as vs
    try:
        root = _root(owner)
        d = vs.find_existing(root, folder)
    except Exception:
        return {}
    if not d.is_dir() or d.is_symlink():
        return {}
    out: Dict[str, Dict[str, str]] = {}
    for p in sorted(d.glob("*.md")):
        if p.name.startswith(".") or p.is_symlink() or not p.is_file():
            continue
        out[p.stem.lower()] = {"name": p.stem, "path": vs.rel_path(root, p)}
    return out


def _raw(owner: Any, rel: str) -> tuple:
    """(frontmatter, body) of the file as it is (listing / viewer only, never model text)."""
    from src.vault import store as vs
    try:
        text = vs.confine(_root(owner), rel).read_text(encoding="utf-8", errors="replace")
    except Exception:
        return {}, ""
    fm_text, body = vs.split_frontmatter(text)
    return vs.parse_frontmatter(fm_text), body


def _trusted(owner: Any, rel: str) -> tuple:
    """(frontmatter, body, current) of the trusted text; (None, None, False) when no trusted version."""
    from src.vault import library, store as vs
    page = library._page_at(owner, rel)
    if page is None:
        return None, None, False
    text, current = library.trusted_text(owner, page)
    if text is None:
        return None, None, False
    fm_text, body = vs.split_frontmatter(text)
    return vs.parse_frontmatter(fm_text), body, current


def mode_of(fm: Optional[Dict[str, Any]]) -> str:
    m = str((fm or {}).get("format_mode") or "").strip().lower()
    return m if m in C.FORMAT_MODES else C.FORMAT_MODES[0]


def _is_stub(fm: Optional[Dict[str, Any]]) -> bool:
    v = (fm or {}).get("stub")
    return v is True or str(v).strip().lower() in ("true", "yes", "1")


def is_format_path(owner: Any, rel: str) -> bool:
    """Page is a guide: ``Formats/<name>.md`` or ``<anything>/Formats/<name>.md`` (a project's)."""
    parts = str(rel or "").strip("/").split("/")
    if len(parts) < 2 or not parts[-1].lower().endswith(".md"):
        return False
    return parts[-2].lower() in (C.VAULT_FORMATS_FOLDER.lower(), C.FORMATS_PROJECT_SUBFOLDER.lower())


# ── list / resolve ────────────────────────────────────────────────────────

def _aliases(owner: Any, page: Optional[Dict[str, str]]) -> set:
    """Lower-case other names of a guide page (its frontmatter ``aliases``: a rename adds the old one)."""
    if not page:
        return set()
    have = _raw(owner, page["path"])[0].get("aliases")
    return {str(a).strip().lower() for a in (have if isinstance(have, list) else [have or ""])} - {""}


def _find(owner: Any, pages: Dict[str, Dict[str, str]], names: Iterable[str]) -> Optional[Dict[str, str]]:
    """The page with one of ``names`` (lower case; first match wins), else the one with it as an alias."""
    names = list(names)
    for n in names:
        if n in pages:
            return pages[n]
    return next((p for p in pages.values() if _aliases(owner, p) & set(names)), None)


def _pair(owner: Any, key: str, pid: Optional[str]) -> tuple:
    """(guide page, the project's version) for a name, current or former; None each when there is none."""
    low = key.lower()
    generic = _scan(owner, C.VAULT_FORMATS_FOLDER)
    g = _find(owner, generic, [low])
    p = None
    if pid:
        names = [low] + ([g["name"].lower(), *sorted(_aliases(owner, g))] if g else [])
        p = _find(owner, _scan(owner, project_folder(owner, pid)), names)
    if p and not g:
        g = _find(owner, generic, [p["name"].lower()])
    return g, p


def list_formats(owner: Any, pid: Optional[str] = None) -> List[Dict[str, Any]]:
    """Every guide: name, former names, generic path, project path (when ``pid`` has one), mode, summary, stub."""
    generic = _scan(owner, C.VAULT_FORMATS_FOLDER)
    pairs = {low: [g, None] for low, g in generic.items()}
    for low, p in (_scan(owner, project_folder(owner, pid)) if pid else {}).items():
        g = _find(owner, generic, [low])
        pairs.setdefault(g["name"].lower() if g else low, [g, None])[1] = p
    out = []
    for low in sorted(pairs):
        g, p = pairs[low]
        gfm = _raw(owner, g["path"])[0] if g else {}
        pfm = _raw(owner, p["path"])[0] if p else {}
        out.append({"name": (g or p)["name"], "aliases": sorted(_aliases(owner, g or p)),
                    "generic": g["path"] if g else None,
                    "project": p["path"] if p else None, "mode": mode_of(pfm) if p else None,
                    "summary": str((pfm if p else gfm).get("summary") or gfm.get("summary") or ""),
                    "stub": _is_stub(pfm if p else gfm)})
    return out


def used_for(owner: Any, name: str) -> str:
    """What Outis uses the guide for by itself ('' = only when chosen or looked up)."""
    for key, what in ((C.FORMAT_LOG, "every project's Log"), (C.FORMAT_REPO_CONVENTIONS, "work on a project's code")):
        g = _pair(owner, key, None)[0]
        if g and g["name"].lower() == str(name).lower():
            return what
    return ""


def project_versions(owner: Any, name: Any) -> List[Dict[str, str]]:
    """Projects with their own version of a guide: ``[{id, name, path, mode}]``."""
    from src.projects import store as projects
    key = clean_name(name)
    if not key:
        return []
    out = []
    for proj in projects.list_projects(owner or None):
        p = _pair(owner, key, proj["id"])[1]
        if p:
            out.append({"id": proj["id"], "name": proj.get("name") or proj["id"], "path": p["path"],
                        "mode": mode_of(_raw(owner, p["path"])[0])})
    return out


def resolve_format(owner: Any, name: Any, pid: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The guide the model gets for ``name``: the project's (replaces), generic + project's (extends), else the
    generic one. ``{name, text, path, paths, scope, mode, stub, skipped}``; None when no such guide.
    ``skipped`` = paths left out (no trusted version)."""
    key = clean_name(name)
    if not key:
        return None
    g, p = _pair(owner, key, pid)
    if not g and not p:
        return None
    skipped: List[str] = []
    gfm = gbody = pfm = pbody = None
    if g:
        gfm, gbody, _ = _trusted(owner, g["path"])
        if gbody is None:
            skipped.append(g["path"])
    if p:
        pfm, pbody, _ = _trusted(owner, p["path"])
        if pbody is None:
            skipped.append(p["path"])
    mode = mode_of(pfm) if p and pbody is not None else None
    if pbody is not None and (mode == "replaces" or gbody is None):
        text, paths, scope = pbody.strip(), [p["path"]], "project"
    elif pbody is not None:
        text = (gbody.strip() + "\n\n## For this project\n\n" + pbody.strip()).strip()
        paths, scope = [g["path"], p["path"]], "project"
    elif gbody is not None:
        text, paths, scope = gbody.strip(), [g["path"]], "generic"
    else:
        text, paths, scope = "", [], "generic"
    stub = _is_stub(pfm) if scope == "project" and mode == "replaces" else _is_stub(gfm) and pbody is None
    return {"name": (g or p)["name"], "text": text, "path": paths[-1] if paths else (p or g)["path"],
            "paths": paths, "scope": scope, "mode": mode, "stub": stub, "skipped": skipped}


def format_block(owner: Any, name: Any, pid: Optional[str] = None, *, why: str = "") -> str:
    """Labelled guide text for a context message ('' when no such guide)."""
    got = resolve_format(owner, name, pid)
    if got is None:
        return ""
    return _block(got, why)


_FOLLOW = "Follow it for this document: structure, register, wording and precision as it says."


def _block(got: Dict[str, Any], why: str = "", follow: str = _FOLLOW) -> str:
    head = f"## Format: {got['name']}"
    src = " + ".join(got["paths"])
    lines = [head, f"Writing guide{' (' + why + ')' if why else ''}; from {src or 'the wiki'}. {follow}"]
    if got["skipped"]:
        lines.append(f"Left out (changed by an untrusted source, waiting in Trust): {', '.join(got['skipped'])}.")
    text = got["text"]
    if len(text) > C.FORMAT_CONTEXT_MAX_CHARS:
        text = text[:C.FORMAT_CONTEXT_MAX_CHARS] + f"\n[... cut; read the rest with find_wiki read {got['path']}]"
    lines += ["", text or "(empty)"]
    return "\n".join(lines)


# ── where guides enter a turn ─────────────────────────────────────────────

def session_project(owner: Any, session_id: Optional[str]) -> str:
    if not session_id:
        return ""
    try:
        from src.memory.context import session_project as _sp
        return _sp(session_id, owner) or ""
    except Exception:
        return ""


def split_refs(refs: List[Dict[str, Any]]) -> tuple:
    """(format refs, other refs) of a turn's carried chips."""
    mine = [r for r in refs or [] if r.get("kind") == REF_KIND]
    return mine, [r for r in refs or [] if r.get("kind") != REF_KIND]


def turn_messages(owner: Any, session_id: Optional[str], refs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Late system message with the guides the user's Format chips name (project version in a project chat)."""
    names = list(dict.fromkeys(clean_name(r.get("id")) for r in refs or [] if r.get("kind") == REF_KIND))
    names = [n for n in names if n][:C.FORMAT_TURN_MAX]
    if not names:
        return []
    pid = session_project(owner, session_id)
    parts = []
    for n in names:
        got = resolve_format(owner, n, pid)
        parts.append(_block(got, "picked by the user for this chat") if got else
                     f"## Format: {n}\n(no such guide in Formats/ any more; say so if it matters)")
    # own row (never merged): later turns send "unchanged since turn N" while it stays the same
    return [{"role": "system", "content": "\n\n".join(parts), "_placement": "late", "_protected": True,
             "metadata": {"source": LABEL}}]


def ref_search(owner: Any, q: str = "", session_id: str = "") -> List[Dict[str, Any]]:
    """Format chip picker rows (``/attach`` kind format); a project chat marks its own versions."""
    pid = session_project(owner, session_id)
    low = " ".join(str(q or "").split()).lower()
    out = []
    for r in list_formats(owner, pid or None):
        if low and low not in r["name"].lower() and low not in r["summary"].lower():
            continue
        detail = (f"this project's ({r['mode']})" if r["project"] else "generic") + (", stub" if r["stub"] else "")
        out.append({"kind": REF_KIND, "id": r["name"], "label": r["name"], "detail": detail})
    return out[:C.CONTEXT_REF_SEARCH_LIMIT]


def code_section_on(owner: Any, pid: str) -> bool:
    """The project's Code section is on (SECTIONS)."""
    from src.projects import sections
    try:
        return "code" in sections.sections(owner or None, pid)
    except sections.SectionError:
        return False


_PROJECT_GUIDES = (
    (C.FORMAT_LOG, "the project's Log", "Follow it for every manage_project log / recap entry."),
    (C.FORMAT_REPO_CONVENTIONS, "this project's code", "Follow it whenever you change this project's repository."),
)


def project_context_lines(owner: Any, pid: str) -> List[str]:
    """Project context lines: the Formats line (every guide by name, this project's marked) and the whole Log guide
    and, with the Code section on, Repo conventions guide when each is the project's version or refined."""
    if not pid:
        return []
    try:
        rows = list_formats(owner, pid)
    except Exception:
        logger.debug("formats not listed", exc_info=True)
        return []
    if not rows:
        return []
    names = ", ".join(r["name"] + (" (this project's)" if r["project"] else "") for r in rows)
    lines = [f"Formats (writing guides): {names}; before writing one of those kinds of document read its guide "
             "(find_wiki format)."]
    for name, why, follow in _PROJECT_GUIDES:
        if name == C.FORMAT_REPO_CONVENTIONS and not code_section_on(owner, pid):
            continue
        try:
            got = resolve_format(owner, name, pid)
        except Exception:
            logger.debug("format %s not read", name, exc_info=True)
            continue
        if got and got["text"] and not got["stub"]:
            lines.append(_block(got, why, follow))
    return lines


def automation_lines(automation: Any) -> List[str]:
    """Run message lines for an automation's ``format`` (its project's version when it runs in a project)."""
    name = clean_name(getattr(automation, "format_guide", None))
    if not name:
        return []
    owner = getattr(automation, "owner", None)
    pid = session_project(owner, getattr(automation, "session_id", None))
    got = resolve_format(owner, name, pid)
    if got is None:
        return [f"This automation's format guide '{name}' is gone from Formats/; write as before and say so."]
    return ["", _block(got, "this automation writes in it")]


def skill_line(skill: Dict[str, Any]) -> str:
    """Pointer line for a skill page that declares ``format``."""
    name = clean_name((skill or {}).get("format"))
    return (f"Format: write the result following the '{name}' writing guide "
            f"(find_wiki {{\"action\": \"format\", \"target\": \"{name}\"}} before writing).") if name else ""


# ── agent: find_wiki format ───────────────────────────────────────────────

def tool_result(owner: Any, args: Dict[str, Any], session_id: Optional[str] = None) -> Dict[str, Any]:
    """``find_wiki format``: target = a guide (resolved text), none = the list."""
    pid = str(args.get("project") or "").strip() or session_project(owner, session_id)
    name = args.get("target") or args.get("name") or args.get("query") or ""
    if not str(name).strip():
        rows = list_formats(owner, pid or None)
        if not rows:
            return {"results": "No formats yet (Formats/ is empty).", "exit_code": 0}
        lines = [f"Formats ({len(rows)}; generic in {C.VAULT_FORMATS_FOLDER}/"
                 + (f", this project's in {project_folder(owner, pid)}/" if pid and project_folder(owner, pid) else "")
                 + "):"]
        for r in rows:
            where = (f"project {r['mode']}" if r["project"] else "generic") + (", stub" if r["stub"] else "")
            fm = _trusted(owner, r["project"] or r["generic"])[0] or {}
            summary = " ".join(str(fm.get("summary") or "").split())
            lines.append(f"- {r['name']} ({where})" + (f": {summary}" if summary else ""))
        lines.append('Read one before writing that kind of document: {"action": "format", "target": "<name>"}.')
        return {"results": "\n".join(lines), "exit_code": 0, "vault_trusted_result": True}
    got = resolve_format(owner, name, pid or None)
    if got is None:
        names = ", ".join(r["name"] for r in list_formats(owner, pid or None)) or "none"
        return {"error": f"No format named {clean_name(name) or name!r}. Formats: {names}.", "exit_code": 1}
    return {"results": _block(got), "exit_code": 0, "vault_trusted_result": True, "format": got["name"],
            "paths": got["paths"]}


# ── viewer / owner actions ────────────────────────────────────────────────

def view(owner: Any, name: Any, pid: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Both versions side by side as they are on disk (the viewer), plus what the model gets."""
    key = clean_name(name)
    if not key:
        return None
    rows = list_formats(owner, pid)
    row = next((r for r in rows if r["name"].lower() == key.lower()), None) \
        or next((r for r in rows if key.lower() in r["aliases"]), None)
    if row is None:
        return None
    out = dict(row)
    for side in ("generic", "project"):
        if row[side]:
            fm, body = _raw(owner, row[side])
            out[side + "_text"] = body.strip()
            out[side + "_summary"] = str(fm.get("summary") or "")
    out["project_folder"] = project_folder(owner, pid) if pid else ""
    out["projects"] = project_versions(owner, row["name"])
    out["used_for"] = used_for(owner, row["name"])
    return out


def make_project_version(owner: Any, name: Any, pid: str, mode: str = "extends") -> Dict[str, Any]:
    """A project's own version of a guide (empty additions for extends, a copy of the generic text for
    replaces); the existing one when there is one."""
    from src.vault import editor as vault_editor, store as vs
    key = clean_name(name)
    folder = project_folder(owner, pid, create=True)
    if not key or not folder:
        raise vs.VaultError("This project has no wiki folder yet.")
    mode = mode if mode in C.FORMAT_MODES else C.FORMAT_MODES[0]
    g, have = _pair(owner, key, pid)
    if have:
        return {"path": have["path"], "created": False}
    key = g["name"] if g else key
    body = ""
    if mode == "replaces" and g:
        body = _raw(owner, g["path"])[1].strip() + "\n"
    elif g:
        body = f"What this project adds to the {g['name']} guide:\n"
    page = vault_editor.create_page(owner or None, folder, key, body, {"format_mode": mode})
    return {"path": page.get("path") or f"{folder}/{key}.md", "created": True}


def new_generic(owner: Any, name: Any, summary: str = "") -> Dict[str, Any]:
    """A new, empty generic guide (stub) in Formats/."""
    from src.vault import editor as vault_editor, store as vs
    key = clean_name(name)
    if not key:
        raise vs.VaultError("Give the format a name (no slashes).")
    have = _scan(owner, C.VAULT_FORMATS_FOLDER).get(key.lower())
    if have:
        return {"path": have["path"], "created": False}
    props: Dict[str, Any] = {"stub": True}
    if summary:
        props["summary"] = " ".join(str(summary).split())[:200]
    page = vault_editor.create_page(owner or None, C.VAULT_FORMATS_FOLDER, key,
                                    f"# {key}\n\nStub: not refined yet.\n", props)
    return {"path": page.get("path") or f"{C.VAULT_FORMATS_FOLDER}/{key}.md", "created": True}
