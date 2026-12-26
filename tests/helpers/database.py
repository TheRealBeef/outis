"""Disposable databases for tests that exercise the real ORM and session manager."""

import sys
from contextlib import contextmanager
from tempfile import TemporaryDirectory

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool


@contextmanager
def disposable_database(tmp_path):
    """Own the database file and engine; keep the canonical ORM classes intact."""
    import core.database as database

    with TemporaryDirectory(prefix="database-", dir=tmp_path) as directory:
        engine = create_engine(
            f"sqlite:///{directory}/test.db",
            connect_args={"check_same_thread": False},
            poolclass=NullPool,
        )
        try:
            database.Base.metadata.create_all(engine)
            yield sessionmaker(bind=engine, autoflush=False, autocommit=False)
        finally:
            effects = sys.modules.get("src.lookout.effects")
            if effects is not None:
                try:
                    effects.flush(timeout=10)
                except Exception:
                    pass
            engine.dispose()


@contextmanager
def isolated_session_database(tmp_path):
    """Bind real manager and DB temporarily; no reload (keeps ORM classes)."""
    import core.database as database
    import core.session_manager as manager

    with disposable_database(tmp_path) as factory:
        engine = factory.kw["bind"]
        with pytest.MonkeyPatch.context() as patcher:
            patcher.setenv("DATABASE_URL", str(engine.url))
            patcher.setattr(database, "DATABASE_URL", str(engine.url))
            patcher.setattr(database, "engine", engine)
            patcher.setattr(database, "SessionLocal", factory)
            patcher.setattr(manager, "SessionLocal", factory)
            yield manager.SessionManager(), database


@pytest.fixture
def db_factory(tmp_path):
    """Session factory on a fresh file DB with every table; ``core.database`` / session manager bound to it.

    Modules that bind ``SessionLocal`` at import need ``bind_session(monkeypatch, factory, module, ...)``.
    """
    with isolated_session_database(tmp_path) as (_manager, database):
        yield database.SessionLocal


@pytest.fixture
def db_session(db_factory):
    """One open Session on ``db_factory``; closed after the test."""
    session = db_factory()
    try:
        yield session
    finally:
        session.close()


def bind_session(monkeypatch, factory, *modules):
    """Point each module's import-bound ``SessionLocal`` at ``factory``."""
    for module in modules:
        monkeypatch.setattr(module, "SessionLocal", factory)
    return factory


def file_db(path, metadata=None):
    """Session factory on a SQLite file at ``path`` with ``metadata``'s tables (default: every
    ``core.database`` table); NullPool, usable across threads. Binds nothing: the caller patches
    ``SessionLocal`` where it needs to. The engine is ``factory.kw["bind"]``."""
    if metadata is None:
        import core.database as database
        metadata = database.Base.metadata
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False}, poolclass=NullPool)
    metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False)
