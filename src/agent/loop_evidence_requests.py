"""Agent loop requested evidence: verification commands, artifact readback, local media inputs."""

import json
import re
import shlex
from pathlib import Path
from typing import Any, Dict, Optional, Sequence
from src.constants import SURFACE_NATIVE
from src.agent.loop_requests import (
    _TUI_MUTATING_REQUEST_RE, _explicit_workspace_files, _looks_like_workspace_coding_request,
)


def _request_authorizes_workspace_mutation_completion(
    text: str,
    *,
    artifact_creation_requested: bool,
    explicit_file_creation: Optional[dict[str, str]],
    inspection_file_edit: Optional[dict[str, str]],
) -> bool:
    """Whether successful workspace write can complete turn."""

    if artifact_creation_requested or explicit_file_creation or inspection_file_edit:
        return True
    value = str(text or "")
    return bool(
        _TUI_MUTATING_REQUEST_RE.search(value)
        and _looks_like_workspace_coding_request(value)
    )


def _requested_post_edit_verification(text: str) -> bool:
    """Whether coding request asks for post-mutation check."""
    value = str(text or "")
    if not re.search(r"\b(?:create|edit|change|update|replace|modify|fix|write)\b", value, re.IGNORECASE):
        return False
    if _requested_verification_command(value):
        return True
    if re.search(
        r"\b(?:inspect|review|check|verify|read(?:\s+it)?\s+back)\b"
        r".{0,100}\b(?:saved|written|created|output|file|artifact)\b",
        value,
        re.IGNORECASE | re.DOTALL,
    ):
        return True
    return bool(re.search(
        r"\b(?:then|after(?:wards)?|and)\b.{0,100}\b(?:run|execute|test|verify|check|inspect|review|read(?:\s+it)?\s+back|build|compile|lint)\b"
        r"|\b(?:run|execute|test|verify|check|inspect|review|read(?:\s+it)?\s+back|build|compile|lint)\b.{0,100}\b(?:after|once|when)\b",
        value,
        re.IGNORECASE | re.DOTALL,
    ))


def _requested_artifact_readback(text: str) -> bool:
    """Whether verification asks to inspect saved artifact."""

    value = str(text or "")
    return bool(re.search(
        r"\b(?:inspect|review|check|verify|read(?:\s+it)?\s+back)\b"
        r".{0,100}\b(?:saved|written|created|output|file|artifact)\b"
        r"|\b(?:saved|written|created|output|file|artifact)\b"
        r".{0,100}\b(?:inspect|review|check|verify|read(?:\s+it)?\s+back)\b",
        value,
        re.IGNORECASE | re.DOTALL,
    ))


def _read_file_block_path(content) -> str:
    """read_file block path, JSON args or bare text."""
    text = str(content or "").strip()
    try:
        args = json.loads(text)
        if isinstance(args, dict):
            return str(args.get("path") or "").strip()
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    return text.splitlines()[0].strip() if text else ""


def _read_file_targets_artifact(content, target) -> bool:
    """True when read_file reads artifact awaiting verification."""
    if not target:
        return False
    path = _read_file_block_path(content)
    if not path:
        return False
    return path == str(target) or Path(path).name == Path(str(target)).name


_LOCAL_MEDIA_SUFFIXES = frozenset({
    ".bmp", ".gif", ".jpeg", ".jpg", ".mkv", ".mov", ".mp4",
    ".mpeg", ".mpg", ".pdf", ".png", ".svg", ".tif", ".tiff", ".webm", ".webp",
})

_LOCAL_MEDIA_EVIDENCE_TOOLS = frozenset({
    "inspect_media", "extract_text", "transcribe_media",
})


def _explicit_local_media_files(text: str) -> list[str]:
    """Local image/video paths named in current request."""
    suffixes = "|".join(
        re.escape(suffix.lstrip(".")) for suffix in sorted(_LOCAL_MEDIA_SUFFIXES)
    )
    pattern = rf"(?P<path>(?:/workspace/|\.\.?/)[^\s,，、;；]+?\.(?:{suffixes}))"
    paths: list[str] = []
    for match in re.finditer(pattern, str(text or ""), re.IGNORECASE):
        path = match.group("path")
        if path not in paths:
            paths.append(path)
    return paths


