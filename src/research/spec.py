"""Research project output spec and presets.

from_args never errors: unknown keys dropped, bad values -> defaults.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    RESEARCH_AUTO, RESEARCH_CHARTS, RESEARCH_CITATION_STYLES, RESEARCH_DEPTHS, RESEARCH_FOLLOWUP_MODES,
    RESEARCH_FORMAT_CITATION_DEFAULTS, RESEARCH_FORMATS, RESEARCH_LENGTH_WORDS, RESEARCH_LENGTH_WORDS_MIN,
    RESEARCH_LENGTHS, RESEARCH_QUESTION_MODES,
    RESEARCH_STYLE_FORMATS, RESEARCH_STYLES,
    RESEARCH_SOURCE_CLASS_WEIGHTS, RESEARCH_SOURCE_CLASSES, RESEARCH_SOURCE_MODES,
    RESEARCH_LIBRARY_ITEMS_MAX_RANGE,
    RESEARCH_ROUNDS_MAX_RANGE, RESEARCH_SOURCE_CHUNKS_MAX_RANGE,
    RESEARCH_SPEC_SECTIONS_GUARD,
    RESEARCH_SPEC_TEXT_MAX_CHARS, RESEARCH_USER_PRESETS_MAX,
)
from src.settings.read import setting, setting_bool, setting_int

FORMAT_DEFAULT_LENGTH = {
    "full_report": "long", "classic": "long", "literature_review": "long", "brief": "short", "decision_memo": "short",
    "comparison_table": "medium", "checklist": "medium", "faq": "medium",
    "digest": "short", "slide_outline": "medium",
}
PERSONAL_PARTS = ("memory", "entities", "preferences")
FORMAT_CHOICES = RESEARCH_FORMATS + (RESEARCH_AUTO,)
STYLE_CHOICES = RESEARCH_STYLES + (RESEARCH_AUTO,)
LENGTH_CHOICES = RESEARCH_LENGTHS + (RESEARCH_AUTO,)
AUTO_FIELDS = ("format", "style", "length")


def _ceiling(key: str, bounds: Tuple[int, int]) -> int:
    return setting_int(key, *bounds)


def rounds_ceiling() -> int:
    """Max search rounds per run / revision (research_rounds_max)."""
    return _ceiling("research_rounds_max", RESEARCH_ROUNDS_MAX_RANGE)


def library_items_ceiling() -> int:
    """Library docs / uploads per spec."""
    return _ceiling("research_library_items_max", RESEARCH_LIBRARY_ITEMS_MAX_RANGE)


def source_chunks_ceiling() -> int:
    """Chunks read of one long source (research_source_chunks_max)."""
    return _ceiling("research_source_chunks_max", RESEARCH_SOURCE_CHUNKS_MAX_RANGE)


def _text(value: Any, limit: int = RESEARCH_SPEC_TEXT_MAX_CHARS) -> str:
    return " ".join(str(value or "").split())[:limit]


def _choice(value: Any, allowed, default: str) -> str:
    value = str(value or "").strip().lower()
    return value if value in allowed else default


def _id_list(value: Any) -> List[str]:
    if not isinstance(value, (list, tuple)):
        return []
    out: List[str] = []
    limit = library_items_ceiling()
    for item in value:
        item = str(item or "").strip()
        if item and len(item) <= 200 and item not in out:
            out.append(item)
        if len(out) >= limit:
            break
    return out


@dataclass
class SourcePolicy:
    exclude: List[str] = field(default_factory=lambda: ["ai_slop"])
    min_score: int = 30
    weights: Dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_args(cls, raw: Any) -> "SourcePolicy":
        raw = raw if isinstance(raw, dict) else {}
        exclude = raw.get("exclude", ["ai_slop"])
        exclude = [c for c in (exclude if isinstance(exclude, (list, tuple)) else [])
                   if c in RESEARCH_SOURCE_CLASSES]
        try:
            min_score = max(0, min(100, int(raw.get("min_score", 30))))
        except (TypeError, ValueError):
            min_score = 30
        weights: Dict[str, int] = {}
        if isinstance(raw.get("weights"), dict):
            for cls_name, weight in raw["weights"].items():
                if cls_name in RESEARCH_SOURCE_CLASSES:
                    try:
                        weights[cls_name] = max(0, min(100, int(weight)))
                    except (TypeError, ValueError):
                        continue
        return cls(exclude=sorted(set(exclude)), min_score=min_score, weights=weights)

    def weight(self, cls_name: str) -> int:
        return self.weights.get(cls_name, RESEARCH_SOURCE_CLASS_WEIGHTS.get(cls_name, 40))


@dataclass
class PersonalContext:
    enabled: bool = True
    parts: List[str] = field(default_factory=lambda: list(PERSONAL_PARTS))

    @classmethod
    def from_args(cls, raw: Any, default_enabled: bool) -> "PersonalContext":
        if isinstance(raw, bool):
            return cls(enabled=raw)
        if not isinstance(raw, dict):
            return cls(enabled=default_enabled)
        enabled = raw.get("enabled", default_enabled)
        parts = raw.get("parts", list(PERSONAL_PARTS))
        parts = [p for p in (parts if isinstance(parts, (list, tuple)) else []) if p in PERSONAL_PARTS]
        return cls(enabled=bool(enabled), parts=parts or list(PERSONAL_PARTS))


@dataclass
class ResearchSpec:
    format: str = "full_report"
    length: str = "long"
    style: str = "analytical"
    charts: str = "auto"
    audience: str = ""
    tone: str = ""
    language: str = "auto"
    sections: List[str] = field(default_factory=list)
    citation_style: str = "numbered"
    personal_context: PersonalContext = field(default_factory=PersonalContext)
    depth: str = "full"
    source_policy: SourcePolicy = field(default_factory=SourcePolicy)
    sources: str = "web"
    library_doc_ids: List[str] = field(default_factory=list)
    upload_ids: List[str] = field(default_factory=list)
    folder_ids: List[str] = field(default_factory=list)
    questions: str = "ask"
    followup_questions: str = "auto"  # round 2: auto|always|never
    max_rounds: int = 0
    max_time: int = 0
    category: str = ""
    search_provider: str = ""
    preset: str = ""

    @classmethod
    def defaults(cls) -> "ResearchSpec":
        fmt = _choice(setting("research_default_format"), FORMAT_CHOICES, "full_report")
        return cls(
            format=fmt,
            length=default_length(fmt),
            style=_choice(setting("research_default_style"), STYLE_CHOICES, "analytical"),
            citation_style=_choice(setting("research_citation_style"),
                                   RESEARCH_CITATION_STYLES, "numbered"),
            personal_context=PersonalContext(enabled=setting_bool("research_personal_context")),
            depth=_choice(setting("research_default_depth"), RESEARCH_DEPTHS, "full"),
            questions=_choice(setting("research_questions"), RESEARCH_QUESTION_MODES, "ask"),
            followup_questions=_choice(setting("research_followup_questions"),
                                       RESEARCH_FOLLOWUP_MODES, "auto"),
        )

    @classmethod
    def from_args(cls, raw: Optional[Dict[str, Any]] = None, *, base: Optional["ResearchSpec"] = None,
                  user_presets: Optional[Dict[str, Dict[str, Any]]] = None) -> "ResearchSpec":
        """Validated spec: base (Settings defaults), then preset, then raw on top."""
        raw = dict(raw or {})
        spec = base.copy() if base is not None else cls.defaults()
        preset_name = str(raw.get("preset") or "").strip()
        if preset_name:
            preset = BUILTIN_PRESETS.get(preset_name) or (user_presets or {}).get(preset_name)
            if isinstance(preset, dict):
                spec = cls.from_args({**preset, "preset": ""}, base=spec)
                spec.preset = preset_name
        explicit_length = "length" in raw
        if "format" in raw:
            spec.format = _choice(raw["format"], FORMAT_CHOICES, spec.format)
            if not explicit_length:
                spec.length = default_length(spec.format, spec.length)
            if "citation_style" not in raw and spec.format in RESEARCH_FORMAT_CITATION_DEFAULTS:
                spec.citation_style = RESEARCH_FORMAT_CITATION_DEFAULTS[spec.format]
        if explicit_length:
            spec.length = cls._length(raw["length"], spec.length)
        if "style" in raw:
            spec.style = _choice(raw["style"], STYLE_CHOICES, spec.style)
        if "charts" in raw:
            value = raw["charts"]
            if isinstance(value, bool):
                value = "auto" if value else "off"
            spec.charts = _choice(value, RESEARCH_CHARTS, spec.charts)
        for key in ("audience", "tone"):
            if key in raw:
                setattr(spec, key, _text(raw[key]))
        if "language" in raw:
            spec.language = _text(raw["language"], 40) or "auto"
        if "sections" in raw and isinstance(raw["sections"], (list, tuple)):
            spec.sections = [s for s in (_text(x, 120) for x in raw["sections"]) if s][:RESEARCH_SPEC_SECTIONS_GUARD]
        if "citation_style" in raw:
            spec.citation_style = _choice(raw["citation_style"], RESEARCH_CITATION_STYLES, spec.citation_style)
        if "personal_context" in raw:
            spec.personal_context = PersonalContext.from_args(raw["personal_context"], spec.personal_context.enabled)
        if "depth" in raw:
            spec.depth = _choice(raw["depth"], RESEARCH_DEPTHS, spec.depth)
        if "source_policy" in raw:
            spec.source_policy = SourcePolicy.from_args(raw["source_policy"])
        if "sources" in raw:
            spec.sources = _choice(raw["sources"], RESEARCH_SOURCE_MODES, spec.sources)
        for key in ("library_doc_ids", "upload_ids", "folder_ids"):
            if key in raw:
                setattr(spec, key, _id_list(raw[key]))
        if "questions" in raw:
            value = raw["questions"]
            if isinstance(value, bool):
                value = "ask" if value else "skip"
            spec.questions = _choice(value, RESEARCH_QUESTION_MODES, spec.questions)
        if "followup_questions" in raw:
            spec.followup_questions = _choice(raw["followup_questions"], RESEARCH_FOLLOWUP_MODES,
                                              spec.followup_questions)
        for key, cap in (("max_rounds", rounds_ceiling()), ("max_time", 86400)):
            if key in raw:
                try:
                    setattr(spec, key, max(0, min(cap, int(raw[key]))))
                except (TypeError, ValueError):
                    pass
        for key in ("category", "search_provider"):
            if key in raw:
                setattr(spec, key, _text(raw[key], 60))
        return spec

    @staticmethod
    def _length(value: Any, default: str) -> str:
        if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
            value = f"words:{int(value)}"
        value = str(value or "").strip().lower()
        if value in LENGTH_CHOICES:
            return value
        if value.startswith("words:"):
            try:
                words = int(value.split(":", 1)[1])
            except ValueError:
                return default
            return f"words:{max(RESEARCH_LENGTH_WORDS_MIN, words)}"
        return default

    def target_words(self) -> int:
        if self.length.startswith("words:"):
            return int(self.length.split(":", 1)[1])
        if self.length == RESEARCH_AUTO:
            return RESEARCH_LENGTH_WORDS["medium"]
        return RESEARCH_LENGTH_WORDS.get(self.length, RESEARCH_LENGTH_WORDS["long"])

    def auto_fields(self) -> List[str]:
        """Fields agent decides (value "auto")."""
        return [f for f in AUTO_FIELDS if getattr(self, f) == RESEARCH_AUTO]

    @property
    def resolved_style(self) -> str:
        """Style writer follows; "" while auto or fixed shape."""
        if self.style == RESEARCH_AUTO or self.format not in RESEARCH_STYLE_FORMATS:
            return ""
        return self.style if self.style in RESEARCH_STYLES else ""

    def copy(self) -> "ResearchSpec":
        return ResearchSpec.from_dict(self.to_dict())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "ResearchSpec":
        """Rebuild stored (validated) spec without Settings defaults."""
        data = dict(data or {})
        known = {f.name for f in fields(cls)}
        spec = cls(**{k: v for k, v in data.items()
                      if k in known and k not in ("personal_context", "source_policy")})
        pc = data.get("personal_context") or {}
        spec.personal_context = PersonalContext(enabled=bool(pc.get("enabled", True)),
                                                parts=list(pc.get("parts") or PERSONAL_PARTS))
        spec.source_policy = SourcePolicy.from_args(data.get("source_policy") or {})
        return spec

    def describe(self) -> str:
        """Spec in words, for Brief document and Log."""
        auto = "the agent decides"
        parts = [f"Format: {auto if self.format == RESEARCH_AUTO else self.format.replace('_', ' ')}",
                 f"length: {auto if self.length == RESEARCH_AUTO else self.length}"]
        if self.format in RESEARCH_STYLE_FORMATS or self.format == RESEARCH_AUTO:
            parts.append(f"style: {auto if self.style == RESEARCH_AUTO else self.style}")
        if self.charts == "off":
            parts.append("charts: off")
        parts += [f"citations: {self.citation_style}", f"depth: {self.depth}", f"sources: {self.sources}"]
        if self.audience:
            parts.append(f"audience: {self.audience}")
        if self.tone:
            parts.append(f"tone: {self.tone}")
        if self.language != "auto":
            parts.append(f"language: {self.language}")
        parts.append("personal context: " + ("on" if self.personal_context.enabled else "off"))
        if self.source_policy.exclude:
            parts.append("excluded sources: " + ", ".join(self.source_policy.exclude))
        return "; ".join(parts)


def default_length(fmt: str, fallback: str = "long") -> str:
    """Length when spec names none."""
    picked = _choice(setting("research_default_length"), LENGTH_CHOICES, "")
    if picked:
        return picked
    if fmt == RESEARCH_AUTO:
        return RESEARCH_AUTO
    return FORMAT_DEFAULT_LENGTH.get(fmt, fallback)


BUILTIN_PRESETS: Dict[str, Dict[str, Any]] = {
    "full_report": {"format": "full_report", "depth": "full"},
    "classic_report": {"format": "classic", "depth": "full"},
    "literature_review": {"format": "literature_review", "depth": "full"},
    "quick_brief": {"format": "brief", "length": "short", "depth": "outline"},
    "decision_memo": {"format": "decision_memo", "length": "short", "depth": "full"},
    "compare_options": {"format": "comparison_table", "length": "medium", "depth": "full"},
    "how_to_checklist": {"format": "checklist", "length": "medium", "depth": "outline"},
    "faq": {"format": "faq", "length": "medium", "depth": "outline"},
    "weekly_digest": {"format": "digest", "length": "short", "depth": "quick", "questions": "skip"},
    "slide_outline": {"format": "slide_outline", "length": "medium", "depth": "outline"},
}
BUILTIN_PRESET_LABELS = {
    "full_report": "Full report", "classic_report": "Classic report", "literature_review": "Literature review",
    "quick_brief": "Quick brief", "decision_memo": "Decision memo",
    "compare_options": "Compare options", "how_to_checklist": "How-to checklist", "faq": "FAQ",
    "weekly_digest": "Weekly digest", "slide_outline": "Slide outline",
}

_PREFS_KEY = "research_presets"


def list_user_presets(owner: Optional[str]) -> Dict[str, Dict[str, Any]]:
    from src.settings.routes.prefs import _load_for_user
    from src.data.owner_data import prefs_user
    prefs = _load_for_user(prefs_user(owner)) or {}
    presets = prefs.get(_PREFS_KEY)
    return presets if isinstance(presets, dict) else {}


def save_user_preset(owner: Optional[str], name: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    """Store named user preset (validated, no project ids)."""
    from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
    from src.data.owner_data import prefs_user
    name = _text(name, 60)
    if not name or name in BUILTIN_PRESETS:
        raise ValueError("Pick a preset name that isn't a built-in one")
    spec = ResearchSpec.from_args(raw).to_dict()
    for key in ("library_doc_ids", "upload_ids", "folder_ids", "preset"):
        spec.pop(key, None)
    with PREFS_LOCK:
        prefs = _load_for_user(prefs_user(owner)) or {}
        presets = prefs.get(_PREFS_KEY) if isinstance(prefs.get(_PREFS_KEY), dict) else {}
        if name not in presets and len(presets) >= RESEARCH_USER_PRESETS_MAX:
            raise ValueError("Too many presets; delete one first")
        presets[name] = spec
        prefs[_PREFS_KEY] = presets
        _save_for_user(prefs_user(owner), prefs)
    return spec


def delete_user_preset(owner: Optional[str], name: str) -> bool:
    from src.settings.routes.prefs import PREFS_LOCK, _load_for_user, _save_for_user
    from src.data.owner_data import prefs_user
    with PREFS_LOCK:
        prefs = _load_for_user(prefs_user(owner)) or {}
        presets = prefs.get(_PREFS_KEY) if isinstance(prefs.get(_PREFS_KEY), dict) else {}
        if name not in presets:
            return False
        presets.pop(name)
        prefs[_PREFS_KEY] = presets
        _save_for_user(prefs_user(owner), prefs)
    return True


AUTOMATION_SPEC_KEYS = (
    "preset", "format", "style", "length", "audience", "tone", "language", "sections", "citation_style",
    "personal_context", "depth", "source_policy", "sources", "library_doc_ids", "upload_ids",
    "folder_ids", "max_rounds", "max_time", "category", "search_provider", "charts",
)
_AUTOMATION_CHOICE_KEYS = {
    "format": FORMAT_CHOICES, "style": STYLE_CHOICES, "citation_style": RESEARCH_CITATION_STYLES,
    "depth": RESEARCH_DEPTHS, "sources": RESEARCH_SOURCE_MODES, "charts": RESEARCH_CHARTS,
}


def automation_spec_from_args(raw: Any, *, user_presets: Optional[Dict[str, Dict[str, Any]]] = None
                        ) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Automation research_spec -> (spec or None, notes).

    Raises ValueError when raw not an object.
    """
    if raw is None:
        return None, []
    if isinstance(raw, str):
        if not raw.strip():
            return None, []
        try:
            raw = json.loads(raw)
        except ValueError:
            raise ValueError("research_spec must be an object, e.g. {\"format\": \"brief\"}")
    if not isinstance(raw, dict):
        raise ValueError("research_spec must be an object, e.g. {\"format\": \"brief\"}")
    notes: List[str] = []
    dropped = sorted(str(k) for k in raw if k not in AUTOMATION_SPEC_KEYS)
    if dropped:
        why = " (automations never ask questions)" if {"questions", "followup_questions"} & set(dropped) else ""
        notes.append(f"research_spec: ignored {', '.join(dropped)}{why}.")
    clean = {k: v for k, v in raw.items() if k in AUTOMATION_SPEC_KEYS and v is not None}
    preset = _text(clean.pop("preset", ""), 60)
    if preset and preset not in BUILTIN_PRESETS and preset not in (user_presets or {}):
        notes.append(f"research_spec: unknown preset '{preset}' ignored "
                     f"(built-in: {', '.join(BUILTIN_PRESETS)}).")
        preset = ""
    full = ResearchSpec.from_args(clean, base=ResearchSpec()).to_dict()
    spec = {k: full[k] for k in clean if k in full}
    for key, allowed in _AUTOMATION_CHOICE_KEYS.items():
        if key in clean and str(clean[key]).strip().lower() != str(full[key]):
            spec.pop(key, None)
            notes.append(f"research_spec: {key} '{clean[key]}' is not one of {', '.join(allowed)}; "
                         "ignored (the default applies).")
    if preset:
        spec["preset"] = preset
    return (spec or None), notes


