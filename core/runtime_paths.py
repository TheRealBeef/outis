"""Runtime paths for source and frozen builds."""

import os
import sys


def get_app_root() -> str:
    """App root: repo root, or bundle content root when frozen."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


LEGACY_DATA_HOME = os.path.join("~", ".odysseus")


def _move_legacy_data_home(home: str) -> None:
    """Rename ``LEGACY_DATA_HOME`` to ``~/.outis`` once, before DATA_DIR. Never raises."""
    legacy = os.path.expanduser(LEGACY_DATA_HOME)
    if os.path.exists(home) or not os.path.isdir(legacy) or os.path.islink(legacy):
        return
    import logging
    try:
        os.rename(legacy, home)
        logging.getLogger(__name__).info("Moved the data home %s to %s (Outis rename)", legacy, home)
    except OSError as exc:
        logging.getLogger(__name__).warning("Could not move %s to %s: %s", legacy, home, exc)


def get_default_data_dir() -> str:
    """Default data dir: ``<root>/data``, or ``~/.outis/data`` when frozen (bundle is ephemeral)."""
    if getattr(sys, "frozen", False):
        home = os.path.join(os.path.expanduser("~"), ".outis")
        _move_legacy_data_home(home)
        return os.path.join(home, "data")
    return os.path.join(get_app_root(), "data")