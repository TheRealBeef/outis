"""Saved looks and saved visual templates, per owner, as vault pages.

Storage (decision): one wiki page per item in the owner's vault, internal folder ``Templates/``:
``Templates/Looks/<name>.md`` (a look, ``visuals/looks.py`` shape) and ``Templates/Visuals/<name>.md`` (a visual
with slots). The data is the page's ```json block; frontmatter ``visual_look`` / ``visual_template`` = format
version. So both move with vault backups and exports, every save is a vault history version (author user /
agent), and a delete is a page delete: the file goes to ``.trash/`` and the shared Trash ("Wiki pages and notes")
restores it (``restore`` here does the same by name). Default look: hidden ``.visual-looks.json`` at the vault
root (``{"default": name}``).

Templates: ``{name, description, template, fields, theme, style, format, slots}``; a slot =
``{name, path, type, label, default}`` with ``path`` a dot path into ``fields`` (``elements.2.text``);
``fill`` puts slot values in a copy of the fields.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.gallery.visuals import VisualError
from src.gallery.visuals import saved_looks as LK

logger = logging.getLogger(__name__)

def _kind_table() -> Dict[str, Dict[str, Any]]:
    """Kind -> folder constant, frontmatter marker, validator (data -> clean data), wording. Rigs and motions sit
    beside looks and templates; other kinds add a row."""
    from src import constants as C
    return {
        "look": {"folder": C.VAULT_VISUAL_LOOKS_FOLDER, "marker": "visual_look", "what": "look",
                 "validate": lambda d: validate_look(d)},
        "template": {"folder": C.VAULT_VISUAL_TEMPLATES_FOLDER, "marker": "visual_template", "what": "saved template",
                     "validate": lambda d: validate_template(d)},
        "rig": {"folder": C.VAULT_VISUAL_RIGS_FOLDER, "marker": "visual_rig", "what": "rig",
                "validate": lambda d: validate_rig(d)},
        "motion": {"folder": C.VAULT_VISUAL_MOTIONS_FOLDER, "marker": "visual_motion", "what": "motion",
                   "validate": lambda d: validate_motion(d)},
        "expression": {"folder": C.VAULT_VISUAL_EXPRESSIONS_FOLDER, "marker": "visual_expression",
                       "what": "face expression", "validate": lambda d: _face_actions().validate_expression(d)},
        "face": {"folder": C.VAULT_VISUAL_FACES_FOLDER, "marker": "visual_face", "what": "face part set",
                 "validate": lambda d: _face_actions().validate_face(d)},
        "card": {"folder": C.VAULT_VISUAL_CARDS_FOLDER, "marker": "visual_card", "what": "saved card",
                 "validate": lambda d: _validate_card(d)},
        "effect": {"folder": C.VAULT_VISUAL_EFFECTS_FOLDER, "marker": "visual_effect", "what": "effect stack",
                   "validate": lambda d: validate_effect(d)},
    }


def _validate_card(data: Any) -> Dict[str, Any]:
    from src.gallery.visuals.cards import validate_saved
    try:
        return validate_saved(_strip(data) if isinstance(data, dict) else data)
    except LibraryError:
        raise
    except VisualError as exc:
        raise LibraryError(str(exc))


def _face_actions():
    from src.tools.impl import visual_face_actions as VFA
    return VFA


KINDS = ("look", "template", "rig", "motion", "expression", "face", "effect")
_FENCE = re.compile(r"```json\s*\n(.*?)\n```", re.S)
_AUTHORS = ("user", "agent", "system")


class LibraryError(VisualError):
    """Model / user-facing error with an HTTP status for routes."""

    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _vs():
    from src.vault import store as vs
    return vs


def _folder_rel(kind: str) -> str:
    return _kind_table()[kind]["folder"]


def _marker(kind: str) -> str:
    return _kind_table()[kind]["marker"]


def _check_kind(kind: str) -> None:
    if kind not in _kind_table():
        raise ValueError(f"kind must be one of {KINDS}")


def _folder(owner: Optional[str], kind: str, *, create: bool = False) -> Path:
    root = _vs().owner_root(owner or None, create=create)
    return root / _folder_rel(kind)


# ── pages ─────────────────────────────────────────────────────────────────

def _page_text(kind: str, data: Dict[str, Any], page_id: str) -> str:
    from src.constants import VISUAL_SAVED_VERSION
    vs = _vs()
    fm = vs.edit_frontmatter(None, {"id": page_id, _marker(kind): VISUAL_SAVED_VERSION,
                                    "description": data.get("description") or ""})
    name = data["name"]
    if kind == "look":
        how = (f'Saved visual look. Use it with any make tool (make_graphic / draw_custom / animate_puppets) `look: "{name}"`, or pick it in Studio > Create > '
               "Looks (edit it there; this page keeps every version).")
    elif kind == "rig":
        how = (f'Saved cutout rig. Use it in animate_puppets recipe cutout: `"characters": [{{"rig": "{name}"}}]`; '
               "any motion plays on it by its standard joint names.")
    elif kind == "motion":
        how = (f'Saved motion clip. Use it in animate_puppets recipe cutout: `"beats": [{{"do": "{name}"}}]` on any '
               "rig with the joints it moves.")
    elif kind == "expression":
        how = (f'Saved face expression. Use it in any face element (draw_custom / animate_puppets): `"expression": "{name}"` (or in '
               "expressions [[t, name]]).")
    elif kind == "effect":
        how = (f'Saved effect stack. Use it in any effects list (draw_custom / animate_puppets): `"effects": ["{name}"]` (scene, '
               "element, group or layer), or in an edit_video clip's effects.")
    elif kind == "face":
        how = (f'Saved face part set (eyes / brows / mouth drawings). Use it in a face element (draw_custom / animate_puppets): '
               f'`"parts": "{name}"`.')
    elif kind == "card":
        how = (f'Saved card ({data.get("method")}, variant {data.get("variant") or "auto"}). Use it with make_graphic '
               f'`template: "card", fields: {{"method": "{name}", ...data}}` or template "{name}"; Studio > Create '
               f'shows it as a variant of {data.get("method")}.')
    else:
        slots = ", ".join(s["name"] for s in data.get("slots") or []) or "none"
        how = (f'Saved visual template ({data.get("template")}; slots: {slots}). Use it with make_graphic '
               f'`saved: "{name}"`, or Studio > Create > My templates.')
    body = f"# {name}\n\n{how}\n\n```json\n{json.dumps(data, indent=2, ensure_ascii=False)}\n```\n"
    return vs.join_frontmatter(fm, body)


def _read(path: Path) -> Optional[Dict[str, Any]]:
    vs = _vs()
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    fm_text, body = vs.split_frontmatter(text)
    fm = vs.parse_frontmatter(fm_text)
    m = _FENCE.search(body or "")
    if not m:
        return None
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    data["_id"] = str(fm.get("id") or "")
    return data


def _items(owner: Optional[str], kind: str) -> List[Tuple[Path, Dict[str, Any]]]:
    d = _folder(owner, kind)
    if not d.is_dir() or d.is_symlink():
        return []
    out = []
    for path in sorted(d.glob("*.md")):
        if path.name.startswith(".") or path.is_symlink() or not path.is_file():
            continue
        data = _read(path)
        if data is None:
            continue
        data["name"] = LK.clean_name(data.get("name")) or path.stem
        data["_path"] = f"{_folder_rel(kind)}/{path.name}"
        if kind == "template":
            data = _upgraded_template(owner, path, data)
        elif kind == "rig":
            data = _upgraded_rig(owner, path, data)
        out.append((path, data))
    return out


def upgrade_template_fields(template: str, fields: Any) -> Any:
    """A saved template's fields from placement units 1 to the current convention (units.py)."""
    from src.gallery.visuals import units as U
    if not isinstance(fields, dict):
        return fields
    if template == "cutout" or fields.get("recipe") == "cutout":
        out = U.upgrade_cutout(fields)
    elif template in U._LAYOUT_RECIPES + ("annotate",) or fields.get("recipe") not in (None, ""):
        out = U.upgrade_recipe({**fields, "recipe": fields.get("recipe") or template})
        if not fields.get("recipe"):
            out.pop("recipe", None)
    elif template == "scene" or "elements" in fields or isinstance(fields.get("scene"), dict) or "layers" in fields:
        out = U.upgrade_scene(fields)
    else:
        return fields
    out = dict(out)
    out.pop("units", None)
    if isinstance(out.get("scene"), dict):
        out["scene"] = {k: v for k, v in out["scene"].items() if k != "units"}
    return out


