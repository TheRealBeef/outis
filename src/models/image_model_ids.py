"""Image-generation model ID helpers."""

from __future__ import annotations

import math


_IMAGE_MODEL_PREFIXES = (
    "gpt-image",
    "dall-e",
    "chatgpt-image",
    "hidream",
    "qwen-image",
    "z-image",
    "flux",
    "stable-diffusion",
    "sdxl",
    "boogu",
    "krea-2",
)


def model_id_leaf(model_id: str) -> str:
    """Provider-stripped lowercase model id leaf."""
    return str(model_id or "").strip().split("/")[-1].lower()


def image_edit_size(model_id: str, width: int, height: int) -> str:
    """Fit source geometry to fixed GPT Image 1 sizes."""
    if width <= 0 or height <= 0:
        raise ValueError("Image dimensions must be positive")
    leaf = model_id_leaf(model_id)
    if leaf in {"gpt-image-1", "gpt-image-1-mini", "gpt-image-1.5",
                "gpt-5-image", "gpt-5-image-mini"}:
        sizes = ((1024, 1024), (1536, 1024), (1024, 1536))
        width, height = min(sizes, key=lambda candidate: (
            abs(math.log((candidate[0] / candidate[1]) / (width / height))),
            abs(candidate[0] * candidate[1] - width * height),
        ))
    return f"{width}x{height}"


def looks_like_image_generation_model(model_id: str) -> bool:
    """Model id uses image generation routes?
    Classify by leaf (``openai/gpt-5-image``) so mixed endpoints keep chat models.
    """
    mid = str(model_id or "").strip().lower()
    leaf = model_id_leaf(mid)
    if not leaf:
        return False
    if any(leaf.startswith(prefix) for prefix in _IMAGE_MODEL_PREFIXES):
        return True
    return (leaf.startswith("gpt-") and "-image" in leaf) or (
        leaf.startswith("gemini-") and "image" in leaf
    )
