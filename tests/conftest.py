"""Shared test config: sys.path, env isolation, heavy-dep stubs."""
import sys
import os
import importlib.util
import tempfile
from unittest.mock import MagicMock
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_database_environment = pytest.MonkeyPatch()
_database_environment.setenv("DATABASE_URL", "sqlite:///:memory:")
if "OUTIS_LOG_REDACT" not in os.environ:
    _database_environment.setenv("OUTIS_LOG_REDACT", "0")
if "OUTIS_MCP_OSV_CHECK" not in os.environ:
    _database_environment.setenv("OUTIS_MCP_OSV_CHECK", "0")
if "OUTIS_RESEARCH_VAULT" not in os.environ:
    _database_environment.setenv("OUTIS_RESEARCH_VAULT", "0")
if "OUTIS_MANUAL" not in os.environ:
    _database_environment.setenv("OUTIS_MANUAL", "0")
if "OUTIS_SHELL_SSH_MUX" not in os.environ:
    _database_environment.setenv("OUTIS_SHELL_SSH_MUX", "0")
if "OUTIS_AGENT_TIME_LEDGER" not in os.environ:
    _database_environment.setenv("OUTIS_AGENT_TIME_LEDGER", "0")
# Visual renders in this process (tests patch module globals a render process cannot see);
# tests/gallery/test_render_jobs.py turns the render processes on.
if "OUTIS_VISUAL_RENDER_PROCESS" not in os.environ:
    _database_environment.setenv("OUTIS_VISUAL_RENDER_PROCESS", "0")
for _blas_threads in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    if _blas_threads not in os.environ:
        _database_environment.setenv(_blas_threads, "1")
# Onnxruntime telemetry off; when it cannot persist its device id it writes ":memory:.ses" into the working
# directory (the repo root).
_database_environment.setenv("ORT_DISABLE_TELEMETRY", "1")
_pycache_prefix = os.path.join(tempfile.gettempdir(), "outis-test-pycache")
_database_environment.setenv("PYTHONPYCACHEPREFIX", _pycache_prefix)
sys.pycache_prefix = _pycache_prefix
from tests.helpers.worker_runtime import bootstrap_runtime, configure_runtime
_runtime_environment = bootstrap_runtime()
# File DB in private data dir; pooled, one connection per thread as in production (one shared in-memory
# connection: worker crashes, one thread's rollback undoes another's DDL)
if _runtime_environment is not None:
    _database_environment.setenv(
        "DATABASE_URL", f"sqlite:///{_runtime_environment.root / 'data' / 'app.db'}")

from tests.helpers import offline_network
offline_network.install()

try:
    import sqlalchemy  # noqa: F401
    import sqlalchemy.orm  # noqa: F401
    import core.database  # noqa: F401
except ImportError:
    pass

from src.app.core_hooks import register_core_hooks  # noqa: E402
register_core_hooks()

def _has_module(mod_name: str) -> bool:
    try:
        return importlib.util.find_spec(mod_name) is not None
    except (ImportError, ValueError):
        return False


for mod_name in [
    "sqlalchemy", "sqlalchemy.orm", "sqlalchemy.types", "sqlalchemy.ext", "sqlalchemy.ext.declarative",
    "sqlalchemy.ext.hybrid", "sqlalchemy.sql", "sqlalchemy.sql.expression",
    "sqlalchemy.sql.sqltypes", "bcrypt", "pyotp",
    "httpx", "fastapi", "fastapi.responses", "fastapi.routing",
    "starlette", "starlette.responses", "starlette.middleware", "starlette.middleware.base",
    "pydantic",
]:
    if mod_name not in sys.modules and not _has_module(mod_name):
        sys.modules[mod_name] = MagicMock()

import core.models  # noqa: E402


