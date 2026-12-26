"""Lookout claim cards need evidence before offered."""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.constants import LOOKOUT_CLAIM_REF_MIN, LOOKOUT_CLAIM_TYPES, LOOKOUT_REASON_MAX

logger = logging.getLogger(__name__)

CLAIM_LINE = (' A claim the assistant did or will do something that was not done ("promised X, didn\'t"): payload '
              '{"claim": {"type": "page"|"file"|"task"|"automation"|"image"|"other", "ref": "<exact title / path / '
              'name / Gallery image id>"}} (+ "change": "replaced" for an image said re-rendered in place); only '
              'when the transcript\'s tool output shows it missing, never during a running turn.')

_WRITES: Dict[str, Optional[frozenset]] = {
    "write_wiki": None,
    "organise_wiki": frozenset({"move", "restore"}),
    "file_to_wiki": frozenset({"file_chat", "file_email", "file_research"}),
    "manage_documents": frozenset({"to_wiki"}),
    "create_document": None,
    "write_file": None, "edit_file": None, "apply_patch": None,
    "change_task": frozenset({"add", "create"}),
    "save_automation": frozenset({"create"}),
}
_WRITERS: Dict[str, Tuple[str, ...]] = {
    "page": ("write_wiki", "organise_wiki", "file_to_wiki", "manage_documents", "create_document"),
    "file": ("write_file", "edit_file", "apply_patch"),
    "task": ("change_task",),
    "automation": ("save_automation",),
}
_NAME_KEYS = ("title", "new_title", "path", "target", "name", "page", "file", "filename")
_UNCONFIRMED = "Couldn't confirm: "
_NOUNS = {"page": "the page ", "file": "the file ", "task": "the task ", "automation": "the automation ",
          "image": "the Gallery image "}
_IMAGE_TOOLS = ("make_graphic", "draw_custom", "animate_puppets", "generate_image", "edit_image", "render_video")


def parse(raw_payload: Any) -> Optional[Dict[str, str]]:
    """Claim a check card names, or None."""
    if not isinstance(raw_payload, dict) or not isinstance(raw_payload.get("claim"), dict):
        return None
    c = raw_payload["claim"]
    kind = str(c.get("type") or "").strip().lower()
    ref = " ".join(str(c.get("ref") or "").split())[:200]
    if kind not in LOOKOUT_CLAIM_TYPES or not ref:
        return None
    if kind == "image" and str(c.get("change") or "").strip().lower() == "replaced":
        return {"type": kind, "ref": ref, "change": "replaced"}
    return {"type": kind, "ref": ref}


def _meta(msg) -> Dict[str, Any]:
    from src.lookout import core as lookout
    return lookout._meta(msg)


def _events(messages: Iterable[Any]) -> List[dict]:
    out = []
    for m in messages or []:
        for ev in _meta(m).get("tool_events") or []:
            if isinstance(ev, dict):
                out.append(ev)
    return out


def _norm(text: str) -> str:
    return " ".join(str(text or "").casefold().replace("_", " ").replace("-", " ").split())


def _title(ref: str) -> str:
    return ref[2:-2] if ref.startswith("[[") and ref.endswith("]]") else ref


def _unescape(value: str) -> str:
    try:
        return json.loads(f'"{value}"')
    except ValueError:
        return value


def _call(raw: str) -> Tuple[str, List[str]]:
    """``(action, target names)`` of recorded call."""
    try:
        args = json.loads(raw)
    except ValueError:
        args = None
    if isinstance(args, dict):
        action = str(args.get("action") or "")
        names = [str(args[k]) for k in _NAME_KEYS if isinstance(args.get(k), str)]
        patch = str(args.get("patch_text") or args.get("patch") or "")
    else:
        m = re.search(r'"action"\s*:\s*"([^"\\]*)"', raw)
        action = m.group(1) if m else ""
        names = [_unescape(v) for _k, v in
                 re.findall(r'"(' + "|".join(_NAME_KEYS) + r')"\s*:\s*"((?:[^"\\]|\\.)*)"', raw)]
        patch = raw
    names += re.findall(r"^\*\*\* (?:Add|Update) File:\s*(.+?)\s*$", patch, re.M)
    if not names and not isinstance(args, dict) and not raw.lstrip().startswith(("{", "***")):
        names = [raw.split("\n", 1)[0]]
    return action.replace("-", "_").strip().lower(), names


