"""Every table and DATA_DIR path classified."""
import re

from src.data import registry as reg

_FTS_SHADOW = re.compile(r"^.+_fts_(config|content|data|docsize|idx)$")


def _app_tables(tmp_path):
    import core.database as database
    from sqlalchemy import text
    from tests.helpers.database import isolated_session_database
    with isolated_session_database(tmp_path) as (_manager, db):
        db.init_db()
        with db.SessionLocal() as sess:
            from src.vault import search as vault_search
            vault_search.ensure_schema(sess)
            sess.commit()
            names = {r[0] for r in sess.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))}
    assert database.Base.metadata.tables.keys() <= names
    return {n for n in names if not _FTS_SHADOW.match(n) and not n.startswith("sqlite_")}


def test_every_app_table_is_classified(tmp_path):
    known = reg.classified_tables()
    missing = sorted(_app_tables(tmp_path) - set(known))
    assert not missing, f"classify these tables in src/data/registry.py: {missing}"


def test_every_data_dir_constant_is_classified():
    known = reg.classified_paths()
    missing = sorted(set(reg.data_dir_constants()) - set(known))
    assert not missing, f"classify these DATA_DIR constants in src/data/registry.py: {missing}"
    # every place that writes: asks for private chats, or is listed with the reason it need not
    from scripts.dev import check_private_writers
    assert not check_private_writers.problems()
