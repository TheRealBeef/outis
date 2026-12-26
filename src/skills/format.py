"""Skill text parser and writer: SKILL.md (shipped / imported bundles) and the Skills/<name>.md page form."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.text_keys import kebab

logger = logging.getLogger(__name__)

# ── Slugify ───────────────────────────────────────────────────────────────


def slugify(text: str, fallback: str = "skill") -> str:
    """Free-form title -> kebab-case dir slug, max 60 chars."""
    return kebab(text, fallback[:60], max_len=60)


# ── Frontmatter (YAML, the vault parser) ──────────────────────────────────


def _key(key: Any) -> str:
    """Skill keys are lower-case snake (``Requires-Toolsets`` -> ``requires_toolsets``)."""
    return re.sub(r"[^a-z0-9_]", "_", str(key).strip().lower())


def parse_frontmatter(text: str) -> tuple[Dict[str, Any], str]:
    """SKILL.md -> (frontmatter, body). Same YAML parser as the vault editor."""
    from src.vault.frontmatter import split_frontmatter
    from src.vault.store import parse_frontmatter as vault_parse
    fm_text, body = split_frontmatter(text)
    if fm_text is None:
        return {}, text
    fm = {_key(k): v for k, v in vault_parse(fm_text).items()}
    if isinstance(fm.get("version"), (int, float)):  # YAML reads 1.10 as 1.1
        fm["version"] = _scalar_source(fm_text, "version") or fm["version"]
    return fm, body.lstrip("\n")


def _scalar_source(fm_text: str, key: str) -> str:
    """Top-level scalar ``key`` as written in the frontmatter ("" when not found)."""
    import yaml
    root = yaml.compose(fm_text, Loader=yaml.SafeLoader)
    return next((v.value for k, v in getattr(root, "value", ()) if _key(getattr(k, "value", "")) == key), "")


# chars forcing quoted scalar (incl. splitlines breaks)
_FM_MUST_QUOTE = (
    ":", "#", "[", "]", "{", "}", ",", "&", "*", "!", "|", ">", "'", '"', "%", "@",
    "\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029",
)

# re-escape NEL / LS / PS: splitlines breaks on them
_FM_POST_DUMPS_ESCAPES = (
    ("\x85", "\\u0085"),
    ("\u2028", "\\u2028"),
    ("\u2029", "\\u2029"),
)


def _emit_scalar(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_emit_scalar(x) for x in v) + "]"
    s = str(v)
    if any(c in s for c in _FM_MUST_QUOTE) or not _plain_yaml_ok(s):
        out = json.dumps(s, ensure_ascii=False)
        for ch, esc in _FM_POST_DUMPS_ESCAPES:
            if ch in out:
                out = out.replace(ch, esc)
        return out
    return s


def _plain_yaml_ok(s: str) -> bool:
    """Unquoted ``s`` reads back as the same string under YAML (not a bool / number / list)."""
    try:
        import yaml
        return yaml.safe_load(s) == s
    except Exception:
        return False


def _as_list(v: Any) -> List[str]:
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x) for x in v if x not in (None, "")]
    return [str(v)]


def _as_float(v: Any, default: float = 0.8) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def emit_frontmatter(fm: Dict[str, Any]) -> str:
    lines = []
    for k, v in fm.items():
        if v is None or v == [] or v == "":
            continue
        lines.append(f"{k}: {_emit_scalar(v)}")
    return "\n".join(lines)


# ── Body sections ─────────────────────────────────────────────────────────

_KNOWN_SECTIONS = ("when_to_use", "procedure", "pitfalls", "verification")
KNOWN_HEADINGS = ("when to use", "procedure", "steps", "pitfalls", "verification")
_HEADING_TO_KEY = {
    "when to use": "when_to_use",
    "procedure": "procedure",
    "steps": "procedure",
    "pitfalls": "pitfalls",
    "verification": "verification",
}
_KEY_TO_HEADING = {
    "when_to_use": "When to Use",
    "procedure": "Procedure",
    "pitfalls": "Pitfalls",
    "verification": "Verification",
}


def parse_body(body: str) -> Dict[str, Any]:
    """Split SKILL.md body into known sections (lists) plus ``body_extra``."""
    out = {k: ([] if k != "when_to_use" else "") for k in _KNOWN_SECTIONS}
    out["body_extra"] = ""
    if not body or not body.strip():
        return out

    sections: List[tuple[Optional[str], List[str]]] = [(None, [])]
    for line in body.splitlines():
        m = re.match(r"^##\s+(.*?)\s*$", line)
        if m:
            heading = m.group(1).strip().lower()
            key = _HEADING_TO_KEY.get(heading)
            sections.append((key, [] if key else [line]))
            continue
        sections[-1][1].append(line)

    for key, lines in sections:
        text = "\n".join(lines).strip("\n")
        if key is None:
            extras = text.strip()
            if extras:
                out["body_extra"] = (out["body_extra"] + "\n\n" + extras).strip()
            continue
        if key == "when_to_use":
            out["when_to_use"] = text.strip()
        else:
            out[key] = _parse_list_lines(text)
    return out


def _parse_list_lines(text: str) -> List[str]:
    """Bullet/numbered lines of section; plain paragraph = one entry."""
    items: List[str] = []
    for line in (text or "").splitlines():
        s = line.strip()
        if not s:
            continue
        m = re.match(r"^(?:[-*]|\d+[.)])\s+(.*)$", s)
        if m:
            items.append(m.group(1).strip())
        elif items:
            items[-1] = items[-1] + " " + s
        else:
            items.append(s)
    return items


def emit_body(sections: Dict[str, Any]) -> str:
    parts: List[str] = []
    extra = (sections.get("body_extra") or "").strip()
    if extra:
        parts.append(extra)
    when = (sections.get("when_to_use") or "").strip()
    if when:
        parts.append(f"## {_KEY_TO_HEADING['when_to_use']}\n\n{when}")
    for key in ("procedure", "pitfalls", "verification"):
        items = sections.get(key) or []
        if not items:
            continue
        heading = _KEY_TO_HEADING[key]
        if key == "procedure":
            body = "\n".join(f"{i + 1}. {x}" for i, x in enumerate(items))
        else:
            body = "\n".join(f"- {x}" for x in items)
        parts.append(f"## {heading}\n\n{body}")
    return "\n\n".join(parts) + ("\n" if parts else "")


# ── Skill record ──────────────────────────────────────────────────────────


@dataclass
class Skill:
    name: str
    description: str = ""
    version: str = "1.0.0"
    category: str = "general"
    tags: List[str] = field(default_factory=list)
    platforms: List[str] = field(default_factory=list)
    requires_toolsets: List[str] = field(default_factory=list)
    requires_any_toolsets: List[str] = field(default_factory=list)
    fallback_for_toolsets: List[str] = field(default_factory=list)
    status: str = "draft"
    confidence: float = 0.8
    source: str = "learned"
    teacher_model: Optional[str] = None
    owner: Optional[str] = None
    created: str = ""
    outside_content: Optional[bool] = None
    when_to_use: str = ""
    procedure: List[str] = field(default_factory=list)
    pitfalls: List[str] = field(default_factory=list)
    verification: List[str] = field(default_factory=list)
    body_extra: str = ""
    format: str = ""
    uses: int = 0
    last_used: Optional[int] = None
    path: Optional[str] = None

    # ── Serialization ─────────────────────────────────────────────────────────

    def to_frontmatter(self) -> Dict[str, Any]:
        fm: Dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "category": self.category,
        }
        if self.tags:                  fm["tags"] = list(self.tags)
        if self.platforms:             fm["platforms"] = list(self.platforms)
        if self.requires_toolsets:     fm["requires_toolsets"] = list(self.requires_toolsets)
        if self.requires_any_toolsets: fm["requires_any_toolsets"] = list(self.requires_any_toolsets)
        if self.fallback_for_toolsets: fm["fallback_for_toolsets"] = list(self.fallback_for_toolsets)
        if self.format:                fm["format"] = self.format
        fm["status"] = self.status
        fm["confidence"] = round(float(self.confidence), 3)
        fm["source"] = self.source
        if self.teacher_model: fm["teacher_model"] = self.teacher_model
        if self.owner:         fm["owner"] = self.owner
        if self.outside_content is not None:
            fm["outside_content"] = bool(self.outside_content)
        fm["created"] = self.created or _now_iso()
        return fm

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "id": self.name,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "category": self.category,
            "tags": list(self.tags),
            "platforms": list(self.platforms),
            "requires_toolsets": list(self.requires_toolsets),
            "requires_any_toolsets": list(self.requires_any_toolsets),
            "fallback_for_toolsets": list(self.fallback_for_toolsets),
            "status": self.status,
            "confidence": round(float(self.confidence), 3),
            "source": self.source,
            "teacher_model": self.teacher_model,
            "owner": self.owner,
            "outside_content": self.outside_content,
            "created": self.created,
            "when_to_use": self.when_to_use,
            "procedure": list(self.procedure),
            "pitfalls": list(self.pitfalls),
            "verification": list(self.verification),
            "body_extra": self.body_extra,
            "format": self.format,
            "uses": int(self.uses or 0),
            "last_used": self.last_used,
            "path": self.path,
        }
        d["title"] = self.description or self.name.replace("-", " ").title()
        d["problem"] = self.when_to_use
        d["solution"] = (self.procedure[0] if self.procedure else "") if not self.body_extra else self.body_extra
        d["steps"] = list(self.procedure)
        return d

    @classmethod
    def from_markdown(cls, text: str, *, path: Optional[str] = None) -> "Skill":
        fm, body = parse_frontmatter(text)
        sections = parse_body(body)
        raw_name = fm.get("skill") if fm.get("skill") not in (None, "") else fm.get("name")
        name = slugify(raw_name if raw_name not in (None, "") else fm.get("description", ""), fallback="skill")
        return cls(
            name=name,
            description=str(fm.get("description", "") or ""),
            version=str(fm.get("version", "1.0.0") or "1.0.0"),
            category=str(fm.get("category", "general") or "general"),
            tags=_as_list(fm.get("tags")),
            platforms=_as_list(fm.get("platforms")),
            requires_toolsets=_as_list(fm.get("requires_toolsets")),
            requires_any_toolsets=_as_list(fm.get("requires_any_toolsets")),
            fallback_for_toolsets=_as_list(fm.get("fallback_for_toolsets")),
            status=str(fm.get("status", "draft") or "draft"),
            confidence=_as_float(fm.get("confidence", 0.8), 0.8),
            source=str(fm.get("source", "learned") or "learned"),
            teacher_model=str(fm.get("teacher_model")) if fm.get("teacher_model") else None,
            owner=str(fm.get("owner")) if fm.get("owner") else None,
            outside_content=_as_provenance(fm.get("outside_content")),
            created=str(fm.get("created") or _now_iso()),
            when_to_use=sections["when_to_use"],
            procedure=list(sections["procedure"]),
            pitfalls=list(sections["pitfalls"]),
            verification=list(sections["verification"]),
            body_extra=sections["body_extra"],
            format=str(fm.get("format") or "").strip(),
            path=path,
        )

    PAGE_KEYS = ("description", "version", "category", "tags", "platforms", "requires_toolsets",
                 "requires_any_toolsets", "fallback_for_toolsets", "format", "created")

    def to_page(self, page_id: str) -> str:
        full = self.to_frontmatter()
        fm: Dict[str, Any] = {"id": page_id, "skill": self.name}
        fm.update({k: full[k] for k in self.PAGE_KEYS if k in full})
        if not self.created:
            fm.pop("created", None)
        return f"---\n{emit_frontmatter(fm)}\n---\n\n{self._body()}"

    def _body(self) -> str:
        return emit_body({
            "when_to_use": self.when_to_use,
            "procedure": self.procedure,
            "pitfalls": self.pitfalls,
            "verification": self.verification,
            "body_extra": self.body_extra,
        })

    def to_markdown(self) -> str:
        fm = emit_frontmatter(self.to_frontmatter())
        body = emit_body({
            "when_to_use": self.when_to_use,
            "procedure": self.procedure,
            "pitfalls": self.pitfalls,
            "verification": self.verification,
            "body_extra": self.body_extra,
        })
        return f"---\n{fm}\n---\n\n{body}"


def _as_provenance(value: Any) -> Optional[bool]:
    """``outside_content`` flag; anything not clearly false is true (fail closed)."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("false", "no", "0", "off")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