def _upgraded_rig(owner: Optional[str], path: Path, data: Dict[str, Any]) -> Dict[str, Any]:
    """A saved rig from before rig units (state / view x, y in rig px) converts once and is saved."""
    from src.gallery.visuals import assets as AS
    from src.gallery.visuals import units as U
    from src import constants as C
    if U.version(data) >= C.VISUAL_UNITS_VERSION:
        return data
    keep = {k: v for k, v in data.items() if k.startswith("_")}
    new = AS.upgrade_rig_units({k: v for k, v in data.items() if not k.startswith("_")})
    try:
        _write(owner, path, _page_text("rig", new, data.get("_id") or str(uuid.uuid4())), data.get("_id") or "",
               author="system", session_id=None, reason="visual rig units 2")
    except Exception:  # noqa: BLE001
        pass
    return {**new, **keep}


def _upgraded_template(owner: Optional[str], path: Path, data: Dict[str, Any]) -> Dict[str, Any]:
    """A template stored before ``units`` converts once (same picture) and is saved in the new form."""
    from src.gallery.visuals import units as U
    from src import constants as C
    if U.version(data) >= C.VISUAL_UNITS_VERSION:
        return data
    new = {**data, "fields": upgrade_template_fields(str(data.get("template") or ""), data.get("fields")),
           "units": C.VISUAL_UNITS_VERSION}
    try:
        clean = validate_template(new)
        _write(owner, path, _page_text("template", clean, data.get("_id") or str(uuid.uuid4())),
               data.get("_id") or "", author="system", session_id=None, reason="visual template units 2")
    except Exception:  # noqa: BLE001
        pass
    return new


def _find(owner: Optional[str], kind: str, name: Any) -> Optional[Tuple[Path, Dict[str, Any]]]:
    want = LK.key_of(name)
    if not want:
        return None
    for path, data in _items(owner, kind):
        if LK.key_of(data["name"]) == want or LK.key_of(path.stem) == want:
            return path, data
    return None


def _public(kind: str, data: Dict[str, Any], owner: Optional[str] = None) -> Dict[str, Any]:
    out = {k: v for k, v in data.items() if not k.startswith("_")}
    out["page_id"] = data.get("_id") or ""
    out["path"] = data.get("_path") or ""
    if kind == "look":
        out["default"] = LK.key_of(default_look_name(owner)) == LK.key_of(data.get("name"))
    return out


def list_items(owner: Optional[str], kind: str) -> List[Dict[str, Any]]:
    _check_kind(kind)
    return [_public(kind, d, owner) for _p, d in _items(owner, kind)]


def get(owner: Optional[str], kind: str, name: Any) -> Optional[Dict[str, Any]]:
    _check_kind(kind)
    hit = _find(owner, kind, name)
    return _public(kind, hit[1], owner) if hit else None


def _names(owner: Optional[str], kind: str) -> List[str]:
    return [d["name"] for _p, d in _items(owner, kind)]


