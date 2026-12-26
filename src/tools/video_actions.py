"""Which action a video tool call means (stdlib only; shared by the tools and trust)."""
from __future__ import annotations

from typing import Any, Dict

EDIT, RENDER, CUTS = "edit_video", "render_video", "find_cuts"
_CUT_FIELDS = (({"query"}, "sfx"), ({"meter", "save"}, "beats"), ({"threshold"}, "scenes"),
               ({"noise_db", "min_silence"}, "silences"), ({"src"}, "probe"))


def infer_action(tool: str, args: Dict[str, Any]) -> str:
    """The action a call means: its ``action``, else read from the fields given ("" = cannot tell)."""
    action = " ".join(str(args.get("action") or "").split()).lower()
    if action:
        return action
    given = {k for k, v in args.items() if v not in (None, "", {}, [])}
    if tool == EDIT:
        return "save" if given & {"spec", "spec_path", "storyboard"} else "open" if "gallery_id" in given else "help"
    if tool == RENDER:
        return ("thumbnail" if given & {"src", "at", "text", "subtitle"} else
                "status" if "wait" in given else "render")
    for keys, act in _CUT_FIELDS:
        if given & keys:
            return act
    return ""