def _matcher(claim: Dict[str, str]):
    """Whole-token test of target name against ref; None when ref too short."""
    if claim["type"] == "file":
        want = claim["ref"].casefold().strip()
        want = want[2:] if want.startswith("./") else want
        if len(want) < LOOKOUT_CLAIM_REF_MIN:
            return None
        pat = re.compile(r"(?<![\w.\-])" + re.escape(want) + r"(?![\w\-/]|\.\w)")
        return lambda name: bool(pat.search(str(name).casefold()))
    want = _norm(_title(claim["ref"]))
    if len(want) < LOOKOUT_CLAIM_REF_MIN:
        return None
    pat = re.compile(r"(?<!\w)" + re.escape(want) + r"(?!\w)")
    return lambda name: bool(pat.search(_norm(name)))


def _image_evidence(claim: Dict[str, str], messages: Iterable[Any]) -> Optional[str]:
    """A successful call whose result names the image (a replace claim: with replaced true)."""
    for ev in _events(messages):
        if str(ev.get("tool") or "") not in _IMAGE_TOOLS or str(ev.get("image_id") or "") != claim["ref"]:
            continue
        if ev.get("exit_code") not in (None, 0) or ev.get("error"):
            continue
        if claim.get("change") == "replaced" and ev.get("replaced") is not True:
            continue
        return f"{ev['tool']} result " + ("replaced it in place" if claim.get("change") == "replaced" else "made it")
    return None


def evidence(claim: Dict[str, str], messages: Iterable[Any]) -> Optional[str]:
    """Successful writer call naming ref -> short description, or None."""
    if claim["type"] == "image":
        return _image_evidence(claim, messages)
    match = _matcher(claim)
    if match is None:
        return None
    tools = _WRITERS.get(claim["type"]) or tuple(_WRITES)
    for ev in _events(messages):
        tool = str(ev.get("tool") or "")
        if tool not in tools:
            continue
        code = ev.get("exit_code")
        if (isinstance(code, int) and not isinstance(code, bool) and code != 0) or ev.get("error") or ev.get("held"):
            continue
        action, names = _call(str(ev.get("command") or ""))
        writes = _WRITES.get(tool)
        if writes is not None and action not in writes:
            continue
        if any(match(n) for n in names):
            return f"{tool} {action} call in the chat" if action else f"{tool} call in the chat"
    return None


def _owned(q, column, owner):
    from sqlalchemy import or_
    return q.filter(column == owner) if owner else q.filter(or_(column == "", column.is_(None)))


def workspace_root(owner, session_id: str = "") -> Optional[str]:
    """Folder chat's file tools see, read-only; None if unusable."""
    from src.projects import store as projects
    info = projects.project_of_session(session_id, owner) if session_id else None
    if info is not None:
        if info["status"] != projects.ACTIVE:
            return None
        try:
            folder = projects.files_dir(info["id"])
        except projects.ProjectError:
            return None
        return os.path.realpath(folder) if folder.is_dir() else None
    from src.trust import security
    from src.workspace import files as wf
    if not security.owner_is_admin_or_single_user(owner):
        return None
    cwd = ""
    if session_id:
        try:
            cwd = wf._session_row(owner, session_id).get("cwd") or ""
        except wf.WorkspaceError:
            return None
    from src.constants import AGENT_WORKSPACE_DIR
    for raw in (cwd, os.environ.get("OUTIS_WORKSPACE_DEFAULT", "").strip(), AGENT_WORKSPACE_DIR):
        if raw and (vetted := wf._vet(raw)):
            return vetted
    return None