def unknown(kind: str, name: Any, owner: Optional[str]) -> str:
    have = _names(owner, kind)
    what = _kind_table()[kind]["what"]
    tail = f"saved: {', '.join(have[:20])}" if have else "none saved yet"
    restore = f"; a deleted one comes back with find_visual action=restore kind={kind}" if _deleted_row(owner, kind, name) else ""
    return f"{what} {str(name)!r} not found ({tail}{restore})."


def _write(owner: Optional[str], path: Path, text: str, page_id: str, *, author: str,
           session_id: Optional[str], reason: str) -> None:
    from src.vault import editor as vault_editor, history as vault_history
    vs = _vs()
    root = vs.owner_root(owner or None, create=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    who = author if author in _AUTHORS else "system"
    with vs._LOCK, vault_history.actor(who, session=session_id, reason=reason):
        sess = vs._default_session()
        try:
            vault_editor._commit_file(sess, owner or None, root, path, text, page_id)
            sess.commit()
        except Exception:
            sess.rollback()
            raise
        finally:
            sess.close()


def save(owner: Optional[str], kind: str, data: Dict[str, Any], *, author: str = "user",
         session_id: Optional[str] = None, rename_from: Optional[str] = None) -> Dict[str, Any]:
    """Create or update (same name = new version). ``rename_from`` = the item's old name (history follows)."""
    from src.constants import VISUAL_SAVED_MAX, VISUAL_TEMPLATE_MAX_BYTES
    _check_kind(kind)
    clean = _kind_table()[kind]["validate"](data)
    text_size = len(json.dumps(clean, ensure_ascii=False))
    if text_size > VISUAL_TEMPLATE_MAX_BYTES:
        raise LibraryError(f"too big to save ({text_size} bytes; at most {VISUAL_TEMPLATE_MAX_BYTES}).")
    vs = _vs()
    folder = _folder(owner, kind, create=True)
    hit = _find(owner, kind, clean["name"])
    old = _find(owner, kind, rename_from) if rename_from else None
    if old and hit and old[0] != hit[0]:
        raise LibraryError(f'"{clean["name"]}" already exists; pick another name.', 409)
    if old and not hit:
        hit = old
    if hit is None and len(_items(owner, kind)) >= VISUAL_SAVED_MAX:
        raise LibraryError(f"at most {VISUAL_SAVED_MAX} saved; delete some first.", 409)
    page_id = (hit[1].get("_id") if hit else "") or str(uuid.uuid4())
    target = folder / f"{vs.safe_filename(clean['name'])}.md"
    if hit and hit[0] != target:
        if target.exists() and not _same_file(target, hit[0]):
            raise LibraryError(f'"{clean["name"]}" already exists; pick another name.', 409)
        from src.vault import history as vault_history
        with vs._LOCK:
            hit[0].replace(target)
            vault_history.record_move(hit[0], target)
        if kind == "look" and LK.key_of(default_look_name(owner)) == LK.key_of(hit[1]["name"]):
            set_default_look(owner, clean["name"])
    elif hit is None and target.exists():
        target = vs._unique(target)
    _write(owner, target, _page_text(kind, clean, page_id), page_id, author=author, session_id=session_id,
           reason=f"visual {kind}")
    if kind == "look" and data.get("default") is True:
        set_default_look(owner, clean["name"])
    return get(owner, kind, clean["name"]) or _public(kind, {**clean, "_id": page_id}, owner)


def _same_file(a: Path, b: Path) -> bool:
    try:
        return a.samefile(b)
    except OSError:
        return False


def delete(owner: Optional[str], kind: str, name: Any) -> Dict[str, Any]:
    """Page to the wiki Trash (restorable). Returns {name, page_id}."""
    from src.vault import notes as vault_notes
    _check_kind(kind)
    hit = _find(owner, kind, name)
    if hit is None:
        raise LibraryError(unknown(kind, name, owner), 404)
    pid = hit[1].get("_id")
    if not pid or not vault_notes.delete_note(pid, owner or None):
        raise LibraryError("not in the wiki index yet; try again in a moment.", 409)
    if kind == "look" and LK.key_of(default_look_name(owner)) == LK.key_of(hit[1]["name"]):
        set_default_look(owner, None)
    return {"name": hit[1]["name"], "page_id": pid}


def _deleted_row(owner: Optional[str], kind: str, name: Any) -> Optional[str]:
    """Page id of the newest deleted page of ``kind`` called ``name``."""
    for row in deleted(owner, kind):
        if LK.key_of(row["name"]) == LK.key_of(name):
            return row["page_id"]
    return None


def deleted(owner: Optional[str], kind: str) -> List[Dict[str, Any]]:
    """Deleted (in the Trash) items of ``kind``: [{name, page_id, deleted_ts}], newest first."""
    from src.vault import history as vault_history
    prefix = _folder_rel(kind).casefold() + "/"
    try:
        with vault_history._db() as conn:
            rows = conn.execute(
                "SELECT v.* FROM vault_versions v JOIN (SELECT page_id, MAX(id) AS mid FROM vault_versions "
                "WHERE owner_dir=? GROUP BY page_id) m ON v.id = m.mid WHERE v.op='delete' ORDER BY v.id DESC",
                (_vs().owner_dir_name(owner or None),)).fetchall()
    except Exception:
        logger.debug("visual library: history unavailable", exc_info=True)
        return []
    out = []
    for r in rows:
        path = str(r["path"] or "")
        if not path.casefold().startswith(prefix) or "/" in path[len(prefix):]:
            continue
        out.append({"name": Path(path).stem, "page_id": r["page_id"], "deleted_ts": r["ts"]})
    return out


def restore(owner: Optional[str], kind: str, name: Any = None, *, page_id: Optional[str] = None) -> Dict[str, Any]:
    """Back from the Trash (by name or page id)."""
    from src.data import trash
    _check_kind(kind)
    pid = page_id or _deleted_row(owner, kind, name)
    if not pid:
        raise LibraryError(f"no deleted {kind} called {str(name)!r} in the Trash.", 404)
    if name and _find(owner, kind, name):
        raise LibraryError(f'"{name}" exists again; rename it first.', 409)
    try:
        trash.restore(owner or "", "pages", pid)
    except trash.TrashError as exc:
        raise LibraryError(str(exc), getattr(exc, "status", 409))
    for _p, d in _items(owner, kind):
        if d.get("_id") == pid:
            return _public(kind, d, owner)
    raise LibraryError("restored, but the page no longer reads as a saved item.", 409)


# ── default look ──────────────────────────────────────────────────────────

def _state_path(owner: Optional[str]) -> Path:
    from src.constants import VISUAL_LOOK_STATE_FILE
    return _vs().owner_root(owner or None) / VISUAL_LOOK_STATE_FILE


def default_look_name(owner: Optional[str]) -> str:
    try:
        data = json.loads(_state_path(owner).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return str(data.get("default") or "") if isinstance(data, dict) else ""


def set_default_look(owner: Optional[str], name: Optional[str]) -> str:
    """Set (a saved look's name) or clear (None / "") the default look."""
    if name and _find(owner, "look", name) is None:
        raise LibraryError(unknown("look", name, owner), 404)
    if name:
        name = _find(owner, "look", name)[1]["name"]
    _vs().owner_root(owner or None, create=True)
    _vs()._atomic_write(_state_path(owner), json.dumps({"default": name or ""}))
    return name or ""


# ── rigs and motions ──────────────────────────────────────────────────────

def _strip(data: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in data.items() if not str(k).startswith("_") and k not in ("page_id", "path",
                                                                                        "builtin")}


def validate_rig(data: Any) -> Dict[str, Any]:
    """The rig as given (stored as written), after the rig check; LibraryError naming every fix."""
    from src.gallery.visuals import rigs as RG
    if not isinstance(data, dict):
        raise LibraryError('rig: an object {name, kind, parts: [...]} (template=help about=rig)')
    data = _strip(data)
    data["name"] = LK.clean_name(data.get("name"))
    if not data["name"]:
        raise LibraryError("Invalid rig: name: required (letters, digits, spaces)")
    _clean, errors = RG.validate_rig(data)
    if errors:
        raise LibraryError("Invalid rig: " + "; ".join(errors[:10]))
    from src.gallery.visuals import assets as AS
    return AS.upgrade_rig_units(data)


def validate_effect(data: Any) -> Dict[str, Any]:
    """An effect stack {name, description, scope, effects}; LibraryError naming the fixes."""
    from src.gallery.visuals import effects as FX
    try:
        return FX.clean_saved(_strip(data) if isinstance(data, dict) else data)
    except ValueError as exc:
        raise LibraryError(f"Invalid effect stack: {exc}")


def validate_motion(data: Any) -> Dict[str, Any]:
    from src.gallery.visuals import motions as MO
    if not isinstance(data, dict):
        raise LibraryError('motion: an object {name, kind, length, channels} (template=help about=motion)')
    data = _strip(data)
    data["name"] = LK.clean_name(data.get("name"))
    if not data["name"]:
        raise LibraryError("Invalid motion: name: required (letters, digits, spaces)")
    _clean, errors = MO.validate_clip(data)
    if errors:
        raise LibraryError("Invalid motion: " + "; ".join(errors[:10]))
    return data


def save_rig(owner: Optional[str], rig: Dict[str, Any], *, author: str = "agent",
             session_id: Optional[str] = None) -> Dict[str, Any]:
    """A rig into the owner's library (Templates/Rigs; same name = new version)."""
    return save(owner, "rig", rig, author=author, session_id=session_id)


def save_motion(owner: Optional[str], clip: Dict[str, Any], *, author: str = "agent",
                session_id: Optional[str] = None) -> Dict[str, Any]:
    """A motion clip into the owner's library (Templates/Motions)."""
    return save(owner, "motion", clip, author=author, session_id=session_id)


def cutout_library(owner: Optional[str], rigs: List[str], motions: List[str]) -> Dict[str, Any]:
    """The owner's saved rigs / motions a cutout spec names ({"rigs": {name: data}, "motions": {...}})."""
    out: Dict[str, Any] = {"rigs": {}, "motions": {}}
    for kind, names, key in (("rig", rigs, "rigs"), ("motion", motions, "motions")):
        for name in names:
            hit = _find(owner, kind, name)
            if hit is not None:
                out[key][name] = _strip(hit[1])
    try:
        from src.gallery import asset_packs as AP
        out["disabled"] = AP.state(owner)
    except Exception:  # noqa: BLE001
        pass
    return out


# ── looks in renders ──────────────────────────────────────────────────────

def validate_look(data: Any) -> Dict[str, Any]:
    clean, errors = LK.validate(data)
    if errors:
        raise LibraryError("Invalid look: " + "; ".join(errors[:8]))
    return clean


def resolve_look(owner: Optional[str], value: Any, *, use_default: bool = True, strict: bool = False
                 ) -> Tuple[Optional[Dict[str, Any]], str]:
    """(look dict or None, note). ``value``: a saved look name, a look dict (unsaved: the look editor's preview), a
    built-in block look / "none" (-> None), or empty (-> the default look). ``strict`` (visual-tool): an
    unknown name is an error naming the nearest preset / saved look, not a render without it."""
    if isinstance(value, dict):
        value = _on_saved_base(owner, value)
        clean, errors = LK.validate(value, need_name=False)
        if errors:
            raise VisualError("look: " + "; ".join(errors[:6]))
        return clean, ""
    if value in (None, ""):
        if not use_default:
            return None, ""
        name = default_look_name(owner)
        if not name:
            return None, ""
        hit = _find(owner, "look", name)
        return (LK.validate(hit[1], need_name=False)[0], "") if hit else (None, "")
    if not isinstance(value, str) or LK.is_off(value) or LK.is_builtin(value):
        return None, ""
    hit = _find(owner, "look", value)
    if hit is None:
        if strict:
            from src.gallery.visuals.words import close
            near = close(LK._snake(value), list(LK.presets()) + _names(owner, "look"), 0.6)
            raise VisualError("look: " + unknown("look", value, owner).rstrip(".") + near
                              + f"; presets: {', '.join(LK.presets())}; look=\"none\" for no look.")
        return None, "Note: " + unknown("look", value, owner) + " Rendered without it."
    return LK.validate(hit[1], need_name=False)[0], ""


def _on_saved_base(owner: Optional[str], value: Dict[str, Any]) -> Dict[str, Any]:
    """``{base: "<saved look>", slot: part, ...}`` = that saved look with the slots given replacing its own (fonts
    / logo kept); a preset or unknown base is left to the validator."""
    parts = value.get("parts") if isinstance(value.get("parts"), dict) else value
    base = parts.get("base")
    if not isinstance(base, str) or not base.strip() or LK.is_builtin(base) or LK.is_off(base):
        return value
    hit = _find(owner, "look", base)
    if hit is None:
        return value
    saved = LK.validate(hit[1], need_name=False)[0]
    over = {k: v for k, v in parts.items() if k != "base"}
    out = {k: v for k, v in saved.items() if k in LK.KEYS and k != "parts"}
    out.update({k: v for k, v in value.items() if k != "parts" and k in LK.KEYS})
    out["parts"] = {**copy.deepcopy(saved.get("parts") or {}), **over}
    return out


def _is_block(kind: Any) -> bool:
    from src.gallery.visuals.blocks import ALIASES, BLOCKS
    k = LK._snake(kind)
    return k in BLOCKS or k in ALIASES


def look_fields(kind: Any, fields: Dict[str, Any], owner: Optional[str], strict: bool = False
                ) -> Tuple[Dict[str, Any], List[str], Optional[Dict[str, Any]], str]:
    """(render fields, keys added, look or None, note): the call's ``look`` (or the default look) applied.
    Blocks get it in their own fields; other visuals drop the ``look`` key (theme / fonts carry it)."""
    if not isinstance(fields, dict):
        return fields, [], None, ""
    key = next((k for k in fields if LK._snake(k) == "look"), None)
    value = fields.get(key) if key else None
    block = _is_block(kind) or (LK._snake(kind) == "recipe" and _is_block(fields.get("recipe")))
    look, note = resolve_look(owner, value, strict=strict)
    if look is None and key and not block and isinstance(value, str) and LK.is_builtin(value) \
            and not LK.is_off(value):
        look, note = resolve_look(owner, {"base": LK._snake(value)}, strict=strict)
    out = dict(fields)
    added: List[str] = []
    if look is None:
        if key and not block and (LK.is_off(value) or not LK.is_builtin(value)):
            out.pop(key)
        elif key and block and LK.is_off(value):
            out.pop(key)
        elif key and block and isinstance(value, str) and not LK.is_builtin(value):
            out.pop(key)
        return out, added, None, note
    if block:
        out, added = LK.block_fields(out, look)
    elif key:
        out.pop(key)
    return out, added, look, note


# ── templates ─────────────────────────────────────────────────────────────

_SKIP_KEYS = {"type", "id", "ease", "easing", "anchor", "font", "align", "shape", "theme", "style", "format",
              "animate", "look", "template", "recipe", "kind", "loop", "fps", "blend", "repeat", "duration",
              "width", "height", "canvas", "mode", "side", "logo_shape", "transparent", "out", "hold", "weight",
              "to", "from", "at", "t", "stroke_width", "opacity", "rotate", "scale", "z", "layer", "seed",
              "placement"}
_IMAGE_KEYS = {"logo", "image", "src", "picture", "photo", "background", "bg_image", "icon_image", "avatar"}
_COLOUR_HINT = ("colour", "color", "fill", "stroke", "accent", "palette", "bg")
_HEXISH = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")


def _leaf_type(key: str, value: Any) -> Optional[str]:
    k = LK._snake(key)
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        v = value.strip()
        if _HEXISH.fullmatch(v) or (any(h in k for h in _COLOUR_HINT) and k not in _IMAGE_KEYS):
            return "colour"
        if k in _IMAGE_KEYS:
            return "image"
        return "text" if v and len(v) <= 4000 else None
    if isinstance(value, list) and value and all(isinstance(x, (str, int, float)) and not isinstance(x, bool)
                                                 for x in value):
        return "list"
    return None


def slot_candidates(fields: Dict[str, Any], *, limit: int = 200) -> List[Dict[str, Any]]:
    """Field paths a template could open as slots: [{path, type, label, value, suggested}]."""
    out: List[Dict[str, Any]] = []

    def walk(node: Any, path: List[str], depth: int) -> None:
        if len(out) >= limit or depth > 6:
            return
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k).startswith("_") or LK._snake(k) in _SKIP_KEYS and LK._snake(k) not in _IMAGE_KEYS:
                    continue
                t = _leaf_type(str(k), v)
                if t:
                    out.append({"path": ".".join(path + [str(k)]), "type": t, "key": str(k), "value": v})
                elif isinstance(v, (dict, list)):
                    walk(v, path + [str(k)], depth + 1)
        elif isinstance(node, list):
            for i, v in enumerate(node[:60]):
                if isinstance(v, (dict, list)):
                    walk(v, path + [str(i)], depth + 1)
                elif depth and _leaf_type(path[-1] if path else "", v) == "text":
                    out.append({"path": ".".join(path + [str(i)]), "type": "text", "key": path[-1], "value": v})
    walk(fields or {}, [], 0)
    names: Dict[str, int] = {}
    for c in out:
        base = LK._snake(c["key"]) or "slot"
        if base.isdigit():
            base = "item"
        n = names.get(base, 0) + 1
        names[base] = n
        c["name"] = base if n == 1 else f"{base}_{n}"
        c["label"] = c["path"].replace("_", " ").replace(".", " > ")
        c["suggested"] = c["type"] in ("text", "image") and c["path"].count(".") <= 3
        c.pop("key", None)
    return out


def _get_path(obj: Any, parts: List[str]) -> Any:
    for p in parts:
        if isinstance(obj, dict) and p in obj:
            obj = obj[p]
        elif isinstance(obj, list) and p.isdigit() and int(p) < len(obj):
            obj = obj[int(p)]
        else:
            raise KeyError(p)
    return obj


def _set_path(obj: Any, parts: List[str], value: Any) -> None:
    for p in parts[:-1]:
        obj = obj[int(p)] if isinstance(obj, list) else obj[p]
    last = parts[-1]
    if isinstance(obj, list):
        obj[int(last)] = value
    else:
        obj[last] = value


def _slot_name(raw: Any) -> str:
    return LK._snake(raw)[:40]


def _coerce(slot: Dict[str, Any], value: Any) -> Any:
    t = slot["type"]
    where = f"fields.{slot['name']}"
    if t == "text":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        if not isinstance(value, str):
            raise VisualError(f"{where}: text")
        return value[:4000]
    if t == "image":
        if not isinstance(value, (str, dict)) or not value:
            raise VisualError(f"{where}: a Gallery image id or wiki path")
        return value
    if t == "colour":
        if not isinstance(value, str) or not value.strip():
            raise VisualError(f"{where}: a colour like #e0b040 or a theme name (accent, text ...)")
        return value.strip()
    if t == "number":
        try:
            n = float(value)
        except (TypeError, ValueError):
            raise VisualError(f"{where}: a number")
        return int(n) if n.is_integer() and isinstance(slot.get("default"), int) else n
    if t == "list":
        if isinstance(value, str):
            value = [x.strip() for x in value.split("\n") if x.strip()]
        if not isinstance(value, list):
            raise VisualError(f"{where}: a list")
        return value
    if t == "bool":
        b = LK._bool(value) if not isinstance(value, bool) else value
        if b is None:
            raise VisualError(f"{where}: true or false")
        return b
    return value


def make_template(name: Any, spec: Dict[str, Any], slots: Any = None, description: str = "") -> Dict[str, Any]:
    """Template dict from a visual spec ({template, fields, theme, style, format}) and the chosen slots
    (names / paths, or {name, path, type?, label?}); none = the suggested text + picture slots."""
    from src.constants import VISUAL_TEMPLATE_MAX_SLOTS
    fields = copy.deepcopy(spec.get("fields") or {})
    cands = slot_candidates(fields)
    by_path = {c["path"]: c for c in cands}
    by_name = {c["name"]: c for c in cands}
    chosen: List[Dict[str, Any]] = []
    if slots in (None, "", []):
        chosen = [dict(c) for c in cands if c["suggested"]][:VISUAL_TEMPLATE_MAX_SLOTS]
    else:
        if not isinstance(slots, list):
            slots = [slots]
        for s in slots:
            if isinstance(s, str):
                c = by_path.get(s.strip()) or by_name.get(_slot_name(s))
                if c is None:
                    raise LibraryError(f"slots: {s!r} is not a field of this visual; fields: "
                                       + ", ".join(x["path"] for x in cands[:30]))
                chosen.append(dict(c))
            elif isinstance(s, dict):
                path = str(s.get("path") or s.get("field") or s.get("name") or "").strip()
                c = by_path.get(path) or by_name.get(_slot_name(path))
                if c is None:
                    raise LibraryError(f"slots: {path!r} is not a field of this visual; fields: "
                                       + ", ".join(x["path"] for x in cands[:30]))
                c = dict(c)
                if s.get("name") and s.get("path"):
                    c["name"] = _slot_name(s["name"]) or c["name"]
                if s.get("label"):
                    c["label"] = str(s["label"])[:80]
                if s.get("type") in ("text", "image", "colour", "number", "list", "bool"):
                    c["type"] = s["type"]
                chosen.append(c)
            else:
                raise LibraryError("slots: a list of field paths or {name, path}")
    seen, out_slots = set(), []
    for c in chosen[:VISUAL_TEMPLATE_MAX_SLOTS]:
        if c["name"] in seen:
            raise LibraryError(f"slots: name {c['name']!r} used twice; give each slot its own name.")
        seen.add(c["name"])
        out_slots.append({"name": c["name"], "path": c["path"], "type": c["type"],
                          "label": c.get("label") or c["name"], "default": c.get("value")})
    return {"name": LK.clean_name(name), "description": str(description or "").strip()[:300],
            "template": str(spec.get("template") or ""), "fields": fields,
            "theme": spec.get("theme") or "", "style": spec.get("style") or "", "format": spec.get("format") or "",
            "slots": out_slots}


def validate_template(data: Any) -> Dict[str, Any]:
    from src import constants as C
    if not isinstance(data, dict):
        raise LibraryError("template: an object")
    name = LK.clean_name(data.get("name"))
    if not name:
        raise LibraryError("name: required (letters, digits, spaces)")
    tpl = str(data.get("template") or "").strip()
    fields = data.get("fields")
    if not tpl or not isinstance(fields, dict):
        raise LibraryError("template: needs the visual's template and fields")
    slots = data.get("slots") or []
    if not isinstance(slots, list) or len(slots) > C.VISUAL_TEMPLATE_MAX_SLOTS:
        raise LibraryError(f"slots: a list of at most {C.VISUAL_TEMPLATE_MAX_SLOTS}")
    clean_slots, seen = [], set()
    for s in slots:
        if not isinstance(s, dict):
            raise LibraryError("slots: objects {name, path, type}")
        nm, path, t = _slot_name(s.get("name")), str(s.get("path") or ""), s.get("type")
        if not nm or nm in seen:
            raise LibraryError(f"slots: missing or repeated name {s.get('name')!r}")
        if t not in C.VISUAL_SLOT_TYPES:
            raise LibraryError(f"slots.{nm}: type one of {', '.join(C.VISUAL_SLOT_TYPES)}")
        try:
            default = _get_path(fields, path.split("."))
        except (KeyError, ValueError, IndexError):
            raise LibraryError(f"slots.{nm}: path {path!r} is not in the fields")
        seen.add(nm)
        clean_slots.append({"name": nm, "path": path, "type": t, "label": str(s.get("label") or nm)[:80],
                            "default": default})
    return {"name": name, "description": str(data.get("description") or "").strip()[:300], "template": tpl,
            "fields": fields, "theme": str(data.get("theme") or ""), "style": str(data.get("style") or ""),
            "format": str(data.get("format") or ""), "slots": clean_slots, "units": C.VISUAL_UNITS_VERSION}


def fill(template: Dict[str, Any], values: Any) -> Tuple[str, Dict[str, Any]]:
    """(kind, fields) of a saved template with slot ``values`` ({slot name: value}) put in."""
    if values is None:
        values = {}
    if not isinstance(values, dict):
        raise VisualError("fields: an object of slot values, e.g. {\"title\": \"...\"}")
    slots = {s["name"]: s for s in template.get("slots") or []}
    fields = copy.deepcopy(template.get("fields") or {})
    extra = {}
    for k, v in values.items():
        s = slots.get(_slot_name(k))
        if s is None:
            if LK._snake(k) in ("theme", "style", "look", "font"):
                extra[LK._snake(k)] = v
                continue
            listing = ", ".join(f"{n} ({x['type']})" for n, x in slots.items()) or "none"
            raise VisualError(f"fields.{k}: not a slot of {template.get('name')!r}; slots: {listing}")
        _set_path(fields, s["path"].split("."), _coerce(s, v))
    for k in ("theme", "style"):
        if template.get(k) and k not in fields:
            fields[k] = template[k]
    fields.update(extra)
    return template["template"], fields


def describe_template(t: Dict[str, Any]) -> str:
    slots = ", ".join(f"{s['name']} ({s['type']})" for s in t.get("slots") or []) or "no slots"
    return f"{t['name']}: {t.get('template')}; slots {slots}" + (f" - {t['description']}" if t.get("description")
                                                                   else "")


def describe_look(lk: Dict[str, Any]) -> str:
    parts = lk.get("parts") or {}
    bits = [f"from {parts.get('base') or 'blank'}"]
    for slot, v in parts.items():
        if slot in ("base", "seed"):
            continue
        if isinstance(v, dict) and (v.get("kind") or v.get("effect")):
            bits.append(f"{slot} {v.get('kind') or v.get('effect')}")
        elif isinstance(v, list):
            bits.append(f"{slot} " + "+".join(str(x.get("kind")) for x in v if isinstance(x, dict)) if v else f"{slot} none")
        else:
            bits.append(slot)
    for k in ("font", "heading_font"):
        if lk.get(k):
            bits.append(f"{k} {lk[k]}")
    if lk.get("logo"):
        bits.append("logo")
    return f"{lk['name']}{' (default)' if lk.get('default') else ''}: " + "; ".join(bits)


def spec_of_image(owner: Optional[str], image_id: str) -> Dict[str, Any]:
    """The visual spec of the owner's Gallery item (LibraryError 404 when not theirs / not a visual-tool)."""
    from core.database import GalleryImage, SessionLocal
    from src.vault import gallery as vault_gallery
    with SessionLocal() as db:
        q = db.query(GalleryImage).filter(GalleryImage.id == str(image_id or ""), GalleryImage.is_active == True)  # noqa: E712
        q = q.filter(GalleryImage.owner == owner) if owner else q.filter(GalleryImage.owner.is_(None))
        row = q.first()
        if row is not None:
            db.expunge(row)
    spec = vault_gallery.read_spec(row) if row is not None else None
    if not isinstance(spec, dict) or not spec.get("template"):
        raise LibraryError(f"image {image_id!r} is not a visual of yours with a saved form (make_graphic / draw_custom / animate_puppets / "
                           "Studio > Create).", 404)
    if spec.get("template") == "frames":
        raise LibraryError("imported frames / files can't be a template (nothing to fill in).")
    return spec


# ── stills for previews / thumbnails ──────────────────────────────────────

def _frame_ms(raster: bytes, poster_ms: int) -> int:
    from src.gallery.visuals.preview import total_ms
    if poster_ms:
        return int(poster_ms)
    return int(total_ms(raster) * 0.6)


def still_png(raster: bytes, poster_ms: int = 0, backdrop: bool = False) -> bytes:
    """PNG of the poster frame (the built frame blocks mark; else 60% in) of a rendered visual; ``backdrop``
    puts a transparent frame over the sample photo (name straps)."""
    import io
    from PIL import Image
    from src.gallery.visuals.preview import frame_at
    frames, _ = frame_at(raster, _frame_ms(raster, poster_ms))
    if not frames:
        raise LibraryError("nothing rendered", 500)
    im = frames[0]
    if backdrop:
        bg = Image.open(io.BytesIO(sample_backdrop(im.width, im.height))).convert("RGBA")
        bg.alpha_composite(im)
        im = bg
    buf = io.BytesIO()
    im.convert("RGB" if backdrop else "RGBA").save(buf, "PNG", optimize=False)
    return buf.getvalue()


def sample_backdrop(width: int, height: int) -> bytes:
    """A busy photo-like test backdrop (sky gradient, city blocks, bokeh lights, grain): straps must read on it."""
    from src.constants import VISUAL_LOOK_BACKDROP_MAX
    w = max(64, min(VISUAL_LOOK_BACKDROP_MAX, int(width)))
    h = max(36, min(VISUAL_LOOK_BACKDROP_MAX, int(height)))
    return _backdrop(w, h)


def _backdrop_impl(w: int, h: int) -> bytes:
    import io
    import random
    from PIL import Image, ImageDraw, ImageFilter
    rng = random.Random(7)
    im = Image.new("RGB", (w, h))
    px = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        px.line([(0, y), (w, y)], fill=(int(40 + 150 * t), int(60 + 60 * t), int(110 - 50 * t)))
    for _ in range(14):
        bw, bh = rng.randint(w // 14, w // 6), rng.randint(h // 4, int(h * 0.8))
        x = rng.randint(-bw // 2, w)
        shade = rng.randint(20, 70)
        px.rectangle([x, h - bh, x + bw, h], fill=(shade, shade + 5, shade + 15))
        for _ in range(rng.randint(4, 20)):
            wx, wy = rng.randint(x, x + bw), rng.randint(h - bh, h)
            px.rectangle([wx, wy, wx + 3, wy + 4], fill=(240, 210, 140))
    bokeh = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bokeh)
    for _ in range(40):
        r = rng.randint(h // 40 + 2, h // 9)
        x, y = rng.randint(0, w), rng.randint(0, h)
        bd.ellipse([x - r, y - r, x + r, y + r], fill=(rng.randint(180, 255), rng.randint(120, 230),
                                                         rng.randint(60, 200), rng.randint(60, 140)))
    bokeh = bokeh.filter(ImageFilter.GaussianBlur(max(2, h // 90)))
    im = Image.alpha_composite(im.convert("RGBA"), bokeh)
    noise = Image.effect_noise((w, h), 28).convert("RGBA")
    noise.putalpha(28)
    im = Image.alpha_composite(im, noise)
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


try:
    from functools import lru_cache as _lru
    _backdrop = _lru(maxsize=8)(_backdrop_impl)
except Exception:  # pragma: no cover
    _backdrop = _backdrop_impl


# ── in-chat Adjust (chat visual cards) ────────────────────────────────────

def adjust_info(owner: Optional[str], image_id: str) -> Dict[str, Any]:
    """What the Adjust pop-up edits: ``mode`` saved (slot form of the saved template it came from) | look (a block:
    the look editor) | fields (a form of its text / colour / number fields), plus the spec and the candidates."""
    spec = spec_of_image(owner, image_id)
    fields = spec.get("fields") or {}
    made = spec.get("made_by") if isinstance(spec.get("made_by"), dict) else {}
    out: Dict[str, Any] = {"spec": {k: spec.get(k) for k in ("template", "fields", "theme", "style", "format")},
                           "title": str(fields.get("title") or spec.get("template") or "visual")[:80],
                           "block": _is_block(spec.get("template")) or _is_block(fields.get("recipe")),
                           "candidates": [c for c in slot_candidates(fields) if c["type"] in
                                          ("text", "colour", "number", "image", "bool")][:60]}
    tpl = get(owner, "template", made.get("saved")) if made.get("saved") else None
    if tpl:
        out["mode"], out["saved"] = "saved", tpl
    elif out["block"]:
        out["mode"] = "look"
    else:
        out["mode"] = "fields"
    return out


def _short(v: Any, n: int = 40) -> str:
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    return s if len(s) <= n else s[:n - 1] + "…"


def _look_label(v: Any) -> str:
    if v in (None, ""):
        return "default"
    if isinstance(v, dict):
        return "custom mix" + (f" from {v.get('base')}" if v.get("base") else "")
    return str(v)


def adjust_note(old: Dict[str, Any], new: Dict[str, Any], *, title: str, image_id: str) -> str:
    """Compact chat note of what the user changed (so the agent continues from the current state)."""
    changes: List[str] = []
    lo, ln = old.get("look"), new.get("look")
    if json.dumps(lo, sort_keys=True) != json.dumps(ln, sort_keys=True):
        changes.append(f"look {_look_label(lo)} -> {_look_label(ln)}")
    olds = {c["path"]: c["value"] for c in slot_candidates({k: v for k, v in old.items() if k != "look"})}
    news = {c["path"]: (c["value"], c["type"]) for c in slot_candidates({k: v for k, v in new.items() if k != "look"})}
    other = 0
    for path, (val, typ) in news.items():
        if olds.get(path) == val:
            continue
        if typ == "text" and len(changes) < 8:
            changes.append(f"{path} {_short(olds.get(path, ''))!r} -> {_short(val)!r}")
        else:
            other += 1
    for k in ("theme", "style"):
        if old.get(k) != new.get(k) and new.get(k):
            changes.append(f"{k} {old.get(k) or 'default'} -> {new.get(k)}")
    if other:
        changes.append(f"{other} other value{'s' if other != 1 else ''} ({', '.join(sorted({c for c in news if olds.get(c) != news[c][0]}))[:120]})")
    what = "; ".join(changes) or "re-rendered without changes"
    return (f"[I adjusted the visual \"{title}\" (Gallery {image_id}) in place: {what}. The card shows the new "
            f"render; continue from it (its spec file, if it has one, holds this state; the tool that made it with replace={image_id} "
            "keeps the same item).]")
