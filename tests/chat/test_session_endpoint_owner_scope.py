from tests.helpers.paths import REPO_ROOT
from tests.helpers.py_source import chat_route_source


def test_chat_endpoint_recovery_paths_are_owner_scoped():
    root = REPO_ROOT
    chat_routes = chat_route_source()
    chat_helpers = (root / "src/chat/request.py").read_text(encoding="utf-8")

    assert "def _clear_orphaned_session_endpoint(sess, owner:" in chat_routes
    assert "def _recover_empty_session_model(sess, session_id: str, owner:" in chat_routes
    assert "q = owner_filter(q, ModelEndpoint, owner)" in chat_routes
    assert "resolve_session_auth(sess, session, owner=effective_user(request))" in chat_routes
    assert "def resolve_session_auth(sess, session_id: str, owner:" in chat_helpers
    assert "stored_q = stored_q.filter(DBSession.owner == owner)" in chat_helpers