def lookup(claim: Dict[str, str], *, owner=None, session_id: str = "") -> Optional[bool]:
    """Target exists? True/False; None when can't tell. Blocking, never creates."""
    kind, ref = claim["type"], claim["ref"]
    try:
        if kind == "page":
            from src.vault import knowledge as vault_knowledge
            title = _title(ref)
            if vault_knowledge.locate(owner, {"title": title}, required=False):
                return True
            from sqlalchemy import func
            from core.database import Document, SessionLocal
            with SessionLocal() as db:
                q = db.query(Document.id).filter(func.lower(Document.title) == title.casefold())
                return _owned(q, Document.owner, owner).first() is not None
        if kind == "task":
            from core.database import SessionLocal, TaskItem
            from src.tasks.store import task_owner
            from sqlalchemy import func
            with SessionLocal() as db:
                q = db.query(TaskItem.id).filter(func.lower(TaskItem.title) == ref.casefold())
                return _owned(q, TaskItem.owner, task_owner(owner)).first() is not None
        if kind == "automation":
            from sqlalchemy import func
            from core.database import Automation, SessionLocal
            with SessionLocal() as db:
                q = db.query(Automation.id).filter(func.lower(Automation.name) == ref.casefold())
                return _owned(q, Automation.owner, owner).first() is not None
        if kind == "image":
            from sqlalchemy import func, or_
            from core.database import GalleryImage, SessionLocal
            from src.gallery import albums as ga
            with SessionLocal() as db:
                q = ga._owner_filter(db.query(GalleryImage.is_active).filter(
                    or_(GalleryImage.id == ref, func.lower(GalleryImage.prompt) == ref.casefold())), owner)
                rows = [r[0] for r in q.all()]
            if not any(rows):
                return False
            return None if claim.get("change") == "replaced" else True
        if kind == "file":
            from src.sandbox import remote_shell
            if remote_shell.remote_target():
                return None
            root = workspace_root(owner, session_id)
            if not root:
                return None
            real_root = os.path.realpath(root)
            name = os.path.expanduser(ref)
            from src.constants import WORKSPACE_MOUNT
            if name == WORKSPACE_MOUNT or name.startswith(WORKSPACE_MOUNT + "/"):
                name = name[len(WORKSPACE_MOUNT):].lstrip("/")
            path = os.path.realpath(name if os.path.isabs(name) else os.path.join(real_root, name))
            from core.path_confinement import is_under
            if not is_under(real_root, path, allow_root=False):
                return None
            return os.path.exists(path)
    except Exception as exc:
        logger.debug("Lookout claim lookup (%s %r) failed: %s", kind, ref, exc)
        return None
    return None


def check(card: Dict[str, Any], claim: Dict[str, str], *, history: list, owner=None, session_id: str = "",
          turn_running: bool = False) -> Tuple[str, str]:
    """``(verdict, why)`` for new claim card: mid_turn/done/missing/unconfirmed.
    Blocking: off event loop."""
    if turn_running:
        return "mid_turn", "the turn was still running"
    found = lookup(claim, owner=owner, session_id=session_id)
    if found:
        return "done", f"{claim['type']} {claim['ref']} exists"
    if found is False:
        return "missing", f"no {claim['type']} {claim['ref']} found"
    did = evidence(claim, history)
    if did:
        return "done", did
    return "unconfirmed", f"{claim['type']} {claim['ref']} could not be looked up"


def apply(card: Dict[str, Any], verdict: str, why: str) -> None:
    """Word offered claim card after check."""
    payload = card.setdefault("payload", {})
    payload["verified"] = verdict
    payload["verified_why"] = why[:200]
    if verdict == "unconfirmed" and not str(card.get("text") or "").startswith(_UNCONFIRMED):
        # Never keep model's "didn't".
        claim = parse(payload) or {}
        ref = claim.get("ref") or ""
        noun = _NOUNS.get(claim.get("type") or "", "")
        said = " ".join(str(card.get("text") or "").split())
        card["text"] = (f'{_UNCONFIRMED}{noun}"{ref}" the agent mentioned.' if noun
                        else f'{_UNCONFIRMED}"{ref}", which the agent mentioned.')
        card["reason"] = " ".join(x for x in (f"Lookout read: {said}" if said else "",
                                             str(card.get("reason") or "")) if x)[:LOOKOUT_REASON_MAX]


def _open(s: Dict[str, Any]) -> Optional[Dict[str, str]]:
    claim = (s.get("payload") or {}).get("claim")
    if s.get("status") not in ("new", "sent") or not isinstance(claim, dict):
        return None
    return parse({"claim": claim})


def recheck_reasons(st: Dict[str, Any], *, owner=None, session_id: str = "",
                    history: list = ()) -> Dict[str, str]:
    """Open claim card id -> withdrawal reason. Blocking; outside state lock."""
    out: Dict[str, str] = {}
    for s in st.get("suggestions") or []:
        claim = _open(s)
        if not claim:
            continue
        found = lookup(claim, owner=owner, session_id=session_id)
        if found:
            out[str(s.get("id") or "")] = f"{claim['type']} {claim['ref']} exists"
        elif found is None and (did := evidence(claim, history)):
            out[str(s.get("id") or "")] = f"done after all ({did})"
    return out


def withdraw(st: Dict[str, Any], reasons: Dict[str, str]) -> List[Tuple[str, str]]:
    """Under state lock: withdraw cards in ``reasons`` -> [(card id, reason)]."""
    from src.lookout import core as lookout
    out = []
    for s in st.get("suggestions") or []:
        sid = str(s.get("id") or "")
        reason = reasons.get(sid)
        if not reason or not _open(s):
            continue
        if s.get("status") == "sent" or s.get("sent_to_chat"):
            lookout._withdraw(st, sid)
        lookout.mark_gone(s, "withdrawn", reason)
        out.append((sid, reason))
    return out
