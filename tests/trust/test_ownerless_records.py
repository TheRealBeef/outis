"""Sign-in off: the one user's ownerless records work; nobody never reaches a named user's records."""
import pytest

from src.tools.runtime.authority import ExactOperation
from src.tools.runtime.owned_resources import resolve_owned_operation
from src.tools.runtime.resources import ResourceIdentityError, seal_owned_scopes


@pytest.fixture
def chats(monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    import core.database as database
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    database.Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(database, "SessionLocal", factory)
    with factory() as db:
        for sid, owner in (("free", None), ("hers", "alice")):
            db.add(database.Session(id=sid, name=sid, endpoint_url="http://127.0.0.1:1", model="m", owner=owner))
        db.commit()


def _resolve(target, owner):
    operation = ExactOperation.normalize("send_to_session", f"{target}\nhi")
    return resolve_owned_operation(operation, owner=owner, thread_id="t").resources[0].record_id


def test_nobody_owns_only_ownerless_records_and_only_with_sign_in_off(chats, monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "false")
    assert _resolve("free", "") == "free"
    assert seal_owned_scopes("", "t", ["send_to_session"])
    with pytest.raises(ResourceIdentityError):
        _resolve("hers", "")

    monkeypatch.setenv("AUTH_ENABLED", "true")
    assert _resolve("hers", "alice") == "hers"
    assert seal_owned_scopes("", "t", ["send_to_session"]) == ()
    for target, owner in (("free", ""), ("hers", ""), ("free", "alice")):
        with pytest.raises(ResourceIdentityError):
            _resolve(target, owner)
