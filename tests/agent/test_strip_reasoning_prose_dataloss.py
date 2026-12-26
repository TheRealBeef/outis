"""_strip_reasoning_prose strips only leading reasoning paragraphs."""
from src.models.text_helpers import strip_think


def test_trailing_reasoning_does_not_destroy_answer():
    text = ("Dear Alice,\n\nI will send the report by Friday.\n\nBest, Bob"
            "\n\nI need to keep this reply concise and professional.")
    out = strip_think(text, prose=True)
    assert "send the report by Friday" in out
    assert "Dear Alice" in out
