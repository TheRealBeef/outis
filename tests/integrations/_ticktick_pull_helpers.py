"""Helpers of test_ticktick_pull.py shared with other tests."""

import asyncio
import pytest
from src.integrations.ticktick import sync
from src.integrations.ticktick.client import TickTickClient


@pytest.fixture
def db(tmp_path):
    from tests.helpers.database import isolated_session_database
    with isolated_session_database(tmp_path) as (_manager, database):
        yield database


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch):
    import src.integrations.ticktick.client as client_mod
    from core import hooks
    monkeypatch.setattr(client_mod, "TICKTICK_RETRY_BASE_SECONDS", 0)
    monkeypatch.setitem(hooks._HOOKS, "notify.spawn", [])


@pytest.fixture
def state_store(monkeypatch):
    store = {}
    monkeypatch.setattr(sync, "load_state", lambda owner: dict(store))
    monkeypatch.setattr(sync, "save_state", lambda owner, **kw: store.update(kw) or dict(store))
    return store


def _pull(fake, owner="alice"):
    async def go():
        async with TickTickClient("tok", transport=fake.transport()) as client:
            return await sync.pull(owner, client=client)
    return asyncio.run(go())