@pytest.hookimpl(optionalhook=True)
def pytest_xdist_auto_num_workers(config):
    """`-n auto` = 1/3 of cores locally so the PC stays usable; CI gets all."""
    override = os.environ.get("PYTEST_XDIST_AUTO_NUM_WORKERS")
    if override:
        return int(override)
    cores = os.cpu_count() or 1
    return cores if os.environ.get("CI") else max(1, cores // 3)


def pytest_configure(config):
    """Register dynamic taxonomy ``sub_*`` markers before collection."""
    config.add_cleanup(_database_environment.undo)

    import pathlib
    from tests._infra.taxonomy import discover_markers

    tests_dir = pathlib.Path(__file__).parent
    paths = list(tests_dir.rglob("test_*.py")) + list(tests_dir.rglob("*_test.py"))
    for marker_name in discover_markers(paths):
        if marker_name.startswith("sub_"):
            config.addinivalue_line("markers", f"{marker_name}: taxonomy sub-area marker")


@pytest.hookimpl(specname="pytest_collection_modifyitems", wrapper=True)
def pytest_collection_worksteal_order(config, items):
    """Worksteal workers: browser tests first. OUTIS_TEST_ORDER=collected disables."""
    result = yield
    workerinput = getattr(config, "workerinput", None)
    if (workerinput and getattr(config.option, "dist", "") == "worksteal"
            and os.environ.get("OUTIS_TEST_ORDER", "") != "collected"):
        from tests._infra.xdist_order import front_load

        items[:] = front_load(list(items), int(workerinput.get("workercount") or 0),
                              lambda item: item.get_closest_marker("browser") is not None)
    return result


def pytest_collection_modifyitems(config, items):
    """Add taxonomy and browser markers."""
    from tests._infra.taxonomy import markers_for_path

    from tests._infra.browser_marks import is_browser_item

    for item in items:
        path = getattr(item, "path", None) or item.fspath
        for marker_name in markers_for_path(path):
            item.add_marker(getattr(pytest.mark, marker_name))
        if is_browser_item(item):
            item.add_marker(pytest.mark.browser)


@pytest.fixture(scope="session")
def app_server_pool(tmp_path_factory):
    """Worker's pool of launched app servers; fresh one per test."""
    from tests.helpers.app_server_pool import POOL

    POOL.root = tmp_path_factory.mktemp("app_servers")
    try:
        yield POOL
    finally:
        POOL.close()


@pytest.fixture
def builtin_mcp(monkeypatch):
    """Built-in MCP servers on for an ``app_server`` test; request it first."""
    monkeypatch.setenv("OUTIS_DISABLE_MCP", "0")


@pytest.fixture(scope="module")
def _module_app_server(app_server_pool):
    """Shared server for ``APP_SERVER_SHARED = True`` modules."""
    holder = {}
    yield holder
    if holder.get("server") is not None:
        app_server_pool.release(holder["server"])


@pytest.fixture(scope="session", autouse=True)
def _serve_test_static():
    """Static assets on ephemeral loopback port, origin in ``OUTIS_TEST_STATIC_ORIGIN``.

    ``OUTIS_TEST_STATIC_PORT`` pins the port.
    """
    import os
    import threading
    import http.server
    import socketserver
    from tests.helpers.paths import REPO_ROOT

    root_dir = REPO_ROOT

    class _Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root_dir), **kwargs)

        def log_message(self, format, *args):
            pass

        def guess_type(self, path):
            if path.endswith(".js") or path.endswith(".mjs"):
                return "application/javascript"
            if path.endswith(".css"):
                return "text/css"
            return super().guess_type(path)

    class _Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = daemon_threads = True

    requested = int(os.environ.get("OUTIS_TEST_STATIC_PORT") or 0)
    if not 0 <= requested <= 65535:
        raise ValueError("OUTIS_TEST_STATIC_PORT must be between 0 and 65535")
    try:
        server = _Server(("127.0.0.1", requested), _Handler)
    except OSError as exc:
        raise RuntimeError(
            f"OUTIS_TEST_STATIC_PORT={requested} is not bindable; unset it to "
            "let the browser tests pick an ephemeral port"
        ) from exc

    origin = f"http://127.0.0.1:{server.server_address[1]}"
    previous_origin = os.environ.get("OUTIS_TEST_STATIC_ORIGIN")
    os.environ["OUTIS_TEST_STATIC_ORIGIN"] = origin

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield origin
    finally:
        if previous_origin is None:
            os.environ.pop("OUTIS_TEST_STATIC_ORIGIN", None)
        else:
            os.environ["OUTIS_TEST_STATIC_ORIGIN"] = previous_origin
        server.shutdown()
        server.server_close()


