"""process-wide caches for heavy local models."""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
import time
from typing import Any, Callable, Dict, Hashable, Optional

logger = logging.getLogger(__name__)

def shared_text_embedding(text_embedding_cls: Any, *, model_name: str, cache_dir: str,
                          threads: Optional[int]) -> Any:
    """Shared ``text_embedding_cls`` instance per options. Class in key keeps test doubles apart. Held in
    EMBED_MODELS, freed after FASTEMBED_IDLE_UNLOAD_SECONDS unused (callers look it up per use, never keep
    it)."""
    key = (id(text_embedding_cls), model_name, cache_dir, threads)

    def load():
        kwargs = {"model_name": model_name, "cache_dir": cache_dir}
        if threads:
            kwargs["threads"] = threads
        inst = text_embedding_cls(**kwargs)
        EMBED_MODELS.drop(lambda k: k[0] == key[0] and k[1] != model_name)
        logger.info("Shared fastembed model loaded: %s (threads=%s)", model_name, threads)
        return inst
    return EMBED_MODELS.get_or_load(key, load)


def embedding_stats() -> list:
    return [{"model": k[1], "threads": k[3]} for k in EMBED_MODELS.keys()]


def clear_shared_embeddings() -> None:
    """Drop all shared embeddings (tests; admin model switch)."""
    EMBED_MODELS.clear()


def _trim_heap() -> None:
    """Freed model memory back to the OS (glibc keeps it otherwise)."""
    from core.heap import trim
    trim()


class IdleModelCache:
    """Thread-safe ``key -> model`` cache; evicts entries unused ``ttl`` s."""

    def __init__(self, name: str, ttl: float, check_every: float,
                 clock: Callable[[], float] = time.monotonic, on_evict: Optional[Callable[[], None]] = None):
        self.on_evict = on_evict
        self.name = name
        self.ttl = float(ttl)
        self.check_every = float(check_every)
        self._clock = clock
        self._lock = threading.Lock()
        self._items: Dict[Hashable, list] = {}
        self._loading: Dict[Hashable, threading.Event] = {}
        self._sweeper: Optional[threading.Thread] = None

    def get_or_load(self, key: Hashable, loader: Callable[[], Any]) -> Any:
        while True:
            with self._lock:
                item = self._items.get(key)
                if item is not None:
                    item[1] = self._clock()
                    return item[0]
                pending = self._loading.get(key)
                if pending is None:
                    pending = self._loading[key] = threading.Event()
                    break
            pending.wait()
        try:
            model = loader()
            with self._lock:
                item = self._items.get(key)
                if item is None:
                    self._items[key] = [model, self._clock(), 0]
                else:
                    model = item[0]
                    item[1] = self._clock()
                self._start_sweeper()
            return model
        finally:
            with self._lock:
                event = self._loading.pop(key, None)
            if event is not None:
                event.set()

    def get(self, key: Hashable, default: Any = None) -> Any:
        with self._lock:
            item = self._items.get(key)
            return item[0] if item is not None else default

    def __getitem__(self, key: Hashable) -> Any:
        with self._lock:
            return self._items[key][0]

    def __setitem__(self, key: Hashable, model: Any) -> None:
        with self._lock:
            self._items[key] = [model, self._clock(), 0]

    def __delitem__(self, key: Hashable) -> None:
        with self._lock:
            del self._items[key]

    def __contains__(self, key: object) -> bool:
        with self._lock:
            return key in self._items

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    @contextmanager
    def hold_model(self, model: Any):
        """Hold ``model`` in use; held entries never evicted."""
        with self._lock:
            keys = [k for k, item in self._items.items() if item[0] is model]
            for k in keys:
                self._items[k][2] += 1
        try:
            yield model
        finally:
            now = self._clock()
            with self._lock:
                for k in keys:
                    item = self._items.get(k)
                    if item is not None and item[0] is model:
                        item[2] = max(0, item[2] - 1)
                        item[1] = now

    def evict_idle(self) -> int:
        now = self._clock()
        with self._lock:
            stale = [k for k, (_m, used, held) in self._items.items() if not held and now - used >= self.ttl]
            for k in stale:
                del self._items[k]
        if stale:
            logger.info("%s: unloaded %d idle model(s): %s", self.name, len(stale), stale)
            _trim_heap()
            if self.on_evict is not None:
                try:
                    self.on_evict()
                except Exception:
                    logger.debug("%s on_evict failed", self.name, exc_info=True)
        return len(stale)

    def drop(self, pred: Callable[[Hashable], bool]) -> None:
        """Remove entries whose key matches ``pred``."""
        with self._lock:
            for k in [k for k in self._items if pred(k)]:
                del self._items[k]

    def keys(self) -> list:
        with self._lock:
            return list(self._items)

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def stats(self) -> list:
        now = self._clock()
        with self._lock:
            return [{"key": str(k), "idle_seconds": round(now - used, 1), "in_use": held}
                    for k, (_m, used, held) in self._items.items()]

    def _start_sweeper(self) -> None:
        if self.ttl <= 0 or (self._sweeper and self._sweeper.is_alive()):
            return

        def _loop():
            while True:
                time.sleep(self.check_every)
                try:
                    self.evict_idle()
                except Exception:  # sweeper must not die
                    logger.debug("%s sweep failed", self.name, exc_info=True)
                with self._lock:
                    if not self._items:
                        self._sweeper = None
                        return

        self._sweeper = threading.Thread(target=_loop, name=f"{self.name}-idle-sweeper", daemon=True)
        self._sweeper.start()


