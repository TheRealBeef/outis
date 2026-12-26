"""Embedding clients: HTTP API first, else local fastembed."""

import os

from src.constants import (
    EMBEDDING_ENDPOINT_FILE, EMBEDDING_QUERY_PREFIX, EMBEDDING_SCORE_BASELINE, FASTEMBED_BATCH_SIZE,
    FASTEMBED_CACHE_DIR, FASTEMBED_DEFAULT_MODEL, FASTEMBED_DEFAULT_THREADS,
)

if os.name == "nt":
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import logging
import numpy as np
import httpx
from typing import List, Optional

from core.runtime_paths import get_app_root

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "all-minilm:l6-v2"


def _base_model(model) -> str:
    """Model id without ``@url|format`` suffix (vault / organise vec_model names)."""
    return str(model or "").split("@", 1)[0]


def query_prefix(model) -> str:
    """retrieval-query instruction for ``model`` ("" when none)."""
    return EMBEDDING_QUERY_PREFIX.get(_base_model(model), "")


def calibrate(score, model):
    """Raw cosine (float or array) -> MiniLM-scale score, so floors hold across models."""
    base = EMBEDDING_SCORE_BASELINE.get(_base_model(model), 0.0)
    return score if not base else (score - base) / (1.0 - base)


def raw_floor(floor: float, model) -> float:
    """MiniLM-scale ``floor`` as a raw cosine for ``model`` (inverse of ``calibrate``)."""
    base = EMBEDDING_SCORE_BASELINE.get(_base_model(model), 0.0)
    return floor if not base else base + float(floor) * (1.0 - base)


