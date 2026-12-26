"""Onnxruntime with its telemetry off (fastembed, OCR, Kokoro TTS).

onnxruntime 1.30 and 1.32 open https connections to mobile.events.data.microsoft.com (1DS telemetry) during
inference. ``disable_telemetry_events()`` alone does not stop them; ``ORT_DISABLE_TELEMETRY=1`` does, but only
when it is set before onnxruntime is first imported (it is read when the library loads). app.py sets it at
start; the image sets it too. Checked versions: ``ONNXRUNTIME_TELEMETRY_CHECKED``.
"""

from __future__ import annotations

import logging
import os
import sys

from src.constants import ORT_TELEMETRY_ENV

logger = logging.getLogger(__name__)


def quiet_env() -> None:
    """Set ORT_DISABLE_TELEMETRY=1 (must run before the first ``import onnxruntime``)."""
    if os.environ.get(ORT_TELEMETRY_ENV) != "1" and "onnxruntime" in sys.modules:
        logger.warning("onnxruntime was imported before %s=1 was set: its telemetry may stay on", ORT_TELEMETRY_ENV)
    os.environ[ORT_TELEMETRY_ENV] = "1"


def quiet():
    """onnxruntime with telemetry off (env before import, then the API switch). Returns the module."""
    quiet_env()
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    return onnxruntime


def cpu_session(path: str, threads: int):
    """CPU InferenceSession on ``path`` with ``threads`` intra-op threads, telemetry off."""
    ort = quiet()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, int(threads))
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(path, sess_options=opts, providers=["CPUExecutionProvider"])