def _whisper_cache() -> IdleModelCache:
    from src.constants import WHISPER_IDLE_CHECK_SECONDS, WHISPER_IDLE_UNLOAD_SECONDS
    return IdleModelCache("whisper", WHISPER_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS)


WHISPER_MODELS = _whisper_cache()


def _embed_cache() -> IdleModelCache:
    from src.constants import FASTEMBED_IDLE_CHECK_SECONDS, FASTEMBED_IDLE_UNLOAD_SECONDS
    return IdleModelCache("fastembed", FASTEMBED_IDLE_UNLOAD_SECONDS, FASTEMBED_IDLE_CHECK_SECONDS)


EMBED_MODELS = _embed_cache()


def _ocr_cache() -> IdleModelCache:
    from src.constants import OCR_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS
    return IdleModelCache("ocr", OCR_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS)


OCR_MODELS = _ocr_cache()


def release_torch_cache() -> None:
    """Free cached CUDA blocks after a torch model unload (torch already imported only)."""
    import sys
    torch = sys.modules.get("torch")
    if torch is None:
        return
    cuda = getattr(torch, "cuda", None)
    if cuda is not None and cuda.is_available():
        cuda.empty_cache()


def _kokoro_cache() -> IdleModelCache:
    """Kokoro TTS onnx session, freed after idle."""
    from src.constants import KOKORO_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS
    return IdleModelCache("kokoro", KOKORO_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS)


KOKORO_MODELS = _kokoro_cache()


def image_model_cache(name: str) -> IdleModelCache:
    """Idle cache for image-editor torch models (SAM masks, object grounding)."""
    from src.constants import IMAGE_MODEL_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS
    return IdleModelCache(name, IMAGE_MODEL_IDLE_UNLOAD_SECONDS, WHISPER_IDLE_CHECK_SECONDS,
                          on_evict=release_torch_cache)


def process_stats() -> dict:
    """Process uptime, CPU, peak RSS, threads from /proc."""
    import os
    out: dict = {}
    try:
        tck = os.sysconf("SC_CLK_TCK")
        with open("/proc/self/stat", encoding="ascii") as fh:
            fields = fh.read().rsplit(")", 1)[1].split()
        with open("/proc/uptime", encoding="ascii") as fh:
            boot_uptime = float(fh.read().split()[0])
        cpu_s = (int(fields[11]) + int(fields[12])) / tck
        uptime_s = max(0.0, boot_uptime - int(fields[19]) / tck)
        out.update(uptime_s=round(uptime_s, 1), cpu_s=round(cpu_s, 2), threads=int(fields[17]),
                   cpu_pct_avg=round(100 * cpu_s / uptime_s, 2) if uptime_s > 0 else None)
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmHWM:"):
                    out["peak_rss_mb"] = round(int(line.split()[1]) / 1024, 1)
    except (OSError, ValueError, IndexError, AttributeError):
        pass
    return out


def live_model_counts() -> dict:
    """Admin diagnostic: shared caches, stray sessions, RSS."""
    import gc
    counts = {"TextEmbedding": 0, "InferenceSession": 0, "WhisperModel": 0}
    for obj in gc.get_objects():
        name = type(obj).__name__
        if name in counts:
            mod = type(obj).__module__ or ""
            if name == "TextEmbedding" and not mod.startswith("fastembed"):
                continue
            if name == "InferenceSession" and not mod.startswith("onnxruntime"):
                continue
            if name == "WhisperModel" and not mod.startswith("faster_whisper"):
                continue
            counts[name] += 1
    rss_mb = None
    try:
        with open("/proc/self/status", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    rss_mb = round(int(line.split()[1]) / 1024, 1)
                    break
    except OSError:
        pass
    return {
        "rss_mb": rss_mb,
        "process": process_stats(),
        "live_objects": counts,
        "shared_embeddings": embedding_stats(),
        "whisper_cache": WHISPER_MODELS.stats(),
        "kokoro_cache": KOKORO_MODELS.stats(),
    }
