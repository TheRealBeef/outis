"""Shared deep-research text cleaning and quality filters."""


def strip_thinking(text):
    """Alias of ``text_helpers.strip_think``; None passes through."""
    if text is None:
        return None
    from src.models.text_helpers import strip_think
    return strip_think(text, prose=False, prompt_echo=True)


LOW_QUALITY_MARKERS = [
    "insufficient to",
    "content is insufficient",
    "no substantive data",
    "does not contain",
    "not relevant to",
    "no relevant information",
    "unable to extract",
    "completely unrelated",
    "boilerplate",
    "footer text",
    "cookie consent",
    "cookie banner",
    "cookie notice",
    "copyright notice",
    "copyright footer",
    "all rights reserved",
    # Small-model narration leakage, not page evidence.
    "the user wants me to extract",
    "provided source data",
    "i need to create",
    "i will create",
    "generic request",
]


def is_low_quality(summary: str) -> bool:
    try:
        if not isinstance(summary, str) or not summary:
            return True
        low = summary.lower()
        if low.strip() in {"(no content)", "no content", "(no relevant content)"}:
            return True
        return any(marker in low for marker in LOW_QUALITY_MARKERS)
    except Exception:
        return False  # fail open