@pytest.fixture(scope="session")
def _effects_store_root(tmp_path_factory):
    return tmp_path_factory.mktemp("effects")


@pytest.fixture(autouse=True)
def _memory_trash_state_restored():
    """Memory routes configure ``src.memory.trash`` module state and its trash file lives in the worker's data dir;
    a later test on the same worker saw another test's store / trashed rows."""
    import os
    mod = sys.modules.get("src.memory.trash")
    saved = (getattr(mod, "_MANAGER", None), getattr(mod, "_VECTOR", None)) if mod is not None else (None, None)
    from src import constants
    trash_file = str(getattr(constants, "MEMORY_TRASH_FILE", "") or "")
    existed = bool(trash_file) and os.path.exists(trash_file)
    yield
    mod = sys.modules.get("src.memory.trash")
    if mod is not None:
        mod._MANAGER, mod._VECTOR = saved
    if trash_file and not existed:
        try:
            os.remove(trash_file)
        except OSError:
            pass


@pytest.fixture(autouse=True)
def _trust_review_state_cleared():
    """``src.trust.review`` keeps per-owner module state (first-new seq, list flights and generations); owners
    repeat across tests, so a later test on the same worker inherited it."""
    yield
    mod = sys.modules.get("src.trust.review")
    if mod is not None:
        for name in ("_FIRST_NEW", "_LIST_FLIGHTS", "_LIST_GEN", "_READY", "_LIVE_DURING_IMPORT", "_RUN_WAIT"):
            box = getattr(mod, name, None)
            if isinstance(box, dict):
                box.clear()


@pytest.fixture(autouse=True)
def _server_zone_is_utc(monkeypatch):
    """Automations with no known device zone use the server zone; pin it (no host leak). Tests that need one patch
    ``src.settings.user_time.server_zone_name`` themselves."""
    monkeypatch.setattr("src.settings.user_time.server_zone_name", lambda: None)


@pytest.fixture(autouse=True)
def _research_handler_restored():
    """Restore ``src.research.pipeline._handler`` after each test."""
    mod = sys.modules.get("src.research.pipeline")
    saved = getattr(mod, "_handler", None) if mod is not None else None
    yield
    mod = sys.modules.get("src.research.pipeline")
    if mod is not None:
        mod._handler = saved


@pytest.fixture(autouse=True)
def _plan_cards_default_big_in_tests(request):
    """Plan cards default ``big`` in tests (constant + DEFAULT_SETTINGS); restored by hand. Browser tests skip it:
    their app server is another process with the shipped defaults."""
    if request.node.get_closest_marker("browser"):
        yield
        return
    import src.constants as constants
    from src.settings import store as settings
    saved = constants.PLAN_CARDS_DEFAULT, settings.DEFAULT_SETTINGS["plan_cards_mode"]
    constants.PLAN_CARDS_DEFAULT = settings.DEFAULT_SETTINGS["plan_cards_mode"] = "big"
    settings._invalidate_caches()
    yield
    constants.PLAN_CARDS_DEFAULT, settings.DEFAULT_SETTINGS["plan_cards_mode"] = saved
    settings._invalidate_caches()


@pytest.fixture(autouse=True)
def _change_source_cleared():
    """The change source lives for one request; a test calling a route directly leaves it set."""
    yield
    mod = sys.modules.get("core.change_source")
    if mod is not None:
        mod._SOURCE.set(None)


@pytest.fixture(autouse=True)
def _model_ids_cache_cleared():
    """Empty ``list_model_ids`` cache per test."""
    mod = sys.modules.get("src.models.llm_core")
    for name in ("_model_ids_cache", "_model_reprobe_at"):
        cache = getattr(mod, name, None) if mod is not None else None
        if cache is not None:
            cache.clear()
    yield


@pytest.fixture(scope="session")
def _organise_plan_cache_dir(tmp_path_factory):
    return tmp_path_factory.mktemp("organise_plans")


