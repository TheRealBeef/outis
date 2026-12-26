"""Helpers of test_files.py shared with other tests."""

import io
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.helpers.import_state import clear_fake_database_modules

clear_fake_database_modules()
from src import constants as C  # noqa: E402
from src.workspace import files as wf  # noqa: E402
from src.trust.source_trust import is_trusted as _REAL_IS_TRUSTED  # noqa: E402
from tests.helpers.settings_values import settings_values


@pytest.fixture
def env(tmp_path, monkeypatch):
    from src.data import trash
    from tests.helpers.database import isolated_session_database
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("OUTIS_WORKSPACE_DEFAULT", str(ws))
    monkeypatch.setattr(C, "WORKSPACE_TRASH_DIR", str(tmp_path / "data" / "workspace_trash"))
    monkeypatch.setattr(C, "WORKSPACE_PROVENANCE_FILE", str(tmp_path / "data" / "workspace_provenance.json"))
    monkeypatch.setattr(C, "TRASH_LEDGER_FILE", str(tmp_path / "data" / "trash_ledger.json"))
    monkeypatch.setattr(C, "PROJECTS_DIR", str(tmp_path / "data" / "projects"))
    monkeypatch.setattr(C, "PROJECTS_WORKSPACE_DIR", str(ws / C.PROJECTS_WORKSPACE_FOLDER))
    settings = settings_values(monkeypatch, tmp_path)
    import src.trust.security as ts
    who = {"user": "alice", "admin": True}
    monkeypatch.setattr(ts, "owner_is_admin_or_single_user", lambda owner: who["admin"])
    with isolated_session_database(tmp_path) as (manager, database):
        monkeypatch.setattr(trash, "_SESSION_MANAGER", manager)
        yield {"ws": ws, "db": database, "who": who, "settings": settings, "manager": manager}


@pytest.fixture
def client(env, monkeypatch):
    import src.workspace.routes as wr
    import src.data.routes.trash as tr
    import core.deps as ah
    who = env["who"]
    monkeypatch.setattr(ah, "require_user", lambda request: who["user"])
    monkeypatch.setattr(ah, "effective_user", lambda request: who["user"])
    monkeypatch.setattr("core.deps.require_user", lambda request: who["user"])
    monkeypatch.setattr("core.deps.effective_user", lambda request: who["user"])
    app = FastAPI()
    app.include_router(wr.setup_workspace_routes())
    app.include_router(tr.setup_trash_routes(env["manager"]))
    c = TestClient(app)
    c.env = env
    return c


def _chat(env, sid, owner="alice", **fields):
    db = env["db"]
    with db.SessionLocal() as s:
        s.add(db.Session(id=sid, name=f"Chat {sid}", endpoint_url="http://x", model="m", owner=owner, **fields))
        s.commit()


def _up(client, files, **form):
    data = {k: (str(v).lower() if isinstance(v, bool) else v) for k, v in form.items() if k != "paths"}
    parts = [("files", (name, io.BytesIO(body))) for name, body in files]
    if "paths" in form:
        parts += [("paths", (None, p)) for p in form["paths"]]
    return client.post("/api/workspace/files/upload", files=parts, data=data)


def _dispatch_read(path, *, workspace, owner="alice"):
    import asyncio
    from src.tools import execution as te
    from src.tools.types import ToolBlock
    from tests.helpers.runtime_evidence import server_authorized_executor
    return asyncio.run(server_authorized_executor(te.execute_tool_block)(
        ToolBlock("read_file", path), workspace=workspace, owner=owner,
        security_context=te.NO_TOOL_SECURITY_CONTEXT))[1]
