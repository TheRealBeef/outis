"""A helper's result and the messages sent to it survive a crash and arrive exactly once."""
import asyncio
from datetime import datetime

from core.models import ChatMessage
from tests.helpers.database import isolated_session_database


def _row(database, **values):
    with database.SessionLocal() as db:
        db.add(database.ChatHelper(session_id="s1", owner="ann", name="N", task="t", tools="[]", steps="[]",
                                   max_rounds=0, model="m", host="h", **values))
        db.commit()


def _get(database, hid, column):
    with database.SessionLocal() as db:
        return getattr(db.get(database.ChatHelper, hid), column)


def test_result_and_messages_survive_a_crash_and_arrive_once(tmp_path, monkeypatch):
    from src.agent import autonomy, subagents
    monkeypatch.setattr(subagents, "_TAKEN", {})
    monkeypatch.setattr(subagents, "_LIVE_BY_ID", {})

    def crash():
        subagents._TAKEN.clear()
        subagents._LIVE_BY_ID.clear()

    def turn():
        return autonomy.begin_turn(), subagents.take_results_for_turn("s1")

    with isolated_session_database(tmp_path) as (sessions, database):
        sessions.create_session("s1", "Chat", "http://x/v1", "m", owner="ann")
        _row(database, id="h1", number=1, status="done", summary="FOUND", result="FOUND",
             finished_at=datetime(2026, 1, 1), delivered=False)

        # read by a turn that dies: read again by the next one, by that one only
        first, got = turn()
        assert len(got) == 1 and not subagents.take_results_for_turn("s1")
        crash()
        second, got = turn()
        assert len(got) == 1
        assert autonomy.end_turn(second) == 1  # ended without an answer
        third, got = turn()
        assert len(got) == 1 and not _get(database, "h1", "delivered")
        sessions.add_message("s1", ChatMessage("assistant", "Used it.",
                                               metadata={"helpers_taken": subagents.taken_here()}))
        assert autonomy.end_turn(third) == 0
        crash()
        assert turn()[1] == [] and _get(database, "h1", "delivered")

        # a message to a working helper: kept until the request that carries it is saved
        _row(database, id="h2", number=2, status="running", run_state="{}")

        async def steer():
            live = subagents._Live(id="h2", session_id="s1", owner="ann", number=2, host="h")
            live.keeper = subagents._keeper(live, {})
            subagents._LIVE_BY_ID["h2"] = live
            assert subagents._add_steer(live, "user", "SKIP X")
            read = subagents.take_steer_messages("h2")
            assert len(read) == 1 and not subagents.take_steer_messages("h2")
            assert "SKIP X" in _get(database, "h2", "steer")
            assert await live.keeper._save([{"role": "user", "content": read[0]["content"]}])
            assert _get(database, "h2", "steer") is None
        asyncio.run(steer())
        with database.SessionLocal() as db:
            stored = [m.data for m in db.query(database.ChatHelperMessage).filter_by(helper_id="h2")]
        assert sum("SKIP X" in x for x in stored) == 1
