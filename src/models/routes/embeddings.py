"""Fastembed model management and custom embedding endpoint routes."""
import os
import json
import shutil
import logging
import asyncio
from pathlib import Path
from fastapi import APIRouter, HTTPException, Form, Depends
from src.constants import EMBEDDING_ENDPOINT_FILE, FASTEMBED_CACHE_DIR, FASTEMBED_DEFAULT_MODEL
from core.middleware import require_admin
from core.runtime_paths import get_app_root

logger = logging.getLogger(__name__)

_ENDPOINT_FILE = EMBEDDING_ENDPOINT_FILE

_downloading: dict = {}

RECOMMENDED_MODELS = {
    "BAAI/bge-small-en-v1.5",
    "sentence-transformers/all-MiniLM-L6-v2",
    "nomic-ai/nomic-embed-text-v1.5-Q",
    "BAAI/bge-base-en-v1.5",
    "snowflake/snowflake-arctic-embed-m",
    "BAAI/bge-large-en-v1.5",
}


def _cache_dir() -> str:
    """Persistent cache dir (survives reboot)."""
    return FASTEMBED_CACHE_DIR


def _model_cache_name(hf_source: str) -> str:
    """HF source -> fastembed cache dir name."""
    return "models--" + hf_source.replace("/", "--")


def _model_cache_path(hf_source: str) -> Path:
    """Confined cache path for HF source."""
    root = Path(_cache_dir()).expanduser().resolve()
    raw_path = root / _model_cache_name(hf_source)
    if raw_path.is_symlink():
        raise ValueError("Model cache path must not be a symlink")
    path = raw_path.resolve(strict=False)
    try:
        path.relative_to(root)
    except ValueError:
        raise ValueError("Model cache path escapes cache root")
    return path


def _is_downloaded(hf_source: str) -> bool:
    """Model already cached?"""
    try:
        model_dir = _model_cache_path(hf_source)
    except ValueError:
        return False
    if not model_dir.is_dir():
        return False
    snapshots = model_dir / "snapshots"
    if snapshots.is_dir():
        return any(snapshots.iterdir())
    blobs = model_dir / "blobs"
    return blobs.is_dir() and any(blobs.iterdir())


def _active_model() -> str:
    """Configured fastembed model name."""
    return os.environ.get("FASTEMBED_MODEL") or FASTEMBED_DEFAULT_MODEL


def _dir_size_mb(path: str) -> float:
    """Dir size in MB."""
    total = 0
    for dirpath, _, filenames in os.walk(path):
        for f in filenames:
            fp = os.path.join(dirpath, f)
            try:
                total += os.path.getsize(fp)
            except OSError:
                pass
    return round(total / (1024 * 1024), 1)