def _normalise(vecs: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs / np.where(norms == 0, 1, norms)


class EmbeddingClient:
    """SentenceTransformer.encode() drop-in over HTTP API."""

    def __init__(self, url: Optional[str] = None, model: Optional[str] = None, api_key: Optional[str] = None):
        self.url = url or os.getenv(
            "EMBEDDING_URL",
            f"http://{os.getenv('LLM_HOST', 'localhost')}:11434/v1/embeddings",
        )
        self.model = model or os.getenv("EMBEDDING_MODEL", _DEFAULT_MODEL)
        self.api_key = api_key or ""
        self._dim: Optional[int] = None
        self._client = httpx.Client(timeout=httpx.Timeout(connect=3.0, read=10.0, write=5.0, pool=3.0))
        self._batch_size = max(1, int(os.getenv("EMBEDDING_BATCH_SIZE", "8")))
        self._max_chars = max(200, int(os.getenv("EMBEDDING_MAX_CHARS", "900")))

    def get_sentence_embedding_dimension(self) -> int:
        """Probe endpoint for dimension if unknown."""
        if self._dim is not None:
            return self._dim
        vec = self.encode(["hello"])
        self._dim = vec.shape[1]
        logger.info(f"Embedding dimension: {self._dim} (model={self.model})")
        return self._dim

    def encode(
        self, texts: List[str], normalize_embeddings: bool = True
    ) -> np.ndarray:
        """Returns (N, dim) float32 array."""
        if not texts:
            return np.array([], dtype="float32")

        all_vecs = []
        for i in range(0, len(texts), self._batch_size):
            batch = texts[i : i + self._batch_size]
            all_vecs.extend(self._embed_batch(batch))

        vecs = np.array(all_vecs, dtype="float32")

        if normalize_embeddings and vecs.size > 0:
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norms = np.where(norms == 0, 1, norms)
            vecs = vecs / norms

        if self._dim is None and vecs.size > 0:
            self._dim = vecs.shape[1]

        return vecs

    def encode_query(self, texts: List[str]) -> np.ndarray:
        """Retrieval queries (model's query instruction when it has one)."""
        prefix = query_prefix(self.model)
        return self.encode([prefix + t for t in texts])

    def _embed_batch(self, batch: List[str]) -> List[List[float]]:
        try:
            return self._post_embeddings(batch)
        except httpx.HTTPStatusError as e:
            status = e.response.status_code if e.response is not None else None
            if status != 400:
                raise
            if len(batch) > 1:
                vecs = []
                for text in batch:
                    vecs.extend(self._embed_batch([text]))
                return vecs
            text = batch[0]
            trimmed = text[: self._max_chars]
            if trimmed != text:
                logger.warning(
                    "Embedding input exceeded endpoint context; retrying with %d chars",
                    len(trimmed),
                )
                return self._post_embeddings([trimmed])
            raise

    def _post_embeddings(self, batch: List[str]) -> List[List[float]]:
        resp = self._client.post(
            self.url,
            headers={"Authorization": f"Bearer {self.api_key}"} if self.api_key else {},
            json={"input": batch, "model": self.model},
        )
        resp.raise_for_status()
        data = resp.json()

        embeddings = data.get("data", [])
        embeddings.sort(key=lambda e: e.get("index", 0))
        return [emb["embedding"] for emb in embeddings]


class FastEmbedClient:
    """Local fastembed (ONNX) client."""

    def __init__(self, model: Optional[str] = None):
        try:
            from src.models.onnx_runtime import quiet
            quiet()
            from fastembed import TextEmbedding
        except ImportError as e:
            raise RuntimeError(
                "Local fastembed is not installed. Either install it "
                "(pip install fastembed) or point the app at a remote "
                "embeddings server."
            ) from e

        self.model = model or os.getenv("FASTEMBED_MODEL") or FASTEMBED_DEFAULT_MODEL
        cache_dir = FASTEMBED_CACHE_DIR
        os.makedirs(cache_dir, exist_ok=True)
        if os.name == "nt":
            try:
                import glob, shutil
                for _onnx in glob.glob(os.path.join(cache_dir, "**", "*.onnx"), recursive=True):
                    if os.path.islink(_onnx) and not os.path.exists(_onnx):
                        _root = _onnx
                        while os.path.basename(_root) and not os.path.basename(_root).startswith("models--"):
                            _parent = os.path.dirname(_root)
                            if _parent == _root:
                                break
                            _root = _parent
                        if os.path.basename(_root).startswith("models--"):
                            logger.warning(
                                "Embedding cache has a broken symlink (%s); clearing %s "
                                "so fastembed re-downloads real files", _onnx, _root,
                            )
                            shutil.rmtree(_root, ignore_errors=True)
            except Exception as _e:
                logger.debug("embedding cache symlink-heal skipped: %s", _e)
        raw_threads = os.getenv("FASTEMBED_THREADS", "").strip()
        threads = FASTEMBED_DEFAULT_THREADS
        if raw_threads:
            try:
                threads = int(raw_threads)
            except ValueError as exc:
                raise ValueError("FASTEMBED_THREADS must be an integer") from exc
            if not 1 <= threads <= 256:
                raise ValueError("FASTEMBED_THREADS must be between 1 and 256")
        self._load_args = (TextEmbedding, {"model_name": self.model, "cache_dir": cache_dir, "threads": threads})
        _ = self._embedding
        self._dim: Optional[int] = None
        self.url = "local://fastembed"
        logger.info(f"FastEmbed loaded model={self.model}")

    @property
    def _embedding(self):
        from src.models.cache import shared_text_embedding
        cls, kwargs = self._load_args
        return shared_text_embedding(cls, **kwargs)

    def get_sentence_embedding_dimension(self) -> int:
        if self._dim is not None:
            return self._dim
        vec = self.encode(["hello"])
        self._dim = vec.shape[1]
        logger.info(f"Embedding dimension: {self._dim} (model={self.model})")
        return self._dim

    def encode(
        self, texts: List[str], normalize_embeddings: bool = True
    ) -> np.ndarray:
        """Returns (N, dim) float32 array."""
        if not texts:
            return np.array([], dtype="float32")

        from src.models.cache import EMBED_MODELS
        with EMBED_MODELS.hold_model(self._embedding) as model:
            vecs = np.array(list(model.embed(texts, batch_size=FASTEMBED_BATCH_SIZE)), dtype="float32")

        if normalize_embeddings and vecs.size > 0:
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            norms = np.where(norms == 0, 1, norms)
            vecs = vecs / norms

        if self._dim is None and vecs.size > 0:
            self._dim = vecs.shape[1]

        return vecs

    def encode_query(self, texts: List[str]) -> np.ndarray:
        """Retrieval queries via fastembed ``query_embed`` + model's query instruction."""
        if not texts:
            return np.array([], dtype="float32")
        prefix = query_prefix(self.model)
        from src.models.cache import EMBED_MODELS
        with EMBED_MODELS.hold_model(self._embedding) as model:
            embed = getattr(model, "query_embed", None) or model.embed
            vecs = np.array(list(embed([prefix + t for t in texts], batch_size=FASTEMBED_BATCH_SIZE)),
                            dtype="float32")
        return _normalise(vecs) if vecs.size else vecs


def _load_persisted_endpoint() -> dict:
    """Custom endpoint saved from admin panel."""
    try:
        endpoint_file = EMBEDDING_ENDPOINT_FILE
        if os.path.exists(endpoint_file):
            import json
            data = json.loads(open(endpoint_file, encoding="utf-8").read())
            if data.get("url"):
                return data
    except Exception:
        pass
    return {}


def configured_endpoint() -> dict:
    """{url, model, api_key} of the HTTP embedding endpoint, {} when none. A saved endpoint has only its own key;
    EMBEDDING_API_KEY belongs to EMBEDDING_URL."""
    saved = _load_persisted_endpoint()
    env_url, env_key = os.environ.get("EMBEDDING_URL", ""), os.environ.get("EMBEDDING_API_KEY", "")
    url = saved.get("url") or env_url
    if not url:
        return {}
    api_key = env_key if url == env_url else ""
    if saved.get("api_key"):
        try:
            from core.secret_storage import decrypt
            api_key = decrypt(saved["api_key"])
        except Exception:
            logger.warning("Could not decrypt saved embedding endpoint API key")
            api_key = ""
    elif saved.get("api_key_env"):
        from src.models.hosts import valid_env_name
        name = saved["api_key_env"]
        api_key = os.environ.get(name, "") if valid_env_name(name) else ""
    return {"url": url, "model": saved.get("model") or os.environ.get("EMBEDDING_MODEL", ""), "api_key": api_key}


_http_embed_down = False


def reset_http_embed_state():
    """Clear endpoint-down latch; call on endpoint setting change."""
    global _http_embed_down
    _http_embed_down = False


def get_embedding_client():
    """HTTP API first, else local fastembed."""
    global _http_embed_down

    if not _http_embed_down:
        try:
            client = EmbeddingClient(**configured_endpoint())
            client.get_sentence_embedding_dimension()
            logger.info(f"Using HTTP embedding API: {client.url} model={client.model}")
            return client
        except Exception as e:
            _http_embed_down = True
            logger.warning(f"HTTP embedding API unavailable ({e}); using local FastEmbed for the rest of this process")

    if _local_resting():
        return None
    try:
        client = FastEmbedClient()
        client.get_sentence_embedding_dimension()
        logger.info(f"Using local FastEmbed: model={client.model}")
        _local_backoff(None)
        return client
    except ImportError:
        logger.error("fastembed not installed — run: pip install fastembed")
    except Exception as e:
        logger.error(f"FastEmbed init failed: {e}")
        _local_backoff(str(e))

    return None


def _local_state() -> dict:
    import json
    from src.constants import EMBED_LOCAL_BACKOFF_FILE
    try:
        with open(EMBED_LOCAL_BACKOFF_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _local_resting() -> bool:
    import time
    nxt = _local_state().get("next")
    if isinstance(nxt, (int, float)) and time.time() < nxt:
        logger.debug("FastEmbed load skipped: last failure backs off until %s", nxt)
        return True
    return False


def _local_backoff(error: Optional[str]) -> None:
    """``error`` None = loaded: clear; else one more failure, the wait doubles (persisted)."""
    import json
    import time
    from src.constants import EMBED_LOCAL_BACKOFF_FILE, EMBED_LOCAL_BACKOFF_SECONDS
    if error is None:
        try:
            os.remove(EMBED_LOCAL_BACKOFF_FILE)
        except OSError:
            pass
        return
    state = _local_state()
    fails = int(state.get("fails") or 0) + 1
    base, cap = EMBED_LOCAL_BACKOFF_SECONDS
    wait = min(cap, base * 2 ** (fails - 1))
    first = not state.get("noticed")
    state.update(fails=fails, next=time.time() + wait, error=error[:300], noticed=True)
    try:
        from core.json_store import write_json
        write_json(EMBED_LOCAL_BACKOFF_FILE, state, backup=False)
    except OSError:
        logger.debug("embedding backoff not saved", exc_info=True)
    if first:
        try:
            from src.notify.notifications import spawn
            spawn("system_status", "Local embedding model not loaded",
                  f"Semantic search and Tidy grouping work without it; trying again in {wait // 60} min, "
                  f"then less often. ({error[:160]})")
        except Exception:
            logger.debug("embedding notice not sent", exc_info=True)
