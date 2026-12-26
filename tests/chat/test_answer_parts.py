"""Text shown as an answer stays, once, in the saved row."""

from src.chat.turn.helpers import _AgentRenderState


def _play(*events):
    state = _AgentRenderState()
    for event in events:
        state.consume(event)
    return state


def test_follow_up_and_silent_rounds_keep_the_shown_answer():
    shown = [{"delta": "Looking."}, {"type": "agent_step", "round": 2}, {"delta": "All done."},
             {"type": "agent_step", "round": 3, "stage": "claims_check"}]

    silent = _play(*shown, {"delta": "Was it?", "thinking": True})
    assert silent.round_text() == "All done." and silent.open_round_text() == ""

    follow = _play(*shown, {"delta": "Correction."})
    assert follow.content == "Looking.\n\nAll done.\n\nCorrection." and follow.round_text() == "Correction."

    cut = _play({"delta": "First half"}, {"type": "agent_step", "round": 2, "stage": "length_continue"},
                {"delta": " and the rest."})
    assert cut.round_text() == cut.content == "First half and the rest."