@pytest.fixture(autouse=True)
def _organise_plan_cache_per_test(_organise_plan_cache_dir):
    """Own Organise plan cache file per test; no plan reused across tests. Own MonkeyPatch: borrowing the test's
    would delay its env undo past other fixtures' teardown."""
    import uuid
    import src.constants as constants
    mp = pytest.MonkeyPatch()
    mp.setattr(constants, "ORGANISE_PLAN_CACHE_FILE", str(_organise_plan_cache_dir / f"{uuid.uuid4().hex}.json"))
    mp.setattr(constants, "ORGANISE_LOOKED_FILE", str(_organise_plan_cache_dir / f"{uuid.uuid4().hex}-looked.json"))
    yield
    mp.undo()


@pytest.fixture(autouse=True)
def _wiki_vectors_off_in_tests():
    """``wiki_vectors`` default off; full-text search in tests."""
    from src.settings import store as settings
    saved = settings.DEFAULT_SETTINGS.get("wiki_vectors", True)
    settings.DEFAULT_SETTINGS["wiki_vectors"] = False
    settings._invalidate_caches()
    yield
    settings.DEFAULT_SETTINGS["wiki_vectors"] = saved
    settings._invalidate_caches()


@pytest.fixture(autouse=True)
def _isolated_effects_store(_effects_store_root):
    """Effect claims in per-session dir; restored by hand, not monkeypatch."""
    from src.tools.runtime import effect_log

    previous = effect_log.EFFECTS_DIR
    effect_log.EFFECTS_DIR = str(_effects_store_root)
    try:
        yield
    finally:
        effect_log.EFFECTS_DIR = previous


@pytest.fixture(autouse=True)
def _isolated_automation_incidents(_effects_store_root):
    """Automation incidents in fresh per-test file."""
    import os
    from src.automations import incidents as automation_incidents

    path = os.path.join(str(_effects_store_root), "automation_incidents.json")
    if os.path.exists(path):
        os.remove(path)
    previous = automation_incidents.AUTOMATION_INCIDENTS_FILE
    automation_incidents.AUTOMATION_INCIDENTS_FILE = path
    try:
        yield
    finally:
        automation_incidents.AUTOMATION_INCIDENTS_FILE = previous


@pytest.fixture(autouse=True)
def _isolated_lookout_trends(tmp_path_factory):
    """per-test Lookout weekly counts; queued effect writes finish before restore."""
    from src import constants

    previous = constants.LOOKOUT_TRENDS_FILE
    constants.LOOKOUT_TRENDS_FILE = str(tmp_path_factory.mktemp("lookout_trends") / "trends.json")
    try:
        yield
    finally:
        mod = sys.modules.get("src.lookout.effects")
        if mod is not None:
            try:
                mod.flush(timeout=10)
            except Exception:
                pass
        constants.LOOKOUT_TRENDS_FILE = previous


@pytest.fixture(autouse=True)
def _isolated_user_zones(tmp_path_factory):
    """per-test stored user zones (src/settings/user_time.py)."""
    from src import constants

    previous = constants.USER_ZONES_FILE
    constants.USER_ZONES_FILE = str(tmp_path_factory.mktemp("user_zones") / "user_zones.json")
    try:
        yield
    finally:
        constants.USER_ZONES_FILE = previous


@pytest.fixture(autouse=True)
def _isolated_vault(tmp_path_factory):
    """per-test vault folder."""
    from src import constants

    previous = constants.VAULT_DIR
    constants.VAULT_DIR = str(tmp_path_factory.mktemp("vault"))
    try:
        yield
    finally:
        constants.VAULT_DIR = previous


@pytest.fixture(autouse=True)
def _isolated_vault_history(tmp_path_factory):
    """per-test vault history folder."""
    from src import constants

    previous = constants.VAULT_HISTORY_DIR
    constants.VAULT_HISTORY_DIR = str(tmp_path_factory.mktemp("vault_history"))
    try:
        yield
    finally:
        constants.VAULT_HISTORY_DIR = previous


