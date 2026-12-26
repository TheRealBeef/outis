"""visual-tool ``action=check_rig``: an asset's check sheet + self-check list.

The rig comes from ``rig`` (object or JSON), ``from_workspace`` (an outis_anim ``Rig(...).save()`` file) or
``name``. The sheet (src/gallery/visuals/asset_sheet.py) is stored in the Gallery and attached when the
model sees images. Steps and the asset prompt: about=guide_assets."""
from __future__ import annotations

import base64
import io
from typing import Any, Dict, Optional

from src.tools.utils import invalid_args, tool_err

ACTIONS = ("check_rig",)
_EXAMPLE = ('{"action": "check_rig", "from_workspace": "rabbit.rig.json"} (or "rig": {...}, or "name": '
            '"simple/rabbit")')


def _rig_from(args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Any:
    from src.tools.impl.visual_rigs import _obj, _read_workspace
    data = _obj(args.get("rig"), "rig")
    if data in (None, "") and args.get("from_workspace"):
        data = _read_workspace(args["from_workspace"], owner, session_id)
    if data in (None, "") and str(args.get("name") or "").strip():
        name = str(args["name"]).strip()
        from src.gallery import visual_library as VL
        from src.gallery.visuals import assets as AS
        item = VL.get(owner, "rig", name)
        if item is not None:
            data = {k: v for k, v in item.items() if k != "page_id"}
        else:
            data = AS.load(name)
            if data is None:
                raise LookupError(VL.unknown("rig", name, owner) + AS.unknown_note(name))
    return data


def handle(action: str, args: Dict[str, Any], owner: Optional[str], session_id: Optional[str]) -> Dict[str, Any]:
    from src.gallery.visuals import asset_sheet as SH
    try:
        data = _rig_from(args, owner, session_id)
    except LookupError as exc:
        return tool_err(str(exc), trust="own")
    except ValueError as exc:
        return invalid_args(str(exc))
    if not isinstance(data, dict):
        return invalid_args(f"check_rig: the rig to check: {_EXAMPLE}")
    sheet, found = SH.check_sheet(data)
    meta = data.get("asset") or {}
    label = f"{meta.get('style') + '/' if meta.get('style') else ''}{meta.get('id') or data.get('name') or 'rig'}"
    from src.tools.impl.cutout_extras import _real_session
    from src.vault import gallery as VG
    row = VG.store_image(owner, SH.png(sheet), "png", name=f"{label} check sheet", prompt=f"{label} check sheet",
                         caption=f"Check sheet of the asset {label}: views, poses, motion, real size, dark theme",
                         model="make_visual:check_rig", tags="rig,asset,check", session_id=_real_session(session_id))
    lines = [f"Check sheet of {label}: Gallery {row.id} (views, rest, poses, motion, states, real size, dark theme)."]
    lines += (["Self-check: all clear. Look at the picture too (gaps at joints, silhouette, lost details)."] if not found
              else [f"Self-check: {len(found)} to fix:"] + [f"- {x}" for x in found])
    lines.append("Fix, then check again; save with action=save_rig. Steps and checklist: about=guide_assets.")
    extra: Dict[str, Any] = {}
    from src.gallery.visuals import route_stats as RS
    if RS.model_sees_images():
        buf = io.BytesIO()
        small = sheet.copy()
        small.thumbnail((1280, 1600))
        small.save(buf, format="JPEG", quality=85)
        extra["images"] = [{"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode("ascii")}]
        lines.append("Check sheet attached.")
    return {"output": "\n".join(lines), "exit_code": 0, "gallery_id": row.id, **extra}
