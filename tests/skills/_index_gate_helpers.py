"""Helpers of test_index_gate.py shared with other tests."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest
from tests.helpers.fake_llm import Text, Tools, tool_call
from src.skills.store import SkillsManager
from src.chat.processor import ChatProcessor
from tests.helpers.draft_cards_fixtures import CREATE, OWNER, SESSION, _add_automation, db, settings  # noqa: F401

USER = "create an automation that gives me a short morning brief every day at 07:30"

INDEX_ROW = {"name": "morning-brief", "description": "How to write a short morning brief.",
             "category": "workflows", "status": "published", "builtin": False, "from_outside": False}


def _skill(**fields):
    base = {"name": "morning-brief", "description": "How to write a short morning brief.",
            "category": "workflows", "when_to_use": "morning brief automation",
            "procedure": ["Collect the calendar", "Write three lines"], "pitfalls": [],
            "verification": [], "tags": ["brief"], "status": "published", "audit_verdict": "pass",
            "confidence": 1.0, "source": "user", "owner": OWNER}
    base.update(fields)
    return base


def _patch_skills(monkeypatch, relevant=()):
    monkeypatch.setattr(SkillsManager, "index_for", lambda self, owner=None, **k: [dict(INDEX_ROW)])
    monkeypatch.setattr(SkillsManager, "load", lambda self, owner=None, **k: [dict(s) for s in relevant])
    monkeypatch.setattr(SkillsManager, "get_relevant_skills",
                        lambda self, *a, **k: [dict(s) for s in relevant])
    from src.skills import injection as skill_injection
    monkeypatch.setattr(skill_injection, "selection_limits", lambda prefs: (0.0, 3))


def _call(name, args):
    return Tools([tool_call(name, args, id=f"c-{name}")])


def _text(text):
    return Text(text)


def _chat_messages():
    """Chat route input: context preface and user message."""
    processor = ChatProcessor(memory_manager=MagicMock(),
                              skills_manager=SimpleNamespace(index_for=lambda owner=None, **k: [dict(INDEX_ROW)]))
    session = SimpleNamespace(endpoint_url="http://x/v1", model="m", headers={})
    preface, _ = processor.build_context_preface(message=USER, session=session, use_memory=False,
                                                 owner=OWNER, agent_mode=True)
    return list(preface) + [{"role": "user", "content": USER}]


def _cards(events):
    return [e["data"] for e in events if e.get("type") == "draft_card"]


@pytest.fixture
def notify(db, settings):  # noqa: F811
    settings.clear()
    _add_automation(db, id="t-new", name="Morning brief")
    return db
