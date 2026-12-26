"""Private filesystem defaults established before application imports."""

import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

import pytest


def bootstrap_runtime():
    """Establish defaults before collection; APP_PORT opts into live smoke."""
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if os.environ.get("APP_PORT") and not worker:
        return None
    runtime = isolated_runtime(worker or "main")
    runtime.root = runtime.__enter__()
    return runtime


def configure_runtime(config, runtime):
    """Register ownership even when configuration or collection fails."""
    if runtime is not None:
        config.add_cleanup(lambda: runtime.__exit__(None, None, None))
        if config.option.basetemp is None and not hasattr(config, "workerinput"):
            config.option.basetemp = str(runtime.root / "pytest")
    parallel = bool(getattr(config.option, "numprocesses", None)) or hasattr(config, "workerinput")
    port_variable = "OUTIS_TEST_STATIC_PORT"
    if parallel and int(os.environ.get(port_variable) or 0):
        raise pytest.UsageError(
            "parallel tests require an ephemeral static-server port; "
            "unset OUTIS_TEST_STATIC_PORT or use -n 0"
        )


@contextmanager
def isolated_runtime(worker="main"):
    """Private per-process defaults; random suffix separates concurrent runs."""
    with tempfile.TemporaryDirectory(prefix=f"ody-{worker}-") as directory:
        root = Path(directory)
        with pytest.MonkeyPatch.context() as patcher:
            paths = {
                "OUTIS_DATA_DIR": root / "data",
                "OUTIS_MAIL_ATTACHMENTS_DIR": root / "mail",
                "FASTEMBED_CACHE_PATH": root / "fastembed",
                "XDG_RUNTIME_DIR": root / "runtime",
            }
            for name, path in paths.items():
                path.mkdir(mode=0o700)
                patcher.setenv(name, str(path))
            (root / "data" / "agent_workspace").mkdir(mode=0o700, exist_ok=True)
            tmp = root / "tmp"
            tmp.mkdir(mode=0o700)
            for name in ("TMPDIR", "TMP", "TEMP"):
                patcher.setenv(name, str(tmp))
            patcher.setattr(tempfile, "tempdir", str(tmp))
            yield root
