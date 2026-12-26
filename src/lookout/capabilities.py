"""Lookout's capability map: the documented route for each common goal.

Each entry names the tools it needs (shown only while every one is a registered tool), the route in one line, what
never to do, and the manual section that documents it (``doc``, a wiki path with heading: its id is what a card's
``route`` field cites). A Lookout hint / check that suggests how to do or verify something must cite one id
(``validate`` drops an invented one), so a suggestion rests on a documented path, not on the agent's plan.
"""
from __future__ import annotations

from typing import Dict, Iterable, Optional

CAPABILITIES: Dict[str, Dict] = {
    "verify_visual": {
        "goal": "check a visual (scene, cutout, storyboard, animated SVG)",
        "how": "read its render report (Measured lines, Report notes); look at the delivered file: "
               "inspect_media path=\"gallery:<id>\" at_beats=true (or at=[seconds])",
        "never": "specs, descriptions or the agent's own words as proof; parsing the SVG / CSS by hand",
        "tools": ("make_graphic", "draw_custom", "animate_puppets", "inspect_media"),
        "doc": "Manual/Agent/Cutout animation guide#Reading the result",
    },
    "change_visual": {
        "goal": "change what a visual shows (position, timing, depth, a pose, size)",
        "how": "change that part in the item's spec file (a beat, a field; escalate only that part a level) and "
               "render it in place: the tool that made it (draw_custom / animate_puppets / make_graphic) with "
               "from_workspace=<spec file> replace=\"<gallery_id>\"",
        "never": "editing, patching or offsetting the generated file (SVG keyframes, frames, CSS)",
        "tools": ("make_graphic", "draw_custom", "animate_puppets"),
        "doc": "Manual/Agent/Cutout animation guide#Procedure",
    },
    "probe_engine": {
        "goal": "find out how the engine handles one field",
        "how": "render the contract box's probe call with only that field and read its Measured lines",
        "never": "guessing from memory or from an earlier render of a different call",
        "tools": ("make_graphic", "draw_custom", "animate_puppets"),
        "doc": "Manual/Agent/Cutout animation guide#Procedure",
    },
    "finish_visual": {
        "goal": "finish a raster draft or set its length / a still",
        "how": "the same call with quality final (or duration / still) and replace=\"<gallery_id>\"",
        "never": "re-encoding or converting the output file by hand",
        "tools": ("make_graphic", "draw_custom", "animate_puppets"),
        "doc": "Manual/Agent/Cutout animation guide#Finishing",
    },
    "verify_video": {
        "goal": "check a video render",
        "how": "render_video status (wait=N) for the job; frames of the finished file: inspect_media "
               "path=\"gallery:<id>\" at=[seconds]",
        "never": "ffmpeg / ffprobe over the Gallery file instead of the render's own status and a look",
        "tools": ("render_video", "inspect_media"),
        "doc": "Manual/Agent/Guides/Editing videos#Render jobs",
    },
    "change_video": {
        "goal": "change a video (clips, timing, text, audio)",
        "how": "change the edit list (edit_video save with the changed spec) and render again (render_video)",
        "never": "editing the rendered MP4 / WebM",
        "tools": ("edit_video", "render_video"),
        "doc": "Manual/Agent/Guides/Editing videos#L1 save, preview, final",
    },
    "pick_format": {
        "goal": "get a different output format (SVG, WebP, MP4, Lottie)",
        "how": "ask the make tool (make_graphic / draw_custom / animate_puppets) for the format in the call",
        "never": "converting the delivered file with shell tools",
        "tools": ("make_graphic", "draw_custom", "animate_puppets"),
        "doc": "Manual/Agent/Guides/Choosing the output format#L2 asking for a format",
    },
    "place_on_ground": {
        "goal": "put characters on the same ground or in front of / behind each other",
        "how": "the ground line and depth words of the call (to <character> ends on its ground line)",
        "never": "shifting rendered coordinates",
        "tools": ("make_graphic", "draw_custom", "animate_puppets"),
        "doc": "Manual/Agent/Placement details guide#Vertical placement and depth",
    },
    "plan_acceptance": {
        "goal": "know when the user's request is met",
        "how": "the plan's acceptance points: met only with a current evidence id (a render, a look, a read)",
        "never": "the agent's plan or answer as the yardstick",
        "tools": ("update_acceptance",),
        "doc": "Manual/Plans and checklists#Acceptance points",
    },
}

HEAD = ("CAPABILITY MAP (documented routes; a hint or check on how to do or verify something sets \"route\" "
        "to one id here, else leave it out; never suggest editing or parsing a generated file):")


def _registered() -> Optional[set]:
    """Tool names with a live function schema (tool metadata); None when unreadable."""
    try:
        from src.tools.schemas import FUNCTION_TOOL_SCHEMAS
        return {s["function"]["name"] for s in FUNCTION_TOOL_SCHEMAS
                if isinstance(s, dict) and isinstance(s.get("function"), dict) and s["function"].get("name")}
    except Exception:
        return None


def available(tools: Optional[Iterable[str]] = None) -> Dict[str, Dict]:
    """Entries whose tools are all registered (``tools`` given: that set); unknown registry = all."""
    have = set(tools) if tools is not None else _registered()
    return {cid: e for cid, e in CAPABILITIES.items() if have is None or set(e["tools"]) <= have}


def text(tools: Optional[Iterable[str]] = None) -> str:
    """The map block for Lookout's system prompt ("" when no entry applies)."""
    rows = available(tools)
    if not rows:
        return ""
    lines = [HEAD] + [f"- {cid}: {e['goal']} -> {e['how']}. Never: {e['never']}. Doc: [[{e['doc']}]]"
                      for cid, e in rows.items()]
    return "\n".join(lines)


def known(route: object) -> bool:
    return isinstance(route, str) and route.strip() in CAPABILITIES


def doc_of(route: str) -> str:
    return CAPABILITIES.get(str(route or "").strip(), {}).get("doc", "")


ROUTED_KINDS = frozenset({"hint", "check"})


def route_ok(kind: str, route: object) -> bool:
    """A card's ``route``: absent, or a known id on a routed kind (an invented or misplaced one drops the card)."""
    if route in (None, ""):
        return True
    return kind in ROUTED_KINDS and known(route)