def _explicit_local_media_inputs(text: str) -> list[str]:
    """Media to inspect vs requested media deliverables."""
    paths = _explicit_local_media_files(text)
    if not paths:
        return []
    fixture_paths = [path for path in paths if path.startswith("/workspace/fixtures/")]
    if fixture_paths:
        return fixture_paths
    creation_requested = bool(re.search(
        r"(?:\b(?:create|generate|save|write|render|export|produce|build|make)\b|"
        r"创建|生成|保存|写入|写在|输出|放进|制作|截取|剪辑|拼接|导出)",
        str(text or ""),
        re.IGNORECASE,
    ))
    if creation_requested:
        return paths[:1] if len(paths) > 1 else []
    return paths


def _runtime_local_media_inputs(
    client_runtime_context: Optional[Dict[str, Any]],
) -> list[str]:
    """Native-runtime input files needing multimodal inspection."""
    if not isinstance(client_runtime_context, dict):
        return []
    if str(client_runtime_context.get("surface") or "") != SURFACE_NATIVE:
        return []
    paths: list[str] = []
    for value in client_runtime_context.get("input_files") or []:
        path = str(value or "").strip()
        if path.startswith("path=/workspace/"):
            path = path[len("path="):]
        if (
            path.startswith("/workspace/")
            and Path(path).suffix.lower() in _LOCAL_MEDIA_SUFFIXES
            and path not in paths
        ):
            paths.append(path)
    return paths


def _native_local_media_inputs(
    text: str,
    client_runtime_context: Optional[Dict[str, Any]],
) -> list[str]:
    """Prompt-named paths plus runner-declared native inputs."""
    paths = _explicit_local_media_inputs(text)
    for path in _runtime_local_media_inputs(client_runtime_context):
        if path not in paths:
            paths.append(path)
    return paths


def _direct_source_media_extraction_requested(
    text: str,
    artifact_paths: Sequence[str] = (),
) -> bool:
    """Whether requested media artifacts must keep source pixels."""
    value = str(text or "")
    if not any(
        Path(str(path or "")).suffix.casefold() in _LOCAL_MEDIA_SUFFIXES
        for path in artifact_paths
    ):
        return False
    if re.search(
        r"\b(?:chart|plot|diagram|illustration|recreat(?:e|ion)|reconstruct(?:ion)?|"
        r"synthesi[sz]e|synthetic)\b|图表|曲线图|示意图|插图|重建|重绘|合成图",
        value,
        re.IGNORECASE,
    ):
        return False
    if re.search(
        r"\b(?:\d+(?:\.\d+)?x\s*(?:speed|faster|slower)|speed\s*up|slow\s*down|"
        r"accelerat(?:e|ed|ion)|decelerat(?:e|ed|ion)|reverse|time[- ]?lapse|"
        r"transcod(?:e|ed|ing)|re[- ]?encod(?:e|ed|ing)|apply\s+(?:a\s+)?filter)\b|"
        r"(?:\d+(?:\.\d+)?\s*倍速|倍速|加速|减速|慢放|快放|倒放|变速|滤镜)",
        value,
        re.IGNORECASE,
    ):
        return False
    direct_media = r"(?:frames?|stills?|screenshots?|screen\s*grabs?|clips?|segments?)"
    direct_action = r"(?:save|export|extract|capture|grab|cut|crop)"
    return bool(
        re.search(
            rf"\b{direct_action}\b[\s\S]{{0,100}}\b{direct_media}\b|"
            rf"\b{direct_media}\b[\s\S]{{0,100}}\b{direct_action}\b|"
            r"(?:保存|导出|截取|截取并保存|剪辑)[\s\S]{0,40}(?:帧|截图|画面|片段)|"
            r"(?:帧|截图|画面|片段)[\s\S]{0,40}(?:保存|导出|截取|剪辑)",
            value,
            re.IGNORECASE,
        )
    )


def _visible_media_caption_requested(text: str) -> bool:
    value = str(text or "")
    draw_action = r"(?:add|draw|write|overlay|burn|place|put|include|annotate)"
    text_kind = r"(?:caption|label|title|text|subtitle|watermark)"
    return bool(
        re.search(
            rf"\b{draw_action}\b[\s\S]{{0,60}}\b{text_kind}\b|"
            rf"\b{text_kind}\b[\s\S]{{0,60}}\b{draw_action}\b|"
            r"(?:添加|加上|写上|叠加|标注)[\s\S]{0,30}(?:字幕|文字|标签|标题|水印)",
            value,
            re.IGNORECASE,
        )
    )