def automation_spec_json(spec: Optional[Dict[str, Any]]) -> Optional[str]:
    """Canonical stored automation spec (None = defaults)."""
    return json.dumps(spec, sort_keys=True, ensure_ascii=False) if spec else None


def automation_spec_loads(value: Any) -> Optional[Dict[str, Any]]:
    """Stored automation spec (JSON text or dict) -> dict; None when absent / bad."""
    if isinstance(value, str):
        try:
            value = json.loads(value) if value.strip() else None
        except ValueError:
            return None
    return dict(value) if isinstance(value, dict) and value else None


def describe_automation_spec(value: Any) -> str:
    """One line for stored automation spec ("" = Settings defaults)."""
    spec = automation_spec_loads(value)
    if not spec:
        return ""
    parts = []
    for key in sorted(spec, key=lambda k: (AUTOMATION_SPEC_KEYS.index(k) if k in AUTOMATION_SPEC_KEYS else 99, k)):
        val = spec[key]
        if key == "personal_context" and isinstance(val, dict):
            val = "on" if val.get("enabled", True) else "off"
        elif isinstance(val, (list, tuple)):
            val = ", ".join(str(v) for v in val) or "none"
        elif isinstance(val, dict):
            val = json.dumps(val, sort_keys=True)
        elif key in _AUTOMATION_CHOICE_KEYS or key == "preset":
            val = str(val).replace("_", " ")
        parts.append(f"{key.replace('_', ' ')}: {val}")
    return "; ".join(parts)
