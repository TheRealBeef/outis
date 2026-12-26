"""Prompt templates from vault ``Templates/Prompts/``."""
from __future__ import annotations

import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.vault import store as vs
from src.vault.store import VaultError

_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][\w-]*)\s*\}\}")
_BUILTINS = ("selection", "date", "input")


def folder() -> str:
    from src.constants import VAULT_PROMPTS_FOLDER
    return VAULT_PROMPTS_FOLDER


def _key(name: str) -> str:
    return re.sub(r"[\s_]+", "-", str(name or "").strip().casefold())


def _args(fm: Dict[str, Any]) -> List[Dict[str, str]]:
    raw = fm.get("args")
    out: List[Dict[str, str]] = []
    if isinstance(raw, dict):
        items = [(k, v) for k, v in raw.items()]
    elif isinstance(raw, list):
        items = []
        for item in raw:
            if isinstance(item, dict) and item.get("name"):
                items.append((item.get("name"), item.get("default")))
            elif isinstance(item, str):
                items.append((item, None))
    elif isinstance(raw, str) and raw.strip():
        items = [(a.strip(), None) for a in raw.split(",") if a.strip()]
    else:
        items = []
    for name, default in items:
        name = str(name or "").strip()
        if not re.fullmatch(r"[A-Za-z_][\w-]*", name) or name in _BUILTINS:
            continue
        if any(a["name"] == name for a in out):
            continue
        out.append({"name": name, "default": "" if default is None else str(default)})
    return out


def _by_agent(owner, page_id: Optional[str]) -> bool:
    """Latest version agent-written?"""
    if not page_id:
        return False
    try:
        from src.vault import history as vault_history
        versions = vault_history.history(owner, page_id, limit=1).get("versions") or []
    except Exception:
        return False
    return bool(versions) and versions[0].get("author") == "agent"


def _rows(owner) -> List[Any]:
    from core.database import VaultPage
    prefix = folder().strip("/") + "/"
    sess = vs._default_session()
    try:
        rows = vs._owner_filter(sess.query(VaultPage), VaultPage.owner, owner).filter(
            VaultPage.path.like(prefix + "%")).all()
        return [(r.id, r.path) for r in rows if r.path.lower().endswith(".md")]
    finally:
        sess.close()


def _view(owner, page: Dict[str, Any]) -> Dict[str, Any]:
    fm = page.get("frontmatter") or {}
    title = Path(page["path"]).stem
    return {"name": _key(title), "title": title, "path": page["path"], "id": page.get("id"),
            "description": str(fm.get("description") or fm.get("summary") or "")[:300],
            "args": _args(fm), "by_agent": _by_agent(owner, page.get("id"))}


def list_templates(owner) -> List[Dict[str, Any]]:
    out = []
    for _pid, rel in _rows(owner):
        try:
            page = vs.read_page(owner, rel)
        except VaultError:
            continue
        fm = page.get("frontmatter") or {}
        if fm.get("type") not in (None, "", "prompt"):
            continue
        out.append(_view(owner, page))
    out.sort(key=lambda t: t["title"].casefold())
    return out


def find(owner, name: str) -> Dict[str, Any]:
    """Template by ``name`` (title, any case, spaces = dashes); unique prefix OK."""
    key = _key(name)
    if not key:
        raise VaultError("Name a template.")
    templates = list_templates(owner)
    exact = [t for t in templates if t["name"] == key]
    if exact:
        return exact[0]
    starts = [t for t in templates if t["name"].startswith(key)]
    if len(starts) == 1:
        return starts[0]
    if starts:
        raise VaultError("Several templates start with that: " + ", ".join(t["title"] for t in starts[:8]))
    raise VaultError(f"No prompt template \"{name}\" in {folder()}/.")


def parse_args(raw: str, spec: List[Dict[str, str]], *, greedy: bool = True) -> Tuple[Dict[str, str], str]:
    """``key=value`` + positional words -> ({arg: value}, leftover). Quotes group."""
    try:
        tokens = shlex.split(raw or "")
    except ValueError:
        tokens = (raw or "").split()
    names = [a["name"] for a in spec]
    values: Dict[str, str] = {}
    positional: List[str] = []
    for tok in tokens:
        key, sep, val = tok.partition("=")
        if sep and key in names:
            values[key] = val
        else:
            positional.append(tok)
    free = [n for n in names if n not in values]
    used = 0
    for i, n in enumerate(free):
        if i < len(positional):
            if greedy and i == len(free) - 1:
                values[n] = " ".join(positional[i:])
                used = len(positional)
            else:
                values[n] = positional[i]
                used = i + 1
    return values, " ".join(positional[used:])


def fill(owner, name: str, raw_args: str = "", *, selection: str = "", today: Optional[str] = None) -> Dict[str, Any]:
    """Fill template; never sends. Unfilled placeholders stay, listed in ``missing``."""
    from src.constants import PROMPT_TEMPLATE_MAX_CHARS
    tpl = find(owner, name)
    page = vs.read_page(owner, tpl["path"])
    body = page.get("body") or ""
    wants_input = any(m.group(1) == "input" for m in _PLACEHOLDER.finditer(body))
    values = {a["name"]: a["default"] for a in tpl["args"]}
    given, rest = parse_args(raw_args, tpl["args"], greedy=not wants_input)
    values.update({k: v for k, v in given.items() if v != ""})
    when = str(today or "").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
        from core.timefmt import user_today
        when = user_today().isoformat()
    builtins = {"selection": str(selection or ""), "date": when, "input": rest}
    missing: List[str] = []

    def repl(m: "re.Match[str]") -> str:
        key = m.group(1)
        if key in builtins:
            if key in ("selection", "input") and not builtins[key]:
                missing.append(key)
                return m.group(0)
            return builtins[key]
        if values.get(key):
            return values[key]
        if key not in missing:
            missing.append(key)
        return m.group(0)

    text = _PLACEHOLDER.sub(repl, body).strip()
    if len(text) > PROMPT_TEMPLATE_MAX_CHARS:
        raise VaultError("The filled template is too long.")
    return {**tpl, "text": text, "missing": missing}


def save_template(owner, title: str, text: str, *, description: str = "") -> Dict[str, Any]:
    """New template from message text; caller picks author."""
    from src.vault import editor as vault_editor
    title = " ".join(str(title or "").split())[:120]
    text = str(text or "").strip()
    if not title:
        raise VaultError("Give the template a name.")
    if not text:
        raise VaultError("The template is empty.")
    props: Dict[str, Any] = {"type": "prompt"}
    if description.strip():
        props["description"] = description.strip()[:300]
    page = vault_editor.create_page(owner, folder(), title, text, props=props)
    return {"name": _key(Path(page["path"]).stem), "title": Path(page["path"]).stem,
            "path": page["path"], "id": page.get("id")}
