"""Concurrent chat sessions stay isolated."""

import asyncio

import pytest

from core.models import Session, ChatMessage
from core.session_manager import SessionManager


@pytest.mark.asyncio
async def test_concurrent_add_message_does_not_cross_contaminate():
    """Concurrent add_message calls must not write to each other's sessions."""
    sm = SessionManager()
    sm.sessions = {}

    s1 = Session(id="a", name="A", endpoint_url="http://ep", model="m1")
    s2 = Session(id="b", name="B", endpoint_url="http://ep", model="m2")
    sm.sessions["a"] = s1
    sm.sessions["b"] = s2

    async def rapid_add(sid, count):
        sess = sm.sessions[sid]
        for i in range(count):
            sess.add_message(ChatMessage("user", f"msg_{i}_from_{sid}"))

    await asyncio.gather(
        rapid_add("a", 5),
        rapid_add("b", 5),
        rapid_add("a", 3),
    )

    a = sm.sessions["a"]
    b = sm.sessions["b"]

    assert len(a.history) == 8, f"Session A has {len(a.history)} messages"
    assert len(b.history) == 5, f"Session B has {len(b.history)} messages"
    for msg in b.history:
        assert msg.content.endswith("_from_b"), f"Session B has cross-contaminated: {msg.content}"