@pytest.fixture(autouse=True)
def _isolated_skill_history(tmp_path_factory):
    """per-test skill history folder."""
    from src import constants

    previous = constants.SKILL_HISTORY_DIR
    constants.SKILL_HISTORY_DIR = str(tmp_path_factory.mktemp("skill_history"))
    try:
        yield
    finally:
        constants.SKILL_HISTORY_DIR = previous


@pytest.fixture(autouse=True)
def _isolated_automation_audit(_effects_store_root):
    import os
    from src.automations import audit as automation_audit

    path = os.path.join(str(_effects_store_root), "automation_audit.json")
    if os.path.exists(path):
        os.remove(path)
    previous = automation_audit.AUTOMATION_AUDIT_FILE
    automation_audit.AUTOMATION_AUDIT_FILE = path
    try:
        yield
    finally:
        automation_audit.AUTOMATION_AUDIT_FILE = previous


try:
    from src.constants import AUTH_FILE as _WORKER_AUTH_FILE
    _WORKER_AUTH_FILE = str(_WORKER_AUTH_FILE)
except Exception:
    _WORKER_AUTH_FILE = None


@pytest.fixture(autouse=True)
def _worker_auth_file_restored():
    """Restore worker ``auth.json`` after each test (removed if created)."""
    if not _WORKER_AUTH_FILE:
        yield
        return
    AUTH_FILE = _WORKER_AUTH_FILE
    try:
        with open(AUTH_FILE, "rb") as handle:
            saved = handle.read()
    except OSError:
        saved = None
    yield
    try:
        if saved is None:
            if os.path.exists(AUTH_FILE):
                os.remove(AUTH_FILE)
        else:
            with open(AUTH_FILE, "rb") as handle:
                current = handle.read()
            if current != saved:
                with open(AUTH_FILE, "wb") as handle:
                    handle.write(saved)
    except OSError:
        pass


@pytest.fixture(autouse=True)
def _no_summary_cooldown_carryover():
    """Reset summary cooldown after each test."""
    yield
    module = sys.modules.get("src.agent.context.compactor")
    if module is not None and hasattr(module, "reset_summary_cooldown"):
        module.reset_summary_cooldown()


@pytest.fixture(autouse=True)
def _no_dead_host_carryover():
    """Clear llm_core dead-host cooldown after each test."""
    yield
    module = sys.modules.get("src.models.llm_core")
    if module is not None and hasattr(module, "_dead_hosts"):
        with module._host_health_lock:
            module._dead_hosts.clear()
            module._host_fails.clear()


@pytest.fixture(autouse=True)
def _no_model_context_carryover():
    """Clear model_context window caches after each test."""
    yield
    module = sys.modules.get("src.models.context")
    if module is None:
        return
    for name in ("_context_cache", "_context_expiry", "_catalog_ctx_cache",
                 "_last_loaded_context", "_last_proven_context"):
        cache = getattr(module, name, None)
        if isinstance(cache, dict):
            cache.clear()


@pytest.fixture(autouse=True)
def _no_pending_approval_carryover():
    """Empty ``tool_approval_store`` in place after each test."""
    yield
    module = sys.modules.get("src.tools.approvals")
    store = getattr(module, "tool_approval_store", None) if module is not None else None
    if store is None or not hasattr(store, "_pending"):
        return
    with store._lock:
        store._pending.clear()
        store._persisted.clear()
        store._restored.clear()
        store._refusals.clear()


@pytest.fixture(autouse=True)
def _no_leaked_module_stubs():
    """Fail the test that leaves a new bare ``src.*``/``core.*`` stub; drop it."""
    from tests.helpers.import_state import bare_module_stubs, clear_module

    before = bare_module_stubs()
    yield
    leaked = sorted(bare_module_stubs() - before)
    if not leaked:
        return
    for name in leaked:
        clear_module(name)
    pytest.fail(
        "test left bare module stub(s) in sys.modules: "
        + ", ".join(leaked)
        + ". Register the stub through monkeypatch.setitem(sys.modules, ...) "
        "or tests.helpers.import_state.preserve_import_state so it is undone "
        "at teardown.",
        pytrace=False,
    )


@pytest.hookimpl(specname="pytest_configure", tryfirst=True)
def pytest_configure_worker_runtime(config):
    configure_runtime(config, _runtime_environment)