def _load_custom_endpoint() -> dict:
    """Saved custom endpoint, if any."""
    try:
        if os.path.exists(_ENDPOINT_FILE):
            data = json.loads(Path(_ENDPOINT_FILE).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _save_custom_endpoint(data: dict):
    from core.atomic_io import atomic_write_json
    Path(_ENDPOINT_FILE).parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(str(_ENDPOINT_FILE), data, indent=2)


def apply_embedding_endpoint(url: str, model: str = "", api_key: str = "", api_key_env: str = "") -> dict:
    """Save health-checked endpoint; ``api_key_env`` = env var name, value read at use."""
    url = url.strip()
    if api_key_env and not api_key:
        from src.models.hosts import valid_env_name
        if not valid_env_name(api_key_env):
            raise HTTPException(400, "Bad token variable name")
        api_key = (os.environ.get(api_key_env) or "").strip()
    else:
        api_key_env = ""
    if not url:
        raise HTTPException(400, "URL is required")

    # SSRF: validate before request; LAN ok, metadata/non-HTTP refused
    from src.trust.url_safety import check_outbound_url
    ok, reason = check_outbound_url(
        url,
        block_private=os.getenv("EMBEDDING_BLOCK_PRIVATE_IPS", "false").lower() == "true",
    )
    if not ok:
        raise HTTPException(400, f"Rejected endpoint URL: {reason}")

    try:
        import httpx
        resp = httpx.post(
            url,
            json={"input": ["test"], "model": model or "test"},
            headers={"Authorization": f"Bearer {api_key}"} if api_key else {},
            timeout=10,
        )
        resp.raise_for_status()
    except Exception as e:
        detail = str(e).replace(api_key, "***") if api_key else str(e)
        raise HTTPException(400, f"Endpoint unreachable: {detail}")

    data = {"url": url}
    if model:
        data["model"] = model
    if api_key_env:
        data["api_key_env"] = api_key_env  # name, never value
    elif api_key:
        from core.secret_storage import encrypt
        data["api_key"] = encrypt(api_key)

    _save_custom_endpoint(data)

    try:
        from src.models.embeddings import reset_http_embed_state
        reset_http_embed_state()
    except Exception:
        pass
    try:
        from src.models.embedding_lanes import reset_embedding_lane_state
        reset_embedding_lane_state()
    except Exception:
        pass
    try:
        from src.tools.index import reset_tool_index
        reset_tool_index()
    except Exception:
        pass

    try:
        from src.models.chroma_client import reset_client
        reset_client()
    except Exception:
        pass

    logger.info(f"Custom embedding endpoint set: {url}")
    return {"success": True, "url": url, "model": model}


def clear_embedding_endpoint() -> dict:
    """Clear custom endpoint; revert to EMBEDDING_URL or local fastembed."""
    if os.path.exists(_ENDPOINT_FILE):
        os.remove(_ENDPOINT_FILE)

    try:
        from src.models.embeddings import reset_http_embed_state
        reset_http_embed_state()
    except Exception:
        pass
    try:
        from src.models.embedding_lanes import reset_embedding_lane_state
        reset_embedding_lane_state()
    except Exception:
        pass
    try:
        from src.tools.index import reset_tool_index
        reset_tool_index()
    except Exception:
        pass

    try:
        from src.models.chroma_client import reset_client
        reset_client()
    except Exception:
        pass

    logger.info("Custom embedding endpoint cleared, reverting to local fastembed")
    return {"success": True}


def setup_embedding_routes():
    router = APIRouter(prefix="/api/embeddings", dependencies=[Depends(require_admin)])

    @router.get("/models")
    def list_models():
        """Fastembed models with download status."""
        try:
            from fastembed import TextEmbedding
        except ImportError:
            raise HTTPException(503, "fastembed is not installed")

        active = _active_model()
        catalog = TextEmbedding.list_supported_models()
        result = []

        for m in catalog:
            hf_src = m.get("sources", {}).get("hf", "")
            downloaded = _is_downloaded(hf_src) if hf_src else False

            cached_size = None
            if downloaded and hf_src:
                try:
                    cached_size = _dir_size_mb(str(_model_cache_path(hf_src)))
                except ValueError:
                    cached_size = None

            result.append({
                "model": m["model"],
                "dim": m.get("dim"),
                "size_gb": m.get("size_in_GB", 0),
                "description": m.get("description", ""),
                "downloaded": downloaded,
                "downloading": m["model"] in _downloading,
                "active": m["model"] == active,
                "recommended": m["model"] in RECOMMENDED_MODELS,
                "cached_size_mb": cached_size,
            })

        result.sort(key=lambda x: (not x["active"], not x["downloaded"], x["size_gb"]))
        return result

    @router.post("/models/{model_name:path}/download")
    async def download_model(model_name: str):
        """Download model; returns when complete."""
        try:
            from fastembed import TextEmbedding
        except ImportError:
            raise HTTPException(503, "fastembed is not installed")

        catalog = {m["model"]: m for m in TextEmbedding.list_supported_models()}
        if model_name not in catalog:
            raise HTTPException(404, f"Unknown model: {model_name}")

        hf_src = catalog[model_name].get("sources", {}).get("hf", "")
        if hf_src and _is_downloaded(hf_src):
            return {"status": "already_downloaded", "model": model_name}

        if model_name in _downloading:
            return {"status": "already_downloading", "model": model_name}

        _downloading[model_name] = True
        try:
            cache = _cache_dir()
            await asyncio.to_thread(TextEmbedding, model_name=model_name, cache_dir=cache)
            return {"status": "downloaded", "model": model_name}
        except Exception as e:
            logger.error(f"Failed to download {model_name}: {e}")
            raise HTTPException(500, f"Download failed: {str(e)}")
        finally:
            _downloading.pop(model_name, None)

    @router.get("/models/{model_name:path}/status")
    def download_status(model_name: str):
        """Model download status."""
        try:
            from fastembed import TextEmbedding
        except ImportError:
            raise HTTPException(503, "fastembed is not installed")

        catalog = {m["model"]: m for m in TextEmbedding.list_supported_models()}
        if model_name not in catalog:
            raise HTTPException(404, f"Unknown model: {model_name}")

        hf_src = catalog[model_name].get("sources", {}).get("hf", "")
        downloaded = _is_downloaded(hf_src) if hf_src else False

        return {
            "model": model_name,
            "downloaded": downloaded,
            "downloading": model_name in _downloading,
        }

    @router.delete("/models/{model_name:path}")
    def delete_model(model_name: str):
        """Delete a cached model."""
        if model_name == _active_model():
            raise HTTPException(400, "Cannot delete the active embedding model")

        if model_name in _downloading:
            raise HTTPException(400, "Model is currently downloading")

        try:
            from fastembed import TextEmbedding
        except ImportError:
            raise HTTPException(503, "fastembed is not installed")

        catalog = {m["model"]: m for m in TextEmbedding.list_supported_models()}
        if model_name not in catalog:
            raise HTTPException(404, f"Unknown model: {model_name}")

        hf_src = catalog[model_name].get("sources", {}).get("hf", "")
        if not hf_src:
            raise HTTPException(400, "No cache source for this model")

        try:
            model_path = _model_cache_path(hf_src)
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not model_path.is_dir():
            return {"deleted": False, "message": "Model not cached"}

        shutil.rmtree(model_path)
        logger.info(f"Deleted cached model: {model_name} ({model_path})")
        return {"deleted": True, "model": model_name}

    @router.get("/endpoint")
    def get_endpoint():
        """Current custom endpoint config."""
        saved = _load_custom_endpoint()
        current_url = os.environ.get("EMBEDDING_URL", "")
        return {
            "url": saved.get("url", current_url),
            "model": saved.get("model", os.environ.get("EMBEDDING_MODEL", "")),
            "active": bool(saved.get("url") or current_url),
        }

    @router.post("/endpoint")
    def set_endpoint(url: str = Form(...), model: str = Form(""), api_key: str = Form("")):
        return apply_embedding_endpoint(url, model, api_key)

    @router.delete("/endpoint")
    def clear_endpoint():
        return clear_embedding_endpoint()

    return router
