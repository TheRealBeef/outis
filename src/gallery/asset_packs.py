"""per-owner on / off for the built-in asset packs (a whole art style, or single items in one).

Turned-off packs and items are not offered anywhere (the agent's name lists and about= text, name resolution, Create
pickers, the Studio Animation library); a call naming one is drawn from the same item in an enabled style with a
note, else refused with the enabled list (``assets.find`` / ``find_note`` with ``off``). Files are never touched.

State: one hidden JSON per owner at the vault root (``ASSET_PACKS_STATE_FILE``): ``{"styles": [style],
"items": ["style/id"]}`` (what is OFF; nothing = everything on). ``scope(owner)`` puts it in ``assets.OFF`` for a
request / tool call; renders carry it in the cutout ``_library`` (``disabled``)."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterable, Iterator, List, Optional

from src import constants as C

_LOCK = threading.RLock()


class PacksError(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _path(owner: Optional[str], create: bool = False):
    from src.vault import store as vs
    return vs.owner_root(owner or None, create=create) / C.ASSET_PACKS_STATE_FILE


def state(owner: Optional[str]) -> Dict[str, List[str]]:
    """{"styles": [off styles], "items": [off "style/id"]} for the owner (empty lists = everything on)."""
    try:
        data = json.loads(_path(owner).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    styles = [s for s in data.get("styles") or [] if s in C.ASSET_STYLES]
    items = [i for i in data.get("items") or [] if isinstance(i, str) and "/" in i]
    return {"styles": styles, "items": items}


def _item_key(raw: Any) -> str:
    from src.gallery.visuals import assets as AS
    st, iid = AS.split_name(raw)
    if not st or st not in C.ASSET_STYLES or not iid or (st, iid) not in AS.index():
        raise PacksError(f"item {raw!r}: a library asset as <style>/<item> (e.g. rounded/fox).")
    return f"{st}/{iid}"


def set_enabled(owner: Optional[str], *, styles: Iterable[Any] = (), items: Iterable[Any] = (),
                enabled: bool = True) -> Dict[str, Any]:
    """Turn packs (styles) and / or items on or off for the owner; returns ``overview``."""
    sts = [str(s or "").strip().lower() for s in styles or ()]
    bad = [s for s in sts if s not in C.ASSET_STYLES]
    if bad:
        raise PacksError(f"styles: {', '.join(bad)}: one of {', '.join(C.ASSET_STYLES)}.")
    keys = [_item_key(i) for i in items or ()]
    if not sts and not keys:
        raise PacksError("give styles and / or items to turn on or off.")
    with _LOCK:
        cur = state(owner)
        off_s, off_i = list(cur["styles"]), list(cur["items"])
        if enabled:
            off_s = [s for s in off_s if s not in sts]
            off_i = [i for i in off_i if i not in keys]
        else:
            off_s += [s for s in sts if s not in off_s]
            off_i += [i for i in keys if i not in off_i]
        from src.vault import store as vs
        vs._atomic_write(_path(owner, create=True), json.dumps({"styles": off_s, "items": sorted(off_i)}, indent=1))
    return overview(owner)


def overview(owner: Optional[str]) -> Dict[str, Any]:
    """The manager's view: every pack with its items, on / off, plus the default art style in use."""
    from src.gallery.visuals import assets as AS
    off = state(owner)
    packs = []
    for st in C.ASSET_STYLES:
        rows = AS.rows(style=st)
        packs.append({"style": st, "label": C.ASSET_STYLE_LABELS.get(st, st), "enabled": st not in off["styles"],
                      "items": [{"id": r["id"], "name": r["name"], "group": r["group"], "kind": r["kind"],
                                 "ref": f"{st}/{r['id']}", "enabled": f"{st}/{r['id']}" not in off["items"]}
                                for r in rows]})
    want = AS.default_style()
    use = AS.default_on(off)
    note = "" if want == use else f"The default art style {want} is turned off; {use} is used instead."
    if not AS.enabled_styles(off):
        note = "Every pack is turned off: animations can only use your own saved rigs."
    return {"packs": packs, "default_style": want, "default_in_use": use, "note": note}


@contextmanager
def scope(owner: Optional[str]) -> Iterator[None]:
    """``assets.OFF`` = the owner's state for the block (contextvars: copied into ``asyncio.to_thread``)."""
    from src.gallery.visuals import assets as AS
    try:
        got = state(owner)
    except Exception:  # noqa: BLE001
        got = {}
    token = AS.OFF.set(got)
    try:
        yield
    finally:
        AS.OFF.reset(token)