def _visual_text_extraction_requested(text: str) -> bool:
    """Whether text must be read from pixels, not audio."""
    value = str(text or "")
    if re.search(r"\bOCR\b|optical\s+character\s+recognition", value, re.IGNORECASE):
        return True
    visual = r"(?:ocr|on[- ]?screen|visible|displayed|shown|flashing|written|burned[- ]?in)"
    text_kind = r"(?:words?|text|captions?|subtitles?|labels?|titles?)"
    return bool(
        re.search(
            rf"\b{visual}\b[\s\S]{{0,80}}\b{text_kind}\b|"
            rf"\b{text_kind}\b[\s\S]{{0,80}}\b{visual}\b|"
            r"(?:屏幕|画面|视频|图像|图片)[\s\S]{0,30}(?:文字|字幕|单词|文本)[\s\S]{0,20}(?:识别|提取|读取)|"
            r"(?:识别|提取|读取)[\s\S]{0,20}(?:屏幕|画面|视频|图像|图片)[\s\S]{0,30}(?:文字|字幕|单词|文本)",
            value,
            re.IGNORECASE,
        )
    )


def _local_media_needs_web_lookup(text: str) -> bool:
    """Keep web tools when local media is one phase of external research."""
    value = str(text or "")
    if re.search(
        r"\b(?:has|have|is|was|whether|did)\b[\s\S]{0,100}"
        r"\b(?:code|implementation|repository|repo)\b[\s\S]{0,80}"
        r"\b(?:open[- ]?sourc(?:e|ed)|released?|available|public)\b|"
        r"\b(?:open[- ]?source|code)\s+(?:status|availability)\b|"
        r"\b(?:github|gitlab)\s+(?:repo(?:sitory)?|release|link)\b",
        value,
        re.IGNORECASE,
    ):
        return True
    if re.search(
        r"\b(?:market\s+price|sell\s+for|worth\s+(?:now|today)|"
        r"(?:current|latest|today(?:'s)?)\s+(?:price|value|news|status|availability|"
        r"release|version|specifications?))\b|"
        r"现价|市场价|卖多少钱|当前(?:价格|价值|消息|状态|版本)|最新(?:价格|消息|状态|版本)",
        value,
        re.IGNORECASE,
    ):
        return True

    verification = (
        r"(?:verify|confirm|check|determine|research|look\s+up|find\s+out|"
        r"cross[- ]?check)"
    )
    external_fact = (
        r"(?:official(?:ly)?|publish(?:ed|cation)?|accept(?:ed|ance)?|"
        r"formal\s+venue|conference|journal|proceedings|publication\s+status|"
        r"online|on\s+the\s+web|official\s+source)"
    )
    return bool(re.search(
        rf"\b{verification}\b[\s\S]{{0,240}}\b{external_fact}\b|"
        rf"\b{external_fact}\b[\s\S]{{0,240}}\b{verification}\b",
        value,
        re.IGNORECASE,
    ))


def _requested_verification_command(text: str, path: str = "") -> str:
    """Explicitly requested verification command, if any."""
    value = str(text or "")
    match = re.search(
        r"\b(?:run|execute)\s+`(?P<command>[^`]+)`",
        value,
        re.IGNORECASE,
    )
    if match:
        return match.group("command").strip()
    match = re.search(
        r"\b(?:run|execute)\s+(?P<command>(?:python|pytest|npm|pnpm|yarn|make|cargo|go)\s+[^.;\n]+)",
        value,
        re.IGNORECASE,
    )
    if match:
        return match.group("command").strip()
    script_paths = [
        candidate
        for candidate in _explicit_workspace_files(value)
        if candidate.casefold().endswith(".py")
    ]
    if (
        len(script_paths) == 1
        and re.search(
            r"\b(?:run|execute)\s+(?:(?:the|this|that)\s+)?(?:python\s+)?script\b",
            value,
            re.IGNORECASE,
        )
    ):
        return f"python {shlex.quote(script_paths[0])}"
    return ""
